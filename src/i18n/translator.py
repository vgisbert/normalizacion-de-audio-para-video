"""Gestor de traducciones y reglas idiomáticas según la Configuración activa.

Enfoque por fases: durante las iteraciones iniciales de desarrollo y depuración
la aplicación opera exclusivamente en Español (`es`) por defecto, manteniendo
todas las llamadas de interfaz, ayudas rápidas (hints), textos de ayuda extensa,
referencia del canal R y detección multipista desacopladas a través de este
módulo para habilitar `en`, `fr`, `de` e `it` tras la depuración completa.

Convención de claves para ayudas (compatible con todos los idiomas futuros):
- `hint.<tema>`: ayuda rápida (tooltip emergente al pasar el ratón).
- `help.<tema>.title`: título de la ventana de ayuda extensa para esa entrada.
- `help.<tema>.body`: explicación detallada, rangos, valores por defecto y guía práctica.
"""

from __future__ import annotations

from src.config import DEFAULT_LANGUAGE, LANGUAGE_TRACK_PATTERNS
from src.core.models import AppLanguage, MediaProfile, TaskStatus

# Temas que disponen de ayuda rápida (`hint.<tema>`) y botón de ayuda extensa
# (`help.<tema>.title` + `help.<tema>.body`). Útil para validar traducciones futuras.
HELP_TOPICS: tuple[str, ...] = (
    "bandpass_low",
    "bandpass_high",
    "norm_mode",
    "lufs_target",
    "rms_diff",
    "language",
    "media_mode",
    "parallel_workers",
    "ffmpeg_tools",
    "backup",
    "table_selection",
    "table_profile",
    "table_track_lr",
    "table_levels",
    "table_preview",
    "dialog_multitrack",
    "dialog_preview",
)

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
    "btn.close": "Cerrar",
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
    "label.channel_r_template": "Canal R ({language})",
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
    "settings.low_hz_hint": "(20 a 19999 · defecto: 160)",
    "settings.high_hz": "Frecuencia máxima (Hz):",
    "settings.high_hz_hint": "(21 a 20000 · defecto: 10000)",
    "settings.norm_title": "Modo de normalización (Paso 4.2)",
    "settings.norm_help": (
        "Clásico ajusta el pico máximo de R a -1 dB (idéntico a Sound Forge). "
        "Loudness EBU R128 normaliza el volumen percibido en LUFS manteniendo el límite de pico en -1 dB."
    ),
    "settings.norm_mode_label": "Método:",
    "settings.norm_mode_peak": "Clásico (Pico -1 dB, como Sound Forge)",
    "settings.norm_mode_lufs": "Loudness EBU R128 (LUFS)",
    "settings.lufs_target_label": "Objetivo (LUFS):",
    "settings.lufs_target_hint": "(-24.0 a -12.0 · defecto: -16.0)",
    "settings.rms_diff_label": "Diferencial L respecto a R (dB RMS):",
    "settings.rms_diff_short_label": "Diferencial L/R (dB RMS):",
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
    "settings.language_default_option": "Español (por defecto)",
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
    "dialog.help.window_title": "Ayuda — {title}",
    "dialog.help.summary_label": "Resumen rápido",
    "help.button_hint": "Ayuda detallada: {title} (clic para abrir)",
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
    # ------------------------------------------------------------------
    # Ayudas rápidas (hints) — Configuración
    # ------------------------------------------------------------------
    "hint.bandpass_low": (
        "Corte pasa-altos en Hz (rango 20–19999, defecto 160 Hz). "
        "Elimina zumbidos graves, viento y golpes de micrófono antes de normalizar."
    ),
    "hint.bandpass_high": (
        "Corte pasa-bajos en Hz (rango 21–20000, defecto 10000 Hz). "
        "Atenúa silbidos y ruido agudo fuera de la voz humana."
    ),
    "hint.norm_mode": (
        "Elige cómo se calcula el volumen objetivo del canal principal (R): "
        "sonoridad percibida EBU R128 (LUFS) o pico máximo clásico a -1 dB."
    ),
    "hint.lufs_target": (
        "Volumen percibido objetivo en modo EBU R128 (-24.0 a -12.0 LUFS, defecto -16.0). "
        "Cuanto más cerca de 0, más alto suena. Solo activo en modo LUFS."
    ),
    "hint.rms_diff": (
        "Diferencia de volumen del canal izquierdo (L, inglés) respecto al derecho (R) en dB RMS "
        "(-40.0 a 0.0 dB, defecto -15.0 dB)."
    ),
    "hint.language": (
        "Define el idioma de la interfaz, las ayudas, el idioma esperado en el canal R "
        "y la detección automática de pistas multipista (activo próximamente)."
    ),
    "hint.media_mode": (
        "Alterna al instante entre procesar archivos de vídeo (salida MP4) "
        "o archivos de solo audio (salida MP3 conservando calidad y muestreo)."
    ),
    "hint.parallel_workers": (
        "Número de archivos procesados simultáneamente en paralelo (1 a 16, defecto 4). "
        "Aprovecha varios núcleos de CPU para acelerar lotes."
    ),
    "hint.ffmpeg_tools": (
        "Comprueba si FFmpeg/FFprobe están instalados, detecta aceleración GPU "
        "y permite descargar o actualizar binarios en la carpeta bin/."
    ),
    "hint.backup": (
        "Crea una copia de seguridad fechada sin comprimir en backups/ "
        "con el código, configuración y documentación del proyecto."
    ),
    "hint.save_settings": (
        "Valida y guarda todos los ajustes en config.json. "
        "Recalcula los niveles de las tareas pendientes al procesar o preescuchar."
    ),
    "hint.restore_defaults": (
        "Restablece todos los parámetros a sus valores recomendados de fábrica "
        "(Vídeo MP4, 160–10000 Hz, EBU R128 -16.0 LUFS, ΔL -15.0 dB, 4 procesos) y los guarda."
    ),
    # ------------------------------------------------------------------
    # Ayudas rápidas (hints) — Pestaña Procesado, Tabla y Diálogos
    # ------------------------------------------------------------------
    "hint.add_files_video": (
        "Selecciona uno o varios archivos de vídeo (.mp4, .mkv, .mov, .mts) "
        "para inspeccionarlos y añadirlos a la cola. Omite archivos ya terminados en _N."
    ),
    "hint.add_files_audio": (
        "Selecciona uno o varios archivos de audio (.mp3, .wav, .m4a, .aac, .flac, .ogg, "
        ".opus, .wma, .aif, .aiff, .mp2, .amr, .ac3, .mka). Omite archivos ya terminados en _N."
    ),
    "hint.add_folder_video": (
        "Escanea una carpeta y todas sus subcarpetas en busca de vídeos pendientes. "
        "Excluye automáticamente carpetas Original/ y ficheros *_N."
    ),
    "hint.add_folder_audio": (
        "Escanea una carpeta y todas sus subcarpetas en busca de audios pendientes. "
        "Excluye automáticamente carpetas Original/ y ficheros *_N."
    ),
    "hint.clear_list": (
        "Vacía la lista visible de la tabla. No borra ni modifica ningún archivo en el disco."
    ),
    "hint.open_output_dir": (
        "Abre en el Explorador de Windows la carpeta del primer archivo seleccionado "
        "(o la carpeta base si la tabla está vacía)."
    ),
    "hint.channel_badge": (
        "Resumen de la configuración activa que se aplicará al procesar y preescuchar: "
        "tipo de salida, idioma del canal R, método de normalización, diferencial L/R y paralelismo."
    ),
    "hint.start_processing": (
        "Inicia la normalización de los archivos marcados con tic (✓) que aún no estén completados. "
        "Los originales verificados se archivan automáticamente en ./Original."
    ),
    "hint.cancel_operation": (
        "Detiene de forma segura la operación en curso (análisis, descarga o procesado) "
        "y elimina archivos temporales sin tocar tus originales."
    ),
    "hint.table_selection": (
        "Marca o desmarca qué archivos se incluirán al pulsar «Iniciar normalización». "
        "Dispones de casilla global, por carpeta y por archivo."
    ),
    "hint.table_profile": (
        "Indica cómo se tratarán los canales de audio del archivo "
        "(estéreo bilingüe, mono, idiomas mezclados o multipista). Pulsa en una fila para cambiarlo."
    ),
    "hint.table_track_lr": (
        "Controla la pista seleccionada en archivos multipista y los ajustes por archivo "
        "«Inv. L/R» (intercambiar canales) e «Igual L y R» (sin atenuación de L)."
    ),
    "hint.table_levels": (
        "Muestra las ganancias calculadas en dB para R y L tras el análisis. "
        "El icono ⚠ indica picos en L suavizados automáticamente por el limitador anti-clipping."
    ),
    "hint.table_preview": (
        "Genera una muestra rápida de 10 segundos para comparar el audio original "
        "y el resultado procesado antes o después de normalizar."
    ),
    "hint.row_select_all": (
        "Selecciona o deselecciona todos los archivos de la tabla de una sola vez."
    ),
    "hint.row_select_folder": (
        "Selecciona o deselecciona todos los archivos pertenecientes a esta carpeta."
    ),
    "hint.row_select_file": (
        "Incluye o excluye este archivo al pulsar «Iniciar normalización»."
    ),
    "hint.row_profile": (
        "Pulsa para cambiar manualmente el perfil de audio detectado para este archivo."
    ),
    "hint.row_track": (
        "Muestra la pista de audio activa. En archivos multipista, pulsa para elegir o confirmar "
        "la pista correspondiente al idioma objetivo."
    ),
    "hint.row_invert_lr": (
        "Intercambia los canales izquierdo (L) y derecho (R) si el idioma principal "
        "viene grabado en el canal izquierdo."
    ),
    "hint.row_equal_lr": (
        "Normaliza el canal izquierdo (L) al mismo nivel que R en lugar de atenuarlo "
        "según el diferencial L/R."
    ),
    "hint.row_levels": (
        "Ganancias calculadas (R y L en dB). Si aparece ⚠, el limitador anti-clipping "
        "protegerá automáticamente algún pico puntual del canal L sin distorsión."
    ),
    "hint.row_preview": (
        "Escucha una muestra de 10 s (ANTES vs DESPUÉS) con los ajustes actuales de este archivo."
    ),
    "hint.dialog_multitrack": (
        "Elige la pista estéreo que contiene el idioma objetivo en su canal R; "
        "las demás pistas de audio se descartarán en el archivo normalizado."
    ),
    "hint.dialog_preview": (
        "Compara una muestra de 10 s del audio original frente al procesado "
        "y usa «+20 s» para avanzar a otro tramo de la grabación."
    ),
    "hint.preview_before": "Reproduce los 10 segundos del archivo ORIGINAL sin procesar.",
    "hint.preview_after": "Reproduce los 10 segundos con el filtro pasa banda, ganancia y limitador aplicados.",
    "hint.preview_stop": "Detiene inmediatamente la reproducción de la muestra actual.",
    "hint.preview_shift_20": "Genera una nueva muestra 20 segundos más adelante (vuelve al inicio al llegar al final).",
    # ------------------------------------------------------------------
    # Ayudas extensas (`help.<tema>.title` y `help.<tema>.body`)
    # ------------------------------------------------------------------
    "help.bandpass_low.title": "Frecuencia mínima del filtro pasa banda (Hz)",
    "help.bandpass_low.body": (
        "¿Qué hace?\n"
        "Aplica un filtro pasa-altos (highpass) antes de medir los niveles y normalizar el audio, "
        "eliminando frecuencias graves por debajo del valor indicado.\n\n"
        "Rango válido y valor por defecto\n"
        "• Rango permitido: 20 Hz a 19999 Hz (debe ser siempre menor que la frecuencia máxima).\n"
        "• Valor por defecto: 160 Hz.\n\n"
        "¿Por qué 160 Hz?\n"
        "La energía de ruido de sala, vibraciones del trípode, aire acondicionado, zumbido eléctrico "
        "(50/60 Hz) y golpes de micrófono suele concentrarse por debajo de 150–160 Hz. Cortar esa zona "
        "limpia la grabación y evita que esos ruidos falseen la medición de volumen.\n\n"
        "Recomendaciones prácticas\n"
        "• Voz hablada estándar y conferencias: 120–160 Hz (160 Hz es ideal para máxima claridad).\n"
        "• Voces muy graves o si notas el tono algo fino: prueba bajar a 100–120 Hz.\n"
        "• Grabaciones con mucho ruido de aire o golpes en mesa: sube ligeramente a 180–200 Hz.\n\n"
        "Nota: Tras modificar este valor, pulsa «Guardar ajustes» para aplicarlo a futuras "
        "preescuchas y normalizaciones."
    ),
    "help.bandpass_high.title": "Frecuencia máxima del filtro pasa banda (Hz)",
    "help.bandpass_high.body": (
        "¿Qué hace?\n"
        "Aplica un filtro pasa-bajos (lowpass) antes de medir y normalizar, reduciendo frecuencias "
        "agudas por encima del límite configurado.\n\n"
        "Rango válido y valor por defecto\n"
        "• Rango permitido: 21 Hz a 20000 Hz (debe ser siempre mayor que la frecuencia mínima).\n"
        "• Valor por defecto: 10000 Hz (10 kHz).\n\n"
        "¿Por qué 10000 Hz?\n"
        "La inteligibilidad de la voz humana y sus consonantes principales se concentran muy por "
        "debajo de 10 kHz. Por encima suele quedar sobre todo siseo de fondo, soplido de cámara "
        "o interferencias agudas.\n\n"
        "Recomendaciones prácticas\n"
        "• Conferencias, enseñanzas y voz hablada: 10000 Hz (equilibrio óptimo entre naturalidad y limpieza).\n"
        "• Grabaciones con mucho soplido agudo (hiss): prueba reducir a 7500–8500 Hz.\n"
        "• Si el archivo incluye música o deseas conservar todo el brillo original: sube a 14000–16000 Hz.\n\n"
        "Nota: Recuerda pulsar «Guardar ajustes» para que el nuevo límite surta efecto."
    ),
    "help.norm_mode.title": "Método de normalización (Paso 4.2)",
    "help.norm_mode.body": (
        "¿Qué hace?\n"
        "Determina cómo calcula Normaliza la ganancia principal aplicada al canal derecho (R, idioma "
        "objetivo) y, a partir de él, el equilibrio del canal izquierdo (L).\n\n"
        "Opciones disponibles\n"
        "1. Loudness EBU R128 (LUFS) — Recomendado y valor por defecto:\n"
        "   • Mide la sonoridad real tal como la percibe el oído humano (en LUFS).\n"
        "   • Consigue que distintos vídeos o audios suenen a un volumen uniforme entre sí, incluso si "
        "uno de ellos tiene una tos o un golpe puntual muy fuerte en el micrófono.\n"
        "   • Un limitador suave (alimiter) mantiene los picos siempre controlados en -1 dB para evitar "
        "distorsión (clipping).\n\n"
        "2. Clásico (Pico -1 dB, como Sound Forge):\n"
        "   • Ajusta el pico máximo absoluto del canal R exactamente a -1 dB.\n"
        "   • Mantiene intacta la dinámica original sin compresión de picos.\n"
        "   • Útil si necesitas replicar exactamente el flujo clásico de normalización por pico; "
        "sin embargo, un único golpe fuerte puede hacer que el resto del vídeo quede más bajo.\n\n"
        "Relación con otros campos\n"
        "El campo «Objetivo (LUFS)» solo se habilita cuando el método activo es Loudness EBU R128."
    ),
    "help.lufs_target.title": "Objetivo de sonoridad (LUFS)",
    "help.lufs_target.body": (
        "¿Qué hace?\n"
        "Establece el volumen percibido objetivo cuando el método de normalización es Loudness EBU R128. "
        "En la escala LUFS los valores son siempre negativos: cuanto más se acerca a 0, más fuerte suena "
        "(subir 8–10 LUFS se percibe aproximadamente como el doble de volumen).\n\n"
        "Rango válido y valor por defecto\n"
        "• Rango permitido: -24.0 a -12.0 LUFS.\n"
        "• Valor por defecto: -16.0 LUFS.\n"
        "• Estado: solo editable en modo Loudness EBU R128 (se desactiva en modo Clásico).\n\n"
        "Guía práctica de valores\n"
        "• -23 a -22 LUFS: muy natural y suave, pero bajo en móviles o portátiles (estándar TV / salas silenciosas).\n"
        "• -19 a -18 LUFS: equilibrado, natural y muy cómodo en sesiones largas (1–2 h) sin fatiga auditiva.\n"
        "• -16 LUFS (defecto): voz con mucha presencia y fácil de escuchar en móviles, portátiles o entornos con ruido.\n"
        "• -14 a -12 LUFS: muy alto; el limitador trabaja con frecuencia y puede cansar el oído en voz hablada larga.\n\n"
        "¿Cómo afecta a ambos canales (R y L)?\n"
        "• Canal R (idioma principal): se ajusta al objetivo LUFS elegido y el limitador frena solo picos bruscos.\n"
        "• Canal L (inglés de fondo): sube o baja de forma proporcional para mantenerse siempre a la distancia "
        "configurada en «Diferencial L/R» (por defecto -15 dB RMS debajo de R), salvo si marcas «Igual L y R»."
    ),
    "help.rms_diff.title": "Diferencial L respecto a R (dB RMS)",
    "help.rms_diff.body": (
        "¿Qué hace?\n"
        "En grabaciones estéreo bilingües (canal izquierdo L = inglés original, canal derecho R = idioma "
        "objetivo), controla cuántos decibelios RMS más bajo quedará el canal izquierdo respecto al derecho "
        "una vez normalizado R.\n\n"
        "Rango válido y valor por defecto\n"
        "• Rango permitido: -40.0 a 0.0 dB.\n"
        "• Valor por defecto: -15.0 dB (L queda 15 dB por debajo de R).\n\n"
        "Cómo interpretar el valor\n"
        "• Cuanto más negativo sea el número (p. ej. -20.0 dB), más discreto y suave quedará el canal L.\n"
        "• Cuanto más cerca de 0.0 dB (p. ej. -10.0 dB), más presente se escuchará el canal L.\n"
        "• Con 0.0 dB ambos canales se igualan en nivel RMS.\n\n"
        "Excepciones por archivo\n"
        "• Si un archivo concreto tiene el mismo idioma o no quieres atenuar el canal L, puedes marcar "
        "la casilla «Igual L y R» en su fila de la tabla Procesado sin cambiar este ajuste global.\n"
        "• Si el idioma principal viene en L en lugar de R, marca «Inv. L/R» en esa fila.\n"
        "• En archivos Mono o Estéreo con idiomas mezclados (R→mono), este diferencial no se aplica."
    ),
    "help.language.title": "Idioma de aplicación, canal R y multipista",
    "help.language.body": (
        "¿Qué controla este ajuste?\n"
        "Unifica en una sola selección todo el comportamiento idiomático de Normaliza:\n"
        "1. Interfaz y ayudas: textos de botones, etiquetas, mensajes, ayudas rápidas (hints) y ventanas "
        "de ayuda detallada.\n"
        "2. Etiqueta e idioma objetivo del canal R: muestra qué idioma se espera en el canal principal.\n"
        "3. Detección automática en archivos multipista: prioriza automáticamente la pista bilingüe "
        "correspondiente al idioma activo:\n"
        "   • Español (es): E-S, español, castellano, spanish, spa…\n"
        "   • English (en): E, english, eng…\n"
        "   • Français (fr): E-F, français, french, fra…\n"
        "   • Deutsch (de): E-G, deutsch, german, deu…\n"
        "   • Italiano (it): E-I, italiano, italian, ita…\n\n"
        "Estado actual\n"
        "Durante esta fase de pruebas y depuración el selector permanece bloqueado en Español (por defecto). "
        "Toda la arquitectura interna (interfaz, ayudas y patrones multipista) ya está preparada para "
        "activar los demás idiomas sin cambios estructurales."
    ),
    "help.media_mode.title": "Tipo de archivos (Vídeo → MP4 / Audio → MP3)",
    "help.media_mode.body": (
        "¿Qué hace?\n"
        "Cambia inmediatamente el modo de trabajo de la aplicación entre normalización de vídeos "
        "y normalización de archivos de solo audio. El cambio se guarda automáticamente en config.json.\n\n"
        "1. Vídeo → MP4 (AVC + AAC LC) — Valor por defecto:\n"
        "   • Extensiones admitidas: .mp4, .mkv, .mov, .mts.\n"
        "   • Salida: .mp4 con sufijo _N (ej. clase.mov → clase_N.mp4), vídeo H.264/AVC "
        "(copia directa sin pérdida -c:v copy siempre que es posible) y audio AAC LC.\n"
        "   • Compensa automáticamente desfases de duración entre imagen y sonido si superan 0,25 s.\n\n"
        "2. Audio → MP3 (calidad original):\n"
        "   • Extensiones admitidas: .mp3, .wav, .m4a, .aac, .flac, .ogg, .opus, .wma, .aif, .aiff, "
        ".mp2, .amr, .ac3, .mka.\n"
        "   • Salida: .mp3 con sufijo _N (ej. charla.wav → charla_N.mp3) manteniendo frecuencia de muestreo "
        "y calidad equivalente al original (320 kbps estéreo / 192 kbps mono para fuentes sin pérdida), "
        "etiquetas ID3v2 y separación real L/R sin diafonía.\n\n"
        "Seguridad de archivos originales\n"
        "En ambos modos, tras verificar la salida correcta, el original se mueve a la subcarpeta ./Original "
        "y los archivos *_N se omiten automáticamente para no reprocesarlos."
    ),
    "help.parallel_workers.title": "Procesos en paralelo y aceleración GPU",
    "help.parallel_workers.body": (
        "¿Qué hace?\n"
        "Indica cuántos archivos de la cola pueden analizarse y renderizarse al mismo tiempo usando "
        "múltiples núcleos del procesador (CPU).\n\n"
        "Rango válido y valor por defecto\n"
        "• Rango permitido: 1 a 16 procesos simultáneos.\n"
        "• Valor por defecto: 4.\n\n"
        "¿Cómo elegir el mejor valor?\n"
        "• Equipos estándar (4–8 núcleos): 2 a 4 procesos suele dar la mejor velocidad sin saturar el disco.\n"
        "• Equipos potentes (8–16+ núcleos y SSD rápido): 4 a 8 procesos acelera notablemente lotes grandes.\n"
        "• Discos mecánicos (HDD) o si deseas seguir usando el PC con fluidez total: usa 1 o 2 procesos.\n\n"
        "Sobre la aceleración por GPU\n"
        "La tarjeta gráfica (NVIDIA NVENC, AMD AMF o Intel QSV) se detecta automáticamente al arrancar. "
        "Ten en cuenta que el análisis y filtrado de audio se ejecutan siempre en CPU, y en vídeos H.264 "
        "compatibles la imagen se copia directamente (-c:v copy, casi instantáneo); la GPU entra en acción "
        "automáticamente solo cuando es necesario recodificar el vídeo."
    ),
    "help.ffmpeg_tools.title": "Comprobar, descargar o actualizar FFmpeg",
    "help.ffmpeg_tools.body": (
        "¿Qué hace?\n"
        "Normaliza utiliza FFmpeg y FFprobe como motor de análisis y procesado multimedia en streaming "
        "(bajo consumo de memoria RAM incluso en grabaciones de varias horas).\n\n"
        "Qué ocurre al pulsar este botón\n"
        "• Si FFmpeg/FFprobe faltan: descarga automáticamente la compilación oficial para Windows "
        "en la subcarpeta local bin/.\n"
        "• Si ya están instalados: verifica la versión local, vuelve a detectar la aceleración por GPU "
        "y comprueba si existe una versión más reciente disponible para actualizar.\n\n"
        "Trabajo sin conexión\n"
        "Si trabajas sin acceso a internet pero ya tienes FFmpeg en bin/ o en el sistema, la aplicación "
        "seguirá funcionando normalmente sin bloquearse."
    ),
    "help.backup.title": "Crear copia de seguridad",
    "help.backup.body": (
        "¿Qué hace?\n"
        "Genera una copia de seguridad completa y legible (sin comprimir en ZIP) del código fuente, "
        "scripts, documentación y recursos del proyecto dentro de la carpeta backups/.\n\n"
        "Estructura y seguridad\n"
        "• Cada copia se guarda en su propia subcarpeta fechada (p. ej. backups/backup_YYYYMMDD_HHMMSS), "
        "por lo que nunca sobrescribe copias anteriores.\n"
        "• Excluye archivos temporales, cachés (__pycache__), vídeos de prueba y entornos virtuales (.venv) "
        "para mantener la copia ligera y rápida.\n"
        "• Esta opción respalda la aplicación y su configuración; tus vídeos/audios originales ya se "
        "archivan automáticamente en la subcarpeta ./Original de cada carpeta que proceses."
    ),
    "help.table_selection.title": "Selección de archivos (global, carpeta y archivo)",
    "help.table_selection.body": (
        "¿Cómo funciona la selección?\n"
        "La Tabla Inteligente utiliza casillas de verificación (tics) en tres niveles sincronizados "
        "para elegir exactamente qué elementos se procesarán al pulsar «Iniciar normalización»:\n\n"
        "1. Tic global (cabecera «Archivo (seleccionados/total)»):\n"
        "   Marca o desmarca todos los archivos cargados de una sola vez.\n"
        "2. Tic por carpeta (fila azul 📁):\n"
        "   Cuando añades carpetas con subcarpetas, los archivos se agrupan por directorio. "
        "El tic de una carpeta selecciona o deselecciona únicamente los archivos de ese directorio.\n"
        "3. Tic por archivo (izquierda de cada fila):\n"
        "   Permite incluir o excluir archivos concretos. Los archivos desmarcados se atenúan visualmente "
        "y se omiten durante el procesado sin eliminarlos de la tabla.\n\n"
        "Protección frente a reprocesado\n"
        "Los archivos ya terminados en _N y las carpetas llamadas Original/ se omiten automáticamente "
        "al cargar carpetas."
    ),
    "help.table_profile.title": "Perfil de audio detectado",
    "help.table_profile.body": (
        "¿Qué es el perfil detectado?\n"
        "Al añadir cada archivo, Normaliza analiza sus pistas y compara los canales L y R para asignar "
        "automáticamente el tratamiento adecuado. Si lo necesitas, puedes pulsar el botón del perfil en "
        "cualquier fila para cambiarlo manualmente:\n\n"
        "• Estéreo L/R (Inglés / Español):\n"
        "  Filtra ambos canales, normaliza R según el método activo (LUFS o Pico -1 dB) y ajusta L "
        "al diferencial configurado (por defecto -15 dB RMS por debajo de R, o igual a R si marcas «Igual L y R»).\n"
        "• Audio mono:\n"
        "  Aplica el filtro pasa banda y normaliza la única pista mono al volumen objetivo.\n"
        "• Estéreo idiomas mezclados (R→mono):\n"
        "  Extrae el canal derecho (R) como referencia limpia y genera una salida mono normalizada.\n"
        "• Multipista:\n"
        "  Para archivos con varias pistas de audio (p. ej. E, E-F, E-G, E-I, E-S). Permite elegir la pista "
        "del idioma objetivo y descartar las demás en la salida."
    ),
    "help.table_track_lr.title": "Pista de audio, «Inv. L/R» e «Igual L y R»",
    "help.table_track_lr.body": (
        "Esta columna agrupa los controles de pista y canales específicos de cada archivo:\n\n"
        "1. Botón de pista (✓ Estéreo / ✓ Mono / ? E-S):\n"
        "   • En archivos con una sola pista muestra el tipo detectado ya confirmado (✓).\n"
        "   • En archivos multipista muestra la pista preseleccionada según el idioma activo. "
        "Si aparece en ámbar con «?», pulsa sobre él para confirmar o elegir otra pista antes de iniciar.\n\n"
        "2. Casilla «Inv. L/R»:\n"
        "   • Actívala si el idioma principal está grabado por error en el canal izquierdo (L) en lugar "
        "del derecho (R). Intercambia ambos canales antes de analizar, preescuchar y normalizar.\n\n"
        "3. Casilla «Igual L y R»:\n"
        "   • Actívala cuando ambos canales contienen contenido principal (o música/estéreo normal) y NO "
        "deseas atenuar el canal izquierdo en -15 dB. Normaliza L con el mismo criterio y objetivo que R.\n\n"
        "Consejo: Puedes probar el efecto de «Inv. L/R» e «Igual L y R» al instante usando el botón ▶ 10s."
    ),
    "help.table_levels.title": "Niveles dB y aviso del limitador (⚠)",
    "help.table_levels.body": (
        "¿Qué muestran los valores en «Niveles dB»?\n"
        "Una vez analizado o procesado el archivo, esta columna muestra las ganancias en decibelios "
        "aplicadas a cada canal (por ejemplo, R:+8.4 | L:-2.1).\n\n"
        "• R: ganancia aplicada al canal principal (idioma objetivo) para alcanzar el objetivo LUFS o Pico -1 dB.\n"
        "• L: ganancia aplicada al canal izquierdo para situarlo en el diferencial RMS configurado "
        "(o al mismo nivel objetivo si marcaste «Igual L y R»).\n\n"
        "¿Qué significa el símbolo ⚠?\n"
        "Cuando aparece ⚠ junto a los niveles (ej. R:+9.2 | L:+4.5 ⚠), es un aviso informativo de que "
        "algún pico puntual del canal izquierdo superaría -1 dB al ajustar su nivel RMS.\n"
        "No implica distorsión: Normaliza incluye un limitador anti-clipping (alimiter) que frena "
        "automáticamente esos picos extremos de forma suave y transparente."
    ),
    "help.table_preview.title": "Preescucha rápida de 10 segundos (▶ 10s)",
    "help.table_preview.body": (
        "¿Qué hace el botón ▶ 10s?\n"
        "Genera en pocos segundos dos fragmentos temporales de 10 segundos (ANTES y DESPUÉS) para que "
        "puedas comprobar de oído cómo quedará el archivo con los ajustes actuales.\n\n"
        "Cuándo puedes usarlo\n"
        "• Antes de normalizar: prueba distintos valores de LUFS, pasa banda, «Inv. L/R» o «Igual L y R» "
        "sin esperar a procesar todo el archivo.\n"
        "• Después de normalizar: compara el archivo original archivado en ./Original con el resultado final.\n\n"
        "Controles dentro de la ventana\n"
        "• ANTES · Escuchar ORIGINAL: reproduce el tramo original sin procesar.\n"
        "• DESPUÉS · Escuchar PROCESADO: reproduce el mismo tramo ya filtrado, normalizado y limitado.\n"
        "• +20 s: avanza 20 segundos para revisar otra parte del vídeo o audio.\n"
        "• Los archivos temporales de preescucha se borran automáticamente al cerrar la ventana."
    ),
    "help.dialog_multitrack.title": "Selección de pista en archivos multipista",
    "help.dialog_multitrack.body": (
        "¿Por qué aparece esta ventana?\n"
        "El archivo contiene varias pistas de audio simultáneas (por ejemplo, distintos idiomas como "
        "E, E-F, E-G, E-I, E-S). Normaliza preselecciona con «★ Recomendada» la pista que mejor coincide "
        "con el idioma configurado, pero solicita confirmación para evitar procesar una pista equivocada.\n\n"
        "Qué ocurrirá al confirmar\n"
        "• La pista elegida se procesará conservando sus canales L y R y se incluirá como única pista "
        "de audio en el archivo normalizado.\n"
        "• Las demás pistas de audio se descartarán en la salida (tu archivo original intacto se archivará "
        "en ./Original).\n"
        "• Puedes volver a cambiar tu elección en cualquier momento antes de procesar pulsando el botón "
        "de la columna «Pista / L↔R»."
    ),
    "help.dialog_preview.title": "Cómo usar la preescucha de 10 segundos",
    "help.dialog_preview.body": (
        "Esta ventana te permite auditar rápidamente el resultado de la normalización sobre un tramo "
        "representativo de 10 segundos:\n\n"
        "1. Espera a que la barra llegue al 100 % y aparezcan las ganancias calculadas (R y L en dB).\n"
        "2. Alterna entre «ANTES · Escuchar ORIGINAL» y «DESPUÉS · Escuchar PROCESADO» para comprobar "
        "la limpieza de ruido, el volumen de la voz y el equilibrio entre L y R.\n"
        "3. Si el tramo actual cae en un silencio o introducción, pulsa «+20 s» para saltar 20 segundos "
        "hacia adelante y generar una nueva muestra.\n"
        "4. Pulsa «Detener audio» para silenciar la reproducción o «Cerrar» (o Esc) para limpiar los "
        "temporales y volver a la lista."
    ),
}

