"""Lectura de documentos PDF y Word a una lista de párrafos con formato.

Los extractores trabajan sobre ``Parrafo``: texto ya limpio, con las líneas
partidas por el ancho de página vueltas a unir, y con la información de
formato necesaria para reconocer títulos de sección y viñetas.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .fechas import buscar_rango
from .texto import es_caracter_vineta, limpiar, quitar_vineta


@dataclass
class Parrafo:
    texto: str
    tamano: float = 0.0       # tamaño de letra en puntos
    negrita: bool = False
    vineta: bool = False
    nivel: int = 0            # nivel de viñeta (0 principal, 1 sub-viñeta)
    pagina: int = 0
    x: float = 0.0            # sangría izquierda (puntos), solo orientativa
    estilo: str = ""          # estilo de Word, si lo hay
    zona: str = ""            # sección de la zona ajustada a mano en la que está (PDF con zonas)


class ErrorLectura(Exception):
    pass


def leer_documento(ruta: str | Path, separadores: list[str] | None = None,
                   zonas: dict[str, list] | None = None) -> list[Parrafo]:
    """``zonas`` (solo PDF): {sección: [(página, x0, y0, x1, y1)]}. El texto se reparte por su
    posición en esas zonas antes de formar líneas y párrafos: lo de zonas distintas nunca se
    junta (aunque estén lado a lado) y cada párrafo sabe su sección (``Parrafo.zona``)."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorLectura(f"No existe el fichero: {ruta}")
    ext = ruta.suffix.lower()
    if ext == ".pdf":
        return leer_pdf(ruta, separadores or ["|"], zonas)
    if ext in (".docx", ".docm"):
        return leer_docx(ruta)
    if ext == ".doc":
        raise ErrorLectura("Formato .doc antiguo no soportado: guárdalo como .docx o PDF.")
    raise ErrorLectura(f"Formato no soportado: {ext}")


def tamano_cuerpo(parrafos: list[Parrafo]) -> float:
    """Tamaño de letra más usado (ponderado por caracteres)."""
    c: Counter[float] = Counter()
    for p in parrafos:
        if p.tamano:
            c[round(p.tamano, 1)] += len(p.texto)
    return c.most_common(1)[0][0] if c else 0.0


# =====================================================================  PDF
# "Plataformas:", "Curso online:", "Herramientas técnicas:" al inicio de línea.
_RE_ETIQUETA = re.compile(r"^[A-ZÁÉÍÓÚÑ][\w/&+\- ]{0,35}:\s")


@dataclass
class _Fila:
    texto: str
    x: float
    x_texto: float      # x donde empieza el texto (tras la viñeta)
    x1: float           # x donde termina la línea
    base: float         # línea base (y)
    tamano: float
    negrita: bool
    vineta: bool
    pagina: int
    columna: int = 0    # en un PDF a columnas, cuál (se leen una detrás de otra)
    zona: str = ""      # sección de su zona ajustada a mano (si la hay)


