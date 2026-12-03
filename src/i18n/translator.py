"""Gestor de traducciones y reglas idiomáticas según la Configuración activa.

Enfoque por fases: durante las iteraciones iniciales de desarrollo y depuración
la aplicación opera exclusivamente en Español (`es`) por defecto, manteniendo
todas las llamadas de interfaz, ayudas, referencia del canal R y detección
multipista desacopladas a través de este módulo para habilitar `en`, `fr`, `de`
e `it` tras la depuración completa.
"""

from __future__ import annotations

from src.config import DEFAULT_LANGUAGE, LANGUAGE_TRACK_PATTERNS
from src.core.models import AppLanguage, MediaProfile, TaskStatus

_ES_CATALOG: dict[str, str] = {
    "app.title": "Normaliza — Normalizador de Audio y Vídeo",
    "app.subtitle": "Arquitectura FFmpeg Streaming · Salida MP4 (AVC + AAC LC)",
    "app.subtitle_audio": "Arquitectura FFmpeg Streaming · Salida MP3 (calidad y muestreo equivalentes)",
    "tab.process": "Procesado",
    "tab.settings": "Configuración",
    "btn.add_files": "Añadir vídeos",
    "btn.add_files_audio": "Añadir audios",
    "btn.add_folder": "Añadir carpeta",
    "btn.clear_list": "Limpiar lista",
    "btn.open_output_dir": "Abrir carpeta",
    "btn.start": "Iniciar normalización",
    "btn.cancel": "Cancelar",
    "btn.preview_short": "▶ 10s",
    "btn.track_select": "Pista",
    "track.single_mono": "Mono",
    "track.single_stereo": "Estéreo",
    "track.single_generic": "Única",
    "btn.confirm": "Confirmar",
    "btn.save": "Guardar ajustes",
    "btn.restore_defaults": "Restaurar valores por defecto",
    "btn.check_ffmpeg": "Comprobar / actualizar FFmpeg",
    "btn.download_ffmpeg": "Descargar FFmpeg",
    "btn.create_backup": "Crear copia de seguridad",
    "col.file": "Archivo",
    "col.size_duration": "Peso / Duración",
    "col.profile": "Perfil detectado",
    "col.track_lr": "Pista / L↔R",
    "col.levels": "Niveles dB",
    "col.status": "Estado / Progreso",
    "col.actions": "Acciones",
    "label.invert_lr": "Inv. L/R",
    "label.equal_lr": "Igual L y R",
    "label.channel_r": "Canal R (Español)",
    "label.empty_table": "Añade vídeos o carpetas (recursivo, excluye Original/ y *_N) para comenzar.",
    "label.empty_table_audio": "Añade audios o carpetas (recursivo, excluye Original/ y *_N) para comenzar.",
    "status.ready": "Listo. Añade vídeos para comenzar.",
    "status.ready_audio": "Listo. Añade audios para comenzar.",
    "status.checking_ffmpeg": "Comprobando FFmpeg...",
    "status.downloading_ffmpeg": "Descargando FFmpeg ({percent:.0f}%)...",
    "status.scanning_files": "Analizando archivos ({current}/{total}): {name}",
    "status.processing_task": "Procesando ({current}/{total}): {name} — {phase}",
    "status.processing_parallel": "Procesando en paralelo ({active} activos · {done}/{total} completados)",
    "status.cancelling": "Cancelando operación en curso y limpiando temporales...",
    "status.cancelled": "Operación cancelada por el usuario.",
    "status.finished": "Cola finalizada: {ok} completados, {err} con error.",
    "phase.pass1": "Pasada 1/2 (análisis RMS/pico)",
    "phase.pass2": "Pasada 2/2 (renderizado)",
    "settings.bandpass_title": "Filtro pasa banda (Paso 4.1)",
    "settings.bandpass_help": "Elimina frecuencias fuera de la voz humana antes de medir y normalizar. Por defecto: 160 Hz – 10000 Hz.",
    "settings.low_hz": "Frecuencia mínima (Hz):",
    "settings.high_hz": "Frecuencia máxima (Hz):",
    "settings.norm_title": "Modo de normalización (Paso 4.2)",
    "settings.norm_help": (
        "Clásico ajusta el pico máximo de R a -1 dB (idéntico a Sound Forge). "
        "Loudness EBU R128 normaliza el volumen percibido en LUFS manteniendo el límite de pico en -1 dB."
    ),
    "settings.norm_mode_label": "Método:",
    "settings.norm_mode_peak": "Clásico (Pico -1 dB, como Sound Forge)",
    "settings.norm_mode_lufs": "Loudness EBU R128 (LUFS)",
    "settings.lufs_target_label": "Objetivo (LUFS):",
    "settings.rms_diff_label": "Diferencial L respecto a R (dB RMS):",
    "settings.rms_diff_hint": "(rango: -40.0 a 0.0 dB · defecto: -15.0 dB)",
    "settings.media_mode_title": "Tipo de archivos (Vídeo / Audio)",
    "settings.media_mode_help": (
        "Elige si deseas normalizar archivos de vídeo (salida MP4) o cualquier archivo de audio "
        "(salida MP3 con calidad y muestreo equivalentes al original, incluyendo L inglés / R español)."
    ),
    "settings.media_mode_label": "Modo activo:",
    "settings.media_mode_video": "Vídeo → MP4 (AVC + AAC LC)",
    "settings.media_mode_audio": "Audio → MP3 (calidad original)",
    "settings.perf_title": "Rendimiento y aceleración",
    "settings.perf_help": (
        "Procesa varios vídeos simultáneamente para aprovechar múltiples núcleos de CPU. "
        "Si un vídeo necesita recodificación, Normaliza utiliza automáticamente GPU "
        "(NVIDIA NVENC / AMD AMF / Intel QSV) cuando está disponible."
    ),
    "settings.parallel_workers_label": "Procesos en paralelo:",
    "settings.parallel_workers_hint": "(rango: 1 a 16 · defecto: 4)",
    "settings.hw_detecting": "Aceleración de vídeo: detectando GPU...",
    "settings.hw_ready_gpu": "Aceleración de vídeo GPU activa: {label} [{encoder}] (copia directa -c:v copy en H.264)",
    "settings.hw_ready_cpu": "Aceleración de vídeo: {label} (copia directa -c:v copy en H.264)",
    "settings.language_title": "Idioma de aplicación, canal R y multipista",
    "settings.language_label": "Idioma activo:",
    "settings.language_help": (
        "En esta fase de desarrollo y depuración la aplicación opera en Español. "
        "El selector dinámico (Español, Inglés, Francés, Alemán, Italiano) se habilitará "
        "al completar la depuración."
    ),
    "settings.tools_title": "Entorno, FFmpeg y copias de seguridad",
    "settings.ffmpeg_status_ok": "FFmpeg {version} listo en: {path}",
    "settings.ffmpeg_status_missing": "FFmpeg no encontrado. Pulsa «Descargar FFmpeg» para instalarlo en bin/.",
    "settings.requirements_ok": "Dependencias verificadas correctamente.",
    "dialog.multitrack.title": "Confirmar pista de audio multipista",
    "dialog.multitrack.heading": "Vídeo multipista detectado: {name}",
    "dialog.multitrack.help": (
        "Selecciona la pista estéreo correspondiente al {channel_r}. "
        "La pista elegida se procesará manteniendo sus canales L/R y se descartarán las demás."
    ),
    "dialog.preview.title": "Preescucha rápida (10 segundos)",
    "dialog.preview.generating": "Generando muestra de 10 s (antes y después)...",
    "dialog.preview.ready": "Muestra lista. Compara el audio original y el normalizado:",
    "dialog.preview.play_before": "ANTES · Escuchar ORIGINAL",
    "dialog.preview.play_after": "DESPUÉS · Escuchar PROCESADO",
    "dialog.preview.shift_20": "+20 s",
    "dialog.preview.segment": "Tramo actual: {start} – {end} (total {total})",
    "dialog.preview.stop": "Detener audio",
    "dialog.preview.close": "Cerrar",
    "profile.video_stereo_l_en_r_target": "Estéreo L/R (Inglés / Español)",
    "profile.video_audio_mono": "Audio mono",
    "profile.video_stereo_mixed_lang": "Estéreo idiomas mezclados (R→mono)",
    "profile.video_multitrack": "Multipista",
    "task_status.Pendiente": "Pendiente",
    "task_status.Requiere confirmación": "Requiere confirmación",
    "task_status.Analizando": "Analizando",
    "task_status.Procesando": "Procesando",
    "task_status.Completado": "Completado",
    "task_status.Cancelado": "Cancelado",
    "task_status.Error": "Error",
}

