"""Caducidad de los CVs: como máximo 2 años en Kapito (sin Qt, se puede probar sola).

- Cada CV caduca a los 2 años de entrar en el Espacio de Lectura (fecha de
  creación de su copia); sus Word convertidos caducan con él.
- Desde 1 mes antes: aviso con la lista y la fila del documento en naranja.
- Desde 1 semana antes: pasan solos a la papelera, a la sección «Por expirar»
  (no se pueden restaurar, solo eliminar) y el día que caducan se borran.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path

from .espacios import Espacios, fecha_entrada

PLAZO_ANIOS = 2
DIAS_AVISO = 30
DIAS_RETIRADA = 7


def fecha_caducidad(entrada: dt.datetime) -> dt.datetime:
    """Fecha de entrada + 2 años (el 29 de febrero pasa al 28)."""
    try:
        return entrada.replace(year=entrada.year + PLAZO_ANIOS)
    except ValueError:
        return entrada.replace(year=entrada.year + PLAZO_ANIOS, day=28)


def dias_restantes(expira: dt.datetime, ahora: dt.datetime | None = None) -> int:
    """Días que faltan (redondeando hacia arriba; 0 o menos = ya caducado)."""
    return math.ceil((expira - (ahora or dt.datetime.now())).total_seconds() / 86400)


@dataclass
class Caducable:
    ruta: Path
    expira: dt.datetime
    cv: Path | None = None        # en un convertido, el CV del que sale

    def dias(self, ahora: dt.datetime | None = None) -> int:
        return dias_restantes(self.expira, ahora)


@dataclass
class Revision:
    avisos: list[Caducable] = field(default_factory=list)       # caducan en menos de un mes
    retirados: list[Caducable] = field(default_factory=list)    # enviados a «Por expirar»
    borrados: int = 0                                           # borrados de la papelera


def proximos(espacios: Espacios, ahora: dt.datetime | None = None,
             dias: int = DIAS_AVISO) -> list[Caducable]:
    """CVs y convertidos que caducan en ``dias`` días o menos, del más urgente al menos."""
    ahora = ahora or dt.datetime.now()
    limite = ahora + dt.timedelta(days=dias)
    lista = []
    for cv in espacios.lectura.documentos_cv():
        entrada = fecha_entrada(cv)
        if entrada is not None and (expira := fecha_caducidad(entrada)) <= limite:
            lista.append(Caducable(cv, expira))
    vinculados = set()
    for v in espacios.vinculos.todos():
        vinculados.add(v.convertido.resolve())
        if v.expira is not None and v.expira <= limite and v.convertido.is_file():
            lista.append(Caducable(v.convertido, v.expira, v.cv))
    for convertido in espacios.lectura.convertidos():        # sin vínculo: lo que dice el propio Word
        if convertido.resolve() not in vinculados and (expira := espacios.expira(convertido)) and expira <= limite:
            lista.append(Caducable(convertido, expira))
    return sorted(lista, key=lambda c: (c.expira, c.ruta.name.lower()))


def revisar(espacios: Espacios, dias_papelera: int, ahora: dt.datetime | None = None) -> Revision:
    """Envía a «Por expirar» lo que caduca en una semana, purga la papelera y devuelve los avisos."""
    ahora = ahora or dt.datetime.now()
    proximo = proximos(espacios, ahora)
    retirar = [c for c in proximo if c.expira <= ahora + dt.timedelta(days=DIAS_RETIRADA)]
    if retirar:
        # Un fichero abierto en otro programa se salta: se reintenta en la siguiente revisión.
        espacios.papelera.enviar([c.ruta for c in retirar], ahora, por_expirar=True,
                                 expiran={c.ruta: c.expira for c in retirar}, tolerante=True)
        retirar = [c for c in retirar if not c.ruta.exists()]
    borrados = espacios.papelera.purgar(dias_papelera, ahora)
    espacios.vinculos.limpiar(ahora)
    return Revision([c for c in proximo if c not in retirar], retirar, borrados)
