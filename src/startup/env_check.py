"""Comprobación de dependencias frente a requirements.txt y requirements-lock.txt."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path
from packaging.requirements import InvalidRequirement, Requirement


def _parse_requirement_lines(path: Path) -> list[str]:
    lines: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        cleaned = raw_line.split("#", 1)[0].strip()
        if cleaned and not cleaned.startswith("-"):
            lines.append(cleaned)
    return lines


def _check_single_file(path: Path, prefix: str) -> list[str]:
    warnings: list[str] = []
    for line in _parse_requirement_lines(path):
        try:
            req = Requirement(line)
        except InvalidRequirement:
            warnings.append(f"{prefix}: entrada no válida '{line}'.")
            continue
        try:
            installed_ver = metadata.version(req.name)
        except metadata.PackageNotFoundError:
            warnings.append(f"{prefix}: falta el paquete '{req.name}' ({req}).")
            continue
        if req.specifier and not req.specifier.contains(installed_ver, prereleases=True):
            warnings.append(
                f"{prefix}: '{req.name}' instalado={installed_ver}, esperado {req.specifier}."
            )
    return warnings


def check_requirements(
    requirements_path: Path,
    lock_path: Path | None = None,
) -> list[str]:
    """Comprueba que los paquetes requeridos estén instalados en el entorno activo.

    Args:
        requirements_path: Ruta al archivo `requirements.txt`.
        lock_path: Ruta opcional al archivo `requirements-lock.txt`.

    Returns:
        Lista de avisos de paquetes faltantes o con versión incompatible.
        Una lista vacía indica que el entorno cumple con los requisitos.
    """
    issues: list[str] = []
    if requirements_path.exists():
        issues.extend(_check_single_file(requirements_path, requirements_path.name))
    else:
        issues.append(f"No se encuentra {requirements_path.name}.")

    if lock_path is not None and lock_path.exists():
        issues.extend(_check_single_file(lock_path, lock_path.name))

    return issues
