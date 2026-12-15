"""Extractores: convierten un documento en un ``CV``.

Hoy existe el extractor por reglas (local). Un extractor con IA solo tendrá
que implementar la misma interfaz ``Extractor``.
"""

from .base import Extractor
from .reglas import ExtractorReglas

__all__ = ["Extractor", "ExtractorReglas"]
