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
    assert "Acme Software (03/2021 – Actualidad)" in textos
    assert "DESARROLLADORA BACKEND SENIOR" in textos
    assert "Consultora Demo, Madrid (España) (09/2018 – 02/2021)" in textos
    assert "Proyecto: Plataforma de pagos." in textos
    assert "Grado en Matemáticas — Universidad de Ejemplo (2014-2018)" in textos
    assert "Docker avanzado — Udemy (06/2022)" in textos

    vineta = next(p for p in doc.paragraphs if p.text == "Diseño de microservicios en Python y Django.")
    assert vineta._p.pPr.find(qn("w:numPr")) is not None

    tabla = doc.tables[0]
    assert [c.text for c in tabla.rows[0].cells] == ["", "Comprensión", "Expresión Oral", "Expresión Escrita"]
    assert [c.text for c in tabla.rows[1].cells] == ["Español", "C2", "C2", "C2"]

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
