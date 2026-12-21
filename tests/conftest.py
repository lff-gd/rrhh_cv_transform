"""CVs ficticios generados en tiempo de test (nunca se usan CVs reales)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt

HOY = dt.date(2026, 12, 15)


@pytest.fixture
def cv_docx(tmp_path: Path) -> Path:
    doc = Document()

    def linea(texto: str, tam: float = 11, negrita: bool = False, estilo: str | None = None):
        p = doc.add_paragraph(style=estilo)
        r = p.add_run(texto)
        r.font.size = Pt(tam)
        r.bold = negrita or None
        return p

    linea("Ana María García de la Fuente", 24, True)
    linea("Desarrolladora Backend")
    linea("Valencia, España | ana.garcia@example.com | +34 600 123 456 | linkedin.com/in/ana-ejemplo")
    linea("PERFIL:", 14, True)
    linea("Desarrolladora backend con seis años de experiencia en servicios de pagos, "
          "APIs REST y bases de datos relacionales en equipos ágiles.")
    linea("EXPERIENCIA PROFESIONAL", 14, True)
    linea("Desarrolladora Backend Senior | 03/2021 – Actualidad | Acme Software, Cliente: Banco Ejemplo")
    linea("Proyecto: Plataforma de pagos.")
    linea("Diseño de microservicios en Python y Django.", estilo="List Bullet")
    linea("Mantenimiento de la base de datos PostgreSQL.", estilo="List Bullet")
    linea("Analista Programadora")
    linea("Consultora Demo (Madrid, España) | sept. 2018 – feb. 2021")
    linea("Desarrollo de informes en SQL.", estilo="List Bullet")
    linea("Becaria | 2017 - 2018 | Prácticas en Universidad de Ejemplo")
    linea("Soporte a la investigación.", estilo="List Bullet")
    linea("Formación", 14, True)
    linea("Grado en Matemáticas – Universidad de Ejemplo (2014-2018)")
    linea("Máster en Ciencia de Datos")
    linea("Universidad Politécnica de Prueba")
    linea("2019 - 2020")
    linea("Curso: Docker avanzado – Udemy (06/2022)")
    linea("Idiomas", 14, True)
    linea("Castellano: lengua materna")
    linea("Inglés: avanzado")
    linea("Francés (B1)")
    linea("Habilidades técnicas", 14, True)
    linea("Python, Django, FastAPI", estilo="List Bullet")
    linea("PostgreSQL y Redis", estilo="List Bullet")
    linea("Aficiones", 14, True)
    linea("Escalada y fotografía.")

    ruta = tmp_path / "cv_ficticio.docx"
    doc.save(ruta)
    return ruta


@pytest.fixture
def cv_pdf(tmp_path: Path) -> Path:
    """PDF con estructura de 'experiencia resumida' + 'experiencia detallada'
    y líneas partidas por el ancho de página."""
    import pymupdf

    doc = pymupdf.open()
    pagina = doc.new_page()
    y = 50.0

    def fila(texto: str, tam: float = 10.5, x: float = 50, salto: float | None = None):
        nonlocal y
        pagina.insert_text((x, y), texto, fontsize=tam, fontname="helv")
        y += salto if salto is not None else tam * 1.15

    def vineta(lineas: list[str], x: float = 50):
        nonlocal y
        pagina.insert_text((x, y), "•", fontsize=10.5, fontname="helv")
        for i, t in enumerate(lineas):
            fila(t, x=x + 15)

    fila("Pedro Ejemplo Ruiz", 22, salto=30)
    fila("Sevilla, España | pedro.ruiz@example.org", 9, salto=22)
    fila("Perfil Profesional", 12, salto=18)
    # Párrafo de 2 líneas: la primera llega al margen derecho.
    fila("Ingeniero de software con experiencia en aplicaciones móviles, pruebas automatizadas y")
    fila("despliegue continuo.", salto=20)
    fila("Experiencia Profesional Resumida", 12, salto=18)
    fila("Tester | 1 año, 6 meses")
    # La fuente básica (helv) no tiene "–": se usa "-" en los rangos.
    fila("ene 2023 - jun 2024 | Empresa Uno")
    vineta(["Pruebas manuales."])
    y += 6
    fila("Competencias Técnicas", 12, salto=18)
    fila("Lenguajes: Python, Kotlin, SQL y otras herramientas de automatización de pruebas.")
    fila("Herramientas: Jira, Jenkins.", salto=20)
    fila("Idiomas", 12, salto=18)
    fila("Español: nativo · Inglés: B2", salto=20)
    fila("Experiencia Profesional Detallada", 12, salto=18)
    fila("Tester | ene 2023 - dic 2023 | Empresa Uno")
    fila("Etapa 1 · Pruebas manuales", 10)
    vineta(["Ejecución de pruebas manuales de la aplicación móvil en distintos dispositivos y",
            "versiones del sistema operativo."])
    fila("Tester | ene 2024 - jun 2024 | Empresa Uno")
    vineta(["Automatización de pruebas con Python."])
    fila("-  Pruebas de rendimiento.", x=72)
    ruta = tmp_path / "cv_ficticio.pdf"
    doc.save(ruta)
    doc.close()
    return ruta


@pytest.fixture
def hoy() -> dt.date:
    return HOY


def poner_fecha_entrada(ruta: Path, fecha: dt.datetime) -> None:
    """Cambia la fecha de creación de un fichero (la «fecha de entrada» de Kapito). Solo Windows."""
    import ctypes
    import os
    from ctypes import wintypes

    marca = int((fecha.timestamp() + 11644473600) * 10**7)
    tiempo = wintypes.FILETIME(marca & 0xFFFFFFFF, marca >> 32)
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    asa = k32.CreateFileW(str(ruta), 0x100, 0, None, 3, 0x80, None)   # FILE_WRITE_ATTRIBUTES, OPEN_EXISTING
    try:
        assert k32.SetFileTime(asa, ctypes.byref(tiempo), None, None)
    finally:
        k32.CloseHandle(asa)
    os.utime(ruta, (fecha.timestamp(), fecha.timestamp()))
