"""Avisos emergentes en la esquina inferior derecha de la ventana (p. ej. al convertir).

Blanco hielo si todo ha ido bien; rojo si algo ha fallado. Se cierran solos
(los de error tardan más) o con la ×, y pueden llevar botones de acción.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from .iconos import icono_estado
from .marca import HIELO_50, HIELO_600, TINTA

ROJO = "#D64545"
ANCHO = 430
MARGEN = 16
DURACION_EXITO_MS = 8000
DURACION_ERROR_MS = 20000


class Notificacion(QFrame):
    def __init__(self, ventana: QWidget, titulo: str, texto: str, exito: bool = True,
                 acciones: list[tuple[str, Callable[[], None]]] | None = None) -> None:
        super().__init__(ventana)
        self.exito = exito
        self.setObjectName("notificacion")
        fondo, borde, color = (HIELO_50, HIELO_600, TINTA) if exito else (ROJO, "#A83232", "#FFFFFF")
        self.setStyleSheet(f"""
            #notificacion {{ background: {fondo}; border: 2px solid {borde}; border-radius: 8px; }}
            #notificacion QLabel {{ color: {color}; background: transparent; }}
            #notificacion QPushButton {{ background: {'#FFFFFF' if exito else '#B83A3A'}; color: {color};
                border: 1px solid {borde}; border-radius: 4px; padding: 3px 12px; }}
            #notificacion QPushButton:hover {{ background: {'#D6EEF8' if exito else '#C94A4A'}; }}
            #notificacion QToolButton {{ color: {color}; border: none; font-size: 14pt; background: transparent; }}
        """)
        icono = QLabel()
        icono.setPixmap(icono_estado("ok" if exito else "error").pixmap(30, 30))
        self.titulo = QLabel(f"<b style='font-size:11pt'>{titulo}</b>")
        self.texto = QLabel(texto)
        self.texto.setWordWrap(True)
        self.texto.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cerrar = QToolButton()
        cerrar.setText("×")
        cerrar.setToolTip("Cerrar")
        cerrar.clicked.connect(self.cerrar)

        cabecera = QHBoxLayout()
        cabecera.addWidget(icono, 0, Qt.AlignmentFlag.AlignTop)
        columna = QVBoxLayout()
        columna.addWidget(self.titulo)
        columna.addWidget(self.texto)
        cabecera.addLayout(columna, 1)
        cabecera.addWidget(cerrar, 0, Qt.AlignmentFlag.AlignTop)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(12, 10, 8, 10)
        capa.addLayout(cabecera)
        self.botones = []
        if acciones:
            fila = QHBoxLayout()
            fila.addStretch(1)
            for texto_boton, accion in acciones:
                boton = QPushButton(texto_boton)
                boton.clicked.connect(lambda _=False, a=accion: (a(), self.cerrar()))
                fila.addWidget(boton)
                self.botones.append(boton)
            capa.addLayout(fila)
        self.setFixedWidth(ANCHO)
        self._temporizador = QTimer(self, singleShot=True)
        self._temporizador.timeout.connect(self.cerrar)
        self._temporizador.start(DURACION_EXITO_MS if exito else DURACION_ERROR_MS)

    def enterEvent(self, evento) -> None:            # con el ratón encima no se cierra
        self._temporizador.stop()
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:
        self._temporizador.start(4000)
        super().leaveEvent(evento)

    def cerrar(self) -> None:
        ventana = self.parentWidget()
        self.hide()
        self.deleteLater()
        if ventana is not None and hasattr(ventana, "_recolocar_avisos"):
            QTimer.singleShot(0, ventana._recolocar_avisos)


def recolocar(ventana: QWidget, avisos: list[Notificacion]) -> list[Notificacion]:
    """Apila los avisos visibles desde la esquina inferior derecha hacia arriba."""
    vivos = [a for a in avisos if not a.isHidden()]
    y = ventana.height() - MARGEN - (ventana.statusBar().height() if hasattr(ventana, "statusBar") else 0)
    for aviso in reversed(vivos):
        aviso.adjustSize()
        y -= aviso.height()
        aviso.move(ventana.width() - aviso.width() - MARGEN, y)
        aviso.raise_()
        y -= 8
    return vivos
