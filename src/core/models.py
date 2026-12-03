"""Modelos de datos del dominio para inspección, multiidioma, DSP y cola de trabajo."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import uuid

from src.config import (
    DEFAULT_BANDPASS_HIGH_HZ,
    DEFAULT_BANDPASS_LOW_HZ,
    DEFAULT_CHANNEL_RMS_DIFF_DB,
    DEFAULT_DURATION_TOLERANCE_SECONDS,
    DEFAULT_LIMITER_CEILING_DB,
    DEFAULT_LUFS_TARGET,
    DEFAULT_PEAK_TARGET_DB,
)


class ProcessCancelledError(Exception):
    """Excepción controlada al cancelar un proceso en ejecución."""


class NormalizationMode(str, Enum):
    """Modo de referencia para normalizar el canal derecho (R) o mono."""

    PEAK = "peak"
    LUFS = "lufs"


class MediaMode(str, Enum):
    """Tipo de archivos procesados por la aplicación (vídeo a MP4 o audio a MP3)."""

    VIDEO = "video"
    AUDIO = "audio"


class AppLanguage(str, Enum):
    """Idiomas soportados en la pestaña de Configuración."""

    ES = "es"
    EN = "en"
    FR = "fr"
    DE = "de"
    IT = "it"


class MediaProfile(str, Enum):
    """Perfiles de tratamiento para vídeos de entrada."""

    VIDEO_STEREO_BILINGUAL_LR = "video_stereo_l_en_r_target"
    VIDEO_AUDIO_MONO = "video_audio_mono"
    VIDEO_STEREO_MIXED_LANG = "video_stereo_mixed_lang"
    VIDEO_MULTITRACK = "video_multitrack"


class TaskStatus(str, Enum):
    """Estados posibles de una fila en la Tabla Inteligente."""

    PENDING = "Pendiente"
    NEEDS_CONFIRMATION = "Requiere confirmación"
    ANALYZING = "Analizando"
    PROCESSING = "Procesando"
    COMPLETED = "Completado"
    CANCELLED = "Cancelado"
    ERROR = "Error"


@dataclass(frozen=True, slots=True)
class DspSettings:
    """Parámetros activos de filtrado y normalización."""

    bandpass_low_hz: int = DEFAULT_BANDPASS_LOW_HZ
    bandpass_high_hz: int = DEFAULT_BANDPASS_HIGH_HZ
    normalization_mode: NormalizationMode = NormalizationMode.LUFS
    peak_target_db: float = DEFAULT_PEAK_TARGET_DB
    lufs_target: float = DEFAULT_LUFS_TARGET
    rms_diff_db: float = DEFAULT_CHANNEL_RMS_DIFF_DB
    limiter_ceiling_db: float = DEFAULT_LIMITER_CEILING_DB
    duration_tolerance_s: float = DEFAULT_DURATION_TOLERANCE_SECONDS


@dataclass(slots=True)
class AudioStreamInfo:
    """Metadatos de una pista de audio detectada con ffprobe."""

    stream_index: int
    channels: int
    codec_name: str
    sample_rate: int
    duration_seconds: float | None = None
    language: str | None = None
    title: str | None = None
    track_name: str | None = None
    bit_rate: int | None = None

    @property
    def display_label(self) -> str:
        """Etiqueta legible de pista para selectores y diálogos multipista."""
        label_name = self.track_name or self.title or "Sin nombre"
        lang_part = f", lang: {self.language}" if self.language else ""
        return (
            f"Pista #{self.stream_index} — {label_name} "
            f"({self.codec_name}, {self.channels} ch, {self.sample_rate} Hz{lang_part})"
        )


@dataclass(slots=True)
class MediaProbeResult:
    """Resultado completo de inspección de un archivo de vídeo o audio."""

    source_path: Path
    file_size_bytes: int
    container_format: str
    video_codec: str | None
    video_duration_seconds: float | None
    audio_streams: list[AudioStreamInfo] = field(default_factory=list)
    detected_profile: MediaProfile | None = None
    suggested_target_stream_index: int | None = None
    lr_correlation_score: float | None = None
    is_audio_only: bool = False
    format_bit_rate: int | None = None

    @property
    def max_duration_seconds(self) -> float:
        """Devuelve la mayor duración entre el flujo de vídeo y las pistas de audio."""
        durations = [s.duration_seconds for s in self.audio_streams if s.duration_seconds is not None]
        if self.video_duration_seconds is not None:
            durations.append(self.video_duration_seconds)
        return max(durations) if durations else 0.0


@dataclass(frozen=True, slots=True)
class ChannelStats:
    """Mediciones acústicas obtenidas en la primera pasada tras el filtro pasa banda."""

    left_peak_db: float | None
    right_peak_db: float
    left_rms_db: float | None
    right_rms_db: float
    right_lufs: float | None = None
    left_lufs: float | None = None


@dataclass(frozen=True, slots=True)
class GainPlan:
    """Plan de ganancias lineales/dB calculadas para la segunda pasada."""

    right_gain_db: float
    left_gain_db: float
    right_rms_after_norm_db: float
    left_target_rms_db: float
    clipping_risk_left: bool = False


@dataclass(slots=True)
class FileTask:
    """Elemento en cola representado en la Tabla Inteligente de la interfaz."""

    source_path: Path
    probe: MediaProbeResult
    profile: MediaProfile
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    selected: bool = True
    invert_lr: bool = False
    equal_lr: bool = False
    confirmed: bool = True
    selected_target_stream_index: int | None = None
    output_path: Path | None = None
    archived_original_path: Path | None = None
    channel_stats: ChannelStats | None = None
    gain_plan: GainPlan | None = None
    status_detail: str = ""
    error_message: str | None = None
