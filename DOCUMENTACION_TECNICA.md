# Documentación Técnica — Normaliza

> **Versión:** 0.3.0-alpha (especificación actualizada: soporte dual **Vídeo → MP4 AVC + AAC LC** y **Audio → MP3 equivalente**, Tabla Inteligente virtualizada para miles de archivos, compatibilidad con ejecutable autónomo `Normaliza.exe` y soporte multiidioma preparado).

## 1. Objetivo del sistema y arquitectura general

Aplicación de escritorio gráfica (GUI) para **Windows 10**, distribuible como ejecutable autónomo (`Normaliza.exe` compilado con PyInstaller `--onefile --windowed`) pensado para **usuarios sin conocimientos técnicos**, capaz de ejecutarse en **cualquier CPU estándar** con un consumo de memoria **RAM inferior a 500 MB** incluso en **grabaciones de varias horas** o lotes de cientos/miles de archivos.

La aplicación sigue una **Arquitectura Generalista FFmpeg Streaming** + `customtkinter` (modo oscuro, azul; sin dependencias de ONNX), con identidad visual propia (`assets/normaliza.ico` / `assets/normaliza.png`) tanto en el acceso directo del lanzador (`Normaliza.lnk` → `Normaliza.bat`) como en la **barra de tareas de Windows** (`SetCurrentProcessExplicitAppUserModelID` en `src/utils/win_icon.py`):

```text
Normaliza.bat / crear_acceso_directo.bat (Normaliza.lnk) -> Normaliza.py
  ├── src/startup/
  │     ├── env_check.py        # Verificación de requirements.txt / requirements-lock.txt
  │     ├── instance_guard.py   # Chequeo de no existencia de restos de instancias anteriores
  │     └── ffmpeg_manager.py   # Localización, comprobación de última versión y descarga de ffmpeg.exe
  ├── src/core/
  │     ├── models.py           # Enums y dataclasses (MediaMode, AppLanguage, MediaProfile, FileTask, GainPlan)
  │     ├── probe.py            # Inspección ffprobe cancelable (vídeo y audio), perfiles, bit_rate y multipista
  │     ├── dsp_calc.py         # Cálculo exacto de ganancias de pico/LUFS (R) y RMS Level (dB) (L)
  │     ├── pipeline.py         # 2 pasadas FFmpeg Streaming (MP4 + GPU auto y MP3 calidad equivalente) y preescucha
  │     └── worker.py           # Cola paralela (ThreadPoolExecutor), reserva _N (.mp4/.mp3) y cancelación inmediata
  ├── src/i18n/
  │     └── translator.py       # Idioma activo (es/en/fr/de/it): UI, ayudas, canal R y multipista
  ├── src/gui/
  │     ├── app.py              # Ventana principal CustomTkinter (Procesado y Configuración en 2×3 tarjetas sin scroll)
  │     ├── file_table.py       # Tabla Inteligente virtualizada (pool de filas, menú único compartido, tics en 3 niveles)
  │     └── dialogs.py          # Confirmación de pista multipista y preescucha de 10 s (+20 s)
  └── src/utils/
        ├── logging_config.py   # Rotación de logs en logs/normaliza.log
        ├── naming.py           # Sufijo _N, exclusión de procesados, .\Original y escaneo recursivo por modo
        ├── settings_store.py   # Persistencia atómica en config.json (media_mode, DSP y max_workers)
        └── win_icon.py         # Icono diferenciador en ventana y barra de tareas de Windows
```

## 2. Ámbito de entrada y formatos normalizados de salida (Vídeo y Audio)

La aplicación admite dos modos conmutables en tiempo real desde la pestaña **Configuración** (`MediaMode.VIDEO` y `MediaMode.AUDIO`, persistido en `config.json` como `media_mode`):

