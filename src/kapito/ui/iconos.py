"""Iconos de Kapito dibujados con QPainter (sin ficheros de imagen).

Se dibujan sobre un lienzo de 64x64 y se escalan a cada tamaño, así se ven
nítidos en pantallas con escalado.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

LIENZO = 64
TAMANOS = (16, 20, 24, 32, 48, 64)

AMBAR = QColor("#E8B44C")
VERDE = QColor("#3FA34D")
ROJO = QColor("#D9534F")
AZUL = QColor("#3D8BD9")


def _icono(dibujar: Callable[[QPainter], None]) -> QIcon:
    icono = QIcon()
    for tam in TAMANOS:
        pm = QPixmap(tam, tam)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(tam / LIENZO, tam / LIENZO)
        dibujar(p)
        p.end()
        icono.addPixmap(pm)
    return icono


def _pluma(color: QColor, ancho: float) -> QPen:
    pluma = QPen(color, ancho)
    pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
    pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pluma


def color_texto() -> QColor:
    app = QApplication.instance()
    return app.palette().windowText().color() if app else QColor("#DDDDDD")


# ================================================================ carpetas
def _carpeta(p: QPainter, color: QColor = AMBAR) -> None:
    borde = color.darker(140)
    p.setPen(QPen(borde, 2.5))
    p.setBrush(color.darker(115))
    trasera = QPainterPath()
    trasera.moveTo(5, 14)
    trasera.lineTo(23, 14)
    trasera.lineTo(28, 20)
    trasera.lineTo(55, 20)
    trasera.lineTo(55, 54)
    trasera.lineTo(5, 54)
    trasera.closeSubpath()
    p.drawPath(trasera)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(5, 26, 50, 28), 3, 3)


def _insignia(p: QPainter, color: QColor) -> None:
    p.setPen(QPen(QColor("white"), 3))
    p.setBrush(color)
    p.drawEllipse(QPointF(47, 16), 14, 14)


def icono_carpeta(insignia: str = "") -> QIcon:
    """Carpeta con insignia en la esquina superior derecha: '+', '-' o 'editar'."""
    def dibujar(p: QPainter) -> None:
        _carpeta(p)
        if not insignia:
            return
        color = {"+": VERDE, "-": ROJO}.get(insignia, AZUL)
        _insignia(p, color)
        p.setPen(_pluma(QColor("white"), 5))
        if insignia in "+-":
            p.drawLine(QPointF(40, 16), QPointF(54, 16))
            if insignia == "+":
                p.drawLine(QPointF(47, 9), QPointF(47, 23))
        else:  # lápiz
            p.save()
            p.translate(47, 16)
            p.rotate(-45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("white"))
            p.drawRect(QRectF(-5, -3, 12, 6))
            p.drawPolygon(QPolygonF([QPointF(-6, -3), QPointF(-11, 0), QPointF(-6, 3)]))
            p.restore()
    return _icono(dibujar)


# ================================================================== vistas
def icono_dividir() -> QIcon:
    """Ventana partida en dos: carpetas arriba, documentos abajo."""
    def dibujar(p: QPainter) -> None:
        c = color_texto()
        p.setPen(QPen(c, 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(6, 8, 52, 48), 5, 5)
        p.drawLine(QPointF(6, 28), QPointF(58, 28))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(AMBAR)
        p.drawRoundedRect(QRectF(13, 14, 14, 9), 2, 2)
        p.setPen(_pluma(c, 3.5))
        for y in (36, 43, 50):
            p.drawLine(QPointF(14, y), QPointF(50, y))
    return _icono(dibujar)


def icono_filtro() -> QIcon:
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(color_texto(), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([QPointF(8, 10), QPointF(56, 10), QPointF(37, 32), QPointF(37, 52),
                                 QPointF(27, 46), QPointF(27, 32)]))
    return _icono(dibujar)


def icono_buscar() -> QIcon:
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(color_texto(), 6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(26, 26), 15, 15)
        p.drawLine(QPointF(37, 37), QPointF(54, 54))
    return _icono(dibujar)


# =============================================================== bloques
def icono_bloque(tipo: str, color: QColor | str | None = None) -> QIcon:
    """Botones de la barra de un bloque: maximizar, restaurar, flotar, acoplar, cerrar."""
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(QColor(color) if color else color_texto(), 5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if tipo == "maximizar":
            p.drawRect(QRectF(12, 12, 40, 40))
            p.drawLine(QPointF(12, 20), QPointF(52, 20))
        elif tipo == "restaurar":
            p.drawRect(QRectF(10, 22, 32, 32))
            p.drawPolyline(QPolygonF([QPointF(22, 22), QPointF(22, 10), QPointF(54, 10),
                                      QPointF(54, 42), QPointF(42, 42)]))
        elif tipo in ("flotar", "acoplar"):
            p.drawPolyline(QPolygonF([QPointF(30, 12), QPointF(10, 12), QPointF(10, 54),
                                      QPointF(52, 54), QPointF(52, 34)]))
            if tipo == "flotar":   # flecha hacia fuera
                p.drawLine(QPointF(26, 38), QPointF(54, 10))
                p.drawPolyline(QPolygonF([QPointF(38, 10), QPointF(54, 10), QPointF(54, 26)]))
            else:                  # flecha hacia dentro
                p.drawLine(QPointF(54, 10), QPointF(28, 36))
                p.drawPolyline(QPolygonF([QPointF(28, 20), QPointF(28, 36), QPointF(44, 36)]))
        elif tipo == "cerrar":
            p.drawLine(QPointF(14, 14), QPointF(50, 50))
            p.drawLine(QPointF(50, 14), QPointF(14, 50))
        elif tipo == "anadir":     # «+», centrado como los demás iconos
            p.drawLine(QPointF(32, 10), QPointF(32, 54))
            p.drawLine(QPointF(10, 32), QPointF(54, 32))
        elif tipo == "ocultos":    # bloques apilados (los que quedan ocultos detrás)
            p.setPen(_pluma(QColor(color) if color else color_texto(), 4))
            p.drawPolyline(QPolygonF([QPointF(22, 22), QPointF(22, 12), QPointF(56, 12),
                                      QPointF(56, 40), QPointF(46, 40)]))
            p.drawPolyline(QPolygonF([QPointF(15, 30), QPointF(15, 20), QPointF(49, 20),
                                      QPointF(49, 48), QPointF(39, 48)]))
            p.drawRect(QRectF(8, 28, 32, 26))
    return _icono(dibujar)


def icono_zoom(tipo: str) -> QIcon:
    """'mas', 'menos' o 'ajustar' (ajustar a la página: verla entera)."""
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(color_texto(), 5))
        if tipo == "ajustar":                          # la página entera, con sus esquinas
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(20, 14, 24, 36))
            p.setPen(_pluma(color_texto(), 4))
            for (x, y, dx, dy) in ((6, 6, 1, 1), (58, 6, -1, 1), (6, 58, 1, -1), (58, 58, -1, -1)):
                p.drawPolyline(QPolygonF([QPointF(x + 9 * dx, y), QPointF(x, y), QPointF(x, y + 9 * dy)]))
            return
        p.drawEllipse(QPointF(28, 28), 18, 18)
        p.drawLine(QPointF(41, 41), QPointF(56, 56))
        p.drawLine(QPointF(20, 28), QPointF(36, 28))
        if tipo == "mas":
            p.drawLine(QPointF(28, 20), QPointF(28, 36))
    return _icono(dibujar)


# ================================================================ navegación
def icono_subir() -> QIcon:
    """Flecha hacia arriba: ir a la carpeta superior."""
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(color_texto(), 6))
        p.drawLine(QPointF(32, 54), QPointF(32, 12))
        p.drawPolyline(QPolygonF([QPointF(14, 30), QPointF(32, 12), QPointF(50, 30)]))
    return _icono(dibujar)


# ================================================================== estados
ESTADOS_ICONO = ("error", "ok", "aviso", "revisar", "procesando", "pendiente", "sin_convertir")
_ROJO_ESTADO = QColor("#D64545")
_VERDE_ESTADO = QColor("#2FA14A")
_AMARILLO_ESTADO = QColor("#F2C230")
_NARANJA_ESTADO = QColor("#EE8A1E")
_GRIS_ESTADO = QColor("#8A96A0")
_cache_estados: dict[str, QIcon] = {}


def _circulo(p: QPainter, color: QColor) -> None:
    p.setPen(QPen(color.darker(125), 2))
    p.setBrush(color)
    p.drawEllipse(QPointF(32, 32), 27, 27)


def icono_estado(tipo: str) -> QIcon:
    """Estado de un documento del Espacio de Lectura (ver ESTADOS_ICONO).

    - error: círculo rojo con una X blanca
    - ok: círculo verde con un tick blanco (un CV: ya tiene su Word convertido)
    - sin_convertir: cuadrado azul con una exclamación blanca (un CV aún sin convertir)
    - aviso: triángulo amarillo con una exclamación negra
    - revisar: círculo naranja con una lupa blanca
    - procesando / pendiente: círculo gris (con puntos / vacío)
    """
    if tipo in _cache_estados:
        return _cache_estados[tipo]

    def dibujar(p: QPainter) -> None:
        blanco = QColor("white")
        if tipo == "error":
            _circulo(p, _ROJO_ESTADO)
            p.setPen(_pluma(blanco, 7))
            p.drawLine(QPointF(22, 22), QPointF(42, 42))
            p.drawLine(QPointF(42, 22), QPointF(22, 42))
        elif tipo == "ok":
            _circulo(p, _VERDE_ESTADO)
            p.setPen(_pluma(blanco, 7))
            p.drawPolyline(QPolygonF([QPointF(19, 33), QPointF(28, 42), QPointF(45, 23)]))
        elif tipo == "aviso":
            p.setPen(QPen(_AMARILLO_ESTADO.darker(135), 2.5))
            p.setBrush(_AMARILLO_ESTADO)
            triangulo = QPainterPath()
            triangulo.moveTo(32, 5)
            triangulo.lineTo(60, 56)
            triangulo.lineTo(4, 56)
            triangulo.closeSubpath()
            p.drawPath(triangulo)
            p.setPen(_pluma(QColor("#1A1A1A"), 7))
            p.drawLine(QPointF(32, 22), QPointF(32, 38))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1A1A1A"))
            p.drawEllipse(QPointF(32, 48), 4, 4)
        elif tipo == "revisar":
            _circulo(p, _NARANJA_ESTADO)
            p.setPen(_pluma(blanco, 5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(28, 28), 10, 10)
            p.setPen(_pluma(blanco, 7))
            p.drawLine(QPointF(36, 36), QPointF(45, 45))
        elif tipo == "procesando":
            _circulo(p, _GRIS_ESTADO)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(blanco)
            for x in (20, 32, 44):
                p.drawEllipse(QPointF(x, 32), 4, 4)
        elif tipo == "sin_convertir":                       # CV sin su Word convertido todavía
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2F80D0"))
            p.drawRoundedRect(QRectF(8, 8, 48, 48), 7, 7)
            p.setPen(_pluma(blanco, 7))
            p.drawLine(QPointF(32, 18), QPointF(32, 36))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(blanco)
            p.drawEllipse(QPointF(32, 46), 4.2, 4.2)
        else:  # pendiente
            p.setPen(QPen(_GRIS_ESTADO, 4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(32, 32), 24, 24)
    icono = _cache_estados[tipo] = _icono(dibujar)
    return icono


def icono_ojo() -> QIcon:
    """Ver / ocultar un documento."""
    def dibujar(p: QPainter) -> None:
        c = color_texto()
        p.setPen(_pluma(c, 4.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        ojo = QPainterPath()
        ojo.moveTo(4, 32)
        ojo.cubicTo(18, 12, 46, 12, 60, 32)
        ojo.cubicTo(46, 52, 18, 52, 4, 32)
        p.drawPath(ojo)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(32, 32), 9, 9)
    return _icono(dibujar)


# ================================================================ documentos
def _documento(p: QPainter) -> None:
    """Hoja con la esquina doblada."""
    hoja = QPainterPath()
    hoja.moveTo(12, 6)
    hoja.lineTo(38, 6)
    hoja.lineTo(52, 20)
    hoja.lineTo(52, 58)
    hoja.lineTo(12, 58)
    hoja.closeSubpath()
    p.setPen(QPen(QColor("#6F8798"), 2.5))
    p.setBrush(QColor("#EEF3F6"))
    p.drawPath(hoja)
    p.setBrush(QColor("#C9D6DF"))
    p.drawPolygon(QPolygonF([QPointF(38, 6), QPointF(38, 20), QPointF(52, 20)]))
    p.setPen(_pluma(QColor("#8FA3B0"), 3))
    for y in (30, 38, 46):
        p.drawLine(QPointF(19, y), QPointF(40, y))


def icono_documento(insignia: str = "") -> QIcon:
    """Documento con insignia en la esquina: '+', '-' o 'editar' (como icono_carpeta)."""
    def dibujar(p: QPainter) -> None:
        _documento(p)
        if not insignia:
            return
        color = {"+": VERDE, "-": ROJO}.get(insignia, AZUL)
        _insignia(p, color)
        p.setPen(_pluma(QColor("white"), 5))
        if insignia in "+-":
            p.drawLine(QPointF(40, 16), QPointF(54, 16))
            if insignia == "+":
                p.drawLine(QPointF(47, 9), QPointF(47, 23))
        else:
            p.save()
            p.translate(47, 16)
            p.rotate(-45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("white"))
            p.drawRect(QRectF(-5, -3, 12, 6))
            p.drawPolygon(QPolygonF([QPointF(-6, -3), QPointF(-11, 0), QPointF(-6, 3)]))
            p.restore()
    return _icono(dibujar)


def icono_descargar() -> QIcon:
    """Flecha hacia abajo sobre una bandeja."""
    def dibujar(p: QPainter) -> None:
        c = color_texto()
        p.setPen(_pluma(c, 5.5))
        p.drawLine(QPointF(32, 8), QPointF(32, 40))
        p.drawPolyline(QPolygonF([QPointF(18, 27), QPointF(32, 41), QPointF(46, 27)]))
        p.drawPolyline(QPolygonF([QPointF(10, 40), QPointF(10, 54), QPointF(54, 54), QPointF(54, 40)]))
    return _icono(dibujar)


# ======================================================== tipos de fichero
# Elegidos por el equipo (ver la hoja de variantes): hojas con relleno «hielo negro» y borde
# blanco, que se distinguen también sobre el azul del botón seleccionado.
GLACIAR = QColor("#2A7BA3")
HIELO = QColor("#4FAED6")
HIELO_NEGRO = QColor("#0E151B")
NIEVE = QColor("#F2F8FB")
NARANJA = QColor("#F08A24")


def _hoja(p: QPainter, x: float = 12, y: float = 4, w: float = 40, h: float = 56, doblez: float = 13) -> None:
    """Hoja con la esquina doblada: relleno hielo negro y borde blanco."""
    c = QPainterPath()
    c.moveTo(x, y)
    c.lineTo(x + w - doblez, y)
    c.lineTo(x + w, y + doblez)
    c.lineTo(x + w, y + h)
    c.lineTo(x, y + h)
    c.closeSubpath()
    p.setPen(_pluma(NIEVE, 3.5))
    p.setBrush(HIELO_NEGRO)
    p.drawPath(c)
    p.drawPolyline(QPolygonF([QPointF(x + w - doblez, y), QPointF(x + w - doblez, y + doblez),
                              QPointF(x + w, y + doblez)]))


def _etiqueta(p: QPainter, rect: QRectF, color: str, texto: str) -> None:
    """Pestaña de color con letras (W, PDF) que asoma por la hoja, como en el icono 1E."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(rect, 4, 4)
    fuente = p.font()
    fuente.setBold(True)
    fuente.setPixelSize(19 if len(texto) == 1 else 14)
    p.setFont(fuente)
    p.setPen(QColor("white"))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, texto)


