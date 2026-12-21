"""Conversión entre el modelo y el texto editable de la interfaz.

Tareas de una experiencia, una por línea:

    - viñeta principal
        - sub-viñeta        (con sangría)
    Párrafo normal          (sin guion)
"""

from __future__ import annotations

from cv_transform.modelo import Tarea


def tareas_a_texto(tareas: list[Tarea]) -> str:
    lineas = []
    for t in tareas:
        if not t.vineta:
            lineas.append(t.texto)
        elif t.nivel > 0:
            lineas.append(f"    - {t.texto}")
        else:
            lineas.append(f"- {t.texto}")
    return "\n".join(lineas)


def texto_a_tareas(texto: str) -> list[Tarea]:
    tareas = []
    for linea in texto.splitlines():
        if not linea.strip():
            continue
        sangria = len(linea) - len(linea.lstrip())
        limpia = linea.strip()
        if limpia[:1] in "-•*" and limpia[1:2] == " ":
            tareas.append(Tarea(limpia[2:].strip(), nivel=1 if sangria >= 2 else 0, vineta=True))
        else:
            tareas.append(Tarea(limpia, vineta=False))
    return tareas


def lineas_a_texto(lineas: list[str], separador: str = "\n") -> str:
    return separador.join(lineas)


def texto_a_lineas(texto: str, con_sangria: bool = False) -> list[str]:
    """Una línea por elemento. ``con_sangria``: una línea con sangría (2 o más espacios o un
    tabulador) es un subpunto y se guarda con 4 espacios delante."""
    if not con_sangria:
        return [linea.strip() for linea in texto.splitlines() if linea.strip()]
    lineas = []
    for linea in texto.splitlines():
        if linea.strip():
            sangria = linea[: len(linea) - len(linea.lstrip())].expandtabs(4)
            lineas.append(("    " if len(sangria) >= 2 else "") + linea.strip())
    return lineas


def texto_a_parrafos(texto: str) -> list[str]:
    """Párrafos separados por una línea en blanco."""
    bloques = [b.strip() for b in texto.replace("\r\n", "\n").split("\n\n")]
    return [" ".join(b.split()) for b in bloques if b]
