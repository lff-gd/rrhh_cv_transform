"""Selector de disposición con miniaturas: una pantalla con las zonas numeradas.

1 · Espacios de Trabajo   2 · Conversor   3 · Documentos   4 · Editor de plantillas
Los números juntos en una zona van en pestañas.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .marca import HIELO_200, HIELO_600, TINTA

NUMEROS = {1: "Espacios de Trabajo", 2: "Conversor", 3: "Documentos", 4: "Editor de plantillas"}

# Zonas de cada disposición: (x, y, ancho, alto) en tanto por uno de la pantalla, y los bloques
# que van en ella (varios = pestañas, en su orden; la del Conversor, 3, es la que se ve).
ZONAS: dict[str, list[tuple[tuple[float, float, float, float], tuple[int, ...]]]] = {
    "estandar": [((0, 0, .30, .5), (1,)), ((0, .5, .30, .5), (2,)), ((.30, 0, .36, 1), (3,)),
                 ((.66, 0, .34, 1), (4,))],
    "columnas": [((0, 0, .27, 1), (1,)), ((.27, 0, .30, 1), (3,)), ((.57, 0, .43, 1), (2, 4))],
    "filas": [((0, 0, 1, .5), (2, 4)), ((0, .5, .4, .5), (1,)), ((.4, .5, .6, .5), (3,))],
    "pestanas": [((0, 0, .3, 1), (1,)), ((.3, 0, .7, 1), (3, 2, 4))],
}
TITULOS = {"estandar": "Por defecto", "columnas": "Tres columnas", "filas": "Conversor arriba", "pestanas": "Dos zonas"}
ANCHO, ALTO = 150, 104


def miniatura(clave: str, escala: float = 2.0) -> QPixmap:
    """Dibujo de una pantalla de escritorio con las zonas numeradas de la disposición."""
    pm = QPixmap(int(ANCHO * escala), int(ALTO * escala))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(escala, escala)
    tinta, azul = QColor(TINTA), QColor(HIELO_600)
    # Monitor y peana.
    p.setPen(QPen(QColor("#9FB0BC"), 3))
    p.setBrush(QColor("#1D2730"))
    p.drawRoundedRect(QRectF(4, 4, ANCHO - 8, ALTO - 22), 6, 6)
    p.setBrush(QColor("#9FB0BC"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRect(QRectF(ANCHO / 2 - 6, ALTO - 18, 12, 8))
    p.drawRoundedRect(QRectF(ANCHO / 2 - 24, ALTO - 11, 48, 5), 2, 2)
    pantalla = QRectF(10, 10, ANCHO - 20, ALTO - 34)
    fuente = QFont()
    fuente.setBold(True)
    fuente.setPointSizeF(10)
    p.setFont(fuente)
    for (x, y, an, al), numeros in ZONAS[clave]:
        zona = QRectF(pantalla.x() + x * pantalla.width() + 1.5, pantalla.y() + y * pantalla.height() + 1.5,
                      an * pantalla.width() - 3, al * pantalla.height() - 3)
        p.setPen(QPen(tinta, 1.2))
        p.setBrush(QColor(HIELO_200))
        p.drawRoundedRect(zona, 3, 3)
        if len(numeros) > 1:                        # pestañas arriba de la zona
            ancho_pestana = min(16.0, (zona.width() - 4) / len(numeros))
            for i, n in enumerate(numeros):
                pestana = QRectF(zona.x() + 2 + i * ancho_pestana, zona.y() + 2, ancho_pestana - 1.5, 11)
                p.setPen(QPen(tinta, 0.8))
                p.setBrush(azul if n == (2 if 2 in numeros else numeros[0]) else QColor("#E6EEF3"))   # el Conversor, activo
                p.drawRoundedRect(pestana, 2, 2)
                p.setFont(QFont(fuente.family(), 6, QFont.Weight.Bold))
                p.setPen(tinta)
                p.drawText(pestana, Qt.AlignmentFlag.AlignCenter, str(n))
            p.setFont(fuente)
            cuerpo = zona.adjusted(0, 12, 0, 0)
        else:
            cuerpo = zona
        p.setPen(tinta)
        p.drawText(cuerpo, Qt.AlignmentFlag.AlignCenter, " · ".join(str(n) for n in numeros))
    p.end()
    pm.setDevicePixelRatio(escala)
    return pm


class SelectorDisposicion(QWidget):
    """Miniaturas de las disposiciones (clic para aplicar) y la leyenda de los números."""

    elegida = Signal(str)

    def __init__(self, atajos: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        rejilla = QGridLayout()
        rejilla.setHorizontalSpacing(10)
        self.botones: dict[str, QToolButton] = {}
        for columna, clave in enumerate(ZONAS):
            boton = QToolButton()
            boton.setIcon(QIcon(miniatura(clave)))
            boton.setIconSize(QSize(ANCHO, ALTO))
            boton.setText(f"{TITULOS[clave]}\n{atajos.get(clave, '')}")
            boton.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            boton.setAutoRaise(True)
            boton.setToolTip(f"Aplicar la disposición «{TITULOS[clave]}» ({atajos.get(clave, '')})")
            boton.clicked.connect(lambda _=False, c=clave: self.elegida.emit(c))
            rejilla.addWidget(boton, 0, columna)
            self.botones[clave] = boton
        leyenda = QLabel("&nbsp;&nbsp;|&nbsp;&nbsp;".join(f"<b>{n}</b> · {nombre}" for n, nombre in NUMEROS.items())
                         + "<br><span style='color:#9FB0BC'>Los números juntos van en pestañas "
                           "(la marcada es la que se ve).</span>")
        leyenda.setAlignment(Qt.AlignmentFlag.AlignCenter)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(10, 8, 10, 8)
        capa.addLayout(rejilla)
        capa.addWidget(leyenda)

