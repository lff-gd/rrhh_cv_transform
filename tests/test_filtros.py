import datetime as dt
from pathlib import Path

from kapito.filtros import FiltroDocumentos

RAIZ = Path("/esp/Lectura")
DOC = RAIZ / "Backend" / "Finalistas" / "CV_Ana_García.pdf"
FECHA = dt.datetime(2026, 3, 10, 12, 0)


def test_sin_filtro_todo_coincide():
    f = FiltroDocumentos()
    assert not f.activo and f.coincide(DOC, None)


def test_texto_sin_tildes_ni_mayusculas_y_por_terminos():
    assert FiltroDocumentos("garcia").coincide(DOC, FECHA)
    assert FiltroDocumentos("ANA  garcía").coincide(DOC, FECHA)
    assert not FiltroDocumentos("ana lopez").coincide(DOC, FECHA)


def test_carpetas_incluyen_subcarpetas():
    assert FiltroDocumentos(carpetas=frozenset({RAIZ / "Backend"})).coincide(DOC, FECHA)
    assert not FiltroDocumentos(carpetas=frozenset({RAIZ / "QA"})).coincide(DOC, FECHA)
    f = FiltroDocumentos(carpetas=frozenset({RAIZ / "Backend" / "Finalistas"}))
    assert f.carpeta_visible(RAIZ / "Backend")          # camino hasta la elegida
    assert not f.carpeta_visible(RAIZ / "QA")
    assert not f.busca and f.activo


def test_intervalo_de_fechas_inclusivo_y_en_cualquier_orden():
    f = FiltroDocumentos(desde=dt.date(2026, 3, 10), hasta=dt.date(2026, 3, 10))
    assert f.coincide(DOC, FECHA)
    assert FiltroDocumentos(desde=dt.date(2026, 4, 1), hasta=dt.date(2026, 3, 1)).coincide(DOC, FECHA)
    assert not FiltroDocumentos(desde=dt.date(2026, 3, 11)).coincide(DOC, FECHA)
    assert not FiltroDocumentos(hasta=dt.date(2026, 3, 9)).coincide(DOC, FECHA)
    assert not f.coincide(DOC, None)
