"""Capas (layouts) propias."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QWidget


class CapaFlujo(QLayout):
    """Coloca los elementos uno detrás de otro y pasa a la línea siguiente si no caben."""

    def __init__(self, padre: QWidget | None = None, espacio: int = 8) -> None:
        super().__init__(padre)
        self._elementos: list = []
        self._espacio = espacio
        self.setContentsMargins(0, 4, 0, 4)

    def addItem(self, elemento) -> None:
        self._elementos.append(elemento)

    def count(self) -> int:
        return len(self._elementos)

    def itemAt(self, i: int):
        return self._elementos[i] if 0 <= i < len(self._elementos) else None

    def takeAt(self, i: int):
        return self._elementos.pop(i) if 0 <= i < len(self._elementos) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, ancho: int) -> int:
        return self._colocar(QRect(0, 0, ancho, 0), probar=True)

    def setGeometry(self, rect) -> None:
        super().setGeometry(rect)
        self._colocar(rect, probar=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        tam = QSize()
        for e in self._elementos:
            tam = tam.expandedTo(e.minimumSize())
        m = self.contentsMargins()
        return tam + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _colocar(self, rect, probar: bool) -> int:
        m = self.contentsMargins()
        x, y, alto_linea = rect.x() + m.left(), rect.y() + m.top(), 0
        derecha = rect.right() - m.right()
        for e in self._elementos:
            tam = e.sizeHint()
            if x + tam.width() > derecha + 1 and alto_linea > 0:
                x, y, alto_linea = rect.x() + m.left(), y + alto_linea + self._espacio, 0
            if not probar:
                e.setGeometry(QRect(QPoint(x, y), tam))
            x += tam.width() + self._espacio
            alto_linea = max(alto_linea, tam.height())
        return y + alto_linea - rect.y() + m.bottom()
