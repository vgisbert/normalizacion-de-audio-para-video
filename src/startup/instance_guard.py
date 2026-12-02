"""Control de instancia única y limpieza de restos de ejecuciones anteriores."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import shutil
import sys

from src.config import BASE_DIR


def _is_pid_running(pid: int) -> bool:
    """Comprueba si un PID sigue activo en el sistema operativo."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        process_query_limited = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == still_active
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class InstanceGuard:
    """Gestiona el archivo de bloqueo/PID y limpia temporales huérfanos."""

    def __init__(
        self,
        lock_path: Path,
        temp_dirs: tuple[Path, ...] | None = None,
    ) -> None:
        self.lock_path = lock_path
        self.temp_dirs = temp_dirs or (
            BASE_DIR / "preview",
            BASE_DIR / "temp",
            BASE_DIR / "tmp",
        )
        self._acquired = False

    def acquire(self) -> bool:
        """Intenta adquirir el bloqueo de instancia; limpia restos si el PID previo murió."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        if self.lock_path.exists():
            try:
                existing_pid = int(self.lock_path.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                existing_pid = -1

            if existing_pid != os.getpid() and _is_pid_running(existing_pid):
                return False

            # Bloqueo huérfano de una instancia cerrada abruptamente
            self.lock_path.unlink(missing_ok=True)
            self.cleanup_stale_artifacts()
        else:
            self.cleanup_stale_artifacts()

        self.lock_path.write_text(str(os.getpid()), encoding="utf-8")
        self._acquired = True
        return True

    def release(self) -> None:
        """Libera el archivo de bloqueo al cerrar la aplicación de forma limpia."""
        if self._acquired or self.lock_path.exists():
            try:
                if self.lock_path.exists():
                    content = self.lock_path.read_text(encoding="utf-8").strip()
                    if content in ("", str(os.getpid())):
                        self.lock_path.unlink(missing_ok=True)
            except OSError:
                self.lock_path.unlink(missing_ok=True)
        self._acquired = False

    def cleanup_stale_artifacts(self) -> int:
        """Elimina archivos temporales o parciales huérfanos de sesiones anteriores."""
        removed = 0
        for folder in self.temp_dirs:
            if folder.exists() and folder.is_dir():
                for child in list(folder.iterdir()):
                    try:
                        if child.is_dir():
                            shutil.rmtree(child, ignore_errors=True)
                        else:
                            child.unlink(missing_ok=True)
                        removed += 1
                    except OSError:
                        pass

        # Limpiar archivos .part.mp4 y descargas .part residuales en la raíz del proyecto
        for pattern in ("*.part.mp4", "*.part", "*.tmp"):
            for stale_file in BASE_DIR.glob(pattern):
                try:
                    stale_file.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass

        bin_dir = BASE_DIR / "bin"
        if bin_dir.exists():
            for stale_dl in bin_dir.glob("*.download.zip"):
                try:
                    stale_dl.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
        return removed