def _persona(p: QPainter, cx: float, cy: float, s: float, relleno: QColor | None = HIELO,
             borde: QColor | None = None, ancho: float = 3.0) -> None:
    """Silueta de persona: cabeza y hombros (rellena o solo contorno)."""
    p.setPen(_pluma(borde, ancho) if borde else Qt.PenStyle.NoPen)
    p.setBrush(relleno if relleno else Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy - s * 0.45), s * 0.38, s * 0.38)
    c = QPainterPath()
    c.moveTo(cx - s * 0.78, cy + s * 0.75)
    c.cubicTo(cx - s * 0.78, cy - s * 0.05, cx + s * 0.78, cy - s * 0.05, cx + s * 0.78, cy + s * 0.75)
    c.closeSubpath()
    p.drawPath(c)


def _foca(p: QPainter, cx: float, cy: float, r: float) -> None:
    """Logo de Kapito simplificado: cabeza de foca con gafas de bucear y morro,
    trazo blanco y relleno azul glaciar."""
    blanco = QColor("white")
    p.setPen(QPen(blanco, r * 0.16))
    p.setBrush(GLACIAR)
    p.drawEllipse(QPointF(cx, cy), r, r * 0.92)                       # cabeza
    p.setPen(QPen(blanco, r * 0.14))                                  # gafas: correa y cristales
    p.drawLine(QPointF(cx - r * 0.95, cy - r * 0.2), QPointF(cx + r * 0.95, cy - r * 0.2))
    p.setBrush(QColor("#7CC6E6"))
    for lado in (-1, 1):
        p.drawEllipse(QPointF(cx + lado * r * 0.4, cy - r * 0.2), r * 0.33, r * 0.3)
    p.setBrush(GLACIAR)                                               # morro y nariz
    p.setPen(QPen(blanco, r * 0.12))
    p.drawEllipse(QPointF(cx, cy + r * 0.45), r * 0.42, r * 0.3)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(blanco)
    p.drawEllipse(QPointF(cx, cy + r * 0.33), r * 0.12, r * 0.09)


