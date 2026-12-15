"""Genera el CV en formato HI Iberia (Word) a partir de un ``CV``.

Se abre la Plantilla HI para conservar cabecera, pie, logos, márgenes y
estilos, se vacía el cuerpo y se escribe el contenido con el formato del
ejemplo de RR. HH.:

    NOMBRE (iniciales, derecha, negrita, verde)
    Perfil (justificado)
    EXPERIENCIA LABORAL:
      Empresa, Ciudad (País) (MM/AAAA – MM/AAAA)     <- verde
      PUESTO                                         <- verde
      Proyecto: …
      • tareas
    EDUCACION Y FORMACION:
      • Título — Centro (AAAA-AAAA)
      • Curso — Entidad (MM/AAAA)
    COMPETENCIAS DE IDIOMAS:  (tabla)
    SKILLS:
      • skill (verde, 11 pt)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor

from .fechas import solo_anio
from .modelo import CV, Experiencia
from .reglas import cargar_reglas
from .texto import terminar_en_punto

_ABSTRACT_VINETAS = (
    '<w:abstractNum {ns} w:abstractNumId="{id}">'
    '<w:multiLevelType w:val="hybridMultilevel"/>'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/>'
    '<w:lvlText w:val=""/><w:lvlJc w:val="left"/>'
    '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol" w:hint="default"/></w:rPr></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="bullet"/>'
    '<w:lvlText w:val="o"/><w:lvlJc w:val="left"/>'
    '<w:pPr><w:ind w:left="1440" w:hanging="360"/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New" w:hint="default"/></w:rPr></w:lvl>'
    "</w:abstractNum>"
)

_BORDES_TABLA = (
    "<w:tblBorders {ns}>"
    + "".join(
        f'<w:{lado} w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        for lado in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    + "</w:tblBorders>"
)


class GeneradorHI:
    def __init__(self, reglas: dict[str, Any] | None = None) -> None:
        self.r = reglas if reglas is not None else cargar_reglas()
        self.s = self.r["salida"]
        self.color = RGBColor.from_string(str(self.s.get("color", "385623")))

    # ================================================================ API
    def generar(self, cv: CV, salida: str | Path, plantilla: str | Path | None = None) -> Path:
        salida = Path(salida)
        self.doc = Document(str(plantilla)) if plantilla else Document()
        self._vaciar_cuerpo()
        self.num_vinetas = self._crear_vinetas()

        self._nombre(cv)
        for texto in cv.perfil:
            p = self._parrafo(texto, alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)
            p.paragraph_format.space_before = Pt(5)
            p.paragraph_format.space_after = Pt(5)

        if cv.experiencia:
            self._titulo("experiencia")
            for e in cv.experiencia:
                self._experiencia(e)
                self._parrafo("")

        if cv.formacion or cv.cursos:
            self._titulo("formacion")
            for f in cv.formacion:
                texto = f.titulo
                if f.centro:
                    texto += f" — {f.centro}"
                anios = self._rango_anios(f.inicio, f.fin)
                if anios:
                    texto += f" ({anios})"
                self._vineta(texto, alinear=WD_ALIGN_PARAGRAPH.LEFT)
            for c in cv.cursos:
                texto = c.nombre
                if c.entidad:
                    texto += f" — {c.entidad}"
                if c.fecha:
                    texto += f" ({c.fecha})"
                self._vineta(texto, alinear=WD_ALIGN_PARAGRAPH.LEFT)

        if cv.idiomas:
            self._titulo("idiomas")
            self._tabla_idiomas(cv)

        if cv.competencias:
            self._titulo("competencias")
            for skill in cv.competencias:
                self._vineta(terminar_en_punto(skill), color=True, tamano=self.s.get("tamano_skills", 11),
                             alinear=WD_ALIGN_PARAGRAPH.LEFT)

        salida.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(salida))
        return salida

    # ========================================================= utilidades
    def _vaciar_cuerpo(self) -> None:
        body = self.doc.element.body
        for hijo in list(body):
            if hijo.tag != qn("w:sectPr"):
                body.remove(hijo)

    def _crear_vinetas(self) -> int:
        numbering = self.doc.part.numbering_part.element
        ids = [int(a.get(qn("w:abstractNumId"))) for a in numbering.findall(qn("w:abstractNum"))]
        abs_id = max(ids, default=-1) + 1
        abstract = parse_xml(_ABSTRACT_VINETAS.format(ns=nsdecls("w"), id=abs_id))
        primer_num = numbering.find(qn("w:num"))
        if primer_num is not None:
            primer_num.addprevious(abstract)
        else:
            numbering.append(abstract)
        return numbering.add_num(abs_id).numId

    def _parrafo(self, texto: str, *, estilo: str | None = None, negrita: bool = False,
                 tamano: float | None = None, color: bool = False, alinear=None):
        try:
            p = self.doc.add_paragraph(style=estilo)
        except KeyError:
            p = self.doc.add_paragraph()
        if alinear is not None:
            p.alignment = alinear
        if texto:
            run = p.add_run(texto)
            if negrita:
                run.bold = True
            if tamano:
                run.font.size = Pt(tamano)
            if color:
                run.font.color.rgb = self.color
        return p

    def _vineta(self, texto: str, nivel: int = 0, **formato):
        formato.setdefault("alinear", WD_ALIGN_PARAGRAPH.JUSTIFY)
        p = self._parrafo(texto, estilo="List Paragraph", **formato)
        numPr = p._p.get_or_add_pPr().get_or_add_numPr()
        numPr.get_or_add_ilvl().val = min(max(nivel, 0), 1)
        numPr.get_or_add_numId().val = self.num_vinetas
        return p

    def _titulo(self, clave: str) -> None:
        self._parrafo("")
        # "Conservar con el siguiente": el título nunca queda solo al pie de página.
        self._parrafo(self.s["titulos"][clave], negrita=True, tamano=self.s.get("tamano_titulo", 14),
                      color=True).paragraph_format.keep_with_next = True
        self._parrafo("").paragraph_format.keep_with_next = True

    # ========================================================= secciones
    def _nombre(self, cv: CV) -> None:
        if self.r["nombre"].get("mostrar", "iniciales") == "completo":
            texto = cv.nombre
        else:
            texto = cv.iniciales or cv.nombre
        self._parrafo(texto, negrita=True, tamano=self.s.get("tamano_titulo", 14), color=True,
                      alinear=WD_ALIGN_PARAGRAPH.RIGHT)

    @staticmethod
    def _rango_fechas(inicio: str, fin: str) -> str:
        if inicio and fin and fin != inicio:
            return f"{inicio} – {fin}"
        return inicio or fin

    @staticmethod
    def _rango_anios(inicio: str, fin: str) -> str:
        ai, af = solo_anio(inicio), solo_anio(fin)
        if ai and af and ai != af:
            return f"{ai}-{af}"
        return ai or af

    def _experiencia(self, e: Experiencia) -> None:
        cabecera = e.empresa or ""
        if e.ciudad and e.pais:
            ubicacion = f"{e.ciudad} ({e.pais})"
        else:
            ubicacion = e.ciudad or e.pais
        if ubicacion:
            cabecera = f"{cabecera}, {ubicacion}" if cabecera else ubicacion
        fechas = self._rango_fechas(e.inicio, e.fin)
        if fechas:
            cabecera = f"{cabecera} ({fechas})" if cabecera else f"({fechas})"
        if cabecera:
            self._parrafo(cabecera, color=True).paragraph_format.keep_with_next = True
        if e.puesto:
            puesto = e.puesto.upper() if self.s.get("puesto_en_mayusculas", True) else e.puesto
            self._parrafo(puesto, color=True).paragraph_format.keep_with_next = True
        if e.cliente:
            self._parrafo(terminar_en_punto(f"Cliente: {e.cliente}"), alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)
        if e.proyecto:
            self._parrafo(terminar_en_punto(f"Proyecto: {e.proyecto}"), alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)
        for t in e.tareas:
            if t.vineta:
                self._vineta(t.texto, nivel=t.nivel)
            else:
                self._parrafo(t.texto, alinear=WD_ALIGN_PARAGRAPH.JUSTIFY)

    def _tabla_idiomas(self, cv: CV) -> None:
        columnas = list(self.s.get("tabla_idiomas", {}).get(
            "columnas", ["Comprensión", "Expresión Oral", "Expresión Escrita"]))
        tabla = self.doc.add_table(rows=1 + len(cv.idiomas), cols=1 + len(columnas))
        try:
            tabla.style = "Table Grid"
        except (KeyError, ValueError):
            tabla._tbl.tblPr.append(parse_xml(_BORDES_TABLA.format(ns=nsdecls("w"))))
        tabla.alignment = WD_TABLE_ALIGNMENT.CENTER

        seccion = self.doc.sections[-1]
        ancho = seccion.page_width - seccion.left_margin - seccion.right_margin
        ancho_col = int(ancho / (1 + len(columnas)))

        filas = [[""] + columnas] + [
            [i.idioma, i.comprension, i.expresion_oral, i.expresion_escrita][: 1 + len(columnas)]
            for i in cv.idiomas
        ]
        for r, valores in enumerate(filas):
            # Filas que no se parten y que se mantienen juntas en la misma página.
            trPr = tabla.rows[r]._tr.get_or_add_trPr()
            trPr.append(parse_xml(f"<w:cantSplit {nsdecls('w')}/>"))
            for c, valor in enumerate(valores):
                celda = tabla.cell(r, c)
                celda.width = ancho_col
                p = celda.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.keep_with_next = r < len(filas) - 1
                if valor:
                    run = p.add_run(valor)
                    if r == 0:
                        run.bold = True
                        run.font.size = Pt(self.s.get("tamano_titulo", 14))
                        run.font.color.rgb = self.color
