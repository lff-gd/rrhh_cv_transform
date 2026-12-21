from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from cv_transform.cli import main
from cv_transform.extractores import ExtractorReglas
from cv_transform.generador_hi import GeneradorHI
from cv_transform.modelo import CV


def _textos(ruta: Path) -> list[str]:
    return [p.text for p in Document(str(ruta)).paragraphs if p.text.strip()]


def test_genera_documento_hi(cv_docx, tmp_path, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    salida = GeneradorHI().generar(cv, tmp_path / "salida.docx")
    doc = Document(str(salida))
    textos = _textos(salida)

    assert textos[0] == "A.M.G.F"                       # nombre anonimizado
    assert "Ana" not in " ".join(textos)                # sin nombre completo
    assert "ana.garcia@example.com" not in " ".join(textos)
    for titulo in ("EXPERIENCIA LABORAL:", "EDUCACION Y FORMACION:", "COMPETENCIAS DE IDIOMAS:", "SKILLS:"):
        assert titulo in textos
    assert "Acme Software | Ubicación no detallada | (03/2021 - Actualidad)" in textos
    assert "DESARROLLADORA BACKEND SENIOR" in textos
    assert "Consultora Demo | Madrid (España) | (09/2018 - 02/2021)" in textos
    assert "Proyecto: Plataforma de pagos." in textos
    assert "Grado en Matemáticas — Universidad de Ejemplo (2014-2018)" in textos
    assert "Docker avanzado — Udemy (06/2022)" in textos

    vineta = next(p for p in doc.paragraphs if p.text == "Diseño de microservicios en Python y Django.")
    assert vineta._p.pPr.find(qn("w:numPr")) is not None

    tabla = doc.tables[0]
    assert [c.text for c in tabla.rows[0].cells] == ["", "Comprensión", "Expresión Oral", "Expresión Escrita"]
    assert [c.text for c in tabla.rows[1].cells] == ["Español"] + ["C2 (Lengua materna)"] * 3

    nombre = doc.paragraphs[0].runs[0]
    assert nombre.bold and str(nombre.font.color.rgb) == "385623"


def test_json_ida_y_vuelta(cv_docx, tmp_path, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    ruta = tmp_path / "cv.json"
    cv.guardar_json(ruta)
    assert CV.cargar_json(ruta) == cv


def test_cli(cv_docx, tmp_path):
    reglas = tmp_path / "reglas.yaml"
    reglas.write_text("salida:\n  plantilla: ''\n", encoding="utf-8")
    salida = tmp_path / "out" / "cv.docx"
    datos = tmp_path / "out" / "cv.json"
    assert main([str(cv_docx), "-o", str(salida), "--json", str(datos), "--reglas", str(reglas)]) == 0
    assert salida.exists() and datos.exists()

    # Regenerar desde el JSON editado a mano.
    cv = CV.cargar_json(datos)
    cv.experiencia[0].puesto = "Arquitecta de Software"
    cv.guardar_json(datos)
    salida2 = tmp_path / "out" / "cv2.docx"
    assert main(["--desde-json", str(datos), "-o", str(salida2), "--reglas", str(reglas)]) == 0
    assert "ARQUITECTA DE SOFTWARE" in _textos(salida2)


def test_cli_fichero_inexistente(tmp_path):
    assert main([str(tmp_path / "no_existe.pdf"), "--solo-extraer"]) == 2


def test_reglas_de_plantilla_ordenan_filtran_y_rellenan_la_tabla(cv_docx, tmp_path, hoy):
    """Las reglas de una plantilla eligen el orden y las secciones, y cómo se rellena la tabla de idiomas."""
    from cv_transform.reglas import cargar_reglas

    propias = tmp_path / "P_Formato.reglas.yaml"
    propias.write_text(
        "idiomas:\n  niveles: {nativo: C2, intermedio: B2}\n"
        "salida:\n  secciones: [idiomas, experiencia]\n"
        "  tabla_idiomas:\n    cabecera_idioma: Idioma\n"
        "    columnas: [Comprensión, Expresión Oral, Expresión Escrita]\n", encoding="utf-8")
    reglas = cargar_reglas(None, propias)
    cv = ExtractorReglas(reglas, hoy=hoy).extraer(cv_docx)
    salida = GeneradorHI(reglas).generar(cv, tmp_path / "salida.docx")
    textos = _textos(salida)
    assert textos.index("COMPETENCIAS DE IDIOMAS:") < textos.index("EXPERIENCIA LABORAL:")
    assert "SKILLS:" not in textos and "EDUCACION Y FORMACION:" not in textos     # filtradas
    tabla = Document(str(salida)).tables[0]
    assert [c.text for c in tabla.rows[0].cells] == ["Idioma", "Comprensión", "Expresión Oral", "Expresión Escrita"]
    assert [c.text for c in tabla.rows[1].cells] == ["Español"] + ["C2 (Lengua materna)"] * 3


def test_cabecera_pie_y_margenes_de_la_plantilla(tmp_path):
    """El editor cambia textos de cabecera/pie y márgenes como reglas; se aplican al generar."""
    from docx import Document
    from docx.shared import Cm

    from cv_transform.documento import aplicar_a_fichero, leer_estructura
    from cv_transform.generador_hi import GeneradorHI
    from cv_transform.modelo import CV
    from cv_transform.reglas import cargar_reglas

    plantilla = tmp_path / "P_prueba.docx"
    doc = Document()
    doc.sections[0].left_margin = Cm(2)
    doc.sections[0].header.paragraphs[0].text = "Empresa ficticia"
    doc.sections[0].footer.paragraphs[0].text = "Página"
    doc.save(str(plantilla))

    e = leer_estructura(plantilla)
    assert e.margenes["izquierdo"] == 2.0
    [cab] = e.cabecera
    assert cab.texto == "Empresa ficticia" and [l.texto for l in e.pie] == ["Página"]

    ajustes = {"margenes": {"izquierdo": 3.5}, "cabecera": {cab.indice: "Otra empresa"}}
    copia = tmp_path / "copia.docx"
    copia.write_bytes(plantilla.read_bytes())
    aplicar_a_fichero(copia, ajustes)
    e2 = leer_estructura(copia)
    assert e2.margenes["izquierdo"] == 3.5 and e2.cabecera[0].texto == "Otra empresa"
    assert leer_estructura(plantilla).cabecera[0].texto == "Empresa ficticia"   # la plantilla no se toca

    reglas = cargar_reglas()
    reglas["documento"] = ajustes
    salida = GeneradorHI(reglas).generar(CV(), tmp_path / "K_x.docx", plantilla)
    assert leer_estructura(salida).cabecera[0].texto == "Otra empresa"


def test_elementos_de_cabecera_formato_nuevos_orden_y_quitados(tmp_path):
    """Formato de un texto, textos e imágenes nuevos, orden y quitados: como reglas, al generar."""
    import pytest
    import base64

    import pymupdf
    from docx import Document
    from docx.shared import Pt

    from cv_transform.documento import aplicar_a_fichero, leer_estructura

    plantilla = tmp_path / "P_prueba.docx"
    doc = Document()
    cab = doc.sections[0].header
    cab.paragraphs[0].text = "Empresa ficticia"
    cab.paragraphs[0].runs[0].font.size = Pt(9)
    cab.add_paragraph("Segunda línea")
    doc.sections[0].footer.paragraphs[0].text = "Pie ficticio"
    doc.save(str(plantilla))
    e = leer_estructura(plantilla)
    a, b = (l.id for l in e.cabecera)
    assert e.cabecera[0].formato["tamano"] == 9.0 and e.cabecera[0].formato["fuente"]   # (la del tema)

    pm = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pm.clear_with(120)
    imagen = base64.b64encode(pm.tobytes("png")).decode()
    ajustes = {"zonas": {
        "cabecera": {"formato": {a: {"negrita": True, "color": "#FF0000", "fuente": "Arial", "alineacion": "centro", "subrayado": True},
                                 "n1": {"cursiva": True}},
                     "nuevos": {"n1": {"tipo": "texto", "texto": "Nueva", "base": a},
                                "n2": {"tipo": "imagen", "datos": imagen, "alto": 0.8}},
                     "orden": [b, "n1", a, "n2"]},
        "pie": {"quitados": [e.pie[0].id]}}}
    copia = tmp_path / "copia.docx"
    copia.write_bytes(plantilla.read_bytes())
    aplicar_a_fichero(copia, ajustes)
    e2 = leer_estructura(copia)
    assert [(l.texto, l.imagen) for l in e2.cabecera] == [("Segunda línea", False), ("Nueva", False),
                                                         ("Empresa ficticia", False), ("", True)]
    f = e2.cabecera[2].formato
    assert f["negrita"] and f["color"] == "#FF0000" and f["fuente"] == "Arial" and f["alineacion"] == "centro"
    assert f["subrayado"]
    assert e2.cabecera[1].formato["cursiva"] and e2.cabecera[1].formato["tamano"] == 9.0   # copia su base
    assert e2.cabecera[3].alto_imagen == pytest.approx(0.8, abs=0.01)
    assert e2.pie == []
    assert [l.texto for l in leer_estructura(plantilla).cabecera] == ["Empresa ficticia", "Segunda línea"]


def test_primera_pagina_distinta_se_lee_y_se_cambia_aparte(tmp_path):
    """Con la primera página distinta, su cabecera y su pie se editan aparte del resto."""
    from docx import Document

    from cv_transform.documento import aplicar_a_fichero, leer_estructura

    plantilla = tmp_path / "P_primera.docx"
    doc = Document()
    s = doc.sections[0]
    s.different_first_page_header_footer = True
    s.footer.paragraphs[0].text = "Pie del resto"
    s.first_page_footer.paragraphs[0].text = "Pie de la primera"
    doc.save(str(plantilla))
    e = leer_estructura(plantilla)
    assert e.primera_distinta and [l.texto for l in e.pie_primera] == ["Pie de la primera"]
    ajustes = {"pie_primera": {e.pie_primera[0].indice: "Primera cambiada"},
               "zonas": {"pie": {"formato": {e.pie[0].id: {"negrita": True}}}}}
    aplicar_a_fichero(plantilla, ajustes)
    e2 = leer_estructura(plantilla)
    assert e2.pie_primera[0].texto == "Primera cambiada" and e2.pie[0].texto == "Pie del resto"
    assert e2.pie[0].formato["negrita"] and not e2.pie_primera[0].formato["negrita"]


def test_las_formas_no_cuentan_como_imagenes(tmp_path):
    """Una línea o forma de Word (sin imagen) no es un elemento; un logo de verdad, sí."""
    import pymupdf
    from docx import Document
    from docx.oxml import parse_xml

    from cv_transform.documento import leer_estructura

    logo = tmp_path / "logo.png"
    pm = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pm.clear_with(90)
    pm.save(str(logo))
    doc = Document()
    cab = doc.sections[0].header
    cab.paragraphs[0].add_run().add_picture(str(logo))
    forma = cab.add_paragraph()._p
    forma.append(parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                           '<w:drawing/></w:r>'))
    ruta = tmp_path / "P_formas.docx"
    doc.save(str(ruta))
    assert [l.imagen for l in leer_estructura(ruta).cabecera] == [True]


def test_textos_en_tablas_se_marcan(tmp_path):
    from docx import Document

    from cv_transform.documento import leer_estructura

    doc = Document()
    cab = doc.sections[0].header
    cab.paragraphs[0].text = "Fuera de tabla"
    tabla = cab.add_table(rows=1, cols=1, width=doc.sections[0].page_width)
    tabla.cell(0, 0).text = "Dentro de tabla"
    ruta = tmp_path / "P_tabla.docx"
    doc.save(str(ruta))
    assert [(l.texto, l.en_tabla) for l in leer_estructura(ruta).cabecera] == [
        ("Fuera de tabla", False), ("Dentro de tabla", True)]


def test_numeracion_de_paginas_en_el_pie(tmp_path):
    """Con «numeración», el pie lleva un campo PAGE con el formato elegido (a la derecha)."""
    from docx import Document

    from cv_transform.documento import aplicar_a_fichero, leer_estructura

    ruta = tmp_path / "P_num.docx"
    doc = Document()
    doc.sections[0].footer.paragraphs[0].text = "Pie ficticio"
    doc.save(str(ruta))
    defecto = leer_estructura(ruta).formato_defecto
    assert defecto["alineacion"] == "derecha" and defecto["tamano"]
    aplicar_a_fichero(ruta, {"zonas": {"pie": {"numeracion": {"formato": {**defecto, "color": "#808080"}}}}})
    pie = Document(str(ruta)).sections[0].footer._element
    instr = [t.text for t in pie.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}instrText")]
    assert instr == [" PAGE "]
    numero = leer_estructura(ruta).pie[-1]
    assert numero.texto == "1" and numero.formato["alineacion"] == "derecha" and numero.formato["color"] == "#808080"


def test_zonas_de_seccion_ajustadas_a_mano(tmp_path):
    """Las zonas automáticas salen de los títulos; con zonas a mano, el texto de cada recuadro va a
    su sección aunque el título no se reconozca."""
    import pymupdf

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.reglas import cargar_reglas
    from cv_transform.zonas import textos_en_zonas, zonas_automaticas

    ruta = tmp_path / "CV_ficticio.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    lineas = [(60, "Persona Ficticia", 20), (110, "Perfil", 13), (130, "Profesional inventada para la prueba.", 10),
              (170, "Lo que sé hacer", 13), (190, "Pruebas automáticas", 10), (205, "Integración continua", 10)]
    for y, texto, tam in lineas:
        pagina.insert_text((60, y), texto, fontsize=tam)
    pdf.save(str(ruta))

    extractor = ExtractorReglas(cargar_reglas())
    parrafos = extractor.leer(ruta)
    auto = zonas_automaticas(pymupdf.open(str(ruta)), extractor.secciones_por_titulos(parrafos))
    assert "perfil" in auto and auto["perfil"][0][0] == 0
    sin_zonas = extractor.extraer(ruta)
    assert "Pruebas automáticas" not in sin_zonas.competencias       # «Lo que sé hacer» no es un título conocido

    zonas = {"perfil": [(0, 50, 95, 545, 140)], "competencias": [(0, 50, 160, 545, 215)]}
    textos = textos_en_zonas(pymupdf.open(str(ruta)), zonas)
    cv = extractor.extraer(ruta, textos)
    assert cv.perfil == ["Profesional inventada para la prueba."]
    assert cv.competencias == ["Pruebas automáticas", "Integración continua"]