### 2.1 Modo Vídeo (`MediaMode.VIDEO`, por defecto) → MP4 (AVC + AAC LC)
- **Entradas admitidas**: `.mp4`, `.mkv`, `.mov`, `.mts` (`SUPPORTED_VIDEO_EXTENSIONS`; mono, estéreo o multipista).
- **Contenedor**: `.mp4` (`-movflags +faststart`), conservando el nombre original más el sufijo **`_N`** (`clase_N.mp4`, o `_2_N.mp4` ante colisión).
- **Vídeo**: **H.264 / AVC** (`-c:v copy` cuando la fuente ya es H.264 compatible y no requiere alargamiento `tpad` de vídeo; recodificación automática por hardware mediante `detect_best_video_encoder` en orden `h264_nvenc` → `h264_amf` → `h264_qsv` → respaldo CPU `libx264` con `yuv420p` en caso contrario).
- **Audio**: **AAC LC** estricto compatible (`-c:a aac -profile:a aac_low -aac_coder twoloop -aac_pns 0 -aac_is 0 -aac_tns 0 -aac_ms 0`) para evitar artefactos de decodificación en editores estrictos (p. ej. Sound Forge Pro) y eliminar acoplamiento/diafonía entre canales independientes en audio bilingüe L/R.

### 2.2 Modo Audio (`MediaMode.AUDIO`) → MP3 equivalente (`libmp3lame`)
- **Entradas admitidas (`SUPPORTED_AUDIO_EXTENSIONS`)**: `.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.wma`, `.aif`, `.aiff`, `.mp2`, `.amr`, `.ac3`, `.mka`.
- **Inspección segura (`probe_media(..., media_mode=MediaMode.AUDIO)`)**:
  - Ignora imágenes de carátula incrustadas (`disposition.attached_pic == 1`) para no confundirlas con pistas de vídeo.
  - Extrae `sample_rate`, `codec_name` y `bit_rate` del flujo de audio (con respaldo en `format.bit_rate`) y marca `MediaProbeResult.is_audio_only = True`.
  - Aplica exactamente la misma clasificación de perfiles (`Estéreo L/R`, `Audio mono`, `Estéreo idiomas mezclados R→mono`, `Multipista`) y opciones de fila (`Inv. L/R`, `Igual L y R`, preescucha de `10 s`).
- **Frecuencia de muestreo equivalente (`select_mp3_sample_rate`)**:
  - Conserva intacta cualquier tasa estándar MP3 (`8000`, `11025`, `12000`, `16000`, `22050`, `24000`, `32000`, `44100`, `48000` Hz).
  - En fuentes de alta resolución (`> 48 kHz`), reduce múltiplos de `44,1 kHz` (`88,2/176,4 kHz`) a **`44100 Hz`** y el resto (`96/192 kHz`) a **`48000 Hz`**; en tasas intermedias no estándar ajusta al valor válido inmediato superior.
- **Calidad de compresión equivalente (`compute_mp3_encoding_params`)**:
  - **Fuentes sin pérdida** (`pcm_*`, `flac`, `alac`, `wavpack`, `ape`, `tta`, `mlp`, `truehd`): **`320k`** en estéreo y **`192k`** en mono (acotado a `160k` si la tasa es MPEG-2 `< 32 kHz`).
  - **MP3 de origen**: conserva el bitrate estándar más próximo (p. ej. `128k → 128k`, `192k → 192k`, `64k @ 22,05 kHz → 64k`).
  - **Códecs más eficientes**: aplica factor de equivalencia perceptual (`×1,30` en `opus`, `×1,15` en `aac`/`vorbis`/`wmav2`/`wmapro`) y ajusta al bitrate MP3 estándar igual o superior (p. ej. `128k AAC → 160k MP3`, `96k Opus → 128k MP3`).
  - **Aislamiento bilingüe L/R y metadatos**: en salida estéreo desactiva *joint stereo* (`-joint_stereo 0`) para eliminar diafonía entre L (inglés) y R (español), conserva metadatos (`-map_metadata 0 -id3v2_version 3`) y genera salida atómica `.part.mp3` → `*_N.mp3`.

### 2.3 Reglas comunes a Vídeo y Audio
- **No reprocesamiento y archivado automático**: todo fichero cuyo nombre termine en `_N` queda excluido de futuros procesamientos (tanto en selección manual como en escaneo de carpetas). Cuando un archivo termina de procesarse correctamente, el fichero original se mueve automáticamente a la subcarpeta **`.\Original`** junto a la fuente; si ocurre error o cancelación, el original permanece intacto.
- **Escaneo recursivo de carpetas**: al añadir una carpeta, `scan_video_folder(folder, extensions=...)` recorre recursivamente todas sus subcarpetas filtrando por las extensiones del modo activo y excluyendo automáticamente cualquier carpeta llamada `Original` y todo fichero `*_N`.

