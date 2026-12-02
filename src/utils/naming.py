"""Utilidades de nomenclatura `_N`, archivado en `Original/` y escaneo recursivo."""

from __future__ import annotations

import os
from pathlib import Path
import shutil

from src.config import (
    ORIGINALS_SUBDIR_NAME,
    OUTPUT_CONTAINER_EXTENSION,
    PROCESSED_SUFFIX,
    SUPPORTED_EXTENSIONS,
)


def is_already_normalized(path: Path) -> bool:
    """Devuelve `True` si el archivo ya lleva la marca de procesado (`_N`)."""
    return path.stem.endswith(PROCESSED_SUFFIX)


def is_inside_originals_dir(
    path: Path,
    originals_dirname: str = ORIGINALS_SUBDIR_NAME,
) -> bool:
    """Devuelve `True` si el archivo reside dentro de una carpeta `Original`."""
    target = originals_dirname.lower()
    return any(part.lower() == target for part in path.parent.parts)


def next_output_path(
    source_path: Path,
    target_extension: str | None = OUTPUT_CONTAINER_EXTENSION,
) -> Path:
    """Devuelve la ruta de salida con sufijo `_N` sin sobrescribir existentes.

    - Primer candidato: `<stem>_N<ext>` (ej. `clase.mov` -> `clase_N.mp4`).
    - Si ya existiera: `<stem>_2_N<ext>`, `<stem>_3_N<ext>`, ... conservando
      siempre `_N` al final para evitar reprocesamientos.
    """
    ext = target_extension if target_extension is not None else source_path.suffix
    if ext and not ext.startswith("."):
        ext = f".{ext}"

    parent = source_path.parent
    stem = source_path.stem

    first = parent / f"{stem}{PROCESSED_SUFFIX}{ext}"
    if not first.exists():
        return first

    index = 2
    while True:
        candidate = parent / f"{stem}_{index}{PROCESSED_SUFFIX}{ext}"
        if not candidate.exists():
            return candidate
        index += 1


def archive_original_file(
    source_path: Path,
    originals_dirname: str = ORIGINALS_SUBDIR_NAME,
) -> Path:
    """Mueve el vídeo original procesado a la subcarpeta `Original` en su directorio.

    Si ya existe un fichero con el mismo nombre dentro de `Original`, añade un
    índice numérico (`_1`, `_2`, ...) para no sobrescribir copias previas.
    """
    dest_dir = source_path.parent / originals_dirname
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest = dest_dir / source_path.name
    if dest.exists():
        index = 1
        while True:
            candidate = dest_dir / f"{source_path.stem}_{index}{source_path.suffix}"
            if not candidate.exists():
                dest = candidate
                break
            index += 1

    shutil.move(str(source_path), str(dest))
    return dest


def scan_video_folder(
    root_dir: Path,
    extensions: frozenset[str] = SUPPORTED_EXTENSIONS,
    originals_dirname: str = ORIGINALS_SUBDIR_NAME,
) -> tuple[list[Path], int, int]:
    """Busca vídeos recursivamente en `root_dir` y subcarpetas excluyendo `Original/` y `*_N`.

    Returns:
        Tupla `(archivos_elegibles, omitidos_sufijo_N, carpetas_Original_excluidas)`.
    """
    eligible: list[Path] = []
    skipped_normalized = 0
    skipped_original_dirs = 0
    originals_lower = originals_dirname.lower()

    for current_root, dirnames, filenames in os.walk(root_dir):
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.lower() == originals_lower:
                skipped_original_dirs += 1
            else:
                kept_dirs.append(d)
        # Modificar dirnames in-place evita que os.walk entre en Original/
        dirnames[:] = kept_dirs

        root_path = Path(current_root)
        for fname in sorted(filenames):
            fpath = root_path / fname
            if fpath.suffix.lower() not in extensions:
                continue
            if is_already_normalized(fpath):
                skipped_normalized += 1
                continue
            eligible.append(fpath)

    return eligible, skipped_normalized, skipped_original_dirs