_LANGUAGE_DISPLAY_NAMES: dict[AppLanguage, str] = {
    AppLanguage.ES: "Español",
    AppLanguage.EN: "English",
    AppLanguage.FR: "Français",
    AppLanguage.DE: "Deutsch",
    AppLanguage.IT: "Italiano",
}


class Translator:
    """Gestiona textos de interfaz, ayudas rápidas, ayuda extensa, canal R y multipista."""

    def __init__(self, language: AppLanguage = AppLanguage(DEFAULT_LANGUAGE)) -> None:
        self.language = language
        self._catalogs: dict[str, dict[str, str]] = {
            AppLanguage.ES.value: _ES_CATALOG,
        }

    def register_catalog(self, language: AppLanguage, catalog: dict[str, str]) -> None:
        """Registra o actualiza un catálogo de traducciones para un idioma futuro."""
        self._catalogs[language.value] = dict(catalog)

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

    def get_hint(self, topic: str, **kwargs: object) -> str:
        """Devuelve la ayuda rápida (tooltip/hint) localizada para el tema indicado."""
        return self.t(f"hint.{topic}", **kwargs)

    def get_help_title(self, topic: str, **kwargs: object) -> str:
        """Devuelve el título localizado de la ayuda extensa para el tema indicado."""
        return self.t(f"help.{topic}.title", **kwargs)

    def get_help_body(self, topic: str, **kwargs: object) -> str:
        """Devuelve el cuerpo localizado de la ayuda extensa para el tema indicado."""
        return self.t(f"help.{topic}.body", **kwargs)

    def get_help(self, topic: str, **kwargs: object) -> tuple[str, str]:
        """Devuelve `(título, cuerpo)` de la ayuda extensa en el idioma activo."""
        return self.get_help_title(topic, **kwargs), self.get_help_body(topic, **kwargs)

    def has_help_topic(self, topic: str) -> bool:
        """Comprueba si existen ayuda rápida y ayuda extensa completas para `topic`."""
        catalog = self._catalogs.get(self.language.value, _ES_CATALOG)
        required = (f"hint.{topic}", f"help.{topic}.title", f"help.{topic}.body")
        return all(bool(catalog.get(k) or _ES_CATALOG.get(k)) for k in required)

    def get_channel_r_label(self) -> str:
        """Devuelve la etiqueta descriptiva del canal derecho (R) según el idioma activo."""
        lang_name = _LANGUAGE_DISPLAY_NAMES.get(self.language, "Español")
        return self.t("label.channel_r_template", language=lang_name)

    def get_profile_label(self, profile: MediaProfile) -> str:
        """Devuelve el nombre legible de un perfil de vídeo."""
        return self.t(f"profile.{profile.value}")

    def get_status_label(self, status: TaskStatus) -> str:
        """Devuelve el nombre legible del estado de una tarea."""
        return self.t(f"task_status.{status.value}")

    def get_target_track_patterns(self) -> tuple[str, ...]:
        """Devuelve los patrones prioritarios de detección multipista para el idioma activo."""
        return LANGUAGE_TRACK_PATTERNS[self.language.value]
