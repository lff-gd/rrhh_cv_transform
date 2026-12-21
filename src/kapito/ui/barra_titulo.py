"""Barra de título propia de la ventana principal: logo, menú y botones de ventana.

Windows sigue llevando el marco (sombra, esquinas redondeadas, ajustar a media pantalla,
redimensionar por los bordes, doble clic para maximizar, menú de Alt+Espacio). Solo se
quita la franja del título (``WM_NCCALCSIZE``) y se le dice qué zonas de esta barra
sirven para arrastrar la ventana (``WM_NCHITTEST``). Fuera de Windows no se toca el
marco y la barra queda como una fila de menú normal bajo el título del sistema.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenuBar, QToolButton, QWidget

from .marca import CUATERNARIO, pixmap_foca

ALTO_BARRA = 36

_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_HTCLIENT, _HTCAPTION = 1, 2
_HTTOP, _HTTOPLEFT, _HTTOPRIGHT = 12, 13, 14
_SM_CXFRAME, _SM_CYFRAME, _SM_CXPADDEDBORDER = 32, 33, 92

# Glifos de Windows para minimizar / maximizar / restaurar / cerrar
_GLIFOS = {"min": "", "max": "", "rest": "", "cerrar": ""}

ESTILO = f"""
#barra_titulo {{ background: {CUATERNARIO}; }}
#barra_titulo QFrame#separador {{ background: rgba(255, 255, 255, 0.22); border: none; }}
#barra_titulo QMenuBar {{ background: transparent; color: #FFFFFF; }}
#barra_titulo QMenuBar::item {{ background: transparent; padding: 6px 10px; border-radius: 4px; }}
#barra_titulo QMenuBar::item:selected, #barra_titulo QMenuBar::item:pressed {{
    background: rgba(79, 174, 214, 0.30); }}
