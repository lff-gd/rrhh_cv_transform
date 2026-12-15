import pytest

from cv_transform.fechas import ACTUALIDAD, a_meses, buscar_rango, es_duracion, normalizar_fecha


@pytest.mark.parametrize(
    "entrada, esperado",
    [
        ("may 2024", "05/2024"),
        ("Mayo de 2024", "05/2024"),
        ("sept. 2018", "09/2018"),
        ("Dic 2026", "12/2026"),
        ("05/2024", "05/2024"),
        ("5-2024", "05/2024"),
        ("2024", "2024"),
        ("Actualidad", ACTUALIDAD),
        ("present", ACTUALIDAD),
    ],
)
def test_normalizar_fecha(entrada, esperado):
    assert normalizar_fecha(entrada) == esperado


def test_buscar_rango():
    r = buscar_rango("QA Tester | may 2024 – dic 2024 | Empresa Ejemplo")
    assert (r.inicio, r.fin) == ("05/2024", "12/2024")
    r = buscar_rango("Empresa (2018-2021)")
    assert (r.inicio, r.fin) == ("2018", "2021")
    r = buscar_rango("03/2021 - Actualidad")
    assert (r.inicio, r.fin) == ("03/2021", ACTUALIDAD)
    assert buscar_rango("Sin fechas aquí") is None
    # Un mes abreviado dentro de una palabra no es una fecha.
    assert buscar_rango("sumar 2020") is None or buscar_rango("sumar 2020").inicio != "03/2020"


@pytest.mark.parametrize("texto", ["2 años, 7 meses", "300 horas", "(6 meses)", "1 year"])
def test_es_duracion(texto):
    assert es_duracion(texto)


def test_no_es_duracion():
    assert not es_duracion("Empresa Ejemplo")
    assert not es_duracion("2024")


def test_a_meses_orden():
    assert a_meses("05/2024") < a_meses("06/2024")
    assert a_meses("2024", es_fin=True) == 2024 * 12 + 12
