"""Gestión de binarios locales de FFmpeg/FFprobe y comprobación de versiones."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from typing import Callable
import urllib.error
import urllib.request
import zipfile

from packaging.version import InvalidVersion, Version

from src.config import BASE_DIR, BIN_DIR
from src.core.models import ProcessCancelledError

FFMPEG_RELEASE_VERSION_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"
FFMPEG_RELEASE_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"


def subprocess_creation_flags() -> int:
    """Devuelve flags de creación para ocultar consolas en subprocesos Windows."""
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


class FFmpegManager:
    """Localiza, valida, actualiza o descarga `ffmpeg.exe` y `ffprobe.exe`."""

    def __init__(self, bin_dir: Path = BIN_DIR) -> None:
        self.bin_dir = bin_dir

    def locate_ffmpeg(self) -> tuple[Path | None, Path | None]:
        """Busca `ffmpeg.exe` y `ffprobe.exe` en `bin/`, carpeta raíz y PATH."""
        exe_ff = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
        exe_fp = "ffprobe.exe" if sys.platform == "win32" else "ffprobe"

        ffmpeg_path = self._find_binary(exe_ff)
        ffprobe_path = self._find_binary(exe_fp)
        return ffmpeg_path, ffprobe_path

    def _find_binary(self, name: str) -> Path | None:
        for candidate in (self.bin_dir / name, BASE_DIR / name):
            if candidate.is_file():
                return candidate
        which_hit = shutil.which(name)
        return Path(which_hit) if which_hit else None

    def get_local_version(self, ffmpeg_path: Path) -> str | None:
        """Obtiene la versión instalada del binario `ffmpeg.exe`."""
        try:
            proc = subprocess.run(
                [str(ffmpeg_path), "-version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=subprocess_creation_flags(),
            )
        except (OSError, subprocess.SubprocessError):
            return None

        first_line = (proc.stdout or "").splitlines()[:1]
        if not first_line:
            return None
        match = re.search(r"ffmpeg\s+version\s+([^\s-]+)", first_line[0], re.IGNORECASE)
        return match.group(1) if match else None

    def check_latest_version(self, timeout_seconds: float = 5.0) -> str | None:
        """Consulta la última versión estable disponible (tolerante a modo sin conexión)."""
        req = urllib.request.Request(
            FFMPEG_RELEASE_VERSION_URL,
            headers={"User-Agent": "Normaliza/0.3"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                text = resp.read().decode("utf-8", errors="ignore").strip()
                return text.splitlines()[0].strip() if text else None
        except (OSError, urllib.error.URLError, TimeoutError, ValueError):
            return None

    @staticmethod
    def is_update_available(local_version: str | None, latest_version: str | None) -> bool:
        """Compara versiones numéricas de FFmpeg sin lanzar excepciones ante sufijos custom."""
        if not local_version or not latest_version:
            return False
        try:
            return Version(latest_version) > Version(local_version)
        except InvalidVersion:
            return latest_version.strip() != local_version.strip()

    def download_ffmpeg(
        self,
        progress_callback: Callable[[float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, Path]:
        """Descarga e instala `ffmpeg.exe` y `ffprobe.exe` en `bin/` con soporte de cancelación."""
        self.bin_dir.mkdir(parents=True, exist_ok=True)
        zip_tmp = self.bin_dir / "ffmpeg-release-essentials.download.zip"
        req = urllib.request.Request(
            FFMPEG_RELEASE_ZIP_URL,
            headers={"User-Agent": "Normaliza/0.3"},
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                total_header = resp.headers.get("Content-Length")
                total_bytes = int(total_header) if total_header and total_header.isdigit() else 0
                downloaded = 0
                chunk_size = 64 * 1024

                with zip_tmp.open("wb") as fh:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise ProcessCancelledError("Descarga de FFmpeg cancelada por el usuario.")
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback is not None and total_bytes > 0:
                            progress_callback(min(0.85, (downloaded / total_bytes) * 0.85))

            if cancel_event is not None and cancel_event.is_set():
                raise ProcessCancelledError("Descarga de FFmpeg cancelada por el usuario.")

            ffmpeg_dest = self.bin_dir / "ffmpeg.exe"
            ffprobe_dest = self.bin_dir / "ffprobe.exe"
            with zipfile.ZipFile(zip_tmp) as zf:
                for member in zf.namelist():
                    if cancel_event is not None and cancel_event.is_set():
                        raise ProcessCancelledError("Extracción de FFmpeg cancelada.")
                    base_name = Path(member).name.lower()
                    if base_name == "ffmpeg.exe":
                        with zf.open(member) as src, ffmpeg_dest.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                    elif base_name == "ffprobe.exe":
                        with zf.open(member) as src, ffprobe_dest.open("wb") as dst:
                            shutil.copyfileobj(src, dst)

            if not ffmpeg_dest.exists() or not ffprobe_dest.exists():
                raise RuntimeError("El paquete descargado no contiene ffmpeg.exe y ffprobe.exe.")

            if progress_callback is not None:
                progress_callback(1.0)
            return ffmpeg_dest, ffprobe_dest
        finally:
            zip_tmp.unlink(missing_ok=True)