## 3. Flujo DSP y FFmpeg Streaming en 2 pasadas

### Pasos funcionales confirmados (`4.1` – `4.6`)

1. **4.1 Filtro pasa banda (L y R)**: eliminación de frecuencias fuera de la voz humana con corte por defecto en **`160 Hz – 10 kHz`**, **editable en Configuración**.
2. **4.2 Normalización del canal objetivo (R)**: seleccionable en Configuración entre dos modos:
   - **Loudness EBU R128 (`LUFS`, por defecto)**: normalización por sonoridad integrada percibida (`ebur128`, objetivo editable entre `-24,0` y `-12,0 LUFS`, por defecto **`-16,0 LUFS`**) conteniendo los picos puntuales con `alimiter` suavizado (`attack=5:release=80:level=false:asc=true`) y margen adicional pre-AAC (`-2,0 dB`) para evitar sobrepicos de reconstrucción al codificar a AAC LC.
     - *Comportamiento por canal en modo LUFS*: la medición `ebur128` se realiza sobre el canal de referencia **R** (español/objetivo), donde el limitador suave (`alimiter`) contiene transitorios al acercarse al techo de seguridad. El canal **L** (inglés) recibe el ajuste lineal proporcional para mantener exactamente `-15,0 dB` RMS respecto a R y pasa igualmente por su propio `alimiter` independiente, aunque al permanecer `15 dB` por debajo conserva su dinámica natural y su limitador solo actúa como protección anti-clipping ante picos extremos.
     - *Referencia psicoacústica (cuanto más próximo a `0`, mayor sonoridad; `+8..10 LU` ≈ doble de volumen percibido)*:
       - `-23` a `-22 LUFS`: dinámica íntegra, volumen bajo en dispositivos móviles (equivalente típico tras normalizar a pico `-1 dB`).
       - `-19` a `-18 LUFS`: equilibrio óptimo para conferencias largas (baja fatiga auditiva, limitador actuando solo en transitorios puntuales).
       - `-16 LUFS`: máxima inteligibilidad en web/móvil/portátil; incrementa ligeramente la presencia del ruido de sala si existe.
       - `-14` a `-12 LUFS`: compresión frecuente del limitador y mayor fatiga auditiva en locuciones extensas.
   - **Clásico (Pico `-1,0 dB`)**: ajuste al **pico máximo** del canal **R** (español por defecto) con una normalización de **`-1,0 dB` como margen de seguridad** (`peak_target_db = -1.0`), equivalente al flujo de Sound Forge.
3. **4.3 Medición de potencia RMS**: obtención del nivel **"RMS Level (dB)"** de los canales **L** y **R** tras el filtro pasa banda y la referencia de normalización de R.
4. **4.4 Cálculo de diferencia objetivo (`-15,0 dB` por defecto, editable en Configuración) o modo «Igual L y R» (`FileTask.equal_lr`)**:
   - **Modo estándar (`equal_lr=False`)**: cálculo del ajuste en dB necesario sobre el **canal izquierdo (L, inglés)** para que `RMS(L_final) = RMS(R_normalizado) + rms_diff_db` (por defecto `-15,0 dB`, rango configurable `-40,0` a `0,0 dB` en `config.json`), manteniendo el canal del idioma seleccionado por encima del canal inglés.
   - **Modo por archivo «Igual L y R» (`equal_lr=True`)**: si el usuario marca `Igual L y R` en la fila, `compute_gain_plan(..., equal_lr=True)` omite el diferencial de `-15 dB` y calcula para **L** exactamente la misma normalización que para **R** (`lufs_target - left_lufs` en modo `LUFS`, o `peak_target_db - left_peak_db` en modo `PEAK`), propagado tanto a `ProcessingWorker` como a `generate_preview_clips`.
5. **4.5 Ajuste de volumen del canal L**: aplicación de la ganancia resultante al **canal izquierdo (L, inglés)**.
   - **Protección anti-clipping**: si el ajuste de L resultara positivo y amenazara con saturar picos, se aplica un limitador de seguridad (`alimiter` a `-1,0 dB`) y se registra aviso en la Tabla Inteligente.
