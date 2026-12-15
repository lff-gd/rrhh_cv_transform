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


class ErrorLectura(Exception):
    pass


def leer_documento(ruta: str | Path, separadores: list[str] | None = None) -> list[Parrafo]:
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorLectura(f"No existe el fichero: {ruta}")
    ext = ruta.suffix.lower()
    if ext == ".pdf":
        return leer_pdf(ruta, separadores or ["|"])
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


def _filas_pdf(ruta: Path) -> list[_Fila]:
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
            # Agrupar por línea base: el texto de una misma línea puede venir
            # en varios bloques (p. ej. la viñeta y su texto).
            spans.sort(key=lambda s: (round(s["origin"][1]), s["bbox"][0]))
            grupos: list[list[dict]] = []
            for s in spans:
                if grupos and abs(grupos[-1][0]["origin"][1] - s["origin"][1]) < 2.5:
                    grupos[-1].append(s)
                else:
                    grupos.append([s])
            for g in grupos:
                g.sort(key=lambda s: s["bbox"][0])
                partes, ultimo_x1 = [], None
                for s in g:
                    if ultimo_x1 is not None and s["bbox"][0] - ultimo_x1 > 1.5 and not partes[-1].endswith(" "):
                        partes.append(" ")
                    partes.append(s["text"])
                    ultimo_x1 = s["bbox"][2]
                texto = limpiar("".join(partes))
                if not texto:
                    continue
                vineta, texto_sin = quitar_vineta(texto)
                x_texto = g[0]["bbox"][0]
                if vineta and len(g) > 1 and es_caracter_vineta(g[0]["text"].strip()[:1] or " "):
                    x_texto = g[1]["bbox"][0]
                cuerpo = [s for s in g if not quitar_vineta(s["text"])[0]] or g
                tam = max(s["size"] for s in cuerpo)
                negrita = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in cuerpo)
                filas.append(_Fila(texto_sin, g[0]["bbox"][0], x_texto, g[-1]["bbox"][2],
                                   g[0]["origin"][1], tam, bool(negrita), vineta, npag))
    return filas


def _parece_cabecera_de_campos(texto: str, separadores: list[str]) -> bool:
    return any(s in texto for s in separadores) or buscar_rango(texto) is not None


def leer_pdf(ruta: Path, separadores: list[str]) -> list[Parrafo]:
    filas = _filas_pdf(ruta)
    if not filas:
        raise ErrorLectura(
            "El PDF no contiene texto seleccionable (¿es un escaneo?). "
            "Hace falta OCR, todavía no soportado."
        )

    # Margen derecho de cada página: donde acaban las líneas largas.
    derecha: dict[int, float] = {}
    for f in filas:
        if len(f.texto) > 30:
            derecha[f.pagina] = max(derecha.get(f.pagina, 0.0), f.x1)

    def llena_la_linea(f: _Fila) -> bool:
        """¿La línea llega (casi) al margen derecho, es decir, el texto sigue debajo?"""
        limite = derecha.get(f.pagina, f.x1)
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
            actual = Parrafo(f.texto, round(f.tamano, 1), f.negrita, f.vineta, nivel, f.pagina, f.x)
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
