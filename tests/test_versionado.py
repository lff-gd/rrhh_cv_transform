import pytest

from kapito.versionado import PROD, STAGING, Version, ultima_prod, version_actual


def test_parse_y_entorno():
    assert Version.parse("0.3.0").entorno == PROD
    assert Version.parse("v0.3.2").entorno == STAGING
    with pytest.raises(ValueError):
        Version.parse("1.0")


def test_siguiente():
    v = Version.parse("0.1.3")
    assert str(v.siguiente(STAGING)) == "0.1.4"
    assert str(v.siguiente(PROD)) == "0.2.0"
    assert str(Version.parse("0.2.0").siguiente(STAGING)) == "0.2.1"


def test_nombre_ejecutable():
    assert Version.parse("0.2.0").nombre_ejecutable == "Kapito_0.2.0"
    assert Version.parse("0.2.3").nombre_ejecutable == "Kapito_0.2.3-staging"


def test_ultima_prod_ignora_staging_y_etiquetas_ajenas():
    etiquetas = ["v0.1.0", "v0.1.1", "v0.2.0", "v0.2.4", "v0.10.0", "otra", "v1"]
    assert str(ultima_prod(etiquetas)) == "0.10.0"
    assert ultima_prod(["v0.0.1", "v0.0.2"]) is None


def test_version_actual_valida():
    assert isinstance(version_actual(), Version)
