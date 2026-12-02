"""Utilidades para asignar el icono diferenciador de Normaliza en ventana y barra de tareas."""

from __future__ import annotations

import ctypes
from pathlib import Path
import sys
import tkinter as tk

from src.config import APP_USER_MODEL_ID, ICON_ICO_PATH, ICON_PNG_PATH


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Registra el AppUserModelID en Windows para mostrar el icono propio en la barra de tareas."""
    if sys.platform != "win32":
        return False
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except (AttributeError, OSError):
        return False


def apply_window_icon(
    window: object,
    ico_path: Path = ICON_ICO_PATH,
    png_path: Path = ICON_PNG_PATH,
) -> None:
    """Aplica el icono `.ico` y `.png` a una ventana Tkinter/CustomTkinter."""
    if sys.platform == "win32" and ico_path.exists() and hasattr(window, "iconbitmap"):
        try:
            window.iconbitmap(default=str(ico_path))
        except tk.TclError:
            pass

    if png_path.exists() and hasattr(window, "wm_iconphoto"):
        try:
            photo = tk.PhotoImage(file=str(png_path))
            window.wm_iconphoto(True, photo)
            # Mantener referencia viva para evitar recolección de basura en Tk
            setattr(window, "_normaliza_icon_photo", photo)
        except tk.TclError:
            pass
