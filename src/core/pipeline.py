"""Pipeline de normalización en 2 pasadas mediante FFmpeg Streaming."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Callable

from src.core.dsp_calc import compute_gain_plan
from src.core.models import (
    AudioStreamInfo,
    ChannelStats,
    DspSettings,
    FileTask,
    GainPlan,
    MediaProfile,
    NormalizationMode,
    ProcessCancelledError,
)
from src.startup.ffmpeg_manager import subprocess_creation_flags

logger = logging.getLogger("normaliza.pipeline")


@dataclass(frozen=True, slots=True)
class VideoEncoderSpec:
    """Especificación de codificador H.264 (GPU o CPU) y sus flags para FFmpeg."""

    name: str
    label: str
    is_hardware: bool
    input_args: tuple[str, ...]
    encode_args: tuple[str, ...]


NVENC_ENCODER = VideoEncoderSpec(
    name="h264_nvenc",
    label="NVIDIA NVENC (CUDA)",
    is_hardware=True,
    input_args=("-hwaccel", "auto"),
    encode_args=(
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-rc",
        "vbr",
        "-cq",
        "22",
        "-b:v",
        "0",
        "-pix_fmt",
        "yuv420p",
    ),
)

AMF_ENCODER = VideoEncoderSpec(
    name="h264_amf",
    label="AMD AMF (GPU)",
    is_hardware=True,
    input_args=("-hwaccel", "auto"),
    encode_args=(
        "-c:v",
        "h264_amf",
        "-quality",
        "balanced",
        "-rc",
        "cqp",
        "-qp_i",
        "22",
        "-qp_p",
        "22",
        "-pix_fmt",
        "yuv420p",
    ),
)

QSV_ENCODER = VideoEncoderSpec(
    name="h264_qsv",
    label="Intel Quick Sync (GPU)",
    is_hardware=True,
    input_args=("-hwaccel", "auto"),
    encode_args=(
        "-c:v",
        "h264_qsv",
        "-preset",
        "medium",
        "-global_quality",
        "22",
        "-pix_fmt",
        "yuv420p",
    ),
)

CPU_X264_ENCODER = VideoEncoderSpec(
    name="libx264",
    label="CPU (libx264)",
    is_hardware=False,
    input_args=(),
    encode_args=(
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
    ),
)

HARDWARE_ENCODER_CANDIDATES: tuple[VideoEncoderSpec, ...] = (
    NVENC_ENCODER,
    AMF_ENCODER,
    QSV_ENCODER,
)


def detect_best_video_encoder(ffmpeg_path: Path) -> VideoEncoderSpec:
    """Sondea codificadores H.264 por hardware en orden de prioridad con respaldo a CPU."""
    for spec in HARDWARE_ENCODER_CANDIDATES:
        cmd = [
            str(ffmpeg_path),
            "-hide_banner",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=256x144:d=0.1:r=25",
            *spec.encode_args,
            "-f",
            "null",
            "-",
        ]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=subprocess_creation_flags(),
            )
            if res.returncode == 0:
                logger.info("Codificador de vídeo detectado: %s (%s)", spec.name, spec.label)
                return spec
        except (OSError, subprocess.SubprocessError):
            continue

    logger.info("Sin aceleración GPU disponible; se usará %s", CPU_X264_ENCODER.label)
    return CPU_X264_ENCODER


def parse_ebur128_integrated(stderr_text: str) -> float | None:
    """Extrae el Integrated Loudness (LUFS) del bloque `Summary:` de `ebur128`."""
    matches = re.findall(
        r"Integrated loudness:\s*\r?\n\s*I:\s*(-?\d+(?:\.\d+)?|-inf)\s*LUFS",
        stderr_text,
        re.IGNORECASE,
    )
    if not matches:
        return None
    raw = matches[-1].strip().lower()
    if raw in ("-inf", "-infinity"):
        return float("-inf")
    return float(raw)


def _parse_ebur128_value(raw: str) -> float:
    cleaned = raw.strip().lower()
    if cleaned in ("-inf", "-infinity"):
        return float("-inf")
    return float(cleaned)


def parse_ebur128_channels(stderr_text: str) -> tuple[float | None, float | None]:
    """Extrae `(left_lufs, right_lufs)` desde filtros `ebur128@lufs_l` / `ebur128@lufs_r`."""
    left_match = re.findall(
        r"\[ebur128@lufs_l[^\]]*\]\s*Summary:[\s\S]*?Integrated loudness:\s*\r?\n\s*I:\s*(-?\d+(?:\.\d+)?|-inf)\s*LUFS",
        stderr_text,
        re.IGNORECASE,
    )
    right_match = re.findall(
        r"\[ebur128@lufs_r[^\]]*\]\s*Summary:[\s\S]*?Integrated loudness:\s*\r?\n\s*I:\s*(-?\d+(?:\.\d+)?|-inf)\s*LUFS",
        stderr_text,
        re.IGNORECASE,
    )
    if left_match or right_match:
        left_lufs = _parse_ebur128_value(left_match[-1]) if left_match else None
        right_lufs = _parse_ebur128_value(right_match[-1]) if right_match else None
        return left_lufs, right_lufs
    return None, parse_ebur128_integrated(stderr_text)


def parse_astats_stderr(stderr_text: str) -> ChannelStats:
    """Extrae pico y RMS en dB para los canales L (1) y R (2) desde `astats`."""
    peaks: dict[int, float] = {}
    rms_vals: dict[int, float] = {}
    current_channel: int | None = None

    for line in stderr_text.splitlines():
        ch_match = re.search(r"Channel:\s*(\d+)", line)
        if ch_match:
            current_channel = int(ch_match.group(1))
            continue
        if "Overall" in line:
            current_channel = None
            continue
        if current_channel is None:
            continue

        if "Peak level dB:" in line:
            raw = line.split("Peak level dB:", 1)[1].strip().lower()
            peaks[current_channel] = float("-inf") if raw in ("-inf", "-infinity") else float(raw)
        elif "RMS level dB:" in line:
            raw = line.split("RMS level dB:", 1)[1].strip().lower()
            rms_vals[current_channel] = float("-inf") if raw in ("-inf", "-infinity") else float(raw)

    left_lufs, right_lufs = parse_ebur128_channels(stderr_text)

    if 2 in peaks and 2 in rms_vals:
        return ChannelStats(
            left_peak_db=peaks.get(1),
            right_peak_db=peaks[2],
            left_rms_db=rms_vals.get(1),
            right_rms_db=rms_vals[2],
            right_lufs=right_lufs,
            left_lufs=left_lufs,
        )

    if 1 in peaks and 1 in rms_vals:
        return ChannelStats(
            left_peak_db=None,
            right_peak_db=peaks[1],
            left_rms_db=None,
            right_rms_db=rms_vals[1],
            right_lufs=right_lufs,
            left_lufs=None,
        )

    raise RuntimeError("No se pudieron leer estadísticas de audio (astats) desde FFmpeg.")


_MP3_VALID_SAMPLE_RATES: tuple[int, ...] = (
    8000,
    11025,
    12000,
    16000,
    22050,
    24000,
    32000,
    44100,
    48000,
)
_MP3_MPEG1_BITRATES: tuple[int, ...] = (
    32,
    40,
    48,
    56,
    64,
    80,
    96,
    112,
    128,
    160,
    192,
    224,
    256,
    320,
)
_MP3_MPEG2_BITRATES: tuple[int, ...] = (
    8,
    16,
    24,
    32,
    40,
    48,
    56,
    64,
    80,
    96,
    112,
    128,
    144,
    160,
)
_LOSSLESS_AUDIO_CODECS: frozenset[str] = frozenset(
    {
        "flac",
        "alac",
        "wavpack",
        "ape",
        "tta",
        "mlp",
        "truehd",
        "dst",
        "dsd_lsbf",
        "dsd_msbf",
    }
)


def is_lossless_audio_codec(codec_name: str | None) -> bool:
    """Devuelve True si el códec de audio de entrada es sin pérdida o PCM sin comprimir."""
    codec = (codec_name or "").strip().lower()
    return codec.startswith("pcm_") or codec in _LOSSLESS_AUDIO_CODECS


def select_mp3_sample_rate(source_sample_rate: int) -> int:
    """Devuelve la frecuencia de muestreo MP3 estándar equivalente a la original."""
    if source_sample_rate <= 0:
        return 44100
    if source_sample_rate in _MP3_VALID_SAMPLE_RATES:
        return source_sample_rate
    if source_sample_rate > 48000:
        return 44100 if source_sample_rate % 44100 == 0 else 48000
    for valid_sr in _MP3_VALID_SAMPLE_RATES:
        if valid_sr >= source_sample_rate:
            return valid_sr
    return 48000


def compute_mp3_encoding_params(
    stream: AudioStreamInfo,
    *,
    mono_out: bool,
    format_bit_rate: int | None = None,
) -> tuple[int, str]:
    """Calcula `(sample_rate_hz, bitrate_str)` para MP3 equivalente a la calidad original."""
    sample_rate = select_mp3_sample_rate(stream.sample_rate)
    valid_bitrates = _MP3_MPEG1_BITRATES if sample_rate >= 32000 else _MP3_MPEG2_BITRATES
    codec = (stream.codec_name or "").strip().lower()

    if is_lossless_audio_codec(codec):
        desired = 192 if mono_out else 320
        chosen = min(valid_bitrates[-1], desired)
        chosen = min(valid_bitrates, key=lambda b: abs(b - chosen))
        return sample_rate, f"{chosen}k"

    raw_bps = stream.bit_rate or format_bit_rate
    if raw_bps is not None and raw_bps > 0:
        src_kbps = raw_bps / 1000.0
        if codec == "opus":
            equiv_mult = 1.30
        elif codec in ("aac", "vorbis", "wmav2", "wmapro"):
            equiv_mult = 1.15
        else:
            equiv_mult = 1.0

        channel_mult = 0.65 if (stream.channels >= 2 and mono_out) else 1.0
        target_kbps = src_kbps * equiv_mult * channel_mult
        if stream.channels >= 2 and mono_out:
            min_mono = 64.0 if sample_rate >= 32000 else 32.0
            target_kbps = max(min_mono, target_kbps)

        if codec == "mp3" and channel_mult == 1.0:
            chosen = min(valid_bitrates, key=lambda b: abs(b - target_kbps))
        else:
            chosen = next((b for b in valid_bitrates if b >= target_kbps), valid_bitrates[-1])
        return sample_rate, f"{chosen}k"

    fallback = 128 if mono_out else 192
    chosen = min(valid_bitrates, key=lambda b: abs(b - min(fallback, valid_bitrates[-1])))
    return sample_rate, f"{chosen}k"


def _db_to_linear(db_value: float) -> float:
    return 10.0 ** (db_value / 20.0)


def _build_limiter_filter(cfg: DspSettings) -> str:
    """Construye el limitador anti-clipping con margen extra en modo LUFS frente a picos AAC."""
    effective_ceiling = (
        cfg.limiter_ceiling_db - 1.0
        if cfg.normalization_mode == NormalizationMode.LUFS
        else cfg.limiter_ceiling_db
    )
    linear_ceiling = _db_to_linear(effective_ceiling)
    return f"alimiter=limit={linear_ceiling:.6f}:attack=5:release=80:level=false:asc=true"


def _is_mono_output(task: FileTask, stream: AudioStreamInfo) -> bool:
    if task.profile in (MediaProfile.VIDEO_AUDIO_MONO, MediaProfile.VIDEO_STEREO_MIXED_LANG):
        return True
    if stream.channels == 1:
        return True
    return False


def _select_audio_stream(task: FileTask) -> AudioStreamInfo:
    target_idx = task.selected_target_stream_index
    if target_idx is None:
        target_idx = task.probe.suggested_target_stream_index
    for stream in task.probe.audio_streams:
        if stream.stream_index == target_idx:
            return stream
    return task.probe.audio_streams[0]


def _run_ffmpeg(
    cmd: list[str],
    total_duration_s: float,
    progress_callback: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
    partial_file: Path | None = None,
) -> str:
    """Ejecuta FFmpeg leyendo progreso en tiempo real y permitiendo cancelación inmediata."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess_creation_flags(),
    )

    stderr_chunks: list[str] = []

    def _drain_stdout() -> None:
        if proc.stdout is None:
            return
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if line.startswith("out_time_us=") and total_duration_s > 0 and progress_callback:
                try:
                    us = int(line.split("=", 1)[1])
                    ratio = max(0.0, min(0.99, (us / 1_000_000.0) / total_duration_s))
                    progress_callback(ratio)
                except ValueError:
                    pass
            elif line == "progress=end" and progress_callback:
                progress_callback(1.0)

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            stderr_chunks.append(line)

    stdout_thread = threading.Thread(target=_drain_stdout, daemon=True)
    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stdout_thread.start()
    stderr_thread.start()

    try:
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                stdout_thread.join(timeout=1)
                stderr_thread.join(timeout=1)
                raise ProcessCancelledError("Operación cancelada por el usuario.")
            time.sleep(0.05)

        returncode = proc.wait()
        stdout_thread.join(timeout=2)
        stderr_thread.join(timeout=2)
        stderr_text = "".join(stderr_chunks)

        if cancel_event is not None and cancel_event.is_set():
            raise ProcessCancelledError("Operación cancelada por el usuario.")

        if returncode != 0:
            tail = "\n".join(stderr_text.splitlines()[-12:])
            raise RuntimeError(f"FFmpeg terminó con error (código {returncode}):\n{tail}")

        return stderr_text
    except ProcessCancelledError:
        if partial_file is not None:
            partial_file.unlink(missing_ok=True)
        raise
    except Exception:
        if partial_file is not None:
            partial_file.unlink(missing_ok=True)
        raise
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


