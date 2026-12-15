"""Utilidades de texto: normalización, viñetas y separación de campos."""

from __future__ import annotations

import re
import unicodedata

# Caracteres que, al inicio de una línea, indican una viñeta.
VINETAS = set("•●▪■◦○‣∙·►▸➢➤✓✔◆◇□*")
# Guiones que solo cuentan como viñeta si van seguidos de un espacio.
GUIONES = set("-–—")


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin puntuación final y con espacios simples."""
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().strip()
    t = re.sub(r"\s+", " ", t)
    return t.strip(" :.;,-–—")


def es_caracter_vineta(c: str) -> bool:
    if c in VINETAS:
        return True
    # Uso privado (Symbol / Wingdings) y símbolos gráficos.
    return unicodedata.category(c) in ("Co", "So")


def quitar_vineta(texto: str) -> tuple[bool, str]:
    """Devuelve (tenía_viñeta, texto_sin_viñeta)."""
    t = texto.lstrip()
    if not t:
        return False, ""
    c = t[0]
    if es_caracter_vineta(c):
        return True, t[1:].strip()
    if c in GUIONES and len(t) > 1 and t[1].isspace():
        return True, t[1:].strip()
    return False, texto.strip()


def limpiar(texto: str) -> str:
    texto = texto.replace(" ", " ").replace("​", "")
    return re.sub(r"[ \t]+", " ", texto).strip()


def dividir_campos(texto: str, separadores: list[str]) -> list[str]:
    """Divide una línea tipo 'Puesto | fechas | Empresa' en sus campos."""
    if not separadores:
        return [texto.strip()]
    patron = "|".join(re.escape(s) for s in separadores)
    return [p.strip() for p in re.split(patron, texto) if p.strip()]


def terminar_en_punto(texto: str) -> str:
    texto = texto.strip()
    if texto and texto[-1] not in ".!?:;":
        texto += "."
    return texto


def coincide_alguno(texto_normalizado: str, patrones: list[str]) -> bool:
    """Compara contra una lista de títulos.

    Cada patrón es un texto literal (se compara normalizado y exacto) o una
    expresión regular si empieza por ``re:``.
    """
    for p in patrones:
        if p.startswith("re:"):
            if re.fullmatch(p[3:].strip(), texto_normalizado):
                return True
        elif normalizar(p) == texto_normalizado:
            return True
    return False
