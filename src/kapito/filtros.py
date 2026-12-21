"""Filtro de documentos del Espacio de Lectura: nombre, carpetas y fechas (sin Qt)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from cv_transform.texto import normalizar


def dentro_de(ruta: Path, carpeta: Path) -> bool:
    """True si ``ruta`` es ``carpeta`` o está dentro de ella."""
    return ruta == carpeta or carpeta in ruta.parents


@dataclass(frozen=True)
class FiltroDocumentos:
    texto: str = ""
    carpetas: frozenset[Path] = field(default_factory=frozenset)  # vacío = todas
    desde: dt.date | None = None
    hasta: dt.date | None = None

    @property
    def terminos(self) -> list[str]:
        return [normalizar(t) for t in self.texto.split() if normalizar(t)]

    @property
    def por_fecha(self) -> bool:
        return self.desde is not None or self.hasta is not None

    @property
    def busca(self) -> bool:
        """Filtra por contenido (nombre o fecha), no solo por carpetas."""
        return bool(self.terminos) or self.por_fecha

    @property
    def activo(self) -> bool:
        return self.busca or bool(self.carpetas)

    def _rango(self) -> tuple[dt.date, dt.date]:
        desde = self.desde or dt.date.min
        hasta = self.hasta or dt.date.max
        return (desde, hasta) if desde <= hasta else (hasta, desde)

    def coincide(self, documento: Path, fecha: dt.datetime | None) -> bool:
        if self.terminos:
            nombre = normalizar(documento.name)
            if not all(t in nombre for t in self.terminos):
                return False
        if self.carpetas and not any(dentro_de(documento.parent, c) for c in self.carpetas):
            return False
        if self.por_fecha:
            if fecha is None:
                return False
            desde, hasta = self._rango()
            if not desde <= fecha.date() <= hasta:
                return False
        return True

    def carpeta_visible(self, carpeta: Path) -> bool:
        """Con filtro de carpetas, se ven las elegidas, sus subcarpetas y el camino hasta ellas."""
        if not self.carpetas:
            return True
        return any(dentro_de(carpeta, c) or dentro_de(c, carpeta) for c in self.carpetas)
