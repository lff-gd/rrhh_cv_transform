"""Operaciones de la app que no dependen de la interfaz: extraer y generar.

La extracción se ejecuta en segundo plano (QThreadPool) para no bloquear la
ventana con PDFs grandes o lotes de varios CVs.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal

from cv_transform.extractores import ExtractorReglas
from cv_transform.generador_hi import GeneradorHI
from cv_transform.lectores import ErrorLectura
from cv_transform.modelo import CV

EXTENSIONES = (".pdf", ".docx")


class Estado(Enum):
    PENDIENTE = "Pendiente"
    PROCESANDO = "Procesando…"
    LISTO = "Listo"
    REVISAR = "Revisar"
    ERROR = "Error"
    GENERADO = "Generado"


@dataclass
class Documento:
    ruta: Path
    cv: CV | None = None
    estado: Estado = Estado.PENDIENTE
    error: str = ""
    salida: Path | None = None
    editado: bool = False        # el usuario ha cambiado los datos a mano

    @property
    def nombre(self) -> str:
        return self.ruta.name


def es_soportado(ruta: str | Path) -> bool:
    return Path(ruta).suffix.lower() in EXTENSIONES


def extraer(ruta: Path, reglas: dict[str, Any], zonas: dict[str, list[str]] | None = None,
            rectangulos: dict[str, list] | None = None) -> CV:
    """Zonas ajustadas a mano: ``rectangulos`` (PDF: se lee zona a zona por posición) o ``zonas``
    (el texto de cada sección, para un Word); o None."""
    return ExtractorReglas(reglas).extraer(ruta, zonas, rectangulos)


def textos_de_zonas(ruta: Path, zonas_json: dict) -> dict[str, list[str]] | None:
    """Texto de las zonas guardadas de un PDF (en un Word hace falta su vista convertida)."""
    if not zonas_json or Path(ruta).suffix.lower() != ".pdf":
        return None
    import pymupdf

    from cv_transform.zonas import de_json, textos_en_zonas

    with pymupdf.open(str(ruta)) as pdf:
        return textos_en_zonas(pdf, de_json(zonas_json))


def generar(cv: CV, salida: Path, plantilla: str, reglas: dict[str, Any]) -> Path:
    return GeneradorHI(reglas).generar(cv, salida, plantilla or None)


def nombre_salida(doc: Documento) -> str:
    return f"{doc.ruta.stem}_HI.docx"


class _Senales(QObject):
    terminado = Signal(object, object)   # Documento, CV
    fallido = Signal(object, str)        # Documento, mensaje


class TareaExtraccion(QRunnable):
    def __init__(self, doc: Documento, reglas: dict[str, Any], zonas: dict[str, list[str]] | None = None,
                 rectangulos: dict[str, list] | None = None) -> None:
        super().__init__()
        self.doc = doc
        self.reglas = reglas
        self.zonas = zonas
        self.rectangulos = rectangulos
        self.senales = _Senales()

    def run(self) -> None:  # se ejecuta en un hilo del QThreadPool
        try:
            cv = extraer(self.doc.ruta, self.reglas, self.zonas, self.rectangulos)
        except ErrorLectura as e:
            self.senales.fallido.emit(self.doc, str(e))
        except Exception as e:  # noqa: BLE001 - se muestra al usuario
            self.senales.fallido.emit(self.doc, f"{e}\n\n{traceback.format_exc()}")
        else:
            self.senales.terminado.emit(self.doc, cv)