#barra_titulo QToolButton {{ border: none; background: transparent; color: #FFFFFF; }}
#barra_titulo QToolButton:hover {{ background: rgba(255, 255, 255, 0.16); }}
#barra_titulo QToolButton#btn_cerrar_ventana:hover {{ background: #C42B1C; }}
"""


def _fuente_glifos() -> QFont:
    familias = set(QFontDatabase.families())
    nombre = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in familias), None)
    fuente = QFont(nombre) if nombre else QFont()
    fuente.setPointSizeF(7.5)
    return fuente


def separador_vertical(alto: int, parent: QWidget | None = None) -> QFrame:
    """Línea vertical fina entre botones (barra de título y tiras de pestañas)."""
    linea = QFrame(parent)
    linea.setObjectName("separador")
    linea.setFixedSize(1, alto)
    linea.setStyleSheet("background: rgba(255, 255, 255, 0.22); border: none;")
    return linea


class BarraTitulo(QWidget):
    """Logo de la foca + menú a la izquierda; minimizar, maximizar y cerrar a la derecha."""

    def __init__(self, ventana: QWidget, menu: QMenuBar) -> None:
        super().__init__(ventana)
        self.ventana = ventana
        self.menu = menu
        self.setObjectName("barra_titulo")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(ESTILO)
        self.setFixedHeight(ALTO_BARRA)

        self.logo = QLabel()
        self.logo.setPixmap(pixmap_foca(26))
        self.logo.setToolTip("Kapito")
        capa = QHBoxLayout(self)
        capa.setContentsMargins(10, 0, 0, 0)
        capa.setSpacing(0)
        capa.addWidget(self.logo)
        capa.addSpacing(8)
        capa.addWidget(menu, 0, Qt.AlignmentFlag.AlignVCenter)
        capa.addStretch(1)

        glifos = _fuente_glifos()
        self.btn_minimizar = self._boton("min", "Minimizar", glifos, ventana.showMinimized)
        self.btn_maximizar = self._boton("max", "Maximizar", glifos, self._alternar_maximizado)
        self.btn_cerrar = self._boton("cerrar", "Cerrar", glifos, ventana.close)
        self.btn_cerrar.setObjectName("btn_cerrar_ventana")
        for i, b in enumerate((self.btn_minimizar, self.btn_maximizar, self.btn_cerrar)):
            if i:
                capa.addWidget(separador_vertical(16), 0, Qt.AlignmentFlag.AlignVCenter)
            capa.addWidget(b)
        self.actualizar()

    def _boton(self, glifo: str, consejo: str, fuente: QFont, accion) -> QToolButton:
        b = QToolButton(self)
        b.setText(_GLIFOS[glifo])
        b.setFont(fuente)
        b.setToolTip(consejo)
        b.setFixedSize(QSize(46, ALTO_BARRA))
        b.clicked.connect(accion)
        return b

    def _alternar_maximizado(self) -> None:
        self.ventana.showNormal() if self.ventana.isMaximized() else self.ventana.showMaximized()

    def actualizar(self) -> None:
        """Icono y texto de maximizar/restaurar según el estado de la ventana."""
        maximizada = self.ventana.isMaximized()
        self.btn_maximizar.setText(_GLIFOS["rest" if maximizada else "max"])
        self.btn_maximizar.setToolTip("Restaurar" if maximizada else "Maximizar")

    def zona_arrastre(self, punto: QPoint) -> bool:
        """¿Arrastra la ventana un clic en este punto de la barra? Sí en el fondo, el logo y
        el hueco del menú que no tiene opciones; no en los menús ni en los botones."""
        if not self.rect().contains(punto):
            return False
        hijo = self.childAt(punto)
        if hijo is None or hijo is self.logo:
            return True
        if hijo is self.menu:
            return self.menu.actionAt(self.menu.mapFrom(self, punto)) is None
        return False


class MarcoWindows:
    """Quita la franja de título nativa y deja que la barra propia haga de título."""

    def __init__(self, ventana: QWidget, barra: BarraTitulo) -> None:
        self.ventana = ventana
        self.barra = barra
        self.activo = sys.platform == "win32"
        if self.activo:
            self._user32 = ctypes.windll.user32
            self._user32.DefWindowProcW.restype = ctypes.c_ssize_t
            self._user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    def aplicar(self) -> None:
        """Hace que Windows vuelva a calcular el marco (tras crear la ventana)."""
        if not self.activo:
            return
        swp = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020   # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
        self._user32.SetWindowPos(wintypes.HWND(int(self.ventana.winId())), None, 0, 0, 0, 0, swp)

    def _bordes(self, hwnd: int) -> tuple[int, int]:
        hwnd = wintypes.HWND(hwnd)
        try:
            dpi = self._user32.GetDpiForWindow(hwnd)
            medir = lambda m: self._user32.GetSystemMetricsForDpi(m, dpi)  # noqa: E731
        except AttributeError:
            medir = self._user32.GetSystemMetrics
        relleno = medir(_SM_CXPADDEDBORDER)
        return medir(_SM_CXFRAME) + relleno, medir(_SM_CYFRAME) + relleno

    def evento(self, mensaje) -> int | None:
        """Atiende un mensaje de Windows; devuelve el resultado, o None para que siga Qt."""
        if not self.activo:
            return None
        msg = wintypes.MSG.from_address(int(mensaje))
        if msg.message == _WM_NCCALCSIZE and msg.wParam:
            rect = wintypes.RECT.from_address(msg.lParam)     # rgrc[0] de NCCALCSIZE_PARAMS
            bx, by = self._bordes(msg.hWnd)
            rect.left += bx
            rect.right -= bx
            rect.bottom -= by
            if self.ventana.isMaximized():
                rect.top += by                                  # maximizada, Windows saca el marco de la pantalla
            return 0
        if msg.message == _WM_NCHITTEST:
            nativo = self._user32.DefWindowProcW(msg.hWnd, msg.message, msg.wParam, msg.lParam)
            if nativo != _HTCLIENT:
                return nativo                                  # bordes izquierdo, derecho e inferior
            x = ctypes.c_short(msg.lParam & 0xFFFF).value
            y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            ventana_rect = wintypes.RECT()
            self._user32.GetWindowRect(wintypes.HWND(msg.hWnd), ctypes.byref(ventana_rect))
            bx, by = self._bordes(msg.hWnd)
            if not self.ventana.isMaximized() and y < ventana_rect.top + by:
                if x < ventana_rect.left + 2 * bx:
                    return _HTTOPLEFT
                if x >= ventana_rect.right - 2 * bx:
                    return _HTTOPRIGHT
                return _HTTOP
            punto = wintypes.POINT(x, y)
            self._user32.ScreenToClient(wintypes.HWND(msg.hWnd), ctypes.byref(punto))
            escala = self.ventana.devicePixelRatioF() or 1.0
            local = QPoint(round(punto.x / escala), round(punto.y / escala))
            if self.barra.zona_arrastre(self.barra.mapFrom(self.ventana, local)):
                return _HTCAPTION
        return None
