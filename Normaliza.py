"""Punto de entrada principal de la aplicación de escritorio Normaliza.

Secuencia de arranque:
1. Registrar `AppUserModelID` en Windows para mostrar el icono propio en la barra de tareas.
2. Inicializar sistema de logging rotativo (`src.utils.logging_config.setup_logging`).
3. Comprobar ausencia de restos o bloqueos de instancias anteriores (`InstanceGuard`).
4. Comprobar dependencias declaradas en `requirements.txt` y `requirements-lock.txt`.
5. Iniciar la interfaz gráfica `customtkinter` (`NormalizaApp`) aplicando el icono de ventana.
"""

from __future__ import annotations

import logging
import sys
from tkinter import messagebox
import tkinter as tk

from src import APP_NAME
from src.config import BASE_DIR, FFMPEG_LOCK_FILENAME, IS_FROZEN, LOGS_DIR
from src.gui.app import NormalizaApp
from src.startup.env_check import check_requirements
from src.startup.instance_guard import InstanceGuard
from src.utils.logging_config import setup_logging
from src.utils.win_icon import set_windows_app_id


def _show_already_running_warning() -> None:
    root = tk.Tk()
    root.withdraw()
    messagebox.showwarning(
        APP_NAME,
        "Ya hay una instancia de Normaliza en ejecución.",
    )
    root.destroy()


def _show_fatal_error(exc: Exception) -> None:
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            APP_NAME,
            f"Error inesperado al iniciar {APP_NAME}:\n\n{exc}\n\nConsulta {LOGS_DIR / 'normaliza.log'}.",
        )
        root.destroy()
    except tk.TclError:
        pass


def main() -> int:
    """Ejecuta el arranque completo de Normaliza."""
    set_windows_app_id()
    logger = setup_logging(LOGS_DIR)

    guard = InstanceGuard(lock_path=LOGS_DIR / FFMPEG_LOCK_FILENAME)
    if not guard.acquire():
        logger.warning("Intento de arranque duplicado detectado por InstanceGuard.")
        _show_already_running_warning()
        return 1

    try:
        if IS_FROZEN:
            warnings: list[str] = []
        else:
            warnings = check_requirements(
                requirements_path=BASE_DIR / "requirements.txt",
                lock_path=BASE_DIR / "requirements-lock.txt",
            )
            for warn in warnings:
                logger.warning("Dependencia: %s", warn)

        app = NormalizaApp(startup_warnings=warnings)
        app.run()
        return 0
    except Exception as exc:
        logging.getLogger("normaliza").exception("Error fatal en la aplicación.")
        if IS_FROZEN:
            _show_fatal_error(exc)
        return 1
    finally:
        guard.release()


if __name__ == "__main__":
    sys.exit(main())