def _columnas(spans: list[dict], ancho: float) -> list[list[dict]]:
    """Trozos de texto de una página en orden de lectura. En un CV a dos columnas (p. ej. una
    barra lateral), cada columna entera, una detrás de otra; si no, la página tal cual.

    Hay dos columnas si hay un «pasillo» vertical (en la parte central de la página) que casi
    ningún texto cruza, con bastante texto a cada lado. Lo que lo cruza (p. ej. el nombre a todo
    lo ancho) va antes de las columnas si está por encima de ellas, y si no, al final."""
    if len(spans) < 8:
        return [spans]
    minimo_lado = max(4, 0.15 * len(spans))
    mejor = None
    x = 0.18 * ancho
    while x <= 0.82 * ancho:
        cruzan = sum(1 for s in spans if s["bbox"][0] < x - 1 and s["bbox"][2] > x + 1)
        izquierda = sum(1 for s in spans if s["bbox"][2] <= x + 1)
        derecha = sum(1 for s in spans if s["bbox"][0] >= x - 1)
        if min(izquierda, derecha) >= minimo_lado and (mejor is None or cruzan < mejor[0]):
            mejor = (cruzan, x)              # (bastante texto a los dos lados: no un margen)
        x += 2
    if mejor is None or mejor[0] > max(2, 0.06 * len(spans)):
        return [spans]
    corte = mejor[1]
    # El pasillo debe ser ancho (no un simple espacio entre palabras de una misma línea).
    vacio = [x for x in range(int(corte) - 40, int(corte) + 41, 2)
             if not any(s["bbox"][0] < x < s["bbox"][2] for s in spans
                        if not (s["bbox"][0] < corte - 1 and s["bbox"][2] > corte + 1))]
    if len(vacio) < 4:
        return [spans]
    anchos = [s for s in spans if s["bbox"][0] < corte - 1 and s["bbox"][2] > corte + 1]
    izq = [s for s in spans if s not in anchos and s["bbox"][2] <= corte + 1]
    der = [s for s in spans if s not in anchos and s not in izq]
    # Una sola columna con campos alineados a la derecha (p. ej. las fechas): lo de la derecha
    # comparte línea con lo de la izquierda y es corto. En dos columnas de verdad, no.
    bases_izq = [s["origin"][1] for s in izq]
    misma_linea = sum(1 for s in der if any(abs(s["origin"][1] - b) < 2.5 for b in bases_izq))
    cortos = sum(1 for s in der if len(s["text"].strip()) <= 20)
    if misma_linea > 0.6 * len(der) and cortos > 0.7 * len(der):     # (fechas, números…)
        return [spans]
    techo = min(s["bbox"][1] for s in izq + der)
    arriba = [s for s in anchos if s["bbox"][3] <= techo + 2]
    abajo = [s for s in anchos if s not in arriba]
    # Primero la columna donde está el nombre (la letra más grande); si no, la izquierda.
    columnas = [izq, der]
    if der and izq and max(s["size"] for s in der) > max(s["size"] for s in izq) + 0.5:
        columnas = [der, izq]
    return [c for c in [arriba, *columnas, abajo] if c]


