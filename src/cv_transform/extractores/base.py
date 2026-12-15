from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..modelo import CV


class Extractor(Protocol):
    """Interfaz común de los extractores (reglas locales, IA…)."""

    nombre: str

    def extraer(self, ruta: str | Path) -> CV:
        """Lee el documento de ``ruta`` y devuelve la información estructurada."""
        ...
