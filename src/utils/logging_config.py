"""Configuración centralizada de logs rotativos para diagnóstico y soporte."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.config import LOGS_DIR


def setup_logging(
    logs_dir: Path = LOGS_DIR,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configura el logger raíz de Normaliza con rotación en disco y consola."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "normaliza.log"

    logger = logging.getLogger("normaliza")
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger
