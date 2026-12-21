"""Calendario para elegir un intervalo de fechas (filtro «Añadidos entre»).

- Un clic pone un límite; el siguiente, el otro (da igual el orden). Mientras, según dónde
  esté el ratón, se tiñen en un tono oscurecido los días que abarcaría.
- Para cambiar un límite: se pincha en él (queda resaltado con un aro) y luego en la nueva
  fecha, con la misma vista previa.
- Un clic en cualquier otro día empieza de cero. Esc o clic derecho cancela lo que se
  estaba eligiendo.
- Un solo día (desde y hasta iguales) se marca con un cuadrado; los límites de un
  intervalo, con círculos, unidos por una banda.
"""

from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QDate, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .marca import PRIMARIO, SECUNDARIO, TERCIARIO, TINTA

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")
DIAS = ("L", "M", "X", "J", "V", "S", "D")

BANDA = QColor(TERCIARIO)                         # días dentro del intervalo elegido
BANDA_PREVIA = QColor("#1E4A62")                  # tono oscurecido: lo que abarcaría
LIMITE = QColor(PRIMARIO)
LIMITE_PREVIO = QColor("#3C8DB0")


def _fecha(d: QDate) -> dt.date:
    return dt.date(d.year(), d.month(), d.day())


class RejillaDias(QWidget):
    """Los días del mes en una rejilla de 7 × 6 (lunes primero), dibujados a mano."""

    elegido = Signal(object)          # dt.date pulsado
    cancelado = Signal()

    CELDA = QSize(34, 28)
    CABECERA = 22

    def __init__(self, calendario: CalendarioIntervalo) -> None:
        super().__init__(calendario)
        self.cal = calendario
        self.setMouseTracking(True)
        self.setFixedSize(self.CELDA.width() * 7, self.CABECERA + self.CELDA.height() * 6)
        self.encima: dt.date | None = None

    # ------------------------------------------------------------ geometría
    def primer_dia(self) -> dt.date:
        """Lunes de la semana en la que empieza el mes que se ve."""
        uno = self.cal.mes
        return uno - dt.timedelta(days=uno.weekday())

    def dia_en(self, punto: QPoint) -> dt.date | None:
        if punto.y() < self.CABECERA:
            return None
        col, fila = punto.x() // self.CELDA.width(), (punto.y() - self.CABECERA) // self.CELDA.height()
        if not (0 <= col < 7 and 0 <= fila < 6):
            return None
        return self.primer_dia() + dt.timedelta(days=fila * 7 + col)

    def rect_dia(self, dia: dt.date) -> QRect:
        n = (dia - self.primer_dia()).days
        return QRect((n % 7) * self.CELDA.width(), self.CABECERA + (n // 7) * self.CELDA.height(),
                     self.CELDA.width(), self.CELDA.height())

    # ---------------------------------------------------------------- ratón
    def mouseMoveEvent(self, evento) -> None:
        dia = self.dia_en(evento.position().toPoint())
        if dia != self.encima:
            self.encima = dia
            self.update()

    def leaveEvent(self, evento) -> None:
        self.encima = None
        self.update()
        super().leaveEvent(evento)

    def mousePressEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.RightButton:
            self.cancelado.emit()
            return
        dia = self.dia_en(evento.position().toPoint())
        if evento.button() == Qt.MouseButton.LeftButton and dia is not None:
            self.elegido.emit(dia)

    # ---------------------------------------------------------------- dibujo
    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fuente = QFont(self.font())
        p.setFont(fuente)
        texto_suave = QColor(SECUNDARIO)
        texto_suave.setAlpha(110)
        for i, letra in enumerate(DIAS):                                   # L M X J V S D
            p.setPen(texto_suave if i >= 5 else QColor("#9FB3C1"))
            p.drawText(QRect(i * self.CELDA.width(), 0, self.CELDA.width(), self.CABECERA),
                       Qt.AlignmentFlag.AlignCenter, letra)

        inicio, fin, previa = self.cal.intervalo_visible(self.encima)
        agarrado = self.cal.limite_agarrado()
        hoy = dt.date.today()
        primero = self.primer_dia()
        alto_banda = self.CELDA.height() - 8
        for n in range(42):
            dia = primero + dt.timedelta(days=n)
            r = self.rect_dia(dia)
            centro = QPointF(r.center()) + QPointF(0.5, 0.5)
            dentro = inicio is not None and inicio <= dia <= fin
            # Banda entre los límites (de borde a borde de la celda, para que se vea seguida)
            if dentro and inicio != fin:
                banda = QRectF(r.left(), r.top() + 4, r.width(), alto_banda)
                if dia == inicio:
                    banda.setLeft(centro.x())
                if dia == fin:
                    banda.setRight(centro.x())
                p.fillRect(banda, BANDA_PREVIA if previa else BANDA)
            es_limite = dentro and dia in (inicio, fin)
            if es_limite:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(LIMITE_PREVIO if previa else LIMITE)
                lado = alto_banda
                if inicio == fin:                                          # un solo día: cuadrado
                    p.drawRoundedRect(QRectF(centro.x() - lado / 2, centro.y() - lado / 2, lado, lado), 3, 3)
                else:                                                      # límite: círculo
                    p.drawEllipse(centro, lado / 2, lado / 2)
            if agarrado is not None and dia == agarrado:                   # límite que se va a mover
                p.setPen(QPen(QColor(SECUNDARIO), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(centro, alto_banda / 2 + 2, alto_banda / 2 + 2)
            elif dia == self.encima and not es_limite:                     # el día bajo el ratón
                p.setPen(QPen(QColor(PRIMARIO), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(centro, alto_banda / 2, alto_banda / 2)
            # Número del día
            del_mes = dia.month == self.cal.mes.month
            color = QColor(TINTA) if es_limite else QColor(SECUNDARIO)
            if not del_mes and not es_limite:
                color.setAlpha(90)
            negrita = QFont(fuente)
            negrita.setBold(es_limite or dia == hoy)
            p.setFont(negrita)
            p.setPen(color)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(dia.day))
            if dia == hoy and not es_limite:                               # hoy: un punto debajo
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(PRIMARIO))
                p.drawEllipse(QPointF(centro.x(), r.bottom() - 4), 1.8, 1.8)
        p.end()


class CalendarioIntervalo(QWidget):
    """Mes con flechas para cambiarlo y la rejilla de días. Avisa al completar un intervalo."""

    intervalo = Signal(object, object)      # (desde, hasta) como dt.date

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        hoy = dt.date.today()
        self.mes = hoy.replace(day=1)
        self.desde: dt.date | None = None
        self.hasta: dt.date | None = None
        self.pendiente: dt.date | None = None        # primer límite puesto; falta el otro
        self.agarrado: str | None = None              # "desde" / "hasta": límite que se va a mover

        self.btn_anterior = self._flecha("‹", "Mes anterior", -1)
        self.btn_siguiente = self._flecha("›", "Mes siguiente", 1)
        self.titulo = QLabel()
        self.titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titulo.setStyleSheet("font-weight: bold;")
        cabecera = QHBoxLayout()
        cabecera.addWidget(self.btn_anterior)
        cabecera.addWidget(self.titulo, 1)
        cabecera.addWidget(self.btn_siguiente)
        self.rejilla = RejillaDias(self)
        self.rejilla.elegido.connect(self.pulsar)
        self.rejilla.cancelado.connect(self.cancelar)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(4)
        capa.addLayout(cabecera)
        capa.addWidget(self.rejilla, 0, Qt.AlignmentFlag.AlignHCenter)
        self._titulo()

    def _flecha(self, texto: str, ayuda: str, paso: int) -> QToolButton:
        b = QToolButton()
        b.setText(texto)
        b.setToolTip(ayuda)
        b.setAutoRaise(True)
        b.setStyleSheet("QToolButton { font-size: 15pt; padding: 0 8px; }")
        b.clicked.connect(lambda: self.cambiar_mes(paso))
        return b

    # -------------------------------------------------------------- estado
    def cambiar_mes(self, paso: int) -> None:
        anio, mes = divmod(self.mes.year * 12 + self.mes.month - 1 + paso, 12)
        self.mes = dt.date(anio, mes + 1, 1)
        self._titulo()
        self.rejilla.update()

    def _titulo(self) -> None:
        self.titulo.setText(f"{MESES[self.mes.month - 1].capitalize()} {self.mes.year}")

    def poner(self, desde: dt.date | None, hasta: dt.date | None) -> None:
        """Muestra un intervalo (sin avisar) y va al mes de su final."""
        self.desde, self.hasta = (min(desde, hasta), max(desde, hasta)) if desde and hasta else (None, None)
        self.pendiente, self.agarrado = None, None
        if self.hasta is not None:
            self.mes = self.hasta.replace(day=1)
            self._titulo()
        self.rejilla.update()

    def limite_agarrado(self) -> dt.date | None:
        return {"desde": self.desde, "hasta": self.hasta}.get(self.agarrado or "")

    def intervalo_visible(self, encima: dt.date | None) -> tuple[dt.date | None, dt.date | None, bool]:
        """(inicio, fin, ¿es vista previa?) de lo que se dibuja con el ratón en ``encima``."""
        if self.pendiente is not None:
            otro = encima or self.pendiente
            return min(self.pendiente, otro), max(self.pendiente, otro), True
        if self.agarrado is not None and encima is not None:
            fijo = self.hasta if self.agarrado == "desde" else self.desde
            return min(fijo, encima), max(fijo, encima), True
        return self.desde, self.hasta, False

    # ------------------------------------------------------------ elegir
    def pulsar(self, dia: dt.date) -> None:
        """Clic en un día (ver la explicación del módulo)."""
        if self.pendiente is not None:                         # segundo límite
            self._completar(self.pendiente, dia)
        elif self.agarrado is not None:                        # mover el límite agarrado
            fijo = self.hasta if self.agarrado == "desde" else self.desde
            self._completar(fijo, dia)
        elif self.desde is not None and dia in (self.desde, self.hasta):
            self.agarrado = "hasta" if dia == self.hasta else "desde"   # se va a cambiar este límite
        else:                                                  # cualquier otro día: desde cero
            self.pendiente = dia
        self.rejilla.update()

    def _completar(self, a: dt.date, b: dt.date) -> None:
        self.desde, self.hasta = min(a, b), max(a, b)
        self.pendiente, self.agarrado = None, None
        self.intervalo.emit(self.desde, self.hasta)

    def cancelar(self) -> None:
        self.pendiente, self.agarrado = None, None
        self.rejilla.update()

    def keyPressEvent(self, evento) -> None:
        if evento.key() == Qt.Key.Key_Escape and (self.pendiente is not None or self.agarrado is not None):
            self.cancelar()
            evento.accept()
            return
        super().keyPressEvent(evento)

    def wheelEvent(self, evento) -> None:
        self.cambiar_mes(-1 if evento.angleDelta().y() > 0 else 1)
        evento.accept()
