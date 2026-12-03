# Normaliza

> **Estado del proyecto:** Aplicación funcional implementada (`v0.3.0-alpha`, con soporte dual **Vídeo → MP4** y **Audio → MP3**, primer ejecutable autónomo `Normaliza.exe` verificado en Windows y arquitectura lista para multiidioma activo).

Aplicación de escritorio gráfica para **Windows 10** enfocada en la **normalización y mejora de inteligibilidad del audio en archivos de vídeo y de solo audio**, con consumo de memoria RAM inferior a **500 MB** mediante **FFmpeg Streaming en 2 pasadas (sin ONNX y sin WAV intermedios)**.

## Características principales

- **Modo dual Vídeo → MP4 y Audio → MP3 (selector inmediato en Configuración)**:
  - **Modo Vídeo (por defecto)**: admite `.mp4`, `.mkv`, `.mov` y `.mts`, generando siempre un fichero **`.mp4` normalizado con vídeo H.264 / AVC y audio AAC LC** con sufijo **`_N`** (p. ej. `clase_N.mp4`).
  - **Modo Audio → MP3 (mención especial)**: al activar el selector **Tipo de archivos** en Configuración, el botón cambia inmediatamente a **«Añadir audios»** y permite normalizar **cualquier formato de audio** (`.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.wma`, `.aif`, `.aiff`, `.mp2`, `.amr`, `.ac3`, `.mka`) a **`.mp3` (`libmp3lame`)** con sufijo **`_N.mp3`**:
    - Conserva la **frecuencia de muestreo equivalente** al original (`8–48 kHz`, reduciendo alta resolución a `44,1/48 kHz`).
    - Calcula la **calidad de compresión (bitrate) equivalente** al archivo original (mismo bitrate en MP3, equivalente perceptual en `AAC`/`Opus`/`Vorbis`/`WMA`, y `320 kbps` estéreo / `192 kbps` mono para fuentes sin pérdida `WAV`/`FLAC`/`ALAC`).
    - Desactiva *joint stereo* (`-joint_stereo 0`) en estéreo para mantener la separación limpia entre **L (inglés)** y **R (español)** sin diafonía, conserva etiquetas **ID3v2** e ignora carátulas incrustadas (`attached_pic`).
    - Mantiene todas las opciones de vídeo: **Estéreo L/R (Inglés / Español)**, **Audio mono**, **Estéreo idiomas mezclados (R→mono)**, **Multipista**, `Inv. L/R`, `Igual L y R`, preescucha de `10 s` y archivado del original en **`.\Original`**.
  - En ambos modos, los ficheros terminados en `_N` no vuelven a procesarse y cada archivo original procesado correctamente se archiva automáticamente en **`.\Original`**.
- **Búsqueda recursiva en carpetas**: al añadir una carpeta se exploran también todas sus subcarpetas filtrando según el modo activo (vídeos o audios), excluyendo automáticamente cualquier carpeta **`Original`** y cualquier fichero ya marcado con `_N`.
- **Arquitectura preparada para multiidioma (por fases)**: la estructura i18n (`src/i18n/`) separa textos, ayudas, idioma del canal **R** y patrones multipista (`E-S`, `E`, `E-F`, `E-G`, `E-I`). Durante las iteraciones iniciales y su depuración la app operará en **Español**; una vez depurada por completo, se habilitará el cambio dinámico entre **Español**, **Inglés**, **Francés**, **Alemán** e **Italiano**.
- **Interfaz moderna (`customtkinter`) virtualizada y con control total de procesos**: tema oscuro en tonos azules, **Tabla Inteligente virtualizada** (con *pool* reutilizable de filas visibles y un único menú de perfiles compartido, capaz de cargar cientos o miles de archivos sin superar los límites de manejadores `HWND`/`HMENU` ni altura de Windows), **selección mediante casillas (tics)** por archivo, por carpeta y global en cabecera (`Archivo (seleccionados/total)`), **cabecera informativa de carpeta** agrupada por directorio, perfil editable, inversión `L/R`, casilla por archivo **«Igual L y R»** (para omitir `-15 dB` y procesar L igual que R), etiquetas claras (`✓ Estéreo` / `✓ Mono` / `✓ Única` en pista única o nombre real en multipista), aviso `⚠` si el limitador contiene picos extremos en L, preescucha rápida de **10 s** (*ANTES · Escuchar ORIGINAL* / *DESPUÉS · Escuchar PROCESADO* con botón `+20 s`, funcional incluso tras archivar el original en `Original/`), **indicador de actividad visible en todo proceso prolongado** y **botón «Cancelar» siempre accesible** (incluyendo cancelación inmediata de `ffprobe` durante la lectura de carpetas).
- **Aceleración y rendimiento**:
  - **Procesamiento paralelo en lote** configurable en Configuración (**`4` procesos simultáneos por defecto**, rango `1–16`) para aprovechar múltiples núcleos de CPU.
  - **Aceleración por GPU automática** al recodificar vídeo (`NVIDIA NVENC / CUDA` → `AMD AMF` → `Intel QSV` → respaldo `CPU libx264`), manteniendo copia directa (`-c:v copy`) cuando la fuente ya es H.264 sin relleno.
  - **Pasada 1 optimizada** (`-vn -sn -dn` y omisión de `ebur128` en modo Clásico) y trazas `INFO` con códec/acelerador usado, muestreo/bitrate en audio y tiempos por pasada en `logs/normaliza.log`.
