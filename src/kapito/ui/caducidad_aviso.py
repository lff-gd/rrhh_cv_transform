"""Aviso de los CVs (y sus convertidos) que caducan: 2 años como máximo en Kapito."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..caducidad import DIAS_RETIRADA, Caducable, Revision
from .iconos import icono_estado

FORMATO_FECHA = "%d/%m/%Y"
NARANJA = QColor(232, 140, 40, 105)


class DialogoCaducidad(QDialog):
    abrir_papelera = Signal()

    def __init__(self, revision: Revision, raiz: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Documentos a punto de caducar")
        self.resize(760, 420)
        self.raiz = raiz
        capa = QVBoxLayout(self)

        cabecera = QHBoxLayout()
        icono = QLabel()
        icono.setPixmap(icono_estado("aviso").pixmap(36, 36))
        cabecera.addWidget(icono)
        texto = QLabel("Los CVs se eliminan a los <b>2 años</b> de entrar en Kapito, junto con sus Word "
                       "convertidos. Una semana antes pasan solos a la sección <b>«Por expirar»</b> de la "
                       "papelera, donde ya no se pueden recuperar, y el día que caducan se borran.")
        texto.setWordWrap(True)
        cabecera.addWidget(texto, 1)
        capa.addLayout(cabecera)

        if revision.retirados:
            capa.addWidget(QLabel(f"<b>Enviados ahora a «Por expirar» ({len(revision.retirados)}):</b> "
                                  "se borrarán automáticamente en la fecha indicada."))
            self.tabla_retirados = self._tabla(revision.retirados)
            capa.addWidget(self.tabla_retirados)
        if revision.avisos:
            capa.addWidget(QLabel(f"<b>Caducan en menos de un mes ({len(revision.avisos)}):</b> pasarán a "
                                  f"«Por expirar» {DIAS_RETIRADA} días antes de su fecha."))
            self.tabla_avisos = self._tabla(revision.avisos)
            capa.addWidget(self.tabla_avisos)

        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        papelera = QPushButton("Abrir la papelera")
        botones.addButton(papelera, QDialogButtonBox.ButtonRole.ActionRole)
        papelera.clicked.connect(lambda: (self.accept(), self.abrir_papelera.emit()))
        botones.rejected.connect(self.reject)
        capa.addWidget(botones)

    def _tabla(self, lista: list[Caducable]) -> QTableWidget:
        tabla = QTableWidget(len(lista), 4)
        tabla.setHorizontalHeaderLabels(["Documento", "Carpeta", "Caduca el", "Quedan"])
        tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            tabla.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        tabla.verticalHeader().setVisible(False)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for fila, c in enumerate(lista):
            try:
                carpeta = c.ruta.parent.relative_to(self.raiz).as_posix()
            except ValueError:
                carpeta = str(c.ruta.parent)
            nombre = c.ruta.name + (f"  (convertido de {c.cv.name})" if c.cv else "")
            for col, valor in enumerate((nombre, carpeta, c.expira.strftime(FORMATO_FECHA),
                                         f"{max(c.dias(), 0)} día(s)")):
                item = QTableWidgetItem(valor)
                item.setBackground(QBrush(NARANJA))
                tabla.setItem(fila, col, item)
        tabla.setMaximumHeight(32 + 30 * min(len(lista), 6))
        return tabla
