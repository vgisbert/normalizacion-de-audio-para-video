"""Inspección multimedia con ffprobe, detección multipista y correlación L/R."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import threading
import time

from src.config import DEFAULT_LANGUAGE, LANGUAGE_TRACK_PATTERNS
from src.core.models import (
    AppLanguage,
    AudioStreamInfo,
    MediaMode,
    MediaProbeResult,
    MediaProfile,
    ProcessCancelledError,
)
from src.startup.ffmpeg_manager import subprocess_creation_flags


def _parse_optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)  # type: ignore[arg-type]
        return parsed if math.isfinite(parsed) else None
    except (TypeError, ValueError):
        return None


def _parse_optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(float(value))  # type: ignore[arg-type]
        return parsed if parsed > 0 else None
    except (TypeError, ValueError):
        return None


def _parse_astats_channel_rms(stderr_text: str) -> dict[int, float]:
    """Extrae el RMS level dB por número de canal desde la salida de `astats`."""
    rms_by_channel: dict[int, float] = {}
    current_channel: int | None = None
    for line in stderr_text.splitlines():
        ch_match = re.search(r"Channel:\s*(\d+)", line)
        if ch_match:
            current_channel = int(ch_match.group(1))
            continue
        if "Overall" in line:
            current_channel = None
            continue
        if current_channel is not None and "RMS level dB:" in line:
            val_str = line.split("RMS level dB:", 1)[1].strip().lower()
            rms_by_channel[current_channel] = (
                float("-inf") if val_str in ("-inf", "-infinity") else float(val_str)
            )
    return rms_by_channel


def match_target_audio_stream(
    audio_streams: list[AudioStreamInfo],
    target_language: AppLanguage = AppLanguage(DEFAULT_LANGUAGE),
) -> int | None:
    """Selecciona el `stream_index` de la pista acorde al idioma configurado.

    Prioriza `tags.name` / `tags.title` (ej. `E-S`, `E-F`, `E-G`, `E-I`, `E`)
    antes que `tags.language`, ya que los contenedores QuickTime/MOV pueden tener
    `language=eng` en pistas bilingües.
    """
    if not audio_streams:
        return None

    patterns = LANGUAGE_TRACK_PATTERNS.get(
        target_language.value,
        LANGUAGE_TRACK_PATTERNS[DEFAULT_LANGUAGE],
    )

    # 1. Coincidencia exacta sobre track_name / title (ej. "e-s" == "e-s")
    for pattern in patterns:
        for stream in audio_streams:
            for candidate in (stream.track_name, stream.title):
                if candidate and candidate.strip().lower() == pattern:
                    return stream.stream_index

    # 2. Coincidencia por tokens separados en track_name / title (evita "e" dentro de "e-s")
    for pattern in patterns:
        if len(pattern) <= 1:
            continue
        token_re = re.compile(rf"(?<![a-z0-9]){re.escape(pattern)}(?![a-z0-9])", re.IGNORECASE)
        for stream in audio_streams:
            for candidate in (stream.track_name, stream.title):
                if candidate and token_re.search(candidate):
                    return stream.stream_index

    # 3. Respaldo por código ISO en tags.language
    for pattern in patterns:
        for stream in audio_streams:
            if stream.language and stream.language.strip().lower() == pattern:
                return stream.stream_index

    return audio_streams[0].stream_index


def estimate_lr_similarity(
    file_path: Path,
    stream_index: int,
    ffmpeg_path: Path,
    sample_seconds: int = 30,
    cancel_event: threading.Event | None = None,
) -> float | None:
    """Estima la similitud entre los canales L y R en `[0.0, 1.0]` mediante matriz Mid/Side."""
    if cancel_event is not None and cancel_event.is_set():
        raise ProcessCancelledError("Inspección cancelada por el usuario.")

    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-nostats",
        "-t",
        str(sample_seconds),
        "-i",
        str(file_path),
        "-map",
        f"0:{stream_index}",
        "-af",
        "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0-0.5*c1,astats=metadata=0:reset=0",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess_creation_flags(),
    )
    stderr_chunks: list[str] = []

    def _drain_stderr() -> None:
        if proc.stderr is not None:
            for line in proc.stderr:
                stderr_chunks.append(line)

    drain_thread = threading.Thread(target=_drain_stderr, daemon=True)
    drain_thread.start()

    deadline = time.monotonic() + 30.0
    try:
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                drain_thread.join(timeout=1)
                raise ProcessCancelledError("Inspección L/R cancelada por el usuario.")
            if time.monotonic() > deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                drain_thread.join(timeout=1)
                return None
            time.sleep(0.05)

        drain_thread.join(timeout=2)
    finally:
        if proc.stderr is not None:
            proc.stderr.close()

    stderr_text = "".join(stderr_chunks)
    if proc.returncode != 0:
        return None

    rms_map = _parse_astats_channel_rms(stderr_text)
    mid_rms = rms_map.get(1)
    side_rms = rms_map.get(2)
    if mid_rms is None or side_rms is None:
        return None
    if math.isinf(mid_rms) and mid_rms < 0:
        return 0.0
    if math.isinf(side_rms) and side_rms < 0:
        return 1.0

    # Si Mid >> Side (p. ej. > 12 dB), L y R son prácticamente idénticos (mono/mezclados)
    diff = mid_rms - side_rms
    score = max(0.0, min(1.0, diff / 14.0))
    return round(score, 3)


def probe_media(
    file_path: Path,
    ffprobe_path: Path,
    ffmpeg_path: Path | None = None,
    target_language: AppLanguage = AppLanguage(DEFAULT_LANGUAGE),
    cancel_event: threading.Event | None = None,
    media_mode: MediaMode = MediaMode.VIDEO,
) -> MediaProbeResult:
    """Inspecciona pistas, códecs, idiomas y duraciones de un archivo de vídeo o audio."""
    if cancel_event is not None and cancel_event.is_set():
        raise ProcessCancelledError("Inspección cancelada por el usuario.")

    cmd = [
        str(ffprobe_path),
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(file_path),
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess_creation_flags(),
    )
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []

    def _drain(stream_obj: object, target: list[str]) -> None:
        if stream_obj is not None:
            for line in stream_obj:  # type: ignore[union-attr]
                target.append(line)

    t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_chunks), daemon=True)
    t_out.start()
    t_err.start()

    deadline = time.monotonic() + 30.0
    try:
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                t_out.join(timeout=1)
                t_err.join(timeout=1)
                raise ProcessCancelledError("Inspección cancelada por el usuario.")
            if time.monotonic() > deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                t_out.join(timeout=1)
                t_err.join(timeout=1)
                raise RuntimeError(f"Tiempo de espera agotado al inspeccionar '{file_path.name}'.")
            time.sleep(0.05)

        t_out.join(timeout=2)
        t_err.join(timeout=2)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()

    if cancel_event is not None and cancel_event.is_set():
        raise ProcessCancelledError("Inspección cancelada por el usuario.")

    stdout_text = "".join(stdout_chunks)
    stderr_text = "".join(stderr_chunks)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe falló al inspeccionar '{file_path.name}': {stderr_text.strip()}"
        )

    payload = json.loads(stdout_text or "{}")
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    format_duration = _parse_optional_float(fmt.get("duration"))
    format_bit_rate = _parse_optional_int(fmt.get("bit_rate"))

    video_codec: str | None = None
    video_duration: float | None = None
    audio_streams: list[AudioStreamInfo] = []

    for s in streams:
        codec_type = s.get("codec_type")
        tags = s.get("tags") or {}
        disposition = s.get("disposition") or {}
        is_attached_pic = bool(disposition.get("attached_pic"))
        if codec_type == "video" and not is_attached_pic and video_codec is None:
            video_codec = s.get("codec_name")
            video_duration = _parse_optional_float(s.get("duration")) or format_duration
        elif codec_type == "audio":
            audio_streams.append(
                AudioStreamInfo(
                    stream_index=int(s["index"]),
                    channels=int(s.get("channels") or 2),
                    codec_name=str(s.get("codec_name") or "unknown"),
                    sample_rate=int(s.get("sample_rate") or 44100),
                    duration_seconds=_parse_optional_float(s.get("duration")) or format_duration,
                    language=tags.get("language"),
                    title=tags.get("title"),
                    track_name=tags.get("name"),
                    bit_rate=_parse_optional_int(s.get("bit_rate")),
                )
            )

    is_audio_only = media_mode == MediaMode.AUDIO
    if is_audio_only:
        video_codec = None
        video_duration = None
        if len(audio_streams) == 1 and audio_streams[0].bit_rate is None and format_bit_rate is not None:
            audio_streams[0].bit_rate = format_bit_rate
    elif video_codec is None:
        raise ValueError(f"El archivo '{file_path.name}' no contiene flujo de vídeo.")

    if not audio_streams:
        raise ValueError(f"El archivo '{file_path.name}' no contiene pistas de audio.")

    suggested_stream: int | None = None
    lr_similarity: float | None = None

    if len(audio_streams) > 1:
        profile = MediaProfile.VIDEO_MULTITRACK
        suggested_stream = match_target_audio_stream(audio_streams, target_language)
    else:
        only_stream = audio_streams[0]
        suggested_stream = only_stream.stream_index
        if only_stream.channels == 1:
            profile = MediaProfile.VIDEO_AUDIO_MONO
        else:
            if ffmpeg_path is not None:
                lr_similarity = estimate_lr_similarity(
                    file_path,
                    only_stream.stream_index,
                    ffmpeg_path,
                    cancel_event=cancel_event,
                )
            if lr_similarity is not None and lr_similarity >= 0.90:
                profile = MediaProfile.VIDEO_STEREO_MIXED_LANG
            else:
                profile = MediaProfile.VIDEO_STEREO_BILINGUAL_LR

    return MediaProbeResult(
        source_path=file_path,
        file_size_bytes=file_path.stat().st_size,
        container_format=str(fmt.get("format_name") or file_path.suffix.lstrip(".")),
        video_codec=video_codec,
        video_duration_seconds=video_duration,
        audio_streams=audio_streams,
        detected_profile=profile,
        suggested_target_stream_index=suggested_stream,
        lr_correlation_score=lr_similarity,
        is_audio_only=is_audio_only,
        format_bit_rate=format_bit_rate,
    )