- **Motor DSP FFmpeg Streaming (2 pasadas)**:
  - Filtro pasa banda configurable en Configuración (**`160 Hz – 10 kHz`** por defecto).
  - Normalización del canal **R** (idioma seleccionado) en modo **Loudness EBU R128 (`-16,0 LUFS` por defecto)** o **Clásico (Pico `-1,0 dB`)**.
  - Ajuste del canal **L** (inglés) para mantener el diferencial RMS configurable (**`-15,0 dB`** por defecto) respecto a R, con limitador anti-clipping (`alimiter`).
  - Al pulsar **Restaurar valores por defecto**, se restablecen modo **Vídeo → MP4**, `160–10000 Hz`, **Loudness EBU R128 (`-16,0 LUFS`)**, diferencial **`-15,0 dB`** y **`4` procesos en paralelo**.
- **Perfiles soportados (tanto en vídeo como en audio)**:
  1. Estéreo bilingüe habitual (`L = Inglés`, `R = Idioma objetivo`).
  2. Audio mono.
  3. Estéreo con idiomas mezclados en L y R (referencia canal R a mono).
  4. Multipista (detección y confirmación de la pista bilingüe del idioma activo, ej. `E-S` para Español).
- **Conservación de duración en vídeo**: iguala la duración máxima entre vídeo y audio sin recodificar el vídeo entero cuando la fuente ya es AVC compatible.

## Capturas de pantalla

### Pestaña Procesado (Tabla Inteligente)

![Pestaña Procesado de Normaliza](Capturas/Principal.png)

*Listado de vídeos agrupado por cabecera de carpeta al cambiar de directorio, con perfil editable, etiqueta clara `✓ Estéreo`, casillas `Inv. L/R` e `Igual L y R`, preescucha rápida `▶ 10s`, barra global de progreso y botón **Cancelar**.*

### Pestaña Configuración (dos columnas sin desplazamiento)

![Pestaña Configuración de Normaliza](Capturas/Configuración.png)

*Vista completa en una sola pantalla (3 + 3 tarjetas): filtro pasa banda, modo Loudness EBU R128 (`LUFS`) / Clásico, diferencial L/R, idioma por fases, selector **Tipo de archivos (Vídeo → MP4 / Audio → MP3)**, procesos en paralelo (`4` por defecto), detección automática de aceleración GPU (`NVIDIA NVENC`), estado de FFmpeg y barra inferior de guardado/restauración.*

## Estructura del proyecto

```text
Normalización de audio para vídeo/
├── .gitignore
├── .gitattributes
├── README.md
├── DOCUMENTACION_TECNICA.md
├── DOCUMENTACION_USUARIO.md
├── requirements.txt
├── requirements-lock.txt
├── Normaliza.bat
├── crear_acceso_directo.bat # Genera Normaliza.lnk con icono diferenciador
├── Normaliza.py
├── backup.py
├── assets/                  # Iconos (normaliza.ico / normaliza.png) y recursos visuales
├── Capturas/                # Capturas de pantalla incorporadas en la documentación
├── backups/                 # Copias de seguridad en subcarpetas fechadas sin ZIP (excluido en Git)
├── bin/                     # FFmpeg/FFprobe locales (excluido en Git)
├── build/                   # Artefactos de compilación (excluido en Git)
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── startup/             # Chequeo de dependencias, instancias previas y FFmpeg
│   ├── core/                # Modelos, análisis ffprobe, cálculo DSP, pipeline y worker
│   ├── i18n/                # Internacionalización (es, en, fr, de, it)
│   ├── gui/                 # Interfaz CustomTkinter, Tabla Inteligente, Configuración y diálogos
│   └── utils/               # Logging, nomenclatura (_N / Original), settings_store.py e icono (win_icon.py)
└── tests/                   # 41 pruebas unitarias e integración (DSP, audio MP3, naming, perfiles, tabla virtualizada, aceleración, backup)
```

## Arranque en desarrollo y copias de seguridad

1. Clonar el repositorio:
   ```powershell
   git clone https://github.com/vgisbert/normalizacion-de-audio-para-video.git
   cd normalizacion-de-audio-para-video
   ```
2. Crear y activar un entorno virtual en `.venv` e instalar dependencias:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-lock.txt
   ```
3. Ejecutar mediante `Normaliza.bat` (o mediante `Normaliza.lnk`, generado con `crear_acceso_directo.bat` para contar con icono propio en Explorador, Escritorio y barra de tareas) o `python Normaliza.py`.
4. Para generar una copia de seguridad directa (sin ZIP) en `backups/backup_YYYYMMDD_HHMMSS/`:
   ```powershell
   python backup.py
   ```

## Documentación relacionada

- [Documentación técnica](DOCUMENTACION_TECNICA.md)
- [Documentación de usuario](DOCUMENTACION_USUARIO.md)

## Aviso y exención de responsabilidad

> **Este proyecto se presenta tal y como está (*as is*), sin garantía de ningún tipo.**  
> **No se admiten *issues*, informes de errores ni solicitudes de soporte o cambios.** Se comparte únicamente con fines informativos y de referencia; cualquier uso o adaptación queda bajo la responsabilidad de quien lo utilice.
