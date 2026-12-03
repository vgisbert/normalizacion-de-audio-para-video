# Normaliza

> **Estado del proyecto:** Aplicación funcional implementada (`v0.3.0-alpha`, en fase de pruebas y depuración previas al multiidioma activo y empaquetado final).

Aplicación de escritorio gráfica para **Windows 10** enfocada en la **normalización y mejora de inteligibilidad del audio en archivos de vídeo**, con consumo de memoria RAM inferior a **500 MB** mediante **FFmpeg Streaming en 2 pasadas (sin ONNX y sin WAV intermedios)**.

## Características principales

- **Procesamiento exclusivo de vídeo con salida estándar MP4**: admite `.mp4`, `.mkv`, `.mov` y `.mts`, generando siempre un fichero **`.mp4` normalizado con vídeo H.264 / AVC y audio AAC LC** con sufijo **`_N`** (p. ej. `clase_N.mp4`). Los ficheros terminados en `_N` no vuelven a procesarse y el vídeo original procesado correctamente se archiva automáticamente en **`.\Original`**.
- **Búsqueda recursiva en carpetas**: al añadir una carpeta se exploran también todas sus subcarpetas, excluyendo automáticamente cualquier carpeta **`Original`** y cualquier vídeo ya marcado con `_N`.
- **Arquitectura preparada para multiidioma (por fases)**: la estructura i18n (`src/i18n/`) separa textos, ayudas, idioma del canal **R** y patrones multipista (`E-S`, `E`, `E-F`, `E-G`, `E-I`). Durante las iteraciones iniciales y su depuración la app operará en **Español**; una vez depurada por completo, se habilitará el cambio dinámico entre **Español**, **Inglés**, **Francés**, **Alemán** e **Italiano**.
- **Interfaz moderna (`customtkinter`) con control total de procesos**: tema oscuro en tonos azules, **Tabla Inteligente** con **selección mediante casillas (tics)** por archivo, por carpeta y global en cabecera (`Archivo (seleccionados/total)`), **cabecera informativa de carpeta** agrupada por directorio, perfil editable, inversión `L/R`, casilla por archivo **«Igual L y R»** (para omitir `-15 dB` y procesar L igual que R) y etiquetas claras (`✓ Estéreo` / `✓ Mono` / `✓ Única` en pista única o nombre real en multipista), preescucha rápida de **10 s** (*ANTES · Escuchar ORIGINAL* / *DESPUÉS · Escuchar PROCESADO* con botón `+20 s`), **indicador de actividad visible en todo proceso prolongado** y **botón «Cancelar» siempre accesible** para interrumpir cualquier tarea ante errores humanos.
- **Aceleración y rendimiento**:
  - **Procesamiento paralelo en lote** configurable en Configuración (**`4` procesos simultáneos por defecto**, rango `1–16`) para aprovechar múltiples núcleos de CPU.
  - **Aceleración por GPU automática** al recodificar vídeo (`NVIDIA NVENC / CUDA` → `AMD AMF` → `Intel QSV` → respaldo `CPU libx264`), manteniendo copia directa (`-c:v copy`) cuando la fuente ya es H.264 sin relleno.
  - **Pasada 1 optimizada** (`-vn -sn -dn` y omisión de `ebur128` en modo Clásico) y trazas `INFO` con códec/acelerador usado y tiempos por pasada en `logs/normaliza.log`.
- **Motor DSP FFmpeg Streaming (2 pasadas)**:
  - Filtro pasa banda configurable en Configuración (**`160 Hz – 10 kHz`** por defecto).
  - Normalización del canal **R** (idioma seleccionado) en modo **Loudness EBU R128 (`-16,0 LUFS` por defecto)** o **Clásico (Pico `-1,0 dB`)**.
  - Ajuste del canal **L** (inglés) para mantener el diferencial RMS configurable (**`-15,0 dB`** por defecto) respecto a R, con limitador anti-clipping (`alimiter`).
  - Al pulsar **Restaurar valores por defecto**, se restablecen `160–10000 Hz`, **Loudness EBU R128 (`-16,0 LUFS`)**, diferencial **`-15,0 dB`** y **`4` procesos en paralelo**.
- **Perfiles de vídeo soportados**:
  1. Vídeo estéreo bilingüe habitual (`L = Inglés`, `R = Idioma objetivo`).
  2. Vídeo con audio mono.
  3. Vídeo con audio estéreo e idiomas mezclados en L y R (referencia canal R a mono).
  4. Vídeo con audio multipista (detección y confirmación de la pista bilingüe del idioma activo, ej. `E-S` para Español).
- **Conservación de duración**: iguala la duración máxima entre vídeo y audio sin recodificar el vídeo entero cuando la fuente ya es AVC compatible.

## Capturas de pantalla

### Pestaña Procesado (Tabla Inteligente)

![Pestaña Procesado de Normaliza](Capturas/Principal.png)

*Listado de vídeos agrupado por cabecera de carpeta al cambiar de directorio, con perfil editable, etiqueta clara `✓ Estéreo`, casillas `Inv. L/R` e `Igual L y R`, preescucha rápida `▶ 10s`, barra global de progreso y botón **Cancelar**.*

### Pestaña Configuración (dos columnas sin desplazamiento)

![Pestaña Configuración de Normaliza](Capturas/Configuración.png)

*Vista completa en una sola pantalla: filtro pasa banda, modo Loudness EBU R128 (`LUFS`) / Clásico, diferencial L/R, idioma por fases, procesos en paralelo (`4` por defecto), detección automática de aceleración GPU (`NVIDIA NVENC`), estado de FFmpeg y barra inferior de guardado/restauración.*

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
└── tests/                   # 36 pruebas unitarias (DSP, naming, perfiles, etiquetas y selección, aceleración, backup)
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
