"""Identidad visual de Kapito: colores azul hielo, icono de la foca y barra de título.

La barra de título nativa de Windows 11 se colorea con DwmSetWindowAttribute
(sin perder el ajuste a media pantalla, el doble clic para maximizar, etc.).
En Windows 10 o en otros sistemas no hace nada y la barra queda como siempre.
Los PNG de ``recursos/`` se generan con ``python tools/marca.py``.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QWidget

# --- Gama de Kapito (base: azul hielo y blanco nieve) -------------------------------
PRIMARIO = "#4FAED6"      # Azul hielo: pestaña activa, bordes de los bloques, selección, foco
SECUNDARIO = "#F2F8FB"    # Blanco nieve: texto e iconos sobre fondos oscuros
TERCIARIO = "#2A7BA3"     # Azul glaciar: tiras de pestañas de los bloques
CUATERNARIO = "#0F2533"   # Azul abismo: barra de menú / título de la ventana
# Fondos de los contenidos («hielo negro»), con texto en blanco nieve
HIELO_NEGRO = "#0E151B"   # fondo de la ventana y de los bloques
HIELO_NEGRO_2 = "#16212A" # campos, listas y tablas
HIELO_NEGRO_3 = "#1E2C37" # botones y cabeceras
TINTA = "#123B4F"         # texto sobre el azul hielo (pestaña activa, botones primarios)

# Nombres anteriores (los usan otras partes de la app)
HIELO_50 = "#EAF7FC"
HIELO_200 = "#BFE7F6"
HIELO_400 = "#8FD3EE"
HIELO_600 = PRIMARIO
HIELO_700 = TERCIARIO
HIELO_800 = TERCIARIO

# Pestañas de toda la ventana: la activa, en el azul de las barras de bloque.
ESTILO_PESTANAS = f"""
QTabBar::tab {{
    padding: 5px 14px; margin-right: 2px;
    border: 1px solid palette(mid); border-bottom: none;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
    background: palette(button); color: palette(button-text);
}}
QTabBar::tab:!selected:hover {{ background: rgba(79, 174, 214, 0.28); }}
QTabBar::tab:selected {{ background: {HIELO_600}; color: {TINTA}; font-weight: bold; border-color: {HIELO_600}; }}
"""

RECURSOS = Path(__file__).resolve().parents[1] / "recursos"
ID_APP_WINDOWS = "HIIberia.Kapito"

# Atributos de DwmSetWindowAttribute (Windows 11, build 22000+)
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20   # 1 = botones minimizar/maximizar/cerrar en blanco
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_PROPIEDAD = "kapito_barra_coloreada"


def _colorref(hexadecimal: str) -> int:
    """'#RRGGBB' -> COLORREF de Windows (0x00BBGGRR)."""
    r, g, b = (int(hexadecimal[i:i + 2], 16) for i in (1, 3, 5))
    return (b << 16) | (g << 8) | r


def icono_app() -> QIcon:
    icono = QIcon()
    for png in sorted(RECURSOS.glob("kapito_[0-9]*.png")):
        icono.addFile(str(png))
    return icono


def pixmap_foca(alto: int = 160) -> QPixmap:
    pm = QPixmap(str(RECURSOS / "kapito_foca.png"))
    return pm.scaledToHeight(alto, Qt.TransformationMode.SmoothTransformation) if not pm.isNull() else pm


def fijar_id_app() -> None:
    """Agrupa la app con su propio icono en la barra de tareas (también al lanzarla con python)."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_APP_WINDOWS)
        except (AttributeError, OSError):
            pass


def colorear_barra(ventana: QWidget, fondo: str = CUATERNARIO, texto: str = "#FFFFFF",
                   borde: str = CUATERNARIO) -> bool:
    """Pinta la barra de título nativa. Devuelve True si Windows lo ha aceptado.

    Windows no deja cambiar el fondo de los botones minimizar/maximizar/cerrar;
    con el modo oscuro de la barra los pinta en blanco, que se ven sobre el azul."""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return False
    try:
        hwnd = ctypes.c_void_p(int(ventana.winId()))
        dwm = ctypes.windll.dwmapi
        oscuro = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, ctypes.c_uint(_DWMWA_USE_IMMERSIVE_DARK_MODE),
                                  ctypes.byref(oscuro), ctypes.sizeof(oscuro))
        resultados = []
        for atributo, color in ((_DWMWA_CAPTION_COLOR, fondo), (_DWMWA_TEXT_COLOR, texto),
                                (_DWMWA_BORDER_COLOR, borde)):
            valor = ctypes.c_uint(_colorref(color))
            resultados.append(dwm.DwmSetWindowAttribute(hwnd, ctypes.c_uint(atributo),
                                                        ctypes.byref(valor), ctypes.sizeof(valor)))
    except (AttributeError, OSError, ValueError) as e:
        logging.info("No se puede colorear la barra de título: %s", e)
        return False
    return resultados[0] == 0


class ColoreadorBarras(QObject):
    """Filtro de eventos: colorea la barra de cada ventana (principal, diálogos, avisos) al mostrarse."""

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:
        if (evento.type() == QEvent.Type.Show and isinstance(objeto, QWidget) and objeto.isWindow()
                and not objeto.property(_PROPIEDAD)
                and not objeto.windowFlags() & Qt.WindowType.FramelessWindowHint
                and objeto.windowType() in (Qt.WindowType.Window, Qt.WindowType.Dialog)):
            objeto.setProperty(_PROPIEDAD, colorear_barra(objeto))
        return False


def paleta_kapito() -> QPalette:
    """Contenidos en «hielo negro» con texto blanco nieve, igual con el tema claro u oscuro de Windows."""
    p = QPalette()
    R = QPalette.ColorRole
    colores = {
        R.Window: HIELO_NEGRO, R.WindowText: SECUNDARIO, R.Base: HIELO_NEGRO_2,
        R.AlternateBase: "#1A2630", R.Text: SECUNDARIO, R.Button: HIELO_NEGRO_3,
        R.ButtonText: SECUNDARIO, R.BrightText: "#FFFFFF", R.Highlight: PRIMARIO,
        R.HighlightedText: TINTA, R.ToolTipBase: CUATERNARIO, R.ToolTipText: SECUNDARIO,
        R.PlaceholderText: "#7E95A5", R.Link: PRIMARIO, R.LinkVisited: HIELO_400,
        R.Light: "#3A4F5E", R.Midlight: "#2A3B48", R.Mid: "#24333F", R.Dark: "#0A1015",
        R.Shadow: "#000000",
    }
    for rol, color in colores.items():
        p.setColor(rol, QColor(color))
    desactivado = QPalette.ColorGroup.Disabled
    for rol in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(desactivado, rol, QColor("#6C7F8C"))
    p.setColor(desactivado, R.Button, QColor("#18232C"))
    return p


def aplicar_marca(app) -> ColoreadorBarras:
    """Icono de la app, paleta de colores y barras de título en azul para todas las ventanas."""
    fijar_id_app()
    app.setWindowIcon(icono_app())
    app.setPalette(paleta_kapito())
    coloreador = ColoreadorBarras(app)
    app.installEventFilter(coloreador)
    return coloreador
