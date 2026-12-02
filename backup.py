"""Utilidad de copia de seguridad para los ficheros críticos de Normaliza.

Crea subcarpetas fechadas sin compresión ZIP dentro de `backups/`
(`backups/backup_YYYYMMDD_HHMMSS/`), copiando los ficheros y paquetes
esenciales del proyecto según el modelo de referencia, excluyendo cachés
(`__pycache__`), entornos virtuales, binarios descargados y copias previas.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys

from src.config import BACKUPS_DIR, BASE_DIR

ITEMS_TO_BACKUP: tuple[str, ...] = (
    "Normaliza.py",
    "Normaliza.bat",
    "crear_acceso_directo.bat",
    "backup.py",
    "requirements.txt",
    "requirements-lock.txt",
    "README.md",
    "DOCUMENTACION_TECNICA.md",
    "DOCUMENTACION_USUARIO.md",
    ".gitignore",
    ".gitattributes",
    "src",
    "tests",
    "assets",
    "Capturas",
)

IGNORED_PATTERNS: tuple[str, ...] = (
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "*.log",
)


def create_backup(
    source_dir: Path = BASE_DIR,
    output_dir: Path = BACKUPS_DIR,
) -> Path:
    """Crea una copia de seguridad fechada en subcarpeta (sin ZIP) de los ficheros críticos.

    Args:
        source_dir: Carpeta raíz del proyecto a respaldar.
        output_dir: Carpeta destino donde se creará `backup_YYYYMMDD_HHMMSS/`.

    Returns:
        Ruta de la subcarpeta de respaldo generada.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = output_dir / f"backup_{timestamp}"
    suffix = 1
    while backup_path.exists():
        backup_path = output_dir / f"backup_{timestamp}_{suffix}"
        suffix += 1

    print("======================================================")
    print(" Copia de Seguridad - Normaliza")
    print(f" Destino: {backup_path}")
    print("======================================================\n")

    backup_path.mkdir(parents=True, exist_ok=True)
    ignore_fn = shutil.ignore_patterns(*IGNORED_PATTERNS)

    copied_items = 0
    total_bytes = 0

    for rel_path in ITEMS_TO_BACKUP:
        src = source_dir / rel_path
        dst = backup_path / rel_path
        if not src.exists():
            print(f"  [Omitido] No existe: {rel_path}")
            continue

        if src.is_dir():
            shutil.copytree(src, dst, ignore=ignore_fn, dirs_exist_ok=True)
            dir_bytes = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file())
            total_bytes += dir_bytes
            print(f"  [OK] (Carpeta) {rel_path} ({dir_bytes:,} bytes)")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            size = dst.stat().st_size
            total_bytes += size
            print(f"  [OK] {rel_path} ({size:,} bytes)")
        copied_items += 1

    mb_total = total_bytes / (1024 * 1024)
    print("\n======================================================")
    print(f"Copia completada con exito: {copied_items} elementos ({mb_total:.2f} MB)")
    print("======================================================\n")
    return backup_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Analiza los argumentos CLI de la utilidad de copia de seguridad."""
    parser = argparse.ArgumentParser(
        prog="backup.py",
        description="Crea una copia de seguridad fechada (sin ZIP) del proyecto Normaliza.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=BACKUPS_DIR,
        help="Directorio destino para las subcarpetas de respaldo.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada CLI de `backup.py`."""
    args = parse_args(argv)
    backup_path = create_backup(output_dir=args.output_dir)
    print(f"Copia de seguridad creada en: {backup_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
