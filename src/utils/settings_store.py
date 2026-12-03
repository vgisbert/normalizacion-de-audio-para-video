"""Persistencia atómica de preferencias de usuario en config.json."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from src.config import (
    BASE_DIR,
    DEFAULT_BANDPASS_HIGH_HZ,
    DEFAULT_BANDPASS_LOW_HZ,
    DEFAULT_CHANNEL_RMS_DIFF_DB,
    DEFAULT_DURATION_TOLERANCE_SECONDS,
    DEFAULT_LANGUAGE,
    DEFAULT_LUFS_TARGET,
    DEFAULT_MAX_WORKERS,
    DEFAULT_MEDIA_MODE,
    DEFAULT_NORMALIZATION_MODE,
    MAX_MAX_WORKERS,
    MIN_MAX_WORKERS,
    SUPPORTED_LANGUAGES,
    SUPPORTED_MEDIA_MODES,
    SUPPORTED_NORMALIZATION_MODES,
)


@dataclass(slots=True)
class UserSettings:
    """Ajustes editables persistidos localmente en `config.json`."""

    bandpass_low_hz: int = DEFAULT_BANDPASS_LOW_HZ
    bandpass_high_hz: int = DEFAULT_BANDPASS_HIGH_HZ
    normalization_mode: str = DEFAULT_NORMALIZATION_MODE
    lufs_target: float = DEFAULT_LUFS_TARGET
    channel_rms_diff_db: float = DEFAULT_CHANNEL_RMS_DIFF_DB
    max_workers: int = DEFAULT_MAX_WORKERS
    media_mode: str = DEFAULT_MEDIA_MODE
    language: str = DEFAULT_LANGUAGE
    last_dir: str = ""
    duration_tolerance_s: float = DEFAULT_DURATION_TOLERANCE_SECONDS


def load_settings(path: Path = BASE_DIR / "config.json") -> UserSettings:
    """Carga los ajustes desde `config.json`, devolviendo valores por defecto si falta o falla."""
    defaults = UserSettings()
    if not path.exists():
        return defaults
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return defaults
    except (OSError, json.JSONDecodeError):
        return defaults

    low_hz = _clamp_int(raw.get("bandpass_low_hz"), 20, 5000, defaults.bandpass_low_hz)
    high_hz = _clamp_int(raw.get("bandpass_high_hz"), 1000, 20000, defaults.bandpass_high_hz)
    if low_hz >= high_hz:
        low_hz, high_hz = defaults.bandpass_low_hz, defaults.bandpass_high_hz

    norm_mode = str(raw.get("normalization_mode", defaults.normalization_mode)).lower()
    if norm_mode not in SUPPORTED_NORMALIZATION_MODES:
        norm_mode = defaults.normalization_mode

    try:
        lufs_target = float(raw.get("lufs_target", defaults.lufs_target))
        if lufs_target < -24.0 or lufs_target > -12.0:
            lufs_target = defaults.lufs_target
    except (TypeError, ValueError):
        lufs_target = defaults.lufs_target

    try:
        rms_diff_db = float(raw.get("channel_rms_diff_db", defaults.channel_rms_diff_db))
        if rms_diff_db < -40.0 or rms_diff_db > 0.0:
            rms_diff_db = defaults.channel_rms_diff_db
    except (TypeError, ValueError):
        rms_diff_db = defaults.channel_rms_diff_db

    lang = str(raw.get("language", defaults.language)).lower()
    if lang not in SUPPORTED_LANGUAGES:
        lang = defaults.language

    last_dir = str(raw.get("last_dir", ""))
    try:
        tol = float(raw.get("duration_tolerance_s", defaults.duration_tolerance_s))
        if tol < 0.0 or tol > 5.0:
            tol = defaults.duration_tolerance_s
    except (TypeError, ValueError):
        tol = defaults.duration_tolerance_s

    max_workers = _clamp_int(
        raw.get("max_workers"),
        MIN_MAX_WORKERS,
        MAX_MAX_WORKERS,
        defaults.max_workers,
    )

    media_mode = str(raw.get("media_mode", defaults.media_mode)).lower()
    if media_mode not in SUPPORTED_MEDIA_MODES:
        media_mode = defaults.media_mode

    return UserSettings(
        bandpass_low_hz=low_hz,
        bandpass_high_hz=high_hz,
        normalization_mode=norm_mode,
        lufs_target=round(lufs_target, 1),
        channel_rms_diff_db=round(rms_diff_db, 1),
        max_workers=max_workers,
        media_mode=media_mode,
        language=lang,
        last_dir=last_dir,
        duration_tolerance_s=tol,
    )


def save_settings(
    settings: UserSettings,
    path: Path = BASE_DIR / "config.json",
) -> Path:
    """Guarda los ajustes de forma atómica en UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(asdict(settings), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(path)
    return path


def _clamp_int(value: object, min_val: int, max_val: int, fallback: int) -> int:
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if parsed < min_val or parsed > max_val:
        return fallback
    return parsed