def _por_zonas(spans: list[dict], zonas: list[tuple[str, tuple]], ancho: float) -> list[tuple[str, list[dict]]]:
    """Trozos de una página repartidos por zonas (por el centro de cada trozo), de arriba abajo;
    lo que no cae en ninguna, por columnas como siempre."""
    partes: dict[int, list[dict]] = {}
    fuera: list[dict] = []
    for s in spans:
        cx, cy = (s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2
        i = next((i for i, (_c, (x0, y0, x1, y1)) in enumerate(zonas) if x0 <= cx <= x1 and y0 <= cy <= y1), None)
        if i is None:
            fuera.append(s)
        else:
            partes.setdefault(i, []).append(s)
    orden = sorted(partes, key=lambda i: (zonas[i][1][1], zonas[i][1][0]))
    resultado = [(zonas[i][0], partes[i]) for i in orden]
    if fuera:
        primero = min(s["bbox"][1] for s in fuera)
        trozos = [("", c) for c in _columnas(fuera, ancho)]
        # Lo de fuera de las zonas que va antes que ellas (p. ej. el nombre arriba), delante.
        if not resultado or primero < min(zonas[i][1][1] for i in orden):
            resultado = trozos + resultado
        else:
            resultado += trozos
    return resultado


RE_NUMERO_PAGINA = re.compile(r"(?i)(?:page|p[aá]gina|p[aá]g\.?)\s*\d+\s*(?:of|de|/)\s*\d+|\d+\s*/\s*\d+")
HUECO_TARJETAS = 25.0      # puntos: hueco horizontal entre tarjetas de una misma fila


def _segmentos(g: list[dict]) -> list[list[dict]]:
    """Trozos de una línea separados por huecos grandes (p. ej. tarjetas en fila)."""
    g = sorted(g, key=lambda s: s["bbox"][0])
    partes = [[g[0]]]
    for s in g[1:]:
        if s["bbox"][0] - partes[-1][-1]["bbox"][2] > HUECO_TARJETAS:
            partes.append([s])
        else:
            partes[-1].append(s)
    return partes


def _texto_de(trozos: list[dict]) -> str:
    return limpiar(" ".join(s["text"].strip() for s in sorted(trozos, key=lambda s: s["bbox"][0])))


def _tarjetas(grupos: list[tuple[int, list[dict]]]) -> list[tuple[int, list[dict], str | None]]:
    """Tarjetas en fila (p. ej. «15+ proyectos / en producción…», «~75 h/semana / de trabajo…»):
    una línea grande partida en bloques y, justo debajo, otra más pequeña con los mismos bloques.
    Se juntan en un solo párrafo, cada tarjeta entera: «15+ proyectos en producción… · ~75…».
    Devuelve (columna, trozos, texto forzado o None)."""
    resultado: list[tuple[int, list[dict], str | None]] = []
    i = 0
    while i < len(grupos):
        ncol, g = grupos[i]
        if i + 1 < len(grupos) and grupos[i + 1][0] == ncol:
            arriba, abajo = _segmentos(g), _segmentos(grupos[i + 1][1])
            tam_arriba = max(s["size"] for s in g)
            tam_abajo = max(s["size"] for s in grupos[i + 1][1])
            cerca = 0 < grupos[i + 1][1][0]["origin"][1] - g[0]["origin"][1] <= 2.2 * tam_arriba
            alineados = len(arriba) == len(abajo) >= 2 and all(
                abs(a[0]["bbox"][0] - b[0]["bbox"][0]) < 12 for a, b in zip(arriba, abajo))
            if alineados and cerca and tam_arriba > tam_abajo + 1:
                texto = " · ".join(f"{_texto_de(a)} {_texto_de(b)}" for a, b in zip(arriba, abajo))
                resultado.append((ncol, g + grupos[i + 1][1], texto))
                i += 2
                continue
        resultado.append((ncol, g, None))
        i += 1
    return resultado


def _filas_pdf(ruta: Path, zonas: dict[str, list] | None = None) -> list[_Fila]:
    import pymupdf

    filas: list[_Fila] = []
    with pymupdf.open(ruta) as doc:
        if doc.is_encrypted:
            raise ErrorLectura("El PDF está protegido con contraseña.")
        for npag, pagina in enumerate(doc):
            spans = []
            for bloque in pagina.get_text("dict")["blocks"]:
                for linea in bloque.get("lines", []):
                    for s in linea["spans"]:
                        if s["text"].strip():
                            spans.append(s)
            # Agrupar por línea base (el texto de una misma línea puede venir en varios bloques,
            # p. ej. la viñeta y su texto), dentro de cada columna.
            grupos: list[tuple[int, list[dict]]] = []
            de_la_pagina = [(c, tuple(z[1:5])) for c, lista in (zonas or {}).items() for z in lista
                            if int(z[0]) == npag]
            if de_la_pagina:
                partes = _por_zonas(spans, de_la_pagina, pagina.rect.width)
            else:
                partes = [("", c) for c in _columnas(spans, pagina.rect.width)]
            zona_de: dict[int, str] = {}
            for ncol, (clave, trozos) in enumerate(partes):
                zona_de[ncol] = clave
                trozos.sort(key=lambda s: (round(s["origin"][1]), s["bbox"][0]))
                inicio = len(grupos)
                for s in trozos:
                    if len(grupos) > inicio and abs(grupos[-1][1][0]["origin"][1] - s["origin"][1]) < 2.5:
                        grupos[-1][1].append(s)
                    else:
                        grupos.append((ncol, [s]))
            for ncol, g, forzado in _tarjetas(grupos):
                g.sort(key=lambda s: s["bbox"][0])
                partes, ultimo_x1 = [], None
                ultimo_color = None
                for s in g:
                    hueco = s["bbox"][0] - ultimo_x1 if ultimo_x1 is not None else 0
                    # Otro color tras un hueco (p. ej. «Empresa» en azul y su descripción en gris):
                    # son campos distintos, se separan con «|».
                    if (ultimo_x1 is not None and hueco > 2.5 and s.get("color") != ultimo_color
                            and partes and not es_caracter_vineta(partes[-1].strip()[-1:] or " ")
                            and s["text"].strip()):
                        partes.append(" | ")
                    elif ultimo_x1 is not None and hueco > 1.5 and not partes[-1].endswith(" "):
                        partes.append(" ")
                    partes.append(s["text"])
                    ultimo_x1 = s["bbox"][2]
                    ultimo_color = s.get("color")
                texto = forzado or limpiar("".join(partes))
                if not texto or RE_NUMERO_PAGINA.fullmatch(texto):     # (pies «Page 1 of 7»)
                    continue
                vineta, texto_sin = quitar_vineta(texto)
                x_texto = g[0]["bbox"][0]
                if vineta and len(g) > 1 and es_caracter_vineta(g[0]["text"].strip()[:1] or " "):
                    x_texto = g[1]["bbox"][0]
                cuerpo = [s for s in g if not quitar_vineta(s["text"])[0]] or g
                tam = max(s["size"] for s in cuerpo)
                if forzado:                       # (tarjetas: texto normal, no un título)
                    tam = min(s["size"] for s in g)
                negrita = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in cuerpo)
                filas.append(_Fila(texto_sin, g[0]["bbox"][0], x_texto, g[-1]["bbox"][2],
                                   g[0]["origin"][1], tam, bool(negrita), vineta, npag, ncol, zona_de[ncol]))
    return filas


