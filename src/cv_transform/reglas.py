"""Carga de las reglas de extracción (YAML) con valores por defecto."""

from __future__ import annotations

import copy
from importlib import resources
from pathlib import Path
from typing import Any

import yaml


def _fusionar(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Fusiona diccionarios en profundidad; listas y valores simples se sustituyen."""
    salida = copy.deepcopy(base)
    for clave, valor in (extra or {}).items():
        if isinstance(valor, dict) and isinstance(salida.get(clave), dict):
            salida[clave] = _fusionar(salida[clave], valor)
        else:
            salida[clave] = copy.deepcopy(valor)
    return salida


def reglas_por_defecto() -> dict[str, Any]:
    texto = resources.files("cv_transform").joinpath("reglas_por_defecto.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(texto)


def cargar_reglas(ruta: str | Path | None = None) -> dict[str, Any]:
    reglas = reglas_por_defecto()
    if ruta:
        extra = yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}
        if not isinstance(extra, dict):
            raise ValueError(f"El fichero de reglas {ruta} no tiene formato de diccionario YAML.")
        reglas = _fusionar(reglas, extra)
    return reglas
