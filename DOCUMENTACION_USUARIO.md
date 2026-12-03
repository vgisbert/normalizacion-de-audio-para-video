# Manual de Usuario — Normaliza

> **Versión:** 0.3.0-alpha (aplicación funcional en fase de pruebas y depuración).

*(Nota: Este archivo utiliza el nombre `DOCUMENTACION_USUARIO.md` sin tilde para mantener coherencia con `DOCUMENTACION_TECNICA.md` y evitar incompatibilidades de codificación en Git y scripts de Windows).*

## 1. ¿Qué hace Normaliza?

**Normaliza** procesa **archivos de vídeo y archivos de solo audio** para que las explicaciones en el idioma seleccionado (**Español** por defecto) se escuchen claras, equilibradas y a buen volumen, reduciendo ruidos fuera de la voz humana (`160 Hz – 10 kHz` por defecto) y atenuando la pista en inglés que acompaña en el canal izquierdo.

- En **modo Vídeo**, todos los vídeos procesados se guardan en un formato estándar y compatible: **MP4 con vídeo AVC (H.264) y audio AAC LC**.
- En **modo Audio**, cualquier archivo de audio (`.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.wma`, `.aif`, `.aiff`, `.mp2`, `.amr`, `.ac3`, `.mka`) se normaliza a **MP3** conservando una **calidad de compresión y frecuencia de muestreo equivalentes al original**, con todas las opciones bilingües (`L` inglés, `R` español, `Inv. L/R`, `Igual L y R`, mono, etc.).

En ambos modos, tus archivos originales nunca se pierden: se archivan automáticamente en la subcarpeta `.\Original` tras verificar el resultado.

## 2. Requisitos e inicio

- **Sistema operativo**: Windows 10 (64 bits) en cualquier CPU estándar (consumo inferior a 500 MB de RAM incluso en grabaciones de varias horas).
- **Motor multimedia (`ffmpeg.exe`)**: al abrir la aplicación, comprobará si `ffmpeg.exe` está disponible en el equipo o en la carpeta `bin/`, lo descargará si falta y comprobará su versión para mantenerlo actualizado (sin bloquear el arranque si trabajas sin conexión).
- **Ejecutable autónomo (`Normaliza.exe`)**: ya se puede compilar y ejecutar en Windows 10 copiando únicamente `Normaliza.exe` a cualquier carpeta con permisos de escritura (no requiere instalar Python; guarda `config.json`, `logs/` y `bin/` junto al ejecutable).
- **Modo desarrollo**: doble clic en el acceso directo `Normaliza.lnk` (creado con `crear_acceso_directo.bat`, que muestra el icono diferenciador de Normaliza) o directamente en `Normaliza.bat`.

## 3. Cómo usar la aplicación

1. **Elegir tipo de archivo (Vídeo o Audio) y cargar ficheros**:
   - Por defecto la aplicación arranca en **Vídeo → MP4**. Si deseas normalizar **archivos de solo audio**, abre la pestaña **Configuración** y cambia el selector **Tipo de archivos (Vídeo / Audio)** a **`Audio → MP3 (calidad original)`**. El cambio se aplica al instante: el botón principal pasa a llamarse **«Añadir audios»** y la insignia superior muestra **`Audio → MP3`**.
   - Añade uno o varios archivos compatibles (`.mp4`, `.mkv`, `.mov`, `.mts` en vídeo; `.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.wma`, `.aif`, `.aiff`, `.mp2`, `.amr`, `.ac3`, `.mka` en audio) o una carpeta. Al elegir una carpeta, Normaliza buscará **recursivamente también en todas sus subcarpetas**, excluyendo automáticamente cualquier carpeta **`Original`** y cualquier fichero ya procesado con sufijo **`_N`**.