6. **4.6 Reconstrucción y sincronización de duración**:
   - **Para no recortar nada**, la duración del resultado es siempre la **mayor de las dos** (`max(duración_vídeo, duración_audio)`), suplementando lo necesario en vídeo o en audio:
   - **Audio < Vídeo**: se suplementa el audio con silencio mediante `apad` manteniendo `-c:v copy` cuando la entrada ya es AVC.
   - **Vídeo < Audio**: si el desfase supera la tolerancia mínima (`0,25 s`), se concatena un clip corto congelado del último fotograma para suplementar vídeo sin recodificar grabaciones de varias horas.
   - Exportación final normalizada a **MP4 (AVC + AAC LC)** con sufijo **`_N`** (archivando el original en `.\Original` tras verificar el resultado).

### Arquitectura FFmpeg Streaming en 2 pasadas (sin WAV intermedios y sin ONNX)

- **Sin extracción a WAV** ni **sin ONNX**, manteniendo el ejecutable ligero y la memoria por debajo de **500 MB RAM**.
- **Pasada 1 (análisis optimizado)**: incluye `-vn -sn -dn` para omitir por completo la decodificación de vídeo y subtítulos, ejecuta pasa banda + `astats` (y `ebur128` con `asplit=2` sobre `ebur128@lufs_r` en modo `LUFS`, o `asplit=3` midiendo también `ebur128@lufs_l` cuando `task.equal_lr=True`, parseado por `parse_ebur128_channels` sin depender del orden de resumen de FFmpeg; en modo `PEAK` omite `ebur128`) sobre `-f null -` sin escribir temporales en disco, y registra tiempos y mediciones (`INFO`) en `logs/normaliza.log`.
- **Pasada 2 (renderizado y aceleración GPU)**: aplica el filtro pasa banda, las ganancias de R y L, el limitador y la compensación de duración en `filter_complex`, produciendo directamente el `.mp4` final (AVC + AAC LC).
  - Si `can_copy_video` es falso (códec distinto de `h264` o necesidad de `tpad`), `AudioNormalizationPipeline.get_video_encoder()` utiliza el codificador detectado por `detect_best_video_encoder()` (sonda real de `0,1 s` al arranque en segundo plano: `h264_nvenc` con `-hwaccel auto -preset p4 -rc vbr -cq 22 -b:v 0 -pix_fmt yuv420p` → `h264_amf` → `h264_qsv` → `libx264`).
  - Si un archivo concreto fallase en el codificador GPU (`RuntimeError`), el pipeline reintenta automáticamente con CPU `libx264` (respetando siempre `ProcessCancelledError`). Registra en `logs/normaliza.log` el modo de vídeo usado (`copy`, `h264_nvenc`, `libx264`) y la duración de Pasada 2.

### Procesamiento paralelo (`ProcessingWorker`) y configuración persistente (`config.json`)

- **Concurrencia configurable**: `UserSettings.max_workers` (`1..16`, **`4` por defecto** en `config.py` y `settings_store.py`). Al pulsar **Restaurar valores por defecto** se restablecen `160–10000 Hz`, modo **`lufs` (`-16,0 LUFS`)**, diferencial **`-15,0 dB`** y **`4` procesos en paralelo**.
- **Ejecución segura (`ThreadPoolExecutor`)**: `ProcessingWorker._run_queue` lanza hasta `max_workers` tareas simultáneas manteniendo `state_lock` (progreso agregado y *throttling* de eventos GUI a `0,10 s`) y `fs_lock` + `_reserve_unique_output_path` para evitar colisiones de nombres `_N` y archivado concurrente en `.\Original`. Cualquier cancelación detiene inmediatamente los subprocesos FFmpeg activos y descarta los temporales `.part.mp4`.

## 4. Perfiles de vídeo (`MediaProfile`) y flujo multipista verificado