_LANGUAGE_DISPLAY_NAMES: dict[AppLanguage, str] = {
    AppLanguage.ES: "Español",
    AppLanguage.EN: "English",
    AppLanguage.FR: "Français",
    AppLanguage.DE: "Deutsch",
    AppLanguage.IT: "Italiano",
}


class Translator:
    """Gestiona textos de interfaz, ayudas, etiqueta de canal R y patrones multipista."""

    def __init__(self, language: AppLanguage = AppLanguage(DEFAULT_LANGUAGE)) -> None:
        self.language = language
        self._catalogs: dict[str, dict[str, str]] = {
            AppLanguage.ES.value: _ES_CATALOG,
        }

    def set_language(self, language: AppLanguage) -> None:
        """Cambia el idioma activo para interfaz, ayudas, canal R y multipista."""
        self.language = language

    def t(self, key: str, **kwargs: object) -> str:
        """Traduce una clave de interfaz o texto de ayuda al idioma activo (respaldo en `es`)."""
        catalog = self._catalogs.get(self.language.value, _ES_CATALOG)
        template = catalog.get(key) or _ES_CATALOG.get(key, key)
        if kwargs:
            try:
                return template.format(**kwargs)
            except (KeyError, ValueError):
                return template
        return template

    def get_channel_r_label(self) -> str:
        """Devuelve la etiqueta descriptiva del canal derecho (R) según el idioma activo."""
        lang_name = _LANGUAGE_DISPLAY_NAMES.get(self.language, "Español")
        return f"Canal R ({lang_name})"

    def get_profile_label(self, profile: MediaProfile) -> str:
        """Devuelve el nombre legible de un perfil de vídeo."""
        return self.t(f"profile.{profile.value}")

    def get_status_label(self, status: TaskStatus) -> str:
        """Devuelve el nombre legible del estado de una tarea."""
        return self.t(f"task_status.{status.value}")

    def get_target_track_patterns(self) -> tuple[str, ...]:
        """Devuelve los patrones prioritarios de detección multipista para el idioma activo."""
        return LANGUAGE_TRACK_PATTERNS[self.language.value]
