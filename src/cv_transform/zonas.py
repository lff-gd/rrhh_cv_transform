"""Zonas de sección sobre el documento original: qué parte de la página es el perfil, la
experiencia, los idiomas…

El extractor reconoce las secciones por sus títulos. Si no lo hace bien, en el Conversor se
pueden ajustar a mano unos recuadros sobre el documento (uno o varios por sección y página):
el texto que cae dentro de cada recuadro es de esa sección.

Una zona es ``(página, x0, y0, x1, y1)`` en puntos del PDF (como lo muestra el visor).
"""

from __future__ import annotations

from typing import Any

from .texto import normalizar

Zona = tuple[int, float, float, float, float]
MARGEN = 3.0          # puntos de holgura alrededor de las líneas al calcular una zona


def lineas_pdf(pdf) -> list[tuple[int, tuple[float, float, float, float], str]]:
    """Líneas de texto del PDF (pymupdf): (página, (x0, y0, x1, y1), texto)."""
    lineas = []
    for n, pagina in enumerate(pdf):
        for bloque in pagina.get_text("dict").get("blocks", []):
            for linea in bloque.get("lines", []):
                texto = "".join(s.get("text", "") for s in linea.get("spans", [])).strip()
                if texto:
                    lineas.append((n, tuple(linea["bbox"]), texto))
    return lineas


VINETAS = "•·◦▪▫‣⁃-–—*●○■□►▶✓✔"


def _clave(texto: str) -> str:
    """Texto comparable: normalizado y sin la viñeta del principio."""
    return " ".join(normalizar(texto.strip().lstrip(VINETAS)).split())


def zonas_automaticas(pdf, secciones: dict[str, list[str]]) -> dict[str, list[Zona]]:
    """Recuadros de cada sección a partir de sus textos (los de la extracción por títulos): las
    líneas del PDF que forman parte de esos textos, juntas por página."""
    textos = {clave: " \n ".join(_clave(t) for t in lista) for clave, lista in secciones.items()}
    cajas: dict[str, dict[int, list[float]]] = {}
    todas = lineas_pdf(pdf)
    ancho: dict[int, tuple[float, float]] = {}       # ancho del texto de cada página
    for pagina, (x0, _y0, x1, _y1), _t in todas:
        a = ancho.get(pagina, (x0, x1))
        ancho[pagina] = (min(a[0], x0), max(a[1], x1))
    for pagina, (x0, y0, x1, y1), texto in todas:
        linea = _clave(texto)
        if len(linea) < 2:
            continue
        clave = next((c for c, t in textos.items() if linea in t), None)
        if clave is None:
            continue
        caja = cajas.setdefault(clave, {}).setdefault(pagina, [x0, y0, x1, y1])
        caja[:] = [min(caja[0], x0), min(caja[1], y0), max(caja[2], x1), max(caja[3], y1)]
    # A lo ancho del texto de la página (más fácil de ajustar que el ancho justo de sus líneas)
    return {clave: [(p, ancho[p][0] - MARGEN, c[1] - MARGEN, ancho[p][1] + MARGEN, c[3] + MARGEN)
                    for p, c in sorted(paginas.items())]
            for clave, paginas in cajas.items()}


def textos_en_zonas(pdf, zonas: dict[str, list[Zona]]) -> dict[str, list[str]]:
    """El texto (normalizado, por líneas) que cae dentro de las zonas de cada sección."""
    resultado: dict[str, list[str]] = {clave: [] for clave in zonas}
    for pagina, (x0, y0, x1, y1), texto in lineas_pdf(pdf):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for clave, lista in zonas.items():
            if any(p == pagina and zx0 <= cx <= zx1 and zy0 <= cy <= zy1 for p, zx0, zy0, zx1, zy1 in lista):
                resultado[clave].append(_clave(texto))
                break
    return resultado


def seccion_de(texto: str, textos: dict[str, list[str]]) -> str | None:
    """Sección (por sus zonas) a la que pertenece un párrafo: la que tiene su texto (un párrafo
    puede ocupar varias líneas del PDF, y una línea puede ser parte de un párrafo)."""
    clave = _clave(texto)
    if not clave:
        return None
    for seccion, lineas in textos.items():
        juntas = " ".join(lineas)
        if clave in juntas or any(l and l in clave for l in lineas if len(l) > 3):
            return seccion
    return None


def a_json(zonas: dict[str, list[Zona]]) -> dict[str, Any]:
    return {k: [[int(z[0])] + [round(float(v), 1) for v in z[1:]] for z in lista] for k, lista in zonas.items()}


def de_json(datos: dict[str, Any] | None) -> dict[str, list[Zona]]:
    zonas: dict[str, list[Zona]] = {}
    for clave, lista in (datos or {}).items():
        try:
            zonas[str(clave)] = [(int(z[0]), float(z[1]), float(z[2]), float(z[3]), float(z[4])) for z in lista]
        except (TypeError, ValueError, IndexError):
            continue
    return zonas
