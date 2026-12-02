"""Configuración centralizada y parámetros por defecto de Normaliza."""

from __future__ import annotations

from pathlib import Path

# Rutas principales del proyecto
BASE_DIR: Path = Path(__file__).resolve().parent.parent
ASSETS_DIR: Path = BASE_DIR / "assets"
BIN_DIR: Path = BASE_DIR / "bin"
BACKUPS_DIR: Path = BASE_DIR / "backups"
LOGS_DIR: Path = BASE_DIR / "logs"

# Identidad visual e icono de la aplicación en Windows (ventana y barra de tareas)
APP_USER_MODEL_ID: str = "Normaliza.AudioVideo.App.1"
ICON_ICO_PATH: Path = ASSETS_DIR / "normaliza.ico"
ICON_PNG_PATH: Path = ASSETS_DIR / "normaliza.png"

# Formatos multimedia soportados (procesamiento exclusivo de vídeo)
SUPPORTED_VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mkv", ".mov", ".mts"})
SUPPORTED_EXTENSIONS: frozenset[str] = SUPPORTED_VIDEO_EXTENSIONS

# Formato único normalizado de salida
OUTPUT_CONTAINER_EXTENSION: str = ".mp4"
OUTPUT_VIDEO_CODEC: str = "libx264"
OUTPUT_AUDIO_CODEC: str = "aac"
OUTPUT_AUDIO_PROFILE: str = "aac_low"
PROCESSED_SUFFIX: str = "_N"
ORIGINALS_SUBDIR_NAME: str = "Original"

# Parámetros DSP por defecto (160 Hz - 10 kHz editable en Configuración)
DEFAULT_BANDPASS_LOW_HZ: int = 160
DEFAULT_BANDPASS_HIGH_HZ: int = 10000
DEFAULT_NORMALIZATION_MODE: str = "lufs"
SUPPORTED_NORMALIZATION_MODES: tuple[str, ...] = ("peak", "lufs")
DEFAULT_PEAK_TARGET_DB: float = -1.0
DEFAULT_LUFS_TARGET: float = -16.0
DEFAULT_CHANNEL_RMS_DIFF_DB: float = -15.0
DEFAULT_LIMITER_CEILING_DB: float = -1.0
DEFAULT_DURATION_TOLERANCE_SECONDS: float = 0.25
PREVIEW_SAMPLE_SECONDS: int = 10

# Internacionalización (i18n) y detección de pistas multipista por idioma activo
DEFAULT_LANGUAGE: str = "es"
SUPPORTED_LANGUAGES: tuple[str, ...] = ("es", "en", "fr", "de", "it")

# Ordenado de mayor a menor prioridad: primero etiquetas explícitas (ej. QuickTime `tags.name`),
# después códigos ISO estándar (`tags.language`).
LANGUAGE_TRACK_PATTERNS: dict[str, tuple[str, ...]] = {
    "es": ("e-s", "español", "castellano", "spanish", "es", "spa", "esp", "sp"),
    "en": ("e", "english", "inglés", "ingles", "en", "eng"),
    "fr": ("e-f", "français", "francais", "french", "francés", "frances", "fr", "fra", "fre"),
    "de": ("e-g", "deutsch", "german", "alemán", "aleman", "de", "deu", "ger"),
    "it": ("e-i", "italiano", "italian", "it", "ita"),
}

# Límites y parámetros operativos
MAX_TARGET_RAM_MB: int = 500
FFMPEG_LOCK_FILENAME: str = "normaliza.lock"
DEFAULT_MAX_WORKERS: int = 4
MIN_MAX_WORKERS: int = 1
MAX_MAX_WORKERS: int = 16
