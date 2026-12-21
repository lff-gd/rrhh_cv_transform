"""Referencias dentro del Word convertido: de qué CV y con qué plantilla se hizo.

Se guardan en las propiedades del documento (Archivo › Información en Word), así
viajan con el fichero aunque se copie o se mueva fuera de Kapito:
- Asunto: «Convertido de CV_x.pdf con P_y.docx»
- Comentarios: una línea por dato (cv, plantilla, caduca, generado), legible y fácil de leer aquí.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from docx import Document

CATEGORIA = "Kapito"


@dataclass
class Referencias:
    cv: str                       # ruta del CV (relativa a los espacios si se puede)
    plantilla: str                # nombre de la plantilla
    expira: dt.datetime | None
    generado: dt.datetime | None


def escribir_referencias(docx: Path, cv: str, plantilla: str, expira: dt.datetime | None,
                         ahora: dt.datetime | None = None) -> None:
    ahora = ahora or dt.datetime.now()
    documento = Document(str(docx))
    p = documento.core_properties
    p.category = CATEGORIA
    p.keywords = "Kapito; CV convertido"
    p.subject = f"Convertido de {Path(cv).name}" + (f" con {plantilla}" if plantilla else "")
    p.comments = "\n".join([
        f"cv: {cv}",
        f"plantilla: {plantilla}",
        f"caduca: {expira.isoformat(timespec='seconds') if expira else ''}",
        f"generado: {ahora.isoformat(timespec='seconds')}",
    ])
    documento.save(str(docx))


def leer_referencias(docx: Path) -> Referencias | None:
    """Las referencias guardadas por Kapito, o None si el Word no las tiene (o no se puede leer)."""
    try:
        p = Document(str(docx)).core_properties
    except Exception:  # noqa: BLE001 - fichero dañado o que no es un Word
        return None
    if p.category != CATEGORIA or not p.comments:
        return None
    datos = {}
    for linea in p.comments.splitlines():
        clave, _, valor = linea.partition(":")
        datos[clave.strip()] = valor.strip()

    def fecha(texto: str) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(texto) if texto else None
        except ValueError:
            return None

    return Referencias(datos.get("cv", ""), datos.get("plantilla", ""), fecha(datos.get("caduca", "")),
                       fecha(datos.get("generado", "")))
