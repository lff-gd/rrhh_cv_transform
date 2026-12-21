"""Datos de arrastrar y soltar compartidos por los paneles.

- Ficheros desde el Explorador de Windows: llegan como URLs locales.
- Documentos arrastrados dentro de Kapito: tipo MIME propio, para no
  confundirlos con ficheros externos (que se copian en lugar de moverse).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData

MIME_DOCUMENTOS = "application/x-kapito-documentos"


def mime_documentos(rutas: list[Path]) -> QMimeData:
    mime = QMimeData()
    mime.setData(MIME_DOCUMENTOS, "\n".join(str(r) for r in rutas).encode("utf-8"))
    return mime


def rutas_internas(mime: QMimeData) -> list[Path]:
    if not mime.hasFormat(MIME_DOCUMENTOS):
        return []
    texto = bytes(mime.data(MIME_DOCUMENTOS)).decode("utf-8")
    return [Path(linea) for linea in texto.splitlines() if linea.strip()]


def rutas_externas(mime: QMimeData) -> list[Path]:
    if mime.hasFormat(MIME_DOCUMENTOS) or not mime.hasUrls():
        return []
    return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
