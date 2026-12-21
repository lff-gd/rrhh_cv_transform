"""Lo que la plantilla pone alrededor del cuerpo: cabecera, pie de página y márgenes.

La plantilla Word (P_x.docx) se deja tal cual; los cambios que se hacen en el Editor de
plantillas se guardan como reglas («documento» en P_x.reglas.yaml) y se aplican a cada Word
que se genera (y a la vista previa):

    documento:
      margenes:          # en centímetros (los que no estén, los de la plantilla)
        superior: 2.5
        inferior: 2.5
        izquierdo: 3.0
        derecho: 3.0
        cabecera: 1.25   # distancia de la cabecera al borde
        pie: 1.25        # distancia del pie al borde
      cabecera:          # texto nuevo de una línea de la cabecera (por su número)
        3: "Texto"
      pie:
        0: "Texto"
      imagenes:          # imagen nueva (en base64) de una línea con imagen, p. ej. el logo
        cabecera:
          0: "iVBORw0KGgo…"

Además, por zona (la cabecera o el pie, por su parte del Word), el formato de cada elemento,
los que se quitan, los nuevos y el orden. Los elementos se nombran por su número de línea
("3") y los nuevos por «n» y un número ("n1"):

    documento:
      zonas:
        pie:
          formato:
            "0": {fuente: Calibri, tamano: 9, color: "#1F6B3A", negrita: true, cursiva: false,
                  alineacion: centro}
          quitados: ["2"]
          nuevos:
            n1: {tipo: texto, texto: "Página", base: "0"}       # base: copia su formato
            n2: {tipo: imagen, datos: "iVBORw0KGgo…", alto: 1.0}   # alto en cm
            n3: {tipo: tabla, celdas: [["A", "B"], ["C", "D"]]}     # filas × columnas
          orden: ["n1", "0", "n2"]
          numeracion:                    # número de página automático (campo de Word), al final
            formato: {fuente: Optima, tamano: 8, color: "#808080", alineacion: derecha}

Si la plantilla tiene la primera página distinta, su cabecera y su pie son «cabecera_primera» y
«pie_primera» (con las mismas claves que «cabecera» y «pie»).

Las líneas de la cabecera y del pie incluyen las de los cuadros de texto (p. ej. el texto
vertical del margen). Las imágenes (logos) se conservan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import base64
import copy
import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

ALINEACIONES = {"izquierda": WD_ALIGN_PARAGRAPH.LEFT, "centro": WD_ALIGN_PARAGRAPH.CENTER,
                "derecha": WD_ALIGN_PARAGRAPH.RIGHT, "justificado": WD_ALIGN_PARAGRAPH.JUSTIFY}

MARGENES = {"superior": "top_margin", "inferior": "bottom_margin", "izquierdo": "left_margin",
            "derecho": "right_margin", "cabecera": "header_distance", "pie": "footer_distance"}
NOMBRES_MARGEN = {"superior": "Superior", "inferior": "Inferior", "izquierdo": "Izquierdo",
                  "derecho": "Derecho", "cabecera": "Cabecera (distancia al borde)",
                  "pie": "Pie (distancia al borde)"}


@dataclass
class Linea:
    """Una línea (párrafo) de la cabecera o del pie."""
    indice: int
    texto: str
    imagen: bool = False          # lleva una imagen (logo)
    en_cuadro: bool = False       # está en un cuadro de texto (p. ej. el texto vertical del margen)
    datos_imagen: bytes = b""     # la imagen (si lleva), tal como está en la plantilla
    formato: dict[str, Any] = field(default_factory=dict)   # fuente, tamano, color, negrita, …
    alto_imagen: float = 0.0      # cm
    en_tabla: bool = False        # está dentro de una tabla

    @property
    def id(self) -> str:
        return str(self.indice)


@dataclass
class Estructura:
    margenes: dict[str, float] = field(default_factory=dict)     # cm
    cabecera: list[Linea] = field(default_factory=list)
    pie: list[Linea] = field(default_factory=list)
    secciones: int = 1
    # Si la plantilla tiene la primera página distinta: su cabecera y su pie (si no, vacíos)
    primera_distinta: bool = False
    cabecera_primera: list[Linea] = field(default_factory=list)
    pie_primera: list[Linea] = field(default_factory=list)
    formato_defecto: dict[str, Any] = field(default_factory=dict)   # fuente y tamaño del documento


# Partes del Word que se editan: (clave en las reglas, atributo de la sección)
PARTES = (("cabecera", "header"), ("pie", "footer"),
          ("cabecera_primera", "first_page_header"), ("pie_primera", "first_page_footer"))


def _parrafos(parte) -> list:
    """Todos los párrafos de una cabecera o pie, también los de dentro de cuadros de texto."""
    return list(parte._element.iter(qn("w:p")))


def _propios(p) -> list:
    """Trozos de texto del párrafo, sin los de los cuadros de texto que lleve dentro."""
    trozos = []
    for t in p.iter(qn("w:t")):
        padre = t.getparent()
        while padre is not None and padre is not p and padre.tag != qn("w:txbxContent"):
            padre = padre.getparent()
        if padre is p:
            trozos.append(t)
    return trozos


def _texto(p) -> str:
    return "".join(t.text or "" for t in _propios(p))


def _imagen_de(parte, p):
    """(parte de imagen, elemento a:blip) de la primera imagen del párrafo, o (None, None)."""
    for blip in p.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed"))
        if rid and rid in parte.part.related_parts:
            return parte.part.related_parts[rid], blip
    return None, None


def _elementos(parte) -> list[tuple[Linea, list]]:
    """Líneas con texto (o con una imagen) de la cabecera o el pie, cada una con sus párrafos: el
    suyo y sus copias (Word guarda cada cuadro de texto dos veces, versión moderna y de respaldo:
    las copias iguales se muestran una vez y se cambian juntas)."""
    elementos, vistas = [], {}
    for i, p in enumerate(_parrafos(parte)):
        en_cuadro = any(a.tag == qn("w:txbxContent") for a in p.iterancestors())
        texto = _texto(p)
        # Imagen: solo si lleva una imagen de verdad (las formas, líneas o cuadros de texto no lo son)
        imagen = not texto.strip() and not en_cuadro and _imagen_de(parte, p)[0] is not None
        if not (texto.strip() or imagen):
            continue
        if texto.strip() and (en_cuadro, texto) in vistas:
            vistas[(en_cuadro, texto)].append(p)
            continue
        datos, alto = b"", 0.0
        if imagen:
            pieza, _blip = _imagen_de(parte, p)
            datos = pieza.blob if pieza is not None else b""
            ext = next(p.iter(qn("wp:extent")), None)
            alto = round(int(ext.get("cy", "0")) / 360000, 2) if ext is not None else 0.0
        parrafos = [p]
        if texto.strip():
            vistas[(en_cuadro, texto)] = parrafos
        en_tabla = any(a.tag == qn("w:tbl") for a in p.iterancestors())
        elementos.append((Linea(i, texto, imagen, en_cuadro, datos, _leer_formato(p, parte), alto, en_tabla),
                          parrafos))
    return elementos


def _lineas(parte) -> list[Linea]:
    return [linea for linea, _p in _elementos(parte)]


# ------------------------------------------------------------------ formato
def _valor_estilo(estilo, atributo: str):
    while estilo is not None:
        valor = getattr(estilo.font, atributo, None)
        if valor is not None:
            return valor
        estilo = estilo.base_style
    return None


def _defectos(parte) -> dict[str, Any]:
    """Fuente y tamaño por defecto del documento (docDefaults)."""
    try:
        estilos = parte.part.document_part.styles.element if hasattr(parte.part, "document_part") \
            else parte.part._document_part.styles.element
    except Exception:  # noqa: BLE001
        return {}
    rpr = estilos.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}")
    if rpr is None:
        return {}
    defectos = {}
    fuentes = rpr.find(qn("w:rFonts"))
    if fuentes is not None and fuentes.get(qn("w:ascii")):
        defectos["fuente"] = fuentes.get(qn("w:ascii"))
    elif fuentes is not None and fuentes.get(qn("w:asciiTheme")):      # la del tema de Office
        defectos["fuente"] = _fuente_tema(parte, "major" in fuentes.get(qn("w:asciiTheme")))
    tam = rpr.find(qn("w:sz"))
    if tam is not None and tam.get(qn("w:val")):
        defectos["tamano"] = int(tam.get(qn("w:val"))) / 2
    return defectos


def _fuente_tema(parte, titulos: bool) -> str:
    from lxml import etree
    for pieza in parte.part.package.iter_parts():
        if str(pieza.partname).startswith("/word/theme/"):
            try:
                raiz = etree.fromstring(pieza.blob)
            except Exception:  # noqa: BLE001
                return ""
            a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            latina = raiz.find(f".//{a}{'majorFont' if titulos else 'minorFont'}/{a}latin")
            return latina.get("typeface", "") if latina is not None else ""
    return ""


def _leer_formato(p, parte) -> dict[str, Any]:
    """Formato de un párrafo (el de su primer trozo con texto), resolviendo estilos."""
    try:
        parrafo = Paragraph(p, parte)
        trozos = [r for r in parrafo.runs if r.text.strip()] or parrafo.runs
        estilo = parrafo.style
    except Exception:  # noqa: BLE001 - un párrafo raro: sin formato
        return {}
    r = trozos[0] if trozos else None
    defectos = _defectos(parte)
    fuente = (r.font.name if r is not None else None) or _valor_estilo(estilo, "name") or defectos.get("fuente")
    tam = (r.font.size if r is not None else None) or _valor_estilo(estilo, "size")
    color = None
    if r is not None and r.font.color is not None and r.font.color.type is not None and r.font.color.rgb:
        color = f"#{r.font.color.rgb}"
    negrita = r.bold if r is not None and r.bold is not None else _valor_estilo(estilo, "bold")
    cursiva = r.italic if r is not None and r.italic is not None else _valor_estilo(estilo, "italic")
    subrayado = r.underline if r is not None and r.underline is not None else _valor_estilo(estilo, "underline")
    alineacion = parrafo.alignment
    e = estilo
    while alineacion is None and e is not None:
        alineacion = e.paragraph_format.alignment
        e = e.base_style
    formato = {"fuente": fuente or "", "tamano": round(tam.pt, 1) if tam else defectos.get("tamano", 11.0),
               "color": color or "#000000", "negrita": bool(negrita), "cursiva": bool(cursiva),
               "subrayado": bool(subrayado),
               "alineacion": next((k for k, v in ALINEACIONES.items() if v == alineacion), "izquierda")}
    return formato


def _poner_formato(p, parte, formato: dict[str, Any]) -> None:
    parrafo = Paragraph(p, parte)
    for r in parrafo.runs:
        if formato.get("fuente"):
            r.font.name = str(formato["fuente"])
            fuentes = r._element.rPr.find(qn("w:rFonts"))
            if fuentes is not None:                     # que el tema no la tape
                for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme"):
                    fuentes.attrib.pop(qn(a), None)
                fuentes.set(qn("w:cs"), str(formato["fuente"]))
        if formato.get("tamano"):
            r.font.size = Pt(float(formato["tamano"]))
        if formato.get("color"):
            r.font.color.rgb = RGBColor.from_string(str(formato["color"]).lstrip("#")[:6].upper())
        if "negrita" in formato:
            r.bold = bool(formato["negrita"])
        if "cursiva" in formato:
            r.italic = bool(formato["cursiva"])
        if "subrayado" in formato:
            r.underline = bool(formato["subrayado"])
    if formato.get("alineacion") in ALINEACIONES:
        parrafo.alignment = ALINEACIONES[formato["alineacion"]]


# ------------------------------------------------------- añadir / quitar / ordenar
def _vaciar(p) -> None:
    """Deja el párrafo sin contenido (no se borra: una celda o un cuadro necesitan uno)."""
    for hijo in list(p):
        if hijo.tag != qn("w:pPr"):
            p.remove(hijo)


def _parrafo_texto(base, texto: str):
    """Un párrafo nuevo con ``texto``: copia de ``base`` (su formato) o uno vacío."""
    if base is None:
        p = OxmlElement("w:p")
    else:
        p = copy.deepcopy(base)
        primero = next((r for r in p.iter(qn("w:r")) if r.find(qn("w:t")) is not None), None)
        for hijo in list(p):
            if hijo.tag != qn("w:pPr"):
                p.remove(hijo)
        if primero is not None:
            for hijo in list(primero):
                if hijo.tag != qn("w:rPr"):
                    primero.remove(hijo)
            p.append(primero)
    r = p.find(qn("w:r"))
    if r is None:
        r = OxmlElement("w:r")
        p.append(r)
    t = OxmlElement("w:t")
    t.text = texto
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    r.append(t)
    return p


def _parrafo_imagen(parte, datos: bytes, alto_cm: float, base=None):
    p = OxmlElement("w:p")
    if base is not None and base.find(qn("w:pPr")) is not None:
        p.append(copy.deepcopy(base.find(qn("w:pPr"))))
    Paragraph(p, parte).add_run().add_picture(io.BytesIO(datos), height=Cm(alto_cm or 1.0))
    return p


def _aplicar_zona(parte, ajustes: dict[str, Any]) -> None:
    mapa = {l.id: ps for l, ps in _elementos(parte)}
    originales = list(mapa)
    nuevos = ajustes.get("nuevos") or {}
    orden = [str(x) for x in (ajustes.get("orden") or originales + list(nuevos))]
    orden += [i for i in originales if i not in orden]                 # (los que falten, al final)
    # Nuevos: tras el anterior en el orden (en su mismo sitio: cuadro de texto incluido).
    for i, clave in enumerate(orden):
        if clave not in nuevos or clave in mapa:
            continue
        datos = nuevos[clave] or {}
        anterior = next((mapa[k] for k in reversed(orden[:i]) if k in mapa), None)
        siguiente = next((mapa[k] for k in orden[i + 1:] if k in mapa), None)
        base = mapa.get(str(datos.get("base", "")))
        base = base[0] if base else (anterior[0] if anterior else None)
        if datos.get("tipo") == "tabla":
            p = _tabla_nueva(parte, datos.get("celdas") or [[""]])
            copias = []
        elif datos.get("tipo") == "imagen":
            try:
                p = _parrafo_imagen(parte, base64.b64decode(datos.get("datos", "")), float(datos.get("alto", 1.0)),
                                    base if base is not None and not _texto(base).strip() else None)
            except Exception:  # noqa: BLE001 - una imagen que no se puede poner
                continue
            copias = []
        else:
            if base is not None and not _texto(base).strip():
                base = None                         # (una imagen no sirve de base para un texto)
            p = _parrafo_texto(base, str(datos.get("texto", "")))
            copias = []
            if anterior is not None and len(anterior) > 1:   # y en las copias del cuadro
                copias = [_parrafo_texto(c, str(datos.get("texto", ""))) for c in anterior[1:]]
        if anterior is not None:
            anterior[0].addnext(p)
            for c, nueva in zip(anterior[1:], copias):
                c.addnext(nueva)
        elif siguiente is not None:
            siguiente[0].addprevious(p)
        else:
            parte._element.append(p)
        if p.tag == qn("w:tbl") and p.getnext() is None:     # Word: tras una tabla, siempre un párrafo
            p.addnext(OxmlElement("w:p"))
        mapa[clave] = [p] + copias
    # Formato
    for clave, formato in (ajustes.get("formato") or {}).items():
        for p in mapa.get(str(clave), []):
            _poner_formato(p, parte, formato or {})
    # Orden: dentro de cada sitio (la cabecera, un cuadro de texto…), solo si cambia.
    vivos = [k for k in orden if k in mapa]
    por_sitio: dict[Any, list[str]] = {}
    for k in vivos:
        por_sitio.setdefault(mapa[k][0].getparent(), []).append(k)
    for sitio, claves in por_sitio.items():
        actuales = sorted(claves, key=lambda k: sitio.index(mapa[k][0]))
        if actuales == claves:
            continue
        posicion = min(sitio.index(mapa[k][0]) for k in claves)
        for k in claves:
            sitio.remove(mapa[k][0])
        for n, k in enumerate(claves):
            sitio.insert(posicion + n, mapa[k][0])
    # Quitados
    for clave in ajustes.get("quitados") or []:
        for p in mapa.get(str(clave), []):
            _vaciar(p)
    # Número de página (campo PAGE de Word), en un párrafo al final
    numeracion = ajustes.get("numeracion")
    if numeracion:
        p = _parrafo_numero()
        parte._element.append(p)
        _poner_formato(p, parte, {"alineacion": "derecha", **(numeracion.get("formato") or {})})


def _tabla_nueva(parte, celdas: list[list[Any]]):
    """Una tabla (con bordes) con el texto de ``celdas`` (filas de columnas), a lo ancho."""
    filas = max(1, len(celdas))
    columnas = max(1, max((len(f) for f in celdas), default=1))
    tabla = parte.add_table(filas, columnas, Cm(16))
    try:
        tabla.style = "Table Grid"
    except Exception:  # noqa: BLE001 - la plantilla no tiene ese estilo: bordes a mano
        borde = OxmlElement("w:tblBorders")
        for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{lado}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "4")
            e.set(qn("w:color"), "808080")
            borde.append(e)
        tabla._tbl.tblPr.append(borde)
    for i, fila in enumerate(celdas):
        for j, texto in enumerate(fila):
            tabla.cell(i, j).text = str(texto or "")
    elemento = tabla._tbl
    elemento.getparent().remove(elemento)            # (se coloca luego en su sitio)
    return elemento


def _parrafo_numero():
    """Un párrafo con el número de página: un campo PAGE (Word lo rellena en cada página)."""
    p = OxmlElement("w:p")
    for tipo, valor in (("begin", None), ("instr", " PAGE "), ("separate", None), ("texto", "1"), ("end", None)):
        r = OxmlElement("w:r")
        if tipo == "instr":
            t = OxmlElement("w:instrText")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = valor
        elif tipo == "texto":
            t = OxmlElement("w:t")
            t.text = valor
        else:
            t = OxmlElement("w:fldChar")
            t.set(qn("w:fldCharType"), tipo)
        r.append(t)
        p.append(r)
    return p


def leer_estructura(plantilla: str | Path) -> Estructura:
    doc = Document(str(plantilla))
    seccion = doc.sections[0]
    margenes = {}
    for clave, atributo in MARGENES.items():
        valor = getattr(seccion, atributo)
        if valor is not None:
            margenes[clave] = round(valor.cm, 2)
    primera = bool(seccion.different_first_page_header_footer)
    defectos = _defectos(seccion.footer)
    estilo = doc.styles["Normal"] if "Normal" in [s.name for s in doc.styles] else None
    fuente = (estilo.font.name if estilo is not None else None) or defectos.get("fuente", "")
    tamano = estilo.font.size.pt if estilo is not None and estilo.font.size else defectos.get("tamano", 11.0)
    formato = {"fuente": fuente, "tamano": round(float(tamano), 1), "color": "#000000", "negrita": False,
               "cursiva": False, "alineacion": "derecha"}
    estructura = Estructura(margenes, _lineas(seccion.header), _lineas(seccion.footer), len(doc.sections), primera,
                            _lineas(seccion.first_page_header) if primera else [],
                            _lineas(seccion.first_page_footer) if primera else [], formato)
    # La tipografía de la cabecera y el pie (la de su primer texto), si la hay: es la que se ve.
    for lineas in (estructura.pie_primera, estructura.pie, estructura.cabecera_primera, estructura.cabecera):
        texto = next((l for l in lineas if l.texto.strip() and l.formato.get("fuente")), None)
        if texto is not None:
            formato.update({k: texto.formato[k] for k in ("fuente", "tamano", "color") if texto.formato.get(k)})
            break
    return estructura


def _cambiar_texto(p, texto: str) -> None:
    """Pone ``texto`` en el párrafo conservando el formato de su primer trozo."""
    trozos = _propios(p)
    if not trozos:
        return
    trozos[0].text = texto
    if texto != texto.strip():
        trozos[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for t in trozos[1:]:
        t.text = ""


def aplicar(doc, ajustes: dict[str, Any] | None) -> None:
    """Aplica los ajustes de «documento» a un Document de python-docx ya abierto."""
    if not ajustes:
        return
    margenes = ajustes.get("margenes") or {}
    for seccion in doc.sections:
        for clave, atributo in MARGENES.items():
            if margenes.get(clave) not in (None, ""):
                setattr(seccion, atributo, Cm(float(margenes[clave])))
        for zona, atributo in PARTES:
            if zona.endswith("_primera") and not seccion.different_first_page_header_footer:
                continue
            parte = getattr(seccion, atributo)
            zonas = (ajustes.get("zonas") or {}).get(zona) or {}
            cambios = ajustes.get(zona) or {}
            imagenes = (ajustes.get("imagenes") or {}).get(zona) or {}
            if not (cambios or imagenes or zonas) or parte.is_linked_to_previous and seccion is not doc.sections[0]:
                continue
            parrafos = _parrafos(parte)
            originales = [_texto(p) for p in parrafos]
            for indice, texto in cambios.items():
                i = int(indice)
                if not 0 <= i < len(parrafos):
                    continue
                # Esa línea y sus copias (la versión de respaldo del mismo cuadro de texto).
                for j, p in enumerate(parrafos):
                    if j == i or (originales[i].strip() and originales[j] == originales[i]):
                        _cambiar_texto(p, str(texto))
            for indice, codificada in ((ajustes.get("imagenes") or {}).get(zona) or {}).items():
                i = int(indice)
                if 0 <= i < len(parrafos) and codificada:
                    _cambiar_imagen(parte, parrafos[i], _b64(codificada))
            if zonas:
                _aplicar_zona(parte, zonas)


def _b64(texto: str) -> bytes:
    return base64.b64decode(texto)


def _cambiar_imagen(parte, p, datos: bytes) -> None:
    """Sustituye la imagen del párrafo por ``datos`` (en el formato de la original); el recuadro
    conserva su alto y el ancho sigue la proporción de la nueva (no se deforma)."""
    import pymupdf

    pieza, _blip = _imagen_de(parte, p)
    if pieza is None:
        return
    nueva = pymupdf.Pixmap(datos)
    if nueva.alpha and "jpeg" in pieza.content_type:
        nueva = pymupdf.Pixmap(nueva, 0)               # JPEG no admite transparencia
    formato = "jpg" if "jpeg" in pieza.content_type else "png"
    pieza._blob = nueva.tobytes(formato)
    if nueva.height:
        proporcion = nueva.width / nueva.height
        for tag in ("wp:extent", "a:ext"):
            for ext in p.iter(qn(tag)):
                cy = int(ext.get("cy", "0"))
                if cy:
                    ext.set("cx", str(int(cy * proporcion)))


def aplicar_a_fichero(docx: str | Path, ajustes: dict[str, Any] | None) -> None:
    if not ajustes:
        return
    doc = Document(str(docx))
    aplicar(doc, ajustes)
    doc.save(str(docx))
