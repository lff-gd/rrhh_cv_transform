"""Informe del error de un documento (se abre al hacer clic en un documento con error)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .iconos import icono_estado

FORMATO_FECHA = "%d/%m/%Y %H:%M"


def _tamano(octetos: int) -> str:
    for unidad in ("bytes", "KB", "MB", "GB"):
        if octetos < 1024 or unidad == "GB":
            return f"{octetos:.0f} {unidad}" if unidad == "bytes" else f"{octetos:.1f} {unidad}"
        octetos /= 1024
    return ""


def texto_informe(ruta: Path, error: str) -> str:
    """Informe en texto plano (lo que se copia al portapapeles)."""
    lineas = [f"Documento: {ruta.name}", f"Carpeta: {ruta.parent}"]
    try:
        info = ruta.stat()
        lineas.append(f"Tamaño: {_tamano(info.st_size)}")
        lineas.append(f"Añadido: {dt.datetime.fromtimestamp(info.st_mtime).strftime(FORMATO_FECHA)}")
    except OSError:
        lineas.append("El fichero ya no está en el disco.")
    lineas += ["", "Error:", error.strip() or "(sin detalles)"]
    return "\n".join(lineas)


class DialogoInforme(QDialog):
    """Qué ha fallado al leer un documento, con el detalle técnico y acciones."""

    reintentar = Signal(object)   # Path

    def __init__(self, ruta: Path, error: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ruta = ruta
        self.error = error
        self.setWindowTitle(f"Informe del error · {ruta.name}")
        self.resize(620, 420)

        icono = QLabel()
        icono.setPixmap(icono_estado("error").pixmap(40, 40))
        resumen = (error.strip().splitlines() or ["Error desconocido"])[0]
        titulo = QLabel(f"<b style='font-size:12pt'>No se ha podido procesar «{ruta.name}»</b>"
                        f"<br>{resumen}")
        titulo.setWordWrap(True)
        cabecera = QHBoxLayout()
        cabecera.addWidget(icono)
        cabecera.addWidget(titulo, 1)

        datos = QFormLayout()
        datos.addRow("Carpeta:", QLabel(str(ruta.parent)))
        try:
            info = ruta.stat()
            datos.addRow("Tamaño:", QLabel(_tamano(info.st_size)))
            datos.addRow("Añadido:", QLabel(dt.datetime.fromtimestamp(info.st_mtime).strftime(FORMATO_FECHA)))
        except OSError:
            datos.addRow("Fichero:", QLabel("ya no está en el disco"))

        self.detalle = QPlainTextEdit(error.strip() or "(sin detalles)")
        self.detalle.setReadOnly(True)
        fuente = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fuente.setStyleHint(QFont.StyleHint.Monospace)
        self.detalle.setFont(fuente)

        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.btn_copiar = QPushButton("Copiar informe")
        self.btn_reintentar = QPushButton("Volver a extraer")
        self.btn_abrir = QPushButton("Abrir documento")
        for b in (self.btn_copiar, self.btn_abrir, self.btn_reintentar):
            botones.addButton(b, QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_copiar.clicked.connect(self.copiar)
        self.btn_abrir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta))))
        self.btn_reintentar.clicked.connect(self._reintentar)
        botones.rejected.connect(self.reject)

        capa = QVBoxLayout(self)
        capa.addLayout(cabecera)
        capa.addLayout(datos)
        capa.addWidget(QLabel("Detalle:"))
        capa.addWidget(self.detalle, 1)
        capa.addWidget(botones)

    def copiar(self) -> None:
        QApplication.clipboard().setText(texto_informe(self.ruta, self.error))
        self.btn_copiar.setText("Copiado ✓")

    def _reintentar(self) -> None:
        self.reintentar.emit(self.ruta)
        self.accept()