def _engranaje(p: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    for i in range(8):
        p.save()
        p.translate(cx, cy)
        p.rotate(i * 45)
        p.drawRect(QRectF(-r * 0.25, -r - r * 0.4, r * 0.5, r * 0.6))
        p.restore()
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setBrush(HIELO_NEGRO)
    p.drawEllipse(QPointF(cx, cy), r * 0.4, r * 0.4)


def _dibujar_fichero(p: QPainter, tipo: str) -> None:
    # La cinta, centrada en la hoja (la hoja va de x=12 a x=52: centro en 32).
    if tipo == "word":
        _hoja(p)
        _etiqueta(p, QRectF(16, 30, 32, 21), "#2B579A", "W")
    elif tipo == "pdf":
        _hoja(p)
        _etiqueta(p, QRectF(9, 32, 46, 19), "#D33A2C", "PDF")
    elif tipo == "plantilla":
        _hoja(p)
        p.setPen(_pluma(NIEVE, 3))
        for y in (20, 28):
            p.drawLine(QPointF(19, y), QPointF(36, y))
        _engranaje(p, 38, 44, 10, HIELO)
    elif tipo == "kapito":
        _hoja(p)
        _foca(p, 31, 37, 19)
    elif tipo == "reglas":
        _hoja(p)
        p.setPen(_pluma(QColor("#8FA3B0"), 3))
        for y in (24, 34, 44):
            p.drawLine(QPointF(28, y), QPointF(45, y))
        p.setPen(_pluma(VERDE, 3.5))
        for y in (24, 34, 44):
            p.drawPolyline(QPolygonF([QPointF(18, y), QPointF(21, y + 3), QPointF(25, y - 3)]))


def icono_fichero(tipo: str) -> QIcon:
    """Icono de cada clase de documento: 'word' y 'pdf' (CVs), 'plantilla' (hoja con engranaje),
    'kapito' (convertido: hoja con la foca) y 'reglas' (reglas de una plantilla)."""
    return _icono(lambda p: _dibujar_fichero(p, tipo))


def icono_seccion(clave: str) -> QIcon:
    """Botones del ojo: Ver Docs (hoja con persona), Ver Plantillas, Ver Kapito y Ver Todo
    (carpeta abierta)."""
    def dibujar(p: QPainter) -> None:
        if clave == "docs":
            _hoja(p)
            _persona(p, 32, 38, 15)
        elif clave == "plantillas":
            _dibujar_fichero(p, "plantilla")
        elif clave == "kapito":
            _dibujar_fichero(p, "kapito")
        else:                                                     # carpeta abierta con papeles
            p.setPen(_pluma(AMBAR.darker(150), 2.5))
            p.setBrush(AMBAR.darker(115))
            trasera = QPainterPath()
            trasera.moveTo(4, 12)
            trasera.lineTo(22, 12)
            trasera.lineTo(27, 18)
            trasera.lineTo(52, 18)
            trasera.lineTo(52, 54)
            trasera.lineTo(4, 54)
            trasera.closeSubpath()
            p.drawPath(trasera)
            p.setBrush(QColor("#F4F8FB"))
            p.drawRect(QRectF(14, 8, 30, 30))
            p.setBrush(AMBAR)
            p.drawPolygon(QPolygonF([QPointF(4, 54), QPointF(14, 28), QPointF(62, 28), QPointF(52, 54)]))
    return _icono(dibujar)


def _insignia_candidato(p: QPainter, tipo: str) -> None:
    """Insignia redonda arriba a la derecha: + verde, − roja o lápiz blanco sobre naranja."""
    color = {"+": VERDE, "-": ROJO}.get(tipo, NARANJA)
    p.setPen(QPen(HIELO_NEGRO, 3))
    p.setBrush(color)
    p.drawEllipse(QPointF(47, 17), 13, 13)
    p.setPen(_pluma(QColor("white"), 4.5))
    if tipo in "+-":
        p.drawLine(QPointF(40, 17), QPointF(54, 17))
        if tipo == "+":
            p.drawLine(QPointF(47, 10), QPointF(47, 24))
    else:
        p.save()
        p.translate(47, 17)
        p.rotate(-45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(-4, -3, 11, 6))
        p.drawPolygon(QPolygonF([QPointF(-4, -3), QPointF(-9, 0), QPointF(-4, 3)]))
        p.restore()


def icono_candidato(insignia: str = "") -> QIcon:
    """Persona en contorno blanco (un candidato) con insignia '+', '-' o 'editar'."""
    def dibujar(p: QPainter) -> None:
        _persona(p, 24, 34, 22, relleno=None, borde=NIEVE, ancho=3.5)
        if insignia:
            _insignia_candidato(p, insignia)
    return _icono(dibujar)


def _cubo(p: QPainter, color: QColor, abierta: bool) -> None:
    """Cubo de basura de trazo: tapa (cerrada o levantada), cuerpo y ranuras."""
    p.setPen(_pluma(color, 3.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    cuerpo = QPainterPath()
    cuerpo.moveTo(12, 20 if abierta else 18)
    cuerpo.lineTo(52, 20 if abierta else 18)
    cuerpo.lineTo(47, 60)
    cuerpo.lineTo(17, 60)
    cuerpo.closeSubpath()
    p.drawPath(cuerpo)
    p.setPen(_pluma(color, 3))
    for x in (24, 32, 40):
        p.drawLine(QPointF(x, 27), QPointF(x, 53))
    p.setPen(_pluma(color, 4))
    if abierta:
        p.save()
        p.translate(14, 16)
        p.rotate(-22)
        p.drawLine(QPointF(-2, 0), QPointF(42, 0))
        p.drawRoundedRect(QRectF(14, -7, 14, 7), 2, 2)
        p.restore()
    else:
        p.drawLine(QPointF(8, 14), QPointF(56, 14))
        p.drawRoundedRect(QRectF(25, 6, 14, 8), 2, 2)


def icono_papelera(abierta: bool = False) -> QIcon:
    """Papelera: cubo cerrado blanco; al llevarle documentos, tapa abierta en rojo iluminado."""
    def dibujar(p: QPainter) -> None:
        if abierta:
            for ancho, alfa in ((14, 40), (9, 70)):                  # halo: rojo «iluminado»
                halo = QColor(ROJO)
                halo.setAlpha(alfa)
                p.save()
                p.setOpacity(1.0)
                pluma = _pluma(halo, ancho)
                p.setPen(pluma)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolygon(QPolygonF([QPointF(12, 20), QPointF(52, 20), QPointF(47, 60), QPointF(17, 60)]))
                p.restore()
            _cubo(p, QColor("#FF5A52"), True)
        else:
            _cubo(p, NIEVE, False)
    return _icono(dibujar)


def icono_doc_accion(insignia: str = "") -> QIcon:
    """Acciones sobre documentos (añadir, eliminar, renombrar): hoja «hielo negro» con la misma
    insignia redonda que los botones de candidato."""
    def dibujar(p: QPainter) -> None:
        _hoja(p, 8, 8, 36, 52, doblez=11)
        p.setPen(_pluma(QColor("#8FA3B0"), 3))
        for y in (32, 40, 48):
            p.drawLine(QPointF(15, y), QPointF(36, y))
        if insignia:
            _insignia_candidato(p, insignia)
    return _icono(dibujar)


def icono_carpeta_candidato() -> QIcon:
    """Carpeta de un candidato: azul hielo (las carpetas fijas siguen en ámbar)."""
    return _icono(lambda p: _carpeta(p, HIELO))


def icono_calendario() -> QIcon:
    """Calendario (filtro por fechas)."""
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(NIEVE, 3.5))
        p.setBrush(HIELO_NEGRO)
        p.drawRoundedRect(QRectF(8, 12, 48, 44), 5, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(HIELO)
        p.drawRoundedRect(QRectF(8, 12, 48, 12), 5, 5)
        p.drawRect(QRectF(8, 18, 48, 6))
        p.setPen(_pluma(NIEVE, 4))
        for x in (20, 44):
            p.drawLine(QPointF(x, 6), QPointF(x, 16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(NIEVE)
        for fila in range(2):
            for col in range(4):
                p.drawRect(QRectF(15 + col * 9, 31 + fila * 10, 5, 5))
    return _icono(dibujar)


def icono_prohibido() -> QIcon:
    """Círculo rojo tachado: quitar los filtros."""
    def dibujar(p: QPainter) -> None:
        p.setPen(_pluma(ROJO, 6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(32, 32), 22, 22)
        p.drawLine(QPointF(17, 17), QPointF(47, 47))
    return _icono(dibujar)



def icono_editor(tipo: str) -> QIcon:
    """Barra del Editor de plantillas: 'guardar', 'nueva', 'deshacer', 'rehacer', 'resaltar'
    y las partes del documento: 'cabecera', 'cuerpo', 'pie', 'margenes'."""
    def dibujar(p: QPainter) -> None:
        c = color_texto()
        if tipo == "guardar":                           # disquete
            p.setPen(_pluma(c, 4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            disco = QPainterPath()
            disco.moveTo(10, 8)
            disco.lineTo(46, 8)
            disco.lineTo(56, 18)
            disco.lineTo(56, 56)
            disco.lineTo(10, 56)
            disco.closeSubpath()
            p.drawPath(disco)
            p.drawRect(QRectF(20, 8, 22, 14))
            p.setBrush(HIELO)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(18, 34, 30, 16), 2, 2)
        elif tipo == "nueva":                           # hoja con +
            _hoja(p, 8, 6, 36, 52, doblez=11)
            _insignia_candidato(p, "+")
        elif tipo in ("deshacer", "rehacer"):           # anillo con el hueco abajo y punta al final
            import math

            p.save()
            if tipo == "rehacer":                       # rehacer: el mismo, en espejo (gira al otro lado)
                p.translate(64, 0)
                p.scale(-1, 1)
            cx, cy, r = 32.0, 32.0, 19.0
            inicio, recorrido = -60.0, 285.0            # grados (Qt: antihorario en pantalla)
            p.setPen(_pluma(c, 6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(inicio * 16), int(recorrido * 16))
            # La punta, en el extremo final y en la dirección del giro (tangente a la circunferencia).
            fin = math.radians(inicio + recorrido)
            extremo = QPointF(cx + r * math.cos(fin), cy - r * math.sin(fin))
            tx, ty = -math.sin(fin), -math.cos(fin)     # sentido del giro en ese punto
            nx, ny = -ty, tx
            punta = QPointF(extremo.x() + tx * 9, extremo.y() + ty * 9)
            base = QPointF(extremo.x() - tx * 3, extremo.y() - ty * 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawPolygon(QPolygonF([punta, QPointF(base.x() + nx * 9, base.y() + ny * 9),
                                     QPointF(base.x() - nx * 9, base.y() - ny * 9)]))
            p.restore()
        elif tipo == "restablecer":                     # flecha en círculo: volver al original
            p.setPen(_pluma(c, 5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(12, 12, 40, 40), 100 * 16, 290 * 16)
            p.drawPolyline(QPolygonF([QPointF(22, 6), QPointF(30, 13), QPointF(22, 20)]))
        elif tipo == "resaltar":                        # rotulador amarillo
            p.save()
            p.translate(32, 32)
            p.rotate(-40)
            p.setPen(_pluma(c, 3))
            p.setBrush(QColor("#F5C518"))
            p.drawRoundedRect(QRectF(-8, -24, 16, 32), 3, 3)
            p.drawPolygon(QPolygonF([QPointF(-8, 8), QPointF(8, 8), QPointF(4, 18), QPointF(-4, 18)]))
            p.restore()
            p.setPen(Qt.PenStyle.NoPen)
            amarillo = QColor("#F5C518")
            amarillo.setAlpha(150)
            p.setBrush(amarillo)
            p.drawRoundedRect(QRectF(6, 50, 52, 8), 3, 3)
        elif tipo.startswith("alin_"):                  # alineación: líneas de texto
            p.setPen(_pluma(c, 5))
            for k, (y, largo) in enumerate(((14, 48), (26, 34), (38, 48), (50, 30))):
                if tipo == "alin_justificado":
                    largo = 48
                x0 = {"alin_izquierda": 8, "alin_centro": 32 - largo / 2, "alin_derecha": 56 - largo,
                      "alin_justificado": 8}[tipo]
                p.drawLine(QPointF(x0, y), QPointF(x0 + largo, y))
        elif tipo == "marcar":                          # seleccionar: un círculo dentro de otro
            p.setPen(_pluma(c, 5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(32, 32), 24, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(32, 32), 12, 12)
        elif tipo == "editar":                          # ✎ lápiz
            p.save()
            p.translate(32, 32)
            p.rotate(45)
            p.setPen(_pluma(c, 3.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(-7, -26, 14, 38))
            p.drawLine(QPointF(-7, -18), QPointF(7, -18))
            p.drawPolygon(QPolygonF([QPointF(-7, 12), QPointF(7, 12), QPointF(0, 26)]))
            p.restore()
        elif tipo in ("sec_tabla", "tabla"):            # una tabla (con «+»: añadir una)
            p.setPen(_pluma(c, 3.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(6, 10, 52, 44), 4, 4)
            p.drawLine(QPointF(6, 25), QPointF(58, 25))
            p.drawLine(QPointF(6, 39), QPointF(58, 39))
            p.drawLine(QPointF(24, 10), QPointF(24, 54))
            p.drawLine(QPointF(41, 10), QPointF(41, 54))
            if tipo == "tabla":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#3FB950"))
                p.drawEllipse(QPointF(50, 48), 13, 13)
                p.setPen(_pluma(QColor("white"), 4))
                p.drawLine(QPointF(50, 41), QPointF(50, 55))
                p.drawLine(QPointF(43, 48), QPointF(57, 48))
        elif tipo in ("texto", "imagen", "sec_texto", "sec_imagen"):   # T / paisaje (con «+»: añadir)
            if tipo.endswith("texto"):
                fuente = p.font()
                fuente.setPixelSize(44)
                fuente.setBold(True)
                fuente.setFamily("Georgia")
                p.setFont(fuente)
                p.setPen(c)
                p.drawText(QRectF(0, 4, 48, 56), Qt.AlignmentFlag.AlignCenter, "T")
            else:
                p.setPen(_pluma(c, 3.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(4, 12, 42, 36), 4, 4)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawPolygon(QPolygonF([QPointF(8, 44), QPointF(20, 28), QPointF(28, 38), QPointF(33, 32),
                                         QPointF(42, 44)]))
                p.drawEllipse(QPointF(34, 21), 4, 4)
            if tipo.startswith("sec_"):
                return
            p.setPen(Qt.PenStyle.NoPen)                  # «+» verde
            p.setBrush(QColor("#3FB950"))
            p.drawEllipse(QPointF(50, 48), 13, 13)
            p.setPen(_pluma(QColor("white"), 4))
            p.drawLine(QPointF(50, 41), QPointF(50, 55))
            p.drawLine(QPointF(43, 48), QPointF(57, 48))
        else:                                           # una página con la parte en azul
            p.setPen(_pluma(c, 3))
            p.setBrush(HIELO_NEGRO)
            p.drawRect(QRectF(14, 6, 36, 52))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FF8C00"))     # naranja, como las zonas en la vista previa (y se ve sobre el azul)
            if tipo == "cabecera":
                p.drawRect(QRectF(16, 8, 32, 11))
            elif tipo == "pie":
                p.drawRect(QRectF(16, 45, 32, 11))
            elif tipo == "cuerpo":
                p.drawRect(QRectF(21, 22, 22, 20))
            elif tipo == "laterales":
                for r in (QRectF(16, 8, 4, 48), QRectF(44, 8, 4, 48)):
                    p.drawRect(r)
            elif tipo == "margenes":                     # todo el borde: cabecera, laterales y pie
                for r in (QRectF(16, 8, 32, 5), QRectF(16, 51, 32, 5), QRectF(16, 13, 4, 38), QRectF(44, 13, 4, 38)):
                    p.drawRect(r)
            p.setPen(_pluma(QColor("#8FA3B0"), 2))
            if tipo != "cuerpo":
                for y in (26, 32, 38):
                    p.drawLine(QPointF(23, y), QPointF(41, y))
    return _icono(dibujar)


def icono_bloques_ocultos(cantidad: int, fondo: str = "#2A7BA3") -> QIcon:
    """Bloques ocultos (otro está maximizado): un contenedor con un ojo tachado y, en la esquina,
    cuántos son en un círculo amarillo. ``fondo``: el de la tira (para el corte de la diagonal)."""
    blanco = QColor("white")

    def pluma(color: QColor, ancho: float) -> QPen:
        return _pluma(color, ancho)

    def dibujar(p: QPainter) -> None:
        # Contenedor (con la línea de su barra de título)
        p.setPen(pluma(blanco, 3.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(4, 8, 44, 40), 4, 4)
        p.drawLine(QPointF(4, 19), QPointF(48, 19))
        # Ojo tachado, en el centro del contenedor
        cx, cy, a, h = 26.0, 33.0, 13.0, 8.3
        ojo = QPainterPath()
        ojo.moveTo(cx - a, cy)
        ojo.quadTo(cx, cy - 2 * h, cx + a, cy)
        ojo.quadTo(cx, cy + 2 * h, cx - a, cy)
        p.setPen(pluma(blanco, 3.2))
        p.drawPath(ojo)
        p.setBrush(blanco)
        p.drawEllipse(QPointF(cx, cy), h * 0.55, h * 0.55)
        inicio, fin = QPointF(cx - a * 0.85, cy + h * 1.6), QPointF(cx + a * 0.85, cy - h * 1.6)
        p.setPen(pluma(QColor(fondo), 7))
        p.drawLine(inicio, fin)
        p.setPen(pluma(blanco, 3.2))
        p.drawLine(inicio, fin)
        # Cuántos, en un círculo amarillo
        p.setPen(pluma(QColor(fondo), 3))
        p.setBrush(QColor("#F5C518"))
        p.drawEllipse(QPointF(47, 46), 15, 15)
        fuente = p.font()
        fuente.setBold(True)
        fuente.setPixelSize(19 if cantidad < 10 else 15)
        p.setFont(fuente)
        p.setPen(QColor("#1A1A1A"))
        p.drawText(QRectF(32, 31, 30, 30), Qt.AlignmentFlag.AlignCenter, str(cantidad))
    return _icono(dibujar)


def icono_vista(tipo: str) -> QIcon:
    """Vista de una columna del Conversor: 'documento' (un folio en blanco) o 'codigo' (</>)."""
    def dibujar(p: QPainter) -> None:
        c = color_texto()
        if tipo == "secciones":                         # un folio con zonas encuadradas
            p.setPen(_pluma(c, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(12, 4, 40, 56))
            for y, h, color in ((10, 12, "#F5C518"), (26, 16, "#FF8C00"), (46, 9, "#3FB950")):
                p.setPen(_pluma(QColor(color), 3))
                p.drawRect(QRectF(17, y, 30, h))
            return
        if tipo == "documento":
            folio = QPainterPath()
            folio.moveTo(14, 6)
            folio.lineTo(40, 6)
            folio.lineTo(52, 18)
            folio.lineTo(52, 58)
            folio.lineTo(14, 58)
            folio.closeSubpath()
            p.setPen(_pluma(c, 3.5))
            p.setBrush(QColor("white"))
            p.drawPath(folio)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(40, 6), QPointF(40, 18), QPointF(52, 18)]))
        else:
            p.setPen(_pluma(c, 5.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(20, 16), QPointF(6, 32), QPointF(20, 48)]))
            p.drawPolyline(QPolygonF([QPointF(44, 16), QPointF(58, 32), QPointF(44, 48)]))
            p.drawLine(QPointF(37, 10), QPointF(27, 54))
    return _icono(dibujar)


def icono_zona_seccion(clave: str, color: str = "#4FAED6") -> QIcon:
    """Secciones de «Ajustar secciones» (en blanco; ``color``, el de la sección):
    contacto (persona en un círculo), perfil (carnet), experiencia («Exp» con una barra que se va llenando),
    proyectos (plano con un engranaje y una bombilla), formación (birrete), idiomas (globo) y
    competencias (llave inglesa y lápiz cruzados)."""
    import math

    blanco = QColor("white")
    acento = QColor(color)

    def pluma(ancho: float, c: QColor = blanco) -> QPen:
        return _pluma(c, ancho)

    def engranaje(p: QPainter, cx: float, cy: float, r: float, c: QColor) -> None:
        p.setPen(pluma(3.5, c))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)),
                       QPointF(cx + 1.5 * r * math.cos(a), cy + 1.5 * r * math.sin(a)))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.drawEllipse(QPointF(cx, cy), r * 0.35, r * 0.35)

    def bombilla(p: QPainter, cx: float, cy: float, s: float, c: QColor) -> None:
        p.setPen(pluma(3.5, c))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cristal = QPainterPath()
        cristal.moveTo(cx - 5 * s, cy + 8 * s)
        cristal.cubicTo(cx - 14 * s, cy, cx - 10 * s, cy - 14 * s, cx, cy - 14 * s)
        cristal.cubicTo(cx + 10 * s, cy - 14 * s, cx + 14 * s, cy, cx + 5 * s, cy + 8 * s)
        cristal.closeSubpath()
        p.drawPath(cristal)
        p.drawLine(QPointF(cx - 4 * s, cy + 12 * s), QPointF(cx + 4 * s, cy + 12 * s))

    def dibujar(p: QPainter) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        if clave == "contacto":                         # persona en un círculo
            p.setPen(pluma(4))
            p.drawEllipse(QPointF(32, 32), 26, 26)
            p.drawEllipse(QPointF(32, 25), 8, 8)
            hombros = QPainterPath()                    # dentro del círculo, sin cortarlo
            hombros.moveTo(16, 50)
            hombros.cubicTo(16, 38, 24, 36, 32, 36)
            hombros.cubicTo(40, 36, 48, 38, 48, 50)
            p.drawPath(hombros)
        elif clave == "perfil":                         # carnet con una franja de color arriba
            p.setPen(pluma(4))
            p.drawRoundedRect(QRectF(6, 12, 52, 40), 5, 5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(acento)
            p.drawRect(QRectF(8, 14, 48, 8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(pluma(3))                           # foto: cabeza y hombros
            p.drawEllipse(QPointF(20, 33), 4, 4)
            hombros = QPainterPath()
            hombros.moveTo(13, 44)
            hombros.cubicTo(13, 39, 16, 38, 20, 38)
            hombros.cubicTo(24, 38, 27, 39, 27, 44)
            p.drawPath(hombros)
            p.setPen(pluma(3.5))
            p.drawLine(QPointF(34, 32), QPointF(50, 32))
            p.drawLine(QPointF(34, 40), QPointF(46, 40))
        elif clave == "experiencia":
            fuente = p.font()
            fuente.setFamily("Segoe UI")
            fuente.setPixelSize(28)
            fuente.setWeight(QFont.Weight.Black)
            fuente.setItalic(True)
            p.setFont(fuente)
            p.setPen(blanco)
            p.drawText(QRectF(0, 4, 64, 38), Qt.AlignmentFlag.AlignCenter, "Exp")
            p.setPen(pluma(2.5))                         # barra rectangular que se va llenando
            p.drawRect(QRectF(26, 44, 32, 12))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(acento)
            p.drawRect(QRectF(28.5, 46.5, 18, 7))
        elif clave == "proyectos":
            p.setPen(pluma(3))                           # plano cuadriculado
            p.drawRect(QRectF(6, 8, 52, 48))
            p.setPen(QPen(QColor("#7FB8D0"), 1.2))
            for k in range(1, 4):
                p.drawLine(QPointF(6 + k * 13, 8), QPointF(6 + k * 13, 56))
                p.drawLine(QPointF(6, 8 + k * 12), QPointF(58, 8 + k * 12))
            engranaje(p, 19, 43, 6.5, acento)            # abajo a la izquierda
            bombilla(p, 44, 25, 0.85, acento)            # arriba a la derecha
        elif clave == "formacion":
            p.setPen(pluma(4))
            p.drawPolygon(QPolygonF([QPointF(32, 14), QPointF(60, 26), QPointF(32, 38), QPointF(4, 26)]))
            p.drawPolyline(QPolygonF([QPointF(16, 31), QPointF(16, 44), QPointF(32, 52), QPointF(48, 44),
                                      QPointF(48, 31)]))
            p.drawLine(QPointF(58, 27), QPointF(58, 44))
        elif clave == "idiomas":
            p.setPen(pluma(4))
            p.drawEllipse(QPointF(32, 32), 25, 25)
            p.drawEllipse(QRectF(21, 7, 22, 50))
            for y in (20, 32, 44):
                p.drawLine(QPointF(7 if y == 32 else 12, y), QPointF(57 if y == 32 else 52, y))
        elif clave == "competencias":
            p.save()                                     # llave inglesa
            p.translate(32, 32)
            p.rotate(45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(blanco)
            p.drawRoundedRect(QRectF(-3.5, -6, 7, 32), 3, 3)
            cabeza = QPainterPath()
            cabeza.addEllipse(QPointF(0, -14), 11, 11)
            boca = QPainterPath()
            boca.addRect(QRectF(-4.5, -30, 9, 16))
            p.drawPath(cabeza.subtracted(boca))
            p.restore()
            p.save()                                     # lápiz cruzado
            p.translate(32, 32)
            p.rotate(-45)
            p.setPen(pluma(3.5))
            p.setBrush(QColor("#0E151B"))
            p.drawRect(QRectF(-5, -24, 10, 34))
            p.drawLine(QPointF(-5, -18), QPointF(5, -18))
            p.drawPolygon(QPolygonF([QPointF(-5, 10), QPointF(5, 10), QPointF(0, 22)]))
            p.restore()
    return _icono(dibujar)