def _parece_cabecera_de_campos(texto: str, separadores: list[str]) -> bool:
    return any(s in texto for s in separadores) or buscar_rango(texto) is not None


def leer_pdf(ruta: Path, separadores: list[str], zonas: dict[str, list] | None = None) -> list[Parrafo]:
    filas = _filas_pdf(ruta, zonas)
    if not filas:
        raise ErrorLectura(
            "El PDF no contiene texto seleccionable (¿es un escaneo?). "
            "Hace falta OCR, todavía no soportado."
        )

    # Margen derecho de cada página (y columna): donde acaban las líneas largas.
    derecha: dict[tuple[int, int], float] = {}
    for f in filas:
        if len(f.texto) > 30:
            derecha[(f.pagina, f.columna)] = max(derecha.get((f.pagina, f.columna), 0.0), f.x1)

    def llena_la_linea(f: _Fila) -> bool:
        """¿La línea llega (casi) al margen derecho, es decir, el texto sigue debajo?"""
        limite = derecha.get((f.pagina, f.columna), f.x1)
        ancho = max(limite - f.x_texto, 1.0)
        falta = limite - f.x1
        if falta > 0.25 * ancho:
            return False
        if f.texto.rstrip().endswith((".", ":", ";")) and falta > 0.08 * ancho:
            return False
        return True

    def empieza_elemento_nuevo(anterior: _Fila, f: _Fila) -> bool:
        """'… desarrollo.' seguido de 'Plataformas: …' -> son dos elementos."""
        return anterior.texto.rstrip().endswith((".", ")")) and bool(_RE_ETIQUETA.match(f.texto))

    parrafos: list[Parrafo] = []
    actual: Parrafo | None = None
    fila_anterior: _Fila | None = None
    x_texto_actual = 0.0
    base_anterior = 0.0
    x_vineta_principal: float | None = None

    for f in filas:
        continua = (
            actual is not None
            and fila_anterior is not None
            and llena_la_linea(fila_anterior)
            and not empieza_elemento_nuevo(fila_anterior, f)
            and not f.vineta
            and f.pagina == actual.pagina
            and f.columna == fila_anterior.columna
            and abs(f.tamano - actual.tamano) < 0.4
            and 0 < f.base - base_anterior <= 1.35 * f.tamano
            and abs(f.x - x_texto_actual) < 4
            and not _parece_cabecera_de_campos(actual.texto, separadores)
            and not _parece_cabecera_de_campos(f.texto, separadores)
        )
        if continua:
            actual.texto = limpiar(f"{actual.texto} {f.texto}")
        else:
            nivel = 0
            if f.vineta:
                if x_vineta_principal is None or f.x <= x_vineta_principal + 8:
                    x_vineta_principal = f.x
                else:
                    nivel = 1
            actual = Parrafo(f.texto, round(f.tamano, 1), f.negrita, f.vineta, nivel, f.pagina, f.x, zona=f.zona)
            parrafos.append(actual)
            x_texto_actual = f.x_texto
        base_anterior = f.base
        fila_anterior = f
    return parrafos


