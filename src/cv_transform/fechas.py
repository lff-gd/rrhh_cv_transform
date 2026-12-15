"""Reconocimiento y normalización de fechas y rangos de fechas de un CV."""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass

from .texto import normalizar

MESES = {
    # español
    "enero": 1, "ene": 1, "febrero": 2, "feb": 2, "marzo": 3, "mar": 3,
    "abril": 4, "abr": 4, "mayo": 5, "may": 5, "junio": 6, "jun": 6,
    "julio": 7, "jul": 7, "agosto": 8, "ago": 8, "septiembre": 9, "setiembre": 9,
    "sep": 9, "sept": 9, "set": 9, "octubre": 10, "oct": 10, "noviembre": 11,
    "nov": 11, "diciembre": 12, "dic": 12,
    # inglés
    "january": 1, "jan": 1, "february": 2, "march": 3, "april": 4, "apr": 4,
    "june": 6, "july": 7, "august": 8, "aug": 8, "september": 9,
    "october": 10, "november": 11, "december": 12, "dec": 12,
}

ACTUALIDAD = "Actualidad"
_PALABRAS_ACTUALIDAD = (
    r"actualidad|actualmente|presente|actual|hoy|en curso|"
    r"present|current|currently|now|today|ongoing"
)

_MES = r"\b(?:" + "|".join(sorted(MESES, key=len, reverse=True)) + r")\.?"
_FECHA = (
    r"(?:"
    r"\b(?:\d{1,2}[/\-.])?\d{1,2}[/\-.](?:19|20)\d{2}\b"  # 05/2024, 1/5/2024
    r"|" + _MES + r"(?:\s+de)?\s+(?:19|20)\d{2}\b"         # may 2024, mayo de 2024
    r"|\b(?:19|20)\d{2}\b"                                  # 2024
    r")"
)
_SEP_RANGO = r"\s*(?:[-–—~]|\ba\b|\bal\b|\bhasta\b|\bto\b|\buntil\b)\s*"
_RE_RANGO = re.compile(
    r"(?P<ini>" + _FECHA + r")" + _SEP_RANGO + r"(?P<fin>" + _FECHA + r"|" + _PALABRAS_ACTUALIDAD + r")",
    re.IGNORECASE,
)
_RE_FECHA = re.compile(_FECHA, re.IGNORECASE)
_RE_DURACION = re.compile(
    r"^\(?\s*\d+(?:[.,]\d+)?\s*(?:años?|anos?|meses|mes|horas?|h|semanas?|years?|months?|hours?)\b"
    r"(?:[\s,y]+\d+\s*(?:meses|mes|months?))?\s*\)?$",
    re.IGNORECASE,
)


@dataclass
class Rango:
    inicio: str
    fin: str
    texto: str      # texto original reconocido
    pos: tuple[int, int]


def normalizar_fecha(texto: str) -> str:
    """'may 2024' -> '05/2024'; '2024' -> '2024'; 'actualidad' -> 'Actualidad'."""
    t = normalizar(texto)
    if re.fullmatch(_PALABRAS_ACTUALIDAD, t):
        return ACTUALIDAD
    m = re.fullmatch(r"(?:(\d{1,2})[/\-.])?(\d{1,2})[/\-.]((?:19|20)\d{2})", t)
    if m:
        mes = int(m.group(2))
        if 1 <= mes <= 12:
            return f"{mes:02d}/{m.group(3)}"
        return m.group(3)
    m = re.fullmatch(r"([a-z]+)\.?(?:\s+de)?\s+((?:19|20)\d{2})", t)
    if m and m.group(1) in MESES:
        return f"{MESES[m.group(1)]:02d}/{m.group(2)}"
    m = re.search(r"(?:19|20)\d{2}", t)
    return m.group(0) if m else texto.strip()


def buscar_rango(texto: str) -> Rango | None:
    m = _RE_RANGO.search(texto)
    if not m:
        return None
    return Rango(
        inicio=normalizar_fecha(m.group("ini")),
        fin=normalizar_fecha(m.group("fin")),
        texto=m.group(0),
        pos=m.span(),
    )


def buscar_fecha(texto: str) -> tuple[str, tuple[int, int]] | None:
    m = _RE_FECHA.search(texto)
    if not m:
        return None
    return normalizar_fecha(m.group(0)), m.span()


def es_duracion(texto: str) -> bool:
    """'2 años, 7 meses', '300 horas'..."""
    return bool(_RE_DURACION.match(texto.strip()))


def a_meses(fecha: str, *, es_fin: bool = False, hoy: _dt.date | None = None) -> int | None:
    """Convierte una fecha normalizada en un índice de mes, para ordenar y comparar."""
    if not fecha:
        return None
    if fecha == ACTUALIDAD:
        hoy = hoy or _dt.date.today()
        return hoy.year * 12 + hoy.month
    m = re.fullmatch(r"(\d{2})/(\d{4})", fecha)
    if m:
        return int(m.group(2)) * 12 + int(m.group(1))
    m = re.fullmatch(r"\d{4}", fecha)
    if m:
        return int(fecha) * 12 + (12 if es_fin else 1)
    return None


def solo_anio(fecha: str) -> str:
    m = re.search(r"\d{4}", fecha or "")
    if fecha == ACTUALIDAD:
        return ACTUALIDAD
    return m.group(0) if m else (fecha or "")
