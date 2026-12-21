"""Esquema de versiones de Kapito: ``0.Y.X``.

- **Y** sube con cada versión de producción (prod). Una versión prod es ``0.Y.0``.
- **X** sube con cada actualización del entorno de prueba (staging): ``0.Y.X`` con X >= 1.

Ejemplo de ciclo::

    0.0.1, 0.0.2 (staging) -> 0.1.0 (prod) -> 0.1.1, 0.1.2 (staging) -> 0.2.0 (prod)

Cada versión publicada se marca en git con la etiqueta ``v0.Y.X``. El ejecutable
de distribución se construye siempre desde la última etiqueta prod.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

APP_NOMBRE = "Kapito"
PROD = "prod"
STAGING = "staging"
_RE = re.compile(r"^v?(0)\.(\d+)\.(\d+)$")


@dataclass(frozen=True, order=True)
class Version:
    mayor: int
    y: int
    x: int

    @classmethod
    def parse(cls, texto: str) -> "Version":
        m = _RE.match(texto.strip())
        if not m:
            raise ValueError(f"Versión no válida: {texto!r} (formato esperado 0.Y.X)")
        return cls(*(int(g) for g in m.groups()))

    def __str__(self) -> str:
        return f"{self.mayor}.{self.y}.{self.x}"

    @property
    def etiqueta(self) -> str:
        return f"v{self}"

    @property
    def entorno(self) -> str:
        return PROD if self.x == 0 else STAGING

    def siguiente(self, entorno: str) -> "Version":
        if entorno == PROD:
            return Version(self.mayor, self.y + 1, 0)
        if entorno == STAGING:
            return Version(self.mayor, self.y, self.x + 1)
        raise ValueError(f"Entorno desconocido: {entorno}")

    @property
    def nombre_ejecutable(self) -> str:
        """Kapito_0.Y.X (en staging se añade el sufijo para no confundirlo con prod)."""
        base = f"{APP_NOMBRE}_{self}"
        return base if self.entorno == PROD else f"{base}-{STAGING}"


def ultima_prod(etiquetas: list[str]) -> Version | None:
    versiones = []
    for e in etiquetas:
        try:
            v = Version.parse(e)
        except ValueError:
            continue
        if v.entorno == PROD:
            versiones.append(v)
    return max(versiones) if versiones else None


def version_actual() -> Version:
    from .version import __version__

    return Version.parse(__version__)


def titulo_app() -> str:
    v = version_actual()
    return f"{APP_NOMBRE} {v}" + ("" if v.entorno == PROD else f" ({STAGING})")