# ====================================================================  WORD
def leer_docx(ruta: Path) -> list[Parrafo]:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(ruta))
    tam_defecto = 11.0
    try:
        estilo_normal = doc.styles["Normal"]
        if estilo_normal.font.size:
            tam_defecto = estilo_normal.font.size.pt
    except KeyError:
        pass

    def tam_y_negrita(p: Paragraph) -> tuple[float, bool]:
        runs = [r for r in p.runs if r.text.strip()]
        tam = None
        for r in runs:
            if r.font.size:
                tam = r.font.size.pt
                break
        estilo = p.style
        while tam is None and estilo is not None:
            if estilo.font.size:
                tam = estilo.font.size.pt
            estilo = estilo.base_style
        negrita_estilo = bool(p.style is not None and p.style.font.bold)
        negrita = bool(runs) and all(r.bold or (r.bold is None and negrita_estilo) for r in runs)
        return tam or tam_defecto, negrita

    def numeracion(p: Paragraph) -> tuple[bool, int]:
        pPr = p._p.pPr
        numPr = pPr.numPr if pPr is not None else None
        estilo = p.style
        while numPr is None and estilo is not None:
            ppr_est = estilo.element.pPr
            numPr = ppr_est.numPr if ppr_est is not None else None
            estilo = estilo.base_style
        if numPr is None:
            return False, 0
        ilvl = numPr.ilvl.val if numPr.ilvl is not None else 0
        return True, int(ilvl)

    salida: list[Parrafo] = []

    def procesar_parrafo(p: Paragraph) -> None:
        bruto = p.text
        if not bruto.strip():
            return
        tam, negrita = tam_y_negrita(p)
        con_num, nivel = numeracion(p)
        estilo = p.style.name if p.style is not None else ""
        if not con_num and "list" in estilo.lower():
            con_num = True
        # Un salto de línea manual (Mayús+Intro) separa líneas lógicas.
        for linea in bruto.split("\n"):
            vineta_txt, texto = quitar_vineta(limpiar(linea))
            if not texto:
                continue
            salida.append(Parrafo(texto, tam, negrita, con_num or vineta_txt, nivel, 0, 0.0, estilo))

    def recorrer(contenedor) -> None:
        for hijo in contenedor.iterchildren():
            if hijo.tag == qn("w:p"):
                procesar_parrafo(Paragraph(hijo, doc))
                # Cuadros de texto dentro del párrafo. Word guarda una copia
                # VML en mc:Fallback que hay que saltar para no duplicar.
                for txbx in hijo.iter(qn("w:txbxContent")):
                    if not any(a.tag.endswith("}Fallback") for a in txbx.iterancestors()):
                        recorrer(txbx)
            elif hijo.tag == qn("w:tbl"):
                tabla = Table(hijo, doc)
                for fila in tabla.rows:
                    vistas = set()
                    for celda in fila.cells:
                        if id(celda._tc) in vistas:
                            continue
                        vistas.add(id(celda._tc))
                        recorrer(celda._tc)
            elif hijo.tag == qn("w:sdt"):
                contenido = hijo.find(qn("w:sdtContent"))
                if contenido is not None:
                    recorrer(contenido)

    recorrer(doc.element.body)
    if not salida:
        raise ErrorLectura("El documento Word no contiene texto.")
    return salida