| Perfil | Caso de entrada | Tratamiento DSP y mapeo | Salida normalizada |
| :--- | :--- | :--- | :--- |
| `VIDEO_STEREO_BILINGUAL_LR` | Vídeo estéreo habitual (`L = Inglés`, `R = Idioma objetivo`) | `4.1, 4.2, 4.3, 4.4 (sobre L), 4.5 (sobre L), 4.6` | MP4 (AVC + AAC LC estéreo) |
| `VIDEO_AUDIO_MONO` | Vídeo con audio mono | `4.1, 4.2, 4.6` | MP4 (AVC + AAC LC mono) |
| `VIDEO_STEREO_MIXED_LANG` | Vídeo estéreo con idiomas mezclados en L y R | Canal R a mono + `4.1, 4.2, 4.6` | MP4 (AVC + AAC LC mono) |
| `VIDEO_MULTITRACK` | Vídeo con múltiples pistas de audio bilingües | Selección y confirmación de la pista bilingüe del idioma activo + `4.1–4.6` sobre esa pista | MP4 (AVC + AAC LC estéreo/mono) |

### Comportamiento verificado con la muestra multipista (`20060909LL1220SR&amp,PG_20140715ED_EX2_2_E_F_G_S_I_C.mov`)

La inspección con `ffprobe` del archivo de muestra confirma cómo están estructurados estos vídeos reales:
- 1 pista de vídeo H.264/AVC (`640x480`, `25 fps`, `357,88 s`).
- 6 pistas de audio AAC LC estéreo etiquetadas en metadatos QuickTime (`tags.name`), mientras `tags.language` figura como `eng` o ausente:
  - Audio #1 (`stream index 1`): `tags.name = "E"`
  - Audio #2 (`stream index 2`): `tags.name = "E-F"`
  - Audio #3 (`stream index 3`): `tags.name = "E-G"`
  - Audio #4 (`stream index 4`): `tags.name = "E-I"`
  - Audio #5 (`stream index 5`): `tags.name = "E-S"` *(par estéreo `L = Inglés, R = Español`)*
  - Audio #6 (`stream index 6`): `tags.name = "E-C"`

En consecuencia, `probe.py` prioriza `tags.name` / `tags.title` sobre `tags.language`, preselecciona la pista bilingüe única correspondiente al idioma activo (por ejemplo `E-S` cuando el idioma es Español), la muestra al usuario para confirmación y aplica `4.1–4.6` directamente sobre esa pista (descartando las demás pistas) para generar el MP4 normalizado (AVC + AAC LC).

## 5. Internacionalización (i18n) por fases y pestaña de Configuración

### Enfoque por fases (desarrollo y depuración primero)

- **Iteraciones iniciales (hasta depuración completa)**: la aplicación funcionará únicamente en **Español (`es`)** por defecto y **no** se implementará todavía el cambio activo de idioma en tiempo de ejecución.
- **Requisito estructural obligatorio desde la iteración 1**: toda la arquitectura (textos de interfaz y ayudas centralizados mediante claves en `src/i18n/translator.py`, etiqueta de referencia del canal R y detección multipista basada en `AppLanguage` / `LANGUAGE_TRACK_PATTERNS`) debe construirse desacoplada y sin cadenas fijas dispersas por la GUI o el núcleo.
- **Fase posterior a la depuración**: una vez que la aplicación esté completamente probada y depurada en Español, se habilitará en la pestaña de **Configuración** el selector activo de idioma entre:
  - **Español (`es`) — por defecto**
  - **Inglés (`en`)**
  - **Francés (`fr`)**
  - **Alemán (`de`)**
  - **Italiano (`it`)**

Al activar el cambio de idioma en esa fase, se actualizarán automáticamente **cuatro dimensiones**:
1. **Interfaz gráfica**: textos de pestañas, botones, encabezados de la Tabla Inteligente, estados y diálogos.
2. **Ayudas**: tooltips, ayudas contextuales y mensajes informativos.
3. **Idioma de referencia del canal R**: etiquetas y referencia del canal derecho (donde reside el idioma seleccionado frente al inglés en L).
4. **Selección automática en vídeos multipista**:

| Idioma | Código | Patrones prioritarios (`tags.name` / `title`) | Códigos ISO / metadatos de respaldo (`tags.language`) |
| :--- | :--- | :--- | :--- |
| **Español** *(defecto)* | `es` | `E-S`, `español`, `castellano`, `spanish` | `es`, `spa`, `esp`, `sp` |
| **Inglés** | `en` | `E`, `english`, `inglés`, `ingles` | `en`, `eng` |
| **Francés** | `fr` | `E-F`, `français`, `francais`, `french`, `francés` | `fr`, `fra`, `fre` |
| **Alemán** | `de` | `E-G`, `deutsch`, `german`, `alemán`, `aleman` | `de`, `deu`, `ger` |
| **Italiano** | `it` | `E-I`, `italiano`, `italian` | `it`, `ita` |

## 6. Arranque, copias de seguridad, UX y robustez operativa

- **Entorno, arranque y soporte `.exe` congelado**:
  - En desarrollo, `src/startup/env_check.py` chequea `requirements-lock.txt` y `requirements.txt`; en ejecutable congelado (`IS_FROZEN` en `src/config.py`), esa comprobación se omite y `BUNDLE_DIR` (`sys._MEIPASS`) resuelve los recursos empaquetados (`assets/normaliza.ico` / `normaliza.png`), mientras `BASE_DIR` apunta a la carpeta del `.exe` para persistir `config.json`, `bin/`, `logs/` y `preview/`. En modo sin consola, `Normaliza.py` muestra un cuadro de error apuntando a `logs/normaliza.log` ante excepciones fatales.
  - `InstanceGuard` verifica la **no existencia de restos de instancias anteriores** limpiando bloqueos o temporales huérfanos.
- **Gestión de FFmpeg (`FFmpegManager`)**: comprueba la existencia de `ffmpeg.exe` local (en el `PATH` o en `bin/`), lo descarga si no existe y **comprueba la versión para ajustarlo a la última actualización** en segundo plano sin bloquear el arranque cuando no hay Internet.
- **Copias de seguridad (`backup.py`, sin ZIP)**: crea subcarpetas fechadas `backups/backup_YYYYMMDD_HHMMSS/` con los ficheros importantes de la aplicación, siguiendo un patrón de respaldo directo en disco sin compresión.
- **Repositorio GitHub (`.gitignore`)**: excluye entornos `.venv/`, `backups/`, `bin/`, `build/`, `dist/`, logs, `Original/`, `*.docx`, `*.lnk` y todos los archivos multimedia (incluidos el `.mov` de muestra y las sucesivas salidas `.mp4`/`.mp3`).

### Indicadores de actividad y cancelación en todo proceso potencialmente largo

Toda operación susceptible de demorarse (descarga/actualización de `ffmpeg.exe`, escaneo e inspección `ffprobe` + correlación L/R de archivos o carpetas, generación de preescucha de 10 s, Pasada 1 de análisis `astats` y Pasada 2 de renderizado MP4/MP3) se ejecuta en segundo plano sin congelar la GUI y garantiza siempre:

1. **Indicador visual de actividad en tiempo real**: barra de progreso determinada (`%` y estado de fase cuando se conoce duración o tamaño) o barra/indicador animado indeterminado + mensaje claro de la operación activa, evitando cualquier duda de si el programa está trabajando o bloqueado.
2. **Botón «Cancelar» siempre accesible**: permite interrumpir de inmediato cualquier proceso en curso (incluido `ffprobe` vía `Popen` con comprobación cada `50 ms`, descartando el lote parcial al cancelar la carga y garantizando siempre `_end_activity()` dentro de `try ... finally`), terminando de forma controlada el subproceso activo, eliminando temporales incompletos y devolviendo la interfaz a un estado limpio.