2. **Revisar y seleccionar ficheros en la Tabla Inteligente**:
   - La tabla soporta **carpetas con cientos o miles de archivos** de forma fluida mediante desplazamiento vertical y rueda del ratón.
   - **Selección con casillas (tics)**:
     - Cada fichero tiene un **tic a la izquierda** para seleccionarlo o deseleccionarlo individualmente (los ficheros desmarcados se atenúan visualmente y se omiten al pulsar **Iniciar normalización**).
     - En la cabecera de la columna **`Archivo (seleccionados/total)`** dispones de un **tic global** para seleccionar o deseleccionar toda la lista de una vez.
     - Cuando cargues **carpetas y subcarpetas**, Normaliza agrupa los ficheros bajo su **línea informativa de carpeta** (`📁 <nombre> — <ruta>`) con un **tic al lado de cada carpeta** para seleccionar o deseleccionar de golpe todos los archivos de ese directorio.
     - Si deseas vaciar por completo el listado actual, utiliza el botón **Limpiar lista** de la barra superior.
   - Verás el nombre del archivo, su peso/duración (y en **modo Audio**, también su frecuencia de muestreo y bitrate/códec original detectados, ej. `44.1 kHz · 128 kbps`), el perfil detectado, los valores en dB y el estado/progreso en tiempo real.
   - Si en un archivo necesitas cambiar el perfil detectado, **invertir los canales L/R** (`Inv. L/R`, si el idioma principal viniera en el canal izquierdo) o marcar **`Igual L y R`** (para **no aplicar** la atenuación de `-15 dB` al canal izquierdo y normalizar L exactamente igual que R, tanto al procesar como en la preescucha de `10 s`), podrás ajustarlo directamente en la tabla.
   - En la columna **Niveles dB**, si aparece el símbolo **`⚠`** junto a las ganancias (`R:... | L:... ⚠`), es un aviso informativo de que algún pico puntual del canal izquierdo (L) superaría `-1 dB` al igualar el RMS; no implica distorsión porque el **limitador anti-clipping (`alimiter`)** frena automáticamente esos picos extremos.
   - En la columna **Pista / L↔R**, los archivos con **una única pista de audio** muestran de forma clara **`✓ Estéreo`**, **`✓ Mono`** o **`✓ Única`** (confirmada automáticamente, sin códigos técnicos `#0`/`#1`). Si un archivo tiene **varias pistas de audio (multipista)** —por ejemplo `E`, `E-F`, `E-G`, `E-I`, `E-S`—, Normaliza mostrará el nombre real de la pista preseleccionada (p. ej. `? E-S` para Español) y te pedirá confirmar la pista de los elementos multipista seleccionados antes de procesar.
   - Puedes usar el botón de **preescucha (`▶ 10s`)** tanto **antes** como **después** de procesar para comparar **ANTES · Escuchar ORIGINAL** (toma el original archivado en `.\Original\` si ya se procesó) y **DESPUÉS · Escuchar PROCESADO**, y pulsar **`+20 s`** para desplazarte por distintos tramos del archivo.

   ![Pestaña Procesado — Tabla Inteligente](Capturas/Principal.png)

3. **Pestaña de Configuración** *(organizada en dos columnas equilibradas de 3 tarjetas para verse completa en una sola pantalla sin necesidad de desplazarse)*:

   ![Pestaña Configuración en dos columnas](Capturas/Configuración.png)

   - **Tipo de archivos (Vídeo / Audio)**: permite alternar al instante entre **`Vídeo → MP4 (AVC + AAC LC)`** y **`Audio → MP3 (calidad original)`**. El ajuste queda guardado en `config.json` y se restablece a Vídeo al pulsar *Restaurar valores por defecto*.
   - **Idioma de la aplicación**: diseñado para elegir entre **Español** (por defecto), **Inglés**, **Francés**, **Alemán** o **Italiano** *(en las primeras versiones de prueba funcionará en Español; el selector de idioma se activará tras completar la depuración)*. Al cambiarlo, actualizará textos de la **interfaz**, **ayudas**, idioma esperado en el **canal derecho (R)** y **selección automática de pista** en multipista (`E-S` Español, `E` Inglés, `E-F` Francés, `E-G` Alemán, `E-I` Italiano).
   - **Filtro pasa banda**: permite ajustar las frecuencias de corte (por defecto `160 Hz – 10 kHz`).
   - **Modo de normalización**: permite elegir entre **Loudness EBU R128 (`LUFS`)** (por defecto a **`-16.0 LUFS`**, objetivo editable) para mantener un volumen percibido uniforme entre distintos vídeos evitando que un golpe puntual en el micrófono reduzca todo el audio, o **Clásico (Pico `-1 dB`, como Sound Forge)**. Al pulsar *Restaurar valores por defecto* se restablecen el modo **Loudness EBU R128 (`-16.0 LUFS`)**, el pasa banda `160–10000 Hz`, el diferencial `-15.0 dB` y **`4` procesos en paralelo**.
   - **Diferencial L respecto a R (dB RMS)**: permite ajustar cuántos dB por debajo del canal principal (R) quedará el canal izquierdo en inglés (por defecto **`-15.0 dB`**, editable entre `-40.0` y `0.0 dB`).
   - **Rendimiento y aceleración**:
     - **Procesos en paralelo**: indica cuántos vídeos pueden procesarse a la vez (rango `1` a `16`, **`4` por defecto**). Aprovecha varios núcleos del procesador para acelerar notablemente lotes de vídeos, incluso cuando el vídeo no necesita recodificarse.
     - **Aceleración por GPU automática**: muestra la tarjeta gráfica detectada (`NVIDIA NVENC / CUDA`, `AMD AMF` o `Intel Quick Sync`, con respaldo automático a CPU). *Nota práctica:* el análisis y filtrado de audio se ejecutan siempre en el procesador (CPU), y en vídeos H.264 habituales el vídeo se copia directamente sin recodificar (`-c:v copy`, casi instantáneo), por lo que la GPU solo entra en acción automáticamente cuando es necesario recodificar la imagen (otros códecs o al compensar duración). Además, `logs/normaliza.log` registra qué motor (`copy`, `h264_nvenc`, `libx264`) y cuántos segundos tarda cada pasada.

#### Guía práctica de valores LUFS (modo Loudness EBU R128)

En la escala **LUFS** los valores son siempre negativos: **cuanto más se acerca el número a `0`, más fuerte suena** (subir unos **8–10 LUFS** se percibe aproximadamente como **el doble de volumen**):

| Valor objetivo | Sensación en el oído | Dinámica y ruido de fondo | Uso recomendado |
| :--- | :--- | :--- | :--- |
| **`-23` a `-22 LUFS`** | Muy natural y suave, pero **bajo en móviles o portátiles**. | Dinámica intacta; el limitador casi nunca actúa y el ruido de fondo apenas se nota. | Salas silenciosas con altavoces o estándar TV. |
| **`-19` a `-18 LUFS`** | **Equilibrado, natural y muy cómodo** durante sesiones largas (1–2 h) sin cansar el oído. | El limitador solo suaviza picos bruscos (golpes de micro/toses); ruido de sala discreto. | **Conferencias largas, clases y grabaciones extensas.** |
| **`-16 LUFS`** *(defecto en modo LUFS)* | Voz **con mucha presencia y facilidad de escucha** en móviles, portátiles o entornos con ruido. | El limitador actúa algo más en énfasis fuertes; el ruido de fondo en pausas se percibe algo más si la fuente tenía soplido. | **Vídeos web/móvil y podcasts.** |
| **`-14` a `-12 LUFS`** | **Muy alto y "pegado al oído"**. Puede provocar **fatiga auditiva** en vídeos largos. | El limitador comprime con frecuencia (voz más aplastada) y sube el ruido de fondo y respiraciones. | Música en streaming; **no recomendable para voz hablada larga**. |

#### ¿Afecta el modo LUFS a los dos canales (español e inglés)?

Conviene tener en cuenta un detalle sencillo: **LUFS** no es un efecto que "comprima" el audio por sí solo, sino una forma más fiel de medir el volumen tal y como lo percibe el oído humano. La sensación de voz más uniforme aparece al subir el volumen hasta el objetivo elegido (por ejemplo `-18` o `-16 LUFS`) mientras un limitador suave frena solo los picos demasiado altos:

- **En el canal derecho (R — español / idioma principal):** se mide su sonoridad en LUFS, se sube el volumen al nivel elegido y el limitador suave contiene únicamente los picos bruscos (como toses o golpes en el micrófono), haciendo que la explicación principal se escuche más pareja y presente.
- **En el canal izquierdo (L — inglés de fondo):** su volumen sube automáticamente de forma proporcional para mantenerse siempre **`15 dB` por debajo del español**, conservando su sonido natural sin comprimir ni realzar ruido de fondo innecesariamente. También incluye un limitador de seguridad propio, pero solo actúa si en ese canal hubiera un golpe extremo que pudiera distorsionar.
4. **Indicador de actividad y botón «Cancelar»**: durante cualquier tarea que pueda tardar (descarga de FFmpeg, carga y análisis de vídeos, preescucha o normalización), verás siempre un **indicador de actividad** en marcha para confirmar que la aplicación sigue trabajando, junto a un **botón «Cancelar»** que detiene el proceso al instante si te has equivocado de archivo o ajuste, sin dañar los originales ni dejar ficheros corruptos.
5. **Localizar el resultado y tus archivos originales**:
   - En **modo Vídeo**, cada archivo procesado se guarda junto al original en formato **`.mp4` (AVC + AAC LC)** con el sufijo **`_N`**: por ejemplo, `clase.mov` generará `clase_N.mp4`.
   - En **modo Audio**, cada archivo procesado se guarda junto al original en formato **`.mp3`** con el sufijo **`_N`**: por ejemplo, `charla.wav`, `charla.m4a` o `charla.mp3` generará `charla_N.mp3` manteniendo la frecuencia de muestreo y una calidad de compresión equivalente a la original (conservando además sus etiquetas ID3v2 y la separación estéreo `L` inglés / `R` español sin diafonía).
   - Todo fichero con sufijo **`_N`** queda protegido para no volver a procesarse por error.
   - Una vez confirmado que el nuevo archivo se ha generado bien, el archivo **original** se mueve automáticamente a una subcarpeta **`.\Original`** dentro del mismo directorio (y esa carpeta queda excluida automáticamente cuando proceses carpetas de forma recursiva). Si cancelas o hay un fallo, el original no se mueve.

## 4. Casos de vídeo y audio que gestiona automáticamente

- **Estéreo bilingüe (`L = Inglés`, `R = Idioma objetivo`)**: aplica el filtro pasa banda, normaliza el canal derecho (`R`) según el modo activo (LUFS o Pico `-1 dB`) y ajusta el canal izquierdo (`L`) a `-15 dB` RMS por debajo de R (o igual que R si marcas **`Igual L y R`**).
- **Audio mono**: limpia frecuencias extremas y normaliza el volumen objetivo.
- **Estéreo con idiomas mezclados en L y R**: toma el canal derecho como referencia y genera el archivo normalizado en mono limpio.
- **Multipista**: selecciona y confirma la pista bilingüe del idioma configurado (por ejemplo `E-S`) y genera el archivo normalizado.
- **Cualquier formato de audio en modo Audio → MP3**: convierte `WAV`, `FLAC`, `ALAC`, `MP3`, `M4A`, `AAC`, `OGG`, `OPUS`, `WMA`, `AIFF`, `MP2`, `AMR`, `AC3` y `MKA` a **`.mp3`** con frecuencia de muestreo y bitrate equivalentes al original (`320 kbps` estéreo / `192 kbps` mono para fuentes sin pérdida; bitrate equivalente para fuentes comprimidas).
- **Desfase de duración entre imagen y sonido (en vídeo)**: si el vídeo dura más que el audio (o viceversa), completa la parte más corta para no recortar contenido.

## 5. Aviso y soporte

> **Este proyecto se presenta tal y como está (*as is*), sin garantía de ningún tipo.**  
> **No se admiten *issues* ni se ofrece soporte técnico o atención de incidencias en GitHub.** Cualquier uso o modificación se realiza bajo la exclusiva responsabilidad del usuario.