class AudioNormalizationPipeline:
    """Orquesta análisis en streaming, cálculo de ganancias y reconstrucción final."""

    def __init__(
        self,
        ffmpeg_path: Path,
        ffprobe_path: Path,
        video_encoder: VideoEncoderSpec | None = None,
    ) -> None:
        self.ffmpeg_path = ffmpeg_path
        self.ffprobe_path = ffprobe_path
        self._video_encoder = video_encoder
        self._encoder_lock = threading.Lock()

    def get_video_encoder(self) -> VideoEncoderSpec:
        """Devuelve el codificador de vídeo cacheado o lo detecta de forma segura."""
        if self._video_encoder is not None:
            return self._video_encoder
        with self._encoder_lock:
            if self._video_encoder is None:
                self._video_encoder = detect_best_video_encoder(self.ffmpeg_path)
            return self._video_encoder

    def analyze_channels(
        self,
        task: FileTask,
        settings: DspSettings | None = None,
        progress_callback: Callable[[float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ChannelStats:
        """Pasada 1: ejecuta pasa banda + `astats` (y `ebur128` en modo LUFS) en streaming."""
        t0 = time.perf_counter()
        cfg = settings or DspSettings()
        stream = _select_audio_stream(task)
        source_media = (
            task.archived_original_path
            if (
                not task.source_path.exists()
                and task.archived_original_path is not None
                and task.archived_original_path.exists()
            )
            else task.source_path
        )
        filters: list[str] = []

        if stream.channels >= 2 and task.invert_lr:
            filters.append("pan=stereo|c0=c1|c1=c0")

        filters.append(f"highpass=f={cfg.bandpass_low_hz}:p=2")
        filters.append(f"lowpass=f={cfg.bandpass_high_hz}:p=2")

        is_mono_target = False
        if task.profile == MediaProfile.VIDEO_STEREO_MIXED_LANG and stream.channels >= 2:
            # Extraer canal derecho (R) como referencia en mono
            filters.append("pan=mono|c0=c1")
            is_mono_target = True
        elif task.profile == MediaProfile.VIDEO_AUDIO_MONO or stream.channels == 1:
            filters.append("pan=mono|c0=c0")
            is_mono_target = True

        base_chain = ",".join(filters)
        if cfg.normalization_mode == NormalizationMode.PEAK:
            filter_complex = f"[0:{stream.stream_index}]{base_chain},astats=metadata=0:reset=0[out1]"
            map_args = ["-map", "[out1]"]
        elif is_mono_target:
            filter_complex = (
                f"[0:{stream.stream_index}]{base_chain},asplit=2[a1][a2];"
                f"[a1]astats=metadata=0:reset=0[out1];"
                f"[a2]ebur128@lufs_r=framelog=quiet[out2]"
            )
            map_args = ["-map", "[out1]", "-map", "[out2]"]
        elif task.equal_lr:
            filter_complex = (
                f"[0:{stream.stream_index}]{base_chain},asplit=3[a1][a2][a3];"
                f"[a1]astats=metadata=0:reset=0[out1];"
                f"[a2]pan=mono|c0=c0,ebur128@lufs_l=framelog=quiet[out2];"
                f"[a3]pan=mono|c0=c1,ebur128@lufs_r=framelog=quiet[out3]"
            )
            map_args = ["-map", "[out1]", "-map", "[out2]", "-map", "[out3]"]
        else:
            filter_complex = (
                f"[0:{stream.stream_index}]{base_chain},asplit=2[a1][a2];"
                f"[a1]astats=metadata=0:reset=0[out1];"
                f"[a2]pan=mono|c0=c1,ebur128@lufs_r=framelog=quiet[out2]"
            )
            map_args = ["-map", "[out1]", "-map", "[out2]"]

        cmd = [
            str(self.ffmpeg_path),
            "-hide_banner",
            "-nostats",
            "-progress",
            "pipe:1",
            "-i",
            str(source_media),
            "-vn",
            "-sn",
            "-dn",
            "-filter_complex",
            filter_complex,
            *map_args,
            "-f",
            "null",
            "-",
        ]
        duration = stream.duration_seconds or task.probe.max_duration_seconds
        stderr_text = _run_ffmpeg(
            cmd,
            total_duration_s=duration,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
        )
        stats = parse_astats_stderr(stderr_text)
        elapsed = time.perf_counter() - t0
        lufs_str = f"{stats.right_lufs:.2f} LUFS" if stats.right_lufs is not None else "n/a"
        l_lufs_part = f" | L_lufs={stats.left_lufs:.2f} LUFS" if stats.left_lufs is not None else ""
        logger.info(
            "Pasada 1 completada en %.2fs [%s | modo=%s | equal_lr=%s | R_peak=%.2f dB | R_rms=%.2f dB | R_lufs=%s%s]",
            elapsed,
            task.source_path.name,
            cfg.normalization_mode.value,
            task.equal_lr,
            stats.right_peak_db,
            stats.right_rms_db,
            lufs_str,
            l_lufs_part,
        )
        return stats

    def render_output(
        self,
        task: FileTask,
        gain_plan: GainPlan,
        output_path: Path,
        settings: DspSettings | None = None,
        progress_callback: Callable[[float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Pasada 2: aplica pasa banda, ganancias y exporta MP4 (vídeo) o MP3 (solo audio)."""
        cfg = settings or DspSettings()
        stream = _select_audio_stream(task)
        mono_out = _is_mono_output(task, stream)
        is_audio_only = task.probe.is_audio_only

        max_dur = task.probe.max_duration_seconds
        video_dur = task.probe.video_duration_seconds or max_dur
        audio_dur = stream.duration_seconds or max_dur
        pad_video_s = 0.0 if is_audio_only else max(0.0, max_dur - video_dur)
        need_video_pad = (not is_audio_only) and (pad_video_s > cfg.duration_tolerance_s)
        need_audio_pad = (not is_audio_only) and ((max_dur - audio_dur) > cfg.duration_tolerance_s)

        limiter_filter = _build_limiter_filter(cfg)

        a_in = f"[0:{stream.stream_index}]"
        bp_chain = f"highpass=f={cfg.bandpass_low_hz}:p=2,lowpass=f={cfg.bandpass_high_hz}:p=2"

        if mono_out:
            # Canal R (o mono) normalizado con limitador
            if stream.channels >= 2:
                pre_mono = "pan=mono|c0=c0" if task.invert_lr else "pan=mono|c0=c1"
                base_chain = f"{a_in}{pre_mono},{bp_chain}"
            else:
                base_chain = f"{a_in}pan=mono|c0=c0,{bp_chain}"

            pad_part = f",apad=whole_dur={max_dur:.6f}" if need_audio_pad else ""
            filter_complex = (
                f"{base_chain},volume={gain_plan.right_gain_db:.4f}dB,"
                f"{limiter_filter}{pad_part}[aout]"
            )
            audio_bitrate = "128k"
        else:
            swap_part = "pan=stereo|c0=c1|c1=c0," if task.invert_lr else ""
            pad_part = f",apad=whole_dur={max_dur:.6f}" if need_audio_pad else ""
            filter_complex = (
                f"{a_in}{swap_part}{bp_chain},channelsplit=channel_layout=stereo[al][ar];"
                f"[al]volume={gain_plan.left_gain_db:.4f}dB,{limiter_filter}[aln];"
                f"[ar]volume={gain_plan.right_gain_db:.4f}dB,{limiter_filter}[arn];"
                f"[aln][arn]join=inputs=2:channel_layout=stereo{pad_part}[aout]"
            )
            audio_bitrate = "192k"

        t0 = time.perf_counter()

        if is_audio_only:
            mp3_sr, mp3_bitrate = compute_mp3_encoding_params(
                stream,
                mono_out=mono_out,
                format_bit_rate=task.probe.format_bit_rate,
            )
            partial_path = output_path.with_suffix(".part.mp3")
            partial_path.parent.mkdir(parents=True, exist_ok=True)
            partial_path.unlink(missing_ok=True)

            cmd = [
                str(self.ffmpeg_path),
                "-y",
                "-hide_banner",
                "-nostats",
                "-progress",
                "pipe:1",
                "-i",
                str(task.source_path),
                "-vn",
                "-sn",
                "-dn",
                "-filter_complex",
                filter_complex,
                "-map",
                "[aout]",
                "-map_metadata",
                "0",
                "-c:a",
                "libmp3lame",
                "-ar",
                str(mp3_sr),
                "-b:a",
                mp3_bitrate,
            ]
            if not mono_out:
                cmd.extend(["-joint_stereo", "0"])
            cmd.extend(["-id3v2_version", "3", "-f", "mp3", str(partial_path)])

            _run_ffmpeg(
                cmd,
                total_duration_s=audio_dur,
                progress_callback=progress_callback,
                cancel_event=cancel_event,
                partial_file=partial_path,
            )
            partial_path.replace(output_path)
            elapsed = time.perf_counter() - t0
            logger.info(
                "Pasada 2 audio completada en %.2fs [%s | codec_origen=%s | sr=%d Hz | bitrate=%s | salida=%s]",
                elapsed,
                task.source_path.name,
                stream.codec_name,
                mp3_sr,
                mp3_bitrate,
                output_path.name,
            )
            return output_path

        v_map = "0:v:0"
        if need_video_pad:
            filter_complex = (
                f"[0:v:0]tpad=stop_mode=clone:stop_duration={pad_video_s:.6f}[vout];"
                + filter_complex
            )
            v_map = "[vout]"

        can_copy_video = (task.probe.video_codec == "h264") and (not need_video_pad)
        partial_path = output_path.with_suffix(".part.mp4")
        partial_path.parent.mkdir(parents=True, exist_ok=True)
        partial_path.unlink(missing_ok=True)

        def _build_render_cmd(encoder: VideoEncoderSpec | None) -> list[str]:
            cmd: list[str] = [
                str(self.ffmpeg_path),
                "-y",
                "-hide_banner",
                "-nostats",
                "-progress",
                "pipe:1",
            ]
            if encoder is not None and encoder.input_args:
                cmd.extend(encoder.input_args)
            cmd.extend(
                [
                    "-i",
                    str(task.source_path),
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    v_map,
                    "-map",
                    "[aout]",
                ]
            )
            if encoder is None:
                cmd.extend(["-c:v", "copy"])
            else:
                cmd.extend(encoder.encode_args)

            cmd.extend(
                [
                    "-c:a",
                    "aac",
                    "-profile:a",
                    "aac_low",
                    "-aac_coder",
                    "twoloop",
                    "-aac_pns",
                    "0",
                    "-aac_is",
                    "0",
                    "-aac_tns",
                    "0",
                    "-aac_ms",
                    "0",
                    "-b:a",
                    audio_bitrate,
                    "-movflags",
                    "+faststart",
                    "-f",
                    "mp4",
                    str(partial_path),
                ]
            )
            return cmd

        if can_copy_video:
            video_mode = "copy"
            _run_ffmpeg(
                _build_render_cmd(None),
                total_duration_s=max_dur,
                progress_callback=progress_callback,
                cancel_event=cancel_event,
                partial_file=partial_path,
            )
        else:
            enc = self.get_video_encoder()
            video_mode = enc.name
            try:
                _run_ffmpeg(
                    _build_render_cmd(enc),
                    total_duration_s=max_dur,
                    progress_callback=progress_callback,
                    cancel_event=cancel_event,
                    partial_file=partial_path,
                )
            except RuntimeError:
                if not enc.is_hardware:
                    raise
                logger.warning(
                    "Codificador GPU %s falló en '%s'; reintentando con CPU libx264...",
                    enc.name,
                    task.source_path.name,
                )
                video_mode = CPU_X264_ENCODER.name
                _run_ffmpeg(
                    _build_render_cmd(CPU_X264_ENCODER),
                    total_duration_s=max_dur,
                    progress_callback=progress_callback,
                    cancel_event=cancel_event,
                    partial_file=partial_path,
                )

        partial_path.replace(output_path)
        elapsed = time.perf_counter() - t0
        logger.info(
            "Pasada 2 completada en %.2fs [%s | video=%s | codec_origen=%s | tpad=%.2fs | salida=%s]",
            elapsed,
            task.source_path.name,
            video_mode,
            task.probe.video_codec or "desconocido",
            pad_video_s if need_video_pad else 0.0,
            output_path.name,
        )
        return output_path

    def generate_preview_clips(
        self,
        task: FileTask,
        preview_dir: Path,
        settings: DspSettings | None = None,
        sample_seconds: int = 10,
        start_seconds: float | None = None,
        progress_callback: Callable[[float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, Path, GainPlan]:
        """Genera clips WAV de 10 s (antes y después) para preescucha rápida."""
        cfg = settings or DspSettings()
        source_video = (
            task.archived_original_path
            if (not task.source_path.exists() and task.archived_original_path and task.archived_original_path.exists())
            else task.source_path
        )
        stream = _select_audio_stream(task)
        mono_out = _is_mono_output(task, stream)
        duration = stream.duration_seconds or task.probe.max_duration_seconds
        max_start = max(0.0, duration - float(sample_seconds))
        if start_seconds is None:
            start_s = 0.0 if duration <= sample_seconds + 2 else min(30.0, duration * 0.2)
        else:
            start_s = max(0.0, min(float(start_seconds), max_start))

        preview_dir.mkdir(parents=True, exist_ok=True)
        stamp = int(round(start_s))
        before_wav = preview_dir / f"{task.task_id}_{stamp}_before.wav"
        after_wav = preview_dir / f"{task.task_id}_{stamp}_after.wav"

        # 1) Analizar estadísticas completas (o reutilizar las ya calculadas al desplazar +20 s)
        stats = task.channel_stats
        if stats is None:
            stats = self.analyze_channels(
                task,
                settings=cfg,
                progress_callback=lambda p: progress_callback(p * 0.5) if progress_callback else None,
                cancel_event=cancel_event,
            )
            task.channel_stats = stats

        gain_plan = compute_gain_plan(
            stats,
            peak_target_db=cfg.peak_target_db,
            rms_diff_db=cfg.rms_diff_db,
            limiter_ceiling_db=cfg.limiter_ceiling_db,
            mono_mode=mono_out,
            normalization_mode=cfg.normalization_mode,
            lufs_target=cfg.lufs_target,
            equal_lr=task.equal_lr,
        )

        # 2) Exportar clip ANTES (10 s exactos del original, sin alterar canales)
        cmd_before = [
            str(self.ffmpeg_path),
            "-y",
            "-hide_banner",
            "-nostats",
            "-progress",
            "pipe:1",
            "-ss",
            f"{start_s:.2f}",
            "-t",
            str(sample_seconds),
            "-i",
            str(source_video),
            "-vn",
            "-sn",
            "-dn",
            "-map",
            f"0:{stream.stream_index}",
            "-af",
            "anull",
            "-c:a",
            "pcm_s16le",
            str(before_wav),
        ]
        _run_ffmpeg(
            cmd_before,
            total_duration_s=float(sample_seconds),
            progress_callback=lambda p: progress_callback(0.5 + p * 0.25) if progress_callback else None,
            cancel_event=cancel_event,
            partial_file=before_wav,
        )

        # 3) Exportar clip DESPUÉS (10 s)
        limiter_filter = _build_limiter_filter(cfg)
        bp_chain = f"highpass=f={cfg.bandpass_low_hz}:p=2,lowpass=f={cfg.bandpass_high_hz}:p=2"
        if mono_out:
            if stream.channels >= 2:
                pre_mono = "pan=mono|c0=c0" if task.invert_lr else "pan=mono|c0=c1"
                after_fc = f"[0:a:0]{pre_mono},{bp_chain},volume={gain_plan.right_gain_db:.4f}dB,{limiter_filter}[aout]"
            else:
                after_fc = f"[0:a:0]pan=mono|c0=c0,{bp_chain},volume={gain_plan.right_gain_db:.4f}dB,{limiter_filter}[aout]"
        else:
            swap_part = "pan=stereo|c0=c1|c1=c0," if task.invert_lr else ""
            after_fc = (
                f"[0:a:0]{swap_part}{bp_chain},channelsplit=channel_layout=stereo[al][ar];"
                f"[al]volume={gain_plan.left_gain_db:.4f}dB,{limiter_filter}[aln];"
                f"[ar]volume={gain_plan.right_gain_db:.4f}dB,{limiter_filter}[arn];"
                f"[aln][arn]join=inputs=2:channel_layout=stereo[aout]"
            )

        cmd_after = [
            str(self.ffmpeg_path),
            "-y",
            "-hide_banner",
            "-nostats",
            "-progress",
            "pipe:1",
            "-i",
            str(before_wav),
            "-filter_complex",
            after_fc,
            "-map",
            "[aout]",
            "-c:a",
            "pcm_s16le",
            str(after_wav),
        ]
        _run_ffmpeg(
            cmd_after,
            total_duration_s=float(sample_seconds),
            progress_callback=lambda p: progress_callback(0.75 + p * 0.25) if progress_callback else None,
            cancel_event=cancel_event,
            partial_file=after_wav,
        )

        return before_wav, after_wav, gain_plan