- **Otras mejoras UX, escalabilidad Win32 y verificación (`customtkinter` + pruebas unitarias)**:
  - **Configuración en dos columnas equilibradas (3 + 3 tarjetas sin scroll, `_build_settings_tab`)**: distribución simétrica `50 % / 50 %` (`uniform="settings_cols"`) separando parámetros DSP/idioma (columna izquierda) y selector **Tipo de archivos (Vídeo / Audio)**, rendimiento GPU y entorno FFmpeg (columna derecha), con barra inferior fija para **Guardar ajustes** y **Restaurar valores por defecto**. El selector de tipo de archivo (`_on_media_mode_selected`) actualiza al instante el botón `Añadir vídeos` ↔ `Añadir audios`, el subtítulo, la insignia de modo y los filtros sin esperar a pulsar *Guardar*.
  - **Tabla Inteligente virtualizada con *pool* de widgets (`SmartFileTable`)**: mantiene el modelo completo en Python (`_tasks_by_id`, `_items`) pero solo instancia un *pool* reutilizable para las filas visibles (`_FolderSlot` / `_TaskRowSlot`, ~8 filas reales en `1180×700`, máx. 24) con `CTkScrollbar` y `<MouseWheel>` vinculado al `toplevel`, más un **único `tk.Menu` compartido** (`_shared_profile_menu`) para cambiar perfiles. Esto elimina definitivamente los límites de Windows/Tkinter de ~200 `HMENU` (`No more menus can be allocated`), 10 000 `HWND` y 32 767 px de altura en lotes de cientos o miles de archivos.
  - **Selección jerárquica sincronizada en 3 niveles y cabeceras agrupadas por carpeta (`FileTask.selected`)**: casillas alineadas verticalmente al píxel en la cabecera global (`Archivo (seleccionados/total)`), en cada cabecera de carpeta (`format_folder_header_text`, agrupando bajo una única cabecera los ficheros de un mismo directorio) y en cada fila (con atenuación visual cuando `selected=False`), sincronizadas incluso para elementos desplazados fuera de pantalla. `NormalizaApp._on_start_processing()` filtra la validación multipista y la cola únicamente a las tareas seleccionadas (`t.selected == True`).
  - **Columna Pista / L↔R y aviso `⚠`**: `format_track_button_text()` (manejo explícito `is not None` para soportar `stream_index == 0`) muestra `✓ Estéreo`, `✓ Mono` o `✓ Única` en pista única y el nombre/índice real en multipista, junto a las casillas `Inv. L/R` e `Igual L y R`. El indicador `⚠` en **Niveles dB** informa de picos extremos en L que contendrá `alimiter`.
  - **Preescucha rápida de 10 s (`generate_preview_clips`)**: **ANTES · Escuchar ORIGINAL** extrae siempre el audio original sin alterar canales (localizando automáticamente `task.archived_original_path` en `.\Original\` si ya se procesó) y **DESPUÉS · Escuchar PROCESADO** aplica una única vez `Inv. L/R`, pasa banda, ganancias y limitador (`analyze_channels` también resuelve `archived_original_path` si se modifican opciones tras procesar).
  - Batería de **41 pruebas unitarias e integración** en `tests/` (`test_dsp_calc.py`, `test_audio_mode.py`, `test_naming.py`, `test_probe.py`, `test_file_table_labels.py`, `test_acceleration.py`, `test_startup_and_backup.py`).

### Vistas actuales de referencia

![Vista Procesado](Capturas/Principal.png)

![Vista Configuración](Capturas/Configuración.png)
- **Compilación (`Normaliza.exe`)**: al final del desarrollo tras depurar y validar toda la aplicación con pruebas reales.

## 7. Hoja de ruta de implementación por iteraciones

1. **Iteración 1 — Arranque, utilidades y respaldo**: `logging_config.py`, `naming.py`, `backup.py` (sin ZIP), `env_check.py`, `instance_guard.py` y `ffmpeg_manager.py`.
2. **Iteración 2 — Inspección multimedia y cálculo DSP**: `probe.py` (perfiles + multipista + correlación L/R) y `dsp_calc.py` + batería de pruebas unitarias.
3. **Iteración 3 — Motor FFmpeg Streaming en 2 pasadas**: `pipeline.py` y `worker.py` con progreso en tiempo real, preescucha de 10 s y cancelación segura de subprocesos.
4. **Iteración 4 — Interfaz `customtkinter` y depuración integral**: `app.py`, `file_table.py`, `dialogs.py` con textos desacoplados vía `src/i18n/translator.py` (en Español por defecto), indicador de actividad y botón «Cancelar» en todo proceso largo; pruebas completas con vídeos reales hasta depurar al 100 %.
5. **Iteración 5 — Internacionalización activa (post-depuración)**: habilitar en Configuración el cambio dinámico entre Español, Inglés, Francés, Alemán e Italiano sobre la estructura `src/i18n/` ya preparada.
6. **Iteración 6 — Empaquetado final**: compilación y validación de `Normaliza.exe` autónomo con PyInstaller.
