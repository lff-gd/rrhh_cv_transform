"""Editor de plantillas: reglas propias de cada plantilla Word (Kapito › Plantillas).

Se pueden tener varias plantillas abiertas a la vez, cada una en su pestaña. En cada una, a la
izquierda la edición (lo que «programamos») y a la derecha la vista previa (el resultado):
- Cabecera y pie: los textos de la cabecera y del pie (también el del margen); los logos se conservan.
- Márgenes: superior, inferior, izquierdo, derecho y distancia de cabecera y pie, en cm.
- Cuerpo: qué secciones salen y cómo (Secciones, Idiomas, Formato, Experiencia y YAML).

Las reglas dicen cómo se pasa la información del CV original al documento
convertido con esa plantilla: qué secciones salen y en qué orden, con qué
títulos, cómo se rellena la tabla de idiomas (p. ej. «Nativo» -> C2 en
Comprensión, Expresión Oral y Expresión Escrita), nombre completo o iniciales…

Se guardan junto a la plantilla (P_x.docx -> P_x.reglas.yaml) y solo con lo que
cambia respecto a las reglas generales. A la derecha, la vista previa del
resultado, rellenada con un CV de ejemplo inventado (nunca el de un candidato).
"""

from __future__ import annotations

import base64
import copy
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QFontComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cv_transform.ejemplo import cv_de_ejemplo
from cv_transform.generador_hi import CAMPOS_NIVEL, SECCIONES_SALIDA, GeneradorHI
from cv_transform.documento import Estructura, Linea, leer_estructura
from cv_transform.reglas import fusionar, leer_fichero_reglas

from ..config import Configuracion
from ..espacios import Espacios, ruta_reglas
from .conversor import PREFIJO_TEMPORAL
from .pdf_word import ConversorPdf
from .capas import CapaFlujo
from .iconos import icono_bloque, icono_doc_accion, icono_editor, icono_ojo
from .visor import VisorDocumento


def _texto(html: str) -> QLabel:
    etiqueta = QLabel(html)
    etiqueta.setWordWrap(True)
    return etiqueta

NOMBRES_SECCION = {"perfil": "Perfil", "experiencia": "Experiencia", "proyectos": "Proyectos",
                   "formacion": "Formación y cursos",
                   "idiomas": "Idiomas", "competencias": "Skills"}
NOMBRES_CAMPO = {"comprension": "Comprensión", "expresion_oral": "Expresión oral",
                 "expresion_escrita": "Expresión escrita"}
NIVELES_MCER = ("A1", "A2", "B1", "B2", "C1", "C2")
RETARDO_PREVIA_MS = 900


# ============================================================ diccionarios
def leer(datos: dict[str, Any], ruta: str, defecto: Any = None) -> Any:
    for clave in ruta.split("."):
        if not isinstance(datos, dict) or clave not in datos:
            return defecto
        datos = datos[clave]
    return datos


def poner(datos: dict[str, Any], ruta: str, valor: Any) -> None:
    claves = ruta.split(".")
    for clave in claves[:-1]:
        datos = datos.setdefault(clave, {})
    datos[claves[-1]] = valor


def quitar(datos: dict[str, Any], ruta: str) -> None:
    """Borra la clave y los diccionarios que queden vacíos por encima."""
    claves = ruta.split(".")
    pila = [datos]
    for clave in claves[:-1]:
        if not isinstance(pila[-1].get(clave), dict):
            return
        pila.append(pila[-1][clave])
    pila[-1].pop(claves[-1], None)
    for nivel in range(len(claves) - 1, 0, -1):
        if not pila[nivel]:
            pila[nivel - 1].pop(claves[nivel - 1], None)


def _boton_icono(icono, ayuda: str) -> QToolButton:
    b = QToolButton()
    b.setIcon(icono)
    b.setIconSize(QSize(22, 22))
    b.setToolTip(ayuda)
    b.setAutoRaise(True)
    return b


CM_A_PUNTOS = 72 / 2.54


def _formato_imagen(datos: bytes) -> str:
    if datos[:4] == b"\xd7\xcd\xc6\x9a" or datos[:2] in (b"\x01\x00", b"\x02\x00") and datos[40:44] != b" EMF":
        return "WMF"
    if datos[40:44] == b" EMF":
        return "EMF"
    return "IMAGEN"


ESTILO_SELECTOR = ("QToolButton { padding: 3px 10px; border: 1px solid #3A5568; border-radius: 4px; }"
                   "QToolButton:checked { background: #2A7BA3; color: white; font-weight: bold;"
                   " border-color: #4FAED6; }"
                   "QToolButton:hover:!checked { background: #263A48; }")


SECCIONES_CONTENIDO = (("texto", "Textos"), ("tabla", "Tablas"), ("imagen", "Imágenes"))


def _marca_origen(original: bool) -> QLabel:
    """Cuadradito: hielo, elemento original de la plantilla; blanco, elemento nuevo."""
    marca = QLabel()
    marca.setFixedSize(14, 14)
    marca.setStyleSheet(f"background: {'#1E90FF' if original else '#FFFFFF'}; border: 1px solid #3A5568;"
                        " border-radius: 2px;")
    marca.setToolTip("Original de la plantilla" if original else "Nuevo (añadido en el editor)")
    return marca


_CapaFlujo = CapaFlujo


def _boton_accion(tipo: str, ayuda: str, marcable: bool = False) -> QToolButton:
    """Seleccionar (✓), Ver (ojo) o Editar (lápiz), debajo de cada imagen."""
    boton = QToolButton()
    boton.setIcon(icono_ojo() if tipo == "ver" else icono_editor("editar" if tipo == "editar" else "marcar"))
    boton.setIconSize(QSize(15, 15))
    boton.setFixedSize(26, 24)
    boton.setToolTip(ayuda)
    boton.setCheckable(marcable)
    boton.setCursor(Qt.CursorShape.PointingHandCursor)
    boton.setStyleSheet("QToolButton { border: 1px solid #3A5568; border-radius: 4px; background: #0E151B; }"
                        "QToolButton:hover { border-color: #4FAED6; }"
                        "QToolButton:checked { background: #2A7BA3; border-color: #6CD4FF; }")
    return boton


def _tarjeta_imagen(datos: bytes, ayuda: str, marca: QLabel, seleccionar: QToolButton,
                    ver: Callable[[], None], editar: Callable[[], None] | None) -> tuple[QWidget, QToolButton]:
    """Tarjeta cuadrada de una imagen: la miniatura, su marca de origen centrada en la esquina de arriba
    a la derecha y, debajo, Seleccionar · Ver · Editar."""
    tarjeta = QFrame()
    tarjeta.setObjectName("fila_elemento")
    tarjeta.setFixedSize(96, 112)
    miniatura = _miniatura(datos, ver, ayuda, lado=80)
    miniatura.setParent(tarjeta)
    miniatura.move(8, 6)
    marca.setParent(tarjeta)
    marca.move(8 + 80 - 7, 6 - 7)                     # centrada en la esquina de arriba a la derecha
    marca.raise_()
    acciones = QWidget(tarjeta)
    capa = QHBoxLayout(acciones)
    capa.setContentsMargins(0, 0, 0, 0)
    capa.setSpacing(2)
    boton_ver = _boton_accion("ver", "Ver la imagen")
    boton_ver.clicked.connect(lambda _=False: ver())
    boton_editar = _boton_accion("editar", "Editar: cambiarla o volver a la original")
    if editar is not None:
        boton_editar.clicked.connect(lambda _=False: editar())
    else:
        boton_editar.setEnabled(False)
    for b in (seleccionar, boton_ver, boton_editar):
        capa.addWidget(b)
    acciones.adjustSize()
    acciones.move((96 - acciones.width()) // 2, 6 + 80 + 2)
    return tarjeta, miniatura


def _tarjeta(miniatura: QToolButton, marca: QLabel, casilla: QCheckBox) -> QWidget:
    """La miniatura con su marca de origen en la esquina de arriba a la derecha y su casilla en el
    centro del borde de abajo."""
    tarjeta = QWidget()
    tarjeta.setFixedSize(60, 64)
    miniatura.setParent(tarjeta)
    miniatura.move(4, 5)
    marca.setParent(tarjeta)
    marca.move(4 + 48 - 7, 5 - 5)
    casilla.setParent(tarjeta)
    casilla.setFixedSize(14, 14)
    casilla.move(4 + 24 - 7, 5 + 48 - 7)              # centrada sobre el borde de abajo
    marca.raise_()
    casilla.raise_()
    return tarjeta


ESTILO_CASILLA = ("QCheckBox { background: transparent; spacing: 0; }"
                  "QCheckBox::indicator { width: 10px; height: 10px; border: 2px solid white; border-radius: 7px;"
                  " background: #0E151B; }"
                  "QCheckBox::indicator:checked { background: #6CD4FF; border: 2px solid #E6F8FF; }"
                  "QCheckBox::indicator:hover { border-color: #6CD4FF; }")

ESTILO_MINIATURA = ("QToolButton {{ background: white; border: {borde}; border-radius: 4px; }}"
                    "QToolButton:hover {{ border-color: #4FAED6; }}")


def _iluminar(miniatura: QToolButton, elegida: bool) -> None:
    """Borde de la miniatura: iluminado (color activo) si está seleccionada."""
    if miniatura.text():                 # (sin imagen que mostrar: su estilo propio)
        return
    miniatura.setStyleSheet(ESTILO_MINIATURA.format(borde="3px solid #4FAED6" if elegida else "1px solid #3A5568"))


def _con_marca(formulario: QFormLayout, marca: QLabel, fila: QWidget) -> None:
    """La fila con su marca de origen delante, centrada en vertical."""
    fila.layout().insertWidget(0, marca, 0, Qt.AlignmentFlag.AlignVCenter)
    fila.layout().insertSpacing(1, 6)
    formulario.addRow(fila)


def _miniatura(datos: bytes, al_pulsar: Callable[[], None], ayuda: str, lado: int = 48) -> QToolButton:
    """Miniatura cuadrada de una imagen; al pulsarla, ``al_pulsar``."""
    boton = QToolButton()
    boton.setFixedSize(lado, lado)
    boton.setIconSize(QSize(lado - 6, lado - 6))
    boton.setCursor(Qt.CursorShape.PointingHandCursor)
    boton.setStyleSheet(ESTILO_MINIATURA.format(borde="1px solid #3A5568"))
    imagen = QPixmap()
    if datos and imagen.loadFromData(datos):
        cuadro = QPixmap(84, 84)
        cuadro.fill(Qt.GlobalColor.white)
        from PySide6.QtGui import QPainter

        escalada = imagen.scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p = QPainter(cuadro)
        p.drawPixmap((84 - escalada.width()) // 2, (84 - escalada.height()) // 2, escalada)
        p.end()
        boton.setIcon(QIcon(cuadro))
        boton.setToolTip(f"{ayuda}: pulsa para verla y cambiarla")
    else:   # p. ej. EMF/WMF de Office: Qt no la dibuja, pero se puede cambiar igual
        formato = _formato_imagen(datos or b"")
        boton.setText(formato)
        boton.setStyleSheet("QToolButton { border: 1px dashed #8FA3B0; border-radius: 4px; color: #9FB3C1;"
                            " font-size: 7pt; font-weight: bold; }")
        boton.setToolTip(f"Imagen en formato {formato}: no se puede previsualizar aquí (sí en la vista "
                         "previa), pero se puede cambiar. Pulsa para cambiarla.")
    boton.clicked.connect(lambda _=False: al_pulsar())
    return boton


class DialogoImagen(QDialog):
    """Ver una imagen en grande y cambiarla (o volver a la original)."""

    def __init__(self, datos: bytes, cambiada: bool, original: bool, parent: QWidget | None = None,
                 solo_ver: bool = False, alto: float | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Imagen")
        self._accion = ""
        self.alto = alto
        vista = QLabel()
        vista.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vista.setMinimumSize(320, 200)
        vista.setStyleSheet("background: white; border: 1px solid #3A5568;")
        imagen = QPixmap()
        if datos and imagen.loadFromData(datos):
            vista.setPixmap(imagen.scaled(480, 320, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation)
                            if imagen.width() > 480 or imagen.height() > 320 else imagen)
            detalle = f"{imagen.width()} × {imagen.height()} px"
        else:
            vista.setText(f"Imagen en formato {_formato_imagen(datos or b'')}: no se puede mostrar aquí")
            vista.setStyleSheet("color: #333; background: white;")
            detalle = ""
        origen = ("Imagen cambiada (la de la plantilla se puede recuperar)" if cambiada else
                  "Imagen original de la plantilla" if original else "Imagen nueva")
        botones = QDialogButtonBox()
        cerrar = botones.addButton("Cerrar", QDialogButtonBox.ButtonRole.RejectRole)
        cerrar.setDefault(True)
        if not solo_ver:
            cambiar = botones.addButton("Cambiar…", QDialogButtonBox.ButtonRole.ActionRole)
            cambiar.setToolTip("Poner otra imagen (PNG o JPG); conserva el alto del recuadro y su proporción")
            cambiar.clicked.connect(lambda: self._elegir("cambiar"))
        if cambiada and not solo_ver:
            volver = botones.addButton("Volver a la original", QDialogButtonBox.ButtonRole.ResetRole)
            volver.clicked.connect(lambda: self._elegir("original"))
        botones.rejected.connect(self.reject)
        capa = QVBoxLayout(self)
        capa.addWidget(vista, 1)
        capa.addWidget(QLabel(origen + (f" · {detalle}" if detalle else "")))
        if alto is not None and not solo_ver:          # imagen nueva: su alto en el documento
            fila_alto = QHBoxLayout()
            fila_alto.addWidget(QLabel("Alto en el documento"))
            caja_alto = QDoubleSpinBox()
            caja_alto.setRange(0.2, 10.0)
            caja_alto.setSingleStep(0.1)
            caja_alto.setSuffix(" cm")
            caja_alto.setValue(alto)
            caja_alto.setToolTip("El ancho sigue la proporción de la imagen")
            caja_alto.valueChanged.connect(lambda v: setattr(self, "alto", v))
            fila_alto.addWidget(caja_alto)
            fila_alto.addStretch(1)
            capa.addLayout(fila_alto)
        capa.addWidget(botones)

    def _elegir(self, accion: str) -> None:
        self._accion = accion
        self.accept()

    def pedir(self) -> str:
        """Muestra la ventana; devuelve "cambiar", "original" o "" (cerrada)."""
        self.exec()
        return self._accion


class DialogoFormato(QDialog):
    """Formato de un texto de la cabecera, el pie o los laterales."""

    def __init__(self, formato: dict[str, Any], original: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Formato del texto")
        self._original = original
        self.fuente = QFontComboBox()
        # Al escribir, la lista se reduce a las fuentes que empiezan por lo escrito («t» → Tahoma, Times…)
        self.fuente.setEditable(True)
        self.fuente.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        buscador = self.fuente.completer()
        buscador.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        buscador.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        buscador.setCompletionMode(buscador.CompletionMode.PopupCompletion)
        self.tamano = QDoubleSpinBox()
        self.tamano.setRange(4, 96)
        self.tamano.setSingleStep(0.5)
        self.tamano.setSuffix(" pt")
        self.btn_color = QPushButton()
        self.btn_color.clicked.connect(self._elegir_color)
        # Estilo: N (negrita), C (cursiva), S (subrayado)
        def boton_estilo(letra: str, ayuda: str, css: str) -> QToolButton:
            b = QToolButton()
            b.setText(letra)
            b.setToolTip(ayuda)
            b.setCheckable(True)
            b.setFixedSize(34, 30)
            b.setStyleSheet(f"QToolButton {{ font-size: 12pt; {css} border: 1px solid #3A5568; border-radius: 4px; }}"
                            "QToolButton:checked { background: #2A7BA3; border-color: #6CD4FF; color: white; }")
            return b
        self.negrita = boton_estilo("N", "Negrita", "font-weight: 900;")
        self.cursiva = boton_estilo("C", "Cursiva", "font-style: italic; font-family: Georgia;")
        self.subrayado = boton_estilo("S", "Subrayado", "text-decoration: underline;")
        # Alineación: izquierda, centro, derecha, justificado (uno a la vez)
        self.botones_alineacion: dict[str, QToolButton] = {}
        excluyentes = QButtonGroup(self)
        for clave, nombre in (("izquierda", "Izquierda"), ("centro", "Centrada"), ("derecha", "Derecha"),
                              ("justificado", "Justificada")):
            b = QToolButton()
            b.setIcon(icono_editor(f"alin_{clave}"))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(nombre)
            b.setCheckable(True)
            b.setFixedSize(34, 30)
            b.setStyleSheet("QToolButton { border: 1px solid #3A5568; border-radius: 4px; }"
                            "QToolButton:checked { background: #2A7BA3; border-color: #6CD4FF; }")
            excluyentes.addButton(b)
            self.botones_alineacion[clave] = b
        self.muestra = QLabel("Texto de muestra · 123")
        self.muestra.setMinimumHeight(48)
        self.muestra.setStyleSheet("background: white; padding: 6px;")
        formulario = QFormLayout()
        formulario.addRow("Fuente", self.fuente)
        formulario.addRow("Tamaño", self.tamano)
        formulario.addRow("Color", self.btn_color)
        estilo = QHBoxLayout()
        estilo.setSpacing(4)
        for b in (self.negrita, self.cursiva, self.subrayado):
            estilo.addWidget(b)
        estilo.addStretch(1)
        formulario.addRow("Estilo", estilo)
        alineacion = QHBoxLayout()
        alineacion.setSpacing(4)
        for b in self.botones_alineacion.values():
            alineacion.addWidget(b)
        alineacion.addStretch(1)
        formulario.addRow("Alineación", alineacion)
        formulario.addRow(self.muestra)
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        original_btn = botones.addButton("Volver al original", QDialogButtonBox.ButtonRole.ResetRole)
        original_btn.clicked.connect(lambda: self._poner(self._original))
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        capa = QVBoxLayout(self)
        capa.addLayout(formulario)
        capa.addWidget(botones)
        for senal in (self.fuente.currentFontChanged, self.tamano.valueChanged, self.negrita.toggled,
                      self.cursiva.toggled, self.subrayado.toggled, excluyentes.buttonToggled):
            senal.connect(lambda *_a: self._muestra())
        self._poner(formato)
        self._familia_inicial = self.fuente.currentFont().family()

    def _poner(self, f: dict[str, Any]) -> None:
        from PySide6.QtGui import QFont

        self._color = str(f.get("color") or "#000000")
        if f.get("fuente"):
            self.fuente.setCurrentFont(QFont(str(f["fuente"])))
        self.tamano.setValue(float(f.get("tamano") or 10))
        self.negrita.setChecked(bool(f.get("negrita")))
        self.cursiva.setChecked(bool(f.get("cursiva")))
        self.subrayado.setChecked(bool(f.get("subrayado")))
        self.botones_alineacion.get(f.get("alineacion") or "izquierda", self.botones_alineacion["izquierda"]).setChecked(True)
        self._muestra()

    def _elegir_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._color), self, "Color del texto")
        if color.isValid():
            self._color = color.name().upper()
            self._muestra()

    def _muestra(self) -> None:
        self.btn_color.setText(self._color)
        self.btn_color.setStyleSheet(f"QPushButton {{ background: {self._color}; color: "
                                     f"{'white' if QColor(self._color).lightness() < 128 else 'black'}; }}")
        fuente = self.fuente.currentFont()
        fuente.setPointSizeF(self.tamano.value())
        fuente.setBold(self.negrita.isChecked())
        fuente.setItalic(self.cursiva.isChecked())
        fuente.setUnderline(self.subrayado.isChecked())
        self.muestra.setFont(fuente)
        alinear = {"izquierda": Qt.AlignmentFlag.AlignLeft, "centro": Qt.AlignmentFlag.AlignHCenter,
                   "derecha": Qt.AlignmentFlag.AlignRight, "justificado": Qt.AlignmentFlag.AlignJustify}
        self.muestra.setAlignment(alinear[self.alineacion_elegida()] | Qt.AlignmentFlag.AlignVCenter)
        self.muestra.setStyleSheet(f"background: white; padding: 6px; color: {self._color};")

    def formato(self) -> dict[str, Any]:
        familia = self.fuente.currentFont().family()
        if not self._original.get("fuente") and familia == self._familia_inicial:
            familia = ""                       # (la del tema: no se toca si no se cambia)
        return {"fuente": familia, "tamano": round(self.tamano.value(), 1),
                "color": self._color.upper(), "negrita": self.negrita.isChecked(),
                "cursiva": self.cursiva.isChecked(), "subrayado": self.subrayado.isChecked(),
                "alineacion": self.alineacion_elegida()}

    def alineacion_elegida(self) -> str:
        return next((k for k, b in self.botones_alineacion.items() if b.isChecked()), "izquierda")


class _BotonZona(QToolButton):
    """Una zona de Márgenes (se pueden marcar varias): marcada o con el ratón encima, icono y
    nombre; si no, solo el icono."""

    def __init__(self, icono, titulo: str) -> None:
        super().__init__()
        self.titulo = titulo
        self.setIcon(icono)
        self.setIconSize(QSize(16, 16))
        self.setCheckable(True)
        self.setToolTip(titulo)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setStyleSheet("QToolButton { padding: 4px 8px; border: 1px solid #3A5568; border-radius: 4px; }"
                           "QToolButton:checked { background: #2A7BA3; color: white; font-weight: bold;"
                           " border-color: #4FAED6; }"
                           "QToolButton:hover:!checked { background: #263A48; }")
        self.toggled.connect(lambda _m: self.actualizar())
        self.actualizar()

    def actualizar(self, encima: bool = False) -> None:
        self.setText(self.titulo if self.isChecked() or encima else "")

    def enterEvent(self, evento) -> None:
        self.actualizar(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:
        self.actualizar()
        super().leaveEvent(evento)


def _normal(texto: str) -> str:
    return " ".join(texto.split()).lower()


def zonas_documento(pdf, margenes: dict[str, float], parte: str,
                    elemento: tuple | None = None) -> list[tuple]:
    """Recuadros de una parte del documento en la vista previa (pymupdf): su zona general
    («zona», en naranja) y lo que hay dentro (imágenes, textos, líneas), en amarillo.

    ``parte``: "cuerpo", "cabecera", "laterales" o "pie". Con ``elemento`` solo ese:
    ("margen", clave) · ("texto", parte, texto) · ("imagen", parte, n)."""
    if parte == "margenes" and elemento is None:          # todo el borde: cabecera, laterales y pie
        return [z for p in ("cabecera", "laterales", "pie") for z in zonas_documento(pdf, margenes, p)]
    nombres = {"cabecera": "Cabecera", "pie": "Pie de página", "cuerpo": "Cuerpo", "laterales": "Margen lateral"}
    zonas = []
    for n_pagina, pagina in enumerate(pdf):
        if n_pagina >= 30:
            break
        ancho, alto = pagina.rect.width, pagina.rect.height
        m = {k: v * CM_A_PUNTOS for k, v in margenes.items()}
        sup, inf = m.get("superior", 72), m.get("inferior", 72)
        izq, der = m.get("izquierdo", 72), m.get("derecho", 72)
        cab, pie = m.get("cabecera", 36), m.get("pie", 36)

        def parte_de(x0, y0, x1, y1) -> str:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if cx < izq or cx > ancho - der:
                return "laterales"
            if cy < sup:
                return "cabecera"
            if cy > alto - inf:
                return "pie"
            return "cuerpo"

        bandas = {   # cada medida, como franja de la página
            "superior": ((izq, 0, ancho - der, sup), f"Margen superior: {margenes.get('superior', 0):.2f} cm"),
            "inferior": ((izq, alto - inf, ancho - der, alto), f"Margen inferior: {margenes.get('inferior', 0):.2f} cm"),
            "izquierdo": ((0, 0, izq, alto), f"Margen izquierdo: {margenes.get('izquierdo', 0):.2f} cm"),
            "derecho": ((ancho - der, 0, ancho, alto), f"Margen derecho: {margenes.get('derecho', 0):.2f} cm"),
            "cabecera": ((izq, 0, ancho - der, cab), f"Distancia de la cabecera al borde: {margenes.get('cabecera', 0):.2f} cm"),
            "pie": ((izq, alto - pie, ancho - der, alto), f"Distancia del pie al borde: {margenes.get('pie', 0):.2f} cm"),
        }
        generales = {
            "cabecera": [((izq, cab, ancho - der, sup), "Cabecera: se repite arriba de cada página")],
            "pie": [((izq, alto - inf, ancho - der, alto - pie), "Pie de página: se repite abajo de cada página")],
            "cuerpo": [((izq, sup, ancho - der, alto - inf), "Cuerpo: aquí va el contenido del CV")],
            "laterales": [bandas["izquierdo"], bandas["derecho"]],
        }
        # Elementos de la página: (parte, tipo, rect, texto)
        elementos, imagenes = [], {}
        for bloque in pagina.get_text("dict").get("blocks", []):
            x0, y0, x1, y1 = bloque["bbox"]
            p = parte_de(x0, y0, x1, y1)
            if bloque.get("type") == 1:
                imagenes.setdefault(p, []).append((x0, y0, x1, y1))
            else:
                texto = " ".join(s["text"] for l in bloque.get("lines", []) for s in l.get("spans", [])).strip()
                if texto:
                    elementos.append((p, "texto", (x0, y0, x1, y1), texto))
        for p, rects in imagenes.items():
            for k, r in enumerate(sorted(rects, key=lambda r: (r[1], r[0]))):
                elementos.append((p, "imagen", r, str(k)))
        for dibujo in pagina.get_drawings():
            r = dibujo.get("rect")
            if r is not None and (r.width > 20 or r.height > 20):
                elementos.append((parte_de(r.x0, r.y0, r.x1, r.y1), "linea", (r.x0, r.y0 - 1, r.x1, r.y1 + 1), ""))

        def etiqueta(p, tipo, texto):
            if tipo == "imagen":
                return f"{nombres[p]} · imagen"
            if tipo == "linea":
                return f"{nombres[p]} · línea o forma"
            return f"{nombres[p]} · texto: «{texto[:70]}»"

        if elemento is None:                        # toda la parte: su zona y lo que hay dentro
            zonas += [(n_pagina, r, t, "zona") for r, t in generales[parte]]
            zonas += [(n_pagina, r, etiqueta(p, tipo, t)) for p, tipo, r, t in elementos if p == parte]
            continue
        clase = elemento[0]
        if clase == "margen":
            r, t = bandas[elemento[1]]
            zonas.append((n_pagina, r, t, "zona"))
        elif clase == "texto":
            buscado = _normal(elemento[2])[:25]
            zonas += [(n_pagina, r, etiqueta(p, tipo, t)) for p, tipo, r, t in elementos
                      if tipo == "texto" and p == elemento[1] and buscado and buscado in _normal(t)]
        elif clase == "imagen":
            zonas += [(n_pagina, r, etiqueta(p, tipo, t)) for p, tipo, r, t in elementos
                      if tipo == "imagen" and p == elemento[1] and t == str(elemento[2])]
    return zonas


def _tabla(columnas: list[str]) -> QTableWidget:
    tabla = QTableWidget(0, len(columnas))
    tabla.setHorizontalHeaderLabels(columnas)
    tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    tabla.verticalHeader().setVisible(False)
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    return tabla


class EditorPlantilla(QWidget):
    """Una plantilla: su edición (izquierda) y su vista previa (derecha)."""

    reglas_guardadas = Signal(object)      # Path de la plantilla
    usar_en_conversor = Signal(object)     # Path de la plantilla
    estado_cambiado = Signal()             # guardada / con cambios (para el título de su pestaña)
    nueva_pedida = Signal()                # «añadir una plantilla nueva»

    def __init__(self, config: Configuracion, espacios: Callable[[], Espacios], pdf: ConversorPdf,
                 original: Callable[[], Path | None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clave = f"editor{id(self)}"     # su vista previa, entre las de otras plantillas abiertas
        self.estructura: Estructura | None = None
        self.config = config
        self._espacios = espacios
        self._original = original
        self.pdf = pdf
        self.plantilla: Path | None = None
        self.base: dict[str, Any] = {}        # reglas generales (por defecto + fichero propio)
        self.propias: dict[str, Any] = {}     # lo que cambia esta plantilla
        self.modificado = False
        self._cargando = False
        self._numero = 0
        self._temporal: Path | None = None
        pdf.listo.connect(self._pdf_listo)
        pdf.fallido.connect(self._pdf_fallido)

        # ----------------------------------------------------- barra
        # Iconos: guardar · nueva plantilla · deshacer · rehacer; y las dos acciones de reglas.
        self.btn_guardar = _boton_icono(icono_editor("guardar"), "Guardar (Ctrl+S): las reglas junto a la "
                                        "plantilla (P_x.reglas.yaml)")
        self.btn_nueva = _boton_icono(icono_editor("nueva"), "Añadir una plantilla nueva (un Word) y abrirla")
        self.btn_deshacer = _boton_icono(icono_editor("deshacer"), "Deshacer (Ctrl+Z)")
        self.btn_rehacer = _boton_icono(icono_editor("rehacer"), "Rehacer (Ctrl+Mayús+Z)")
        self.btn_general = QPushButton("Usar reglas generales")
        self.btn_general.setToolTip("Quita las reglas propias de esta plantilla (vuelve al Word tal cual)")
        self.btn_usar = QPushButton("Usar en el Conversor")
        self.btn_guardar.clicked.connect(self.guardar)
        self.btn_nueva.clicked.connect(self.nueva_pedida)
        self.btn_deshacer.clicked.connect(self.deshacer)
        self.btn_rehacer.clicked.connect(self.rehacer)
        self.btn_general.clicked.connect(self._usar_generales)
        self.btn_usar.clicked.connect(lambda: self.plantilla and self.usar_en_conversor.emit(self.plantilla))
        for atajos, accion in ((("Ctrl+Z",), self.deshacer), (("Ctrl+Shift+Z", "Ctrl+Y"), self.rehacer),
                               (("Ctrl+S",), self.guardar)):
            a = QAction(self)
            a.setShortcuts([QKeySequence(x) for x in atajos])
            a.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            a.triggered.connect(lambda _=False, f=accion: f())
            self.addAction(a)
        self.estado = QLabel()                       # (no se muestra: el «•» de la pestaña lo dice)
        botones = QHBoxLayout()
        botones.setSpacing(2)
        for b in (self.btn_guardar, self.btn_nueva, self.btn_deshacer, self.btn_rehacer):
            botones.addWidget(b)
        botones.addSpacing(8)
        botones.addWidget(self.btn_general)
        botones.addWidget(self.btn_usar)
        botones.addStretch(1)
        self.btn_descartar = self.btn_deshacer       # (nombre anterior)
        self._historial: list[dict[str, Any]] = []   # estados de las reglas propias (deshacer)
        self._posicion = -1
        self._guardado: dict[str, Any] = {}

        # ---------------------------------------------------- pestañas
        self.pestanas = QTabWidget()
        self.pestanas.addTab(self._pagina_secciones(), "Secciones")
        self.pestanas.addTab(self._pagina_idiomas(), "Idiomas")
        self.pestanas.addTab(self._pagina_formato(), "Formato")
        self.pestanas.addTab(self._pagina_experiencia(), "Experiencia")
        self.pestanas.addTab(self._pagina_avanzado(), "YAML")
        self.pestanas.setUsesScrollButtons(True)
        # Las partes del documento: el cuerpo y los márgenes (cabecera, laterales y pie).
        # Resaltar (en la vista previa): el de arriba, toda la parte; el ojo de Márgenes, la zona
        # elegida; el de cada campo, solo ese elemento. Uno a la vez.
        self._resaltar_fijos: list[tuple[QToolButton, tuple]] = []      # (botón, elemento) de las medidas
        self._resaltar_campos: list[tuple[QToolButton, tuple]] = []     # los de textos e imágenes
        self.btn_resaltar = _boton_icono(icono_editor("resaltar"), "Resaltar en la vista previa toda esta "
                                         "parte: sus zonas en naranja y lo que hay dentro en amarillo "
                                         "(pasa el ratón por un recuadro para ver qué es)")
        self.btn_resaltar.setCheckable(True)
        self.btn_resaltar.toggled.connect(lambda marcado: self._resaltado_elegido(self.btn_resaltar, marcado))
        self.partes = QTabWidget()
        self.partes.setUsesScrollButtons(True)
        for clave, titulo, pagina in (("cuerpo", "Cuerpo", self.pestanas),
                                      ("margenes", "Márgenes", self._pagina_margenes())):
            self.partes.addTab(pagina, icono_editor(clave), titulo)
        self.partes.setCurrentIndex(0)
        self.partes.setMinimumWidth(220)
        self.partes.currentChanged.connect(lambda _i: self.actualizar_resaltados())
        self.partes.setCornerWidget(self.btn_resaltar, Qt.Corner.TopRightCorner)
        izquierda = QWidget()
        capa_izquierda = QVBoxLayout(izquierda)
        capa_izquierda.setContentsMargins(0, 0, 0, 0)
        capa_izquierda.addWidget(self.partes, 1)      # (la barra de iconos es del bloque: siempre visible)

        self.visor = VisorDocumento(texto_vacio="Elige una plantilla de Kapito › Plantillas.")
        self.visor.cargado.connect(self.actualizar_resaltados)
        derecha = QWidget()
        self.capa_derecha = QVBoxLayout(derecha)
        self.capa_derecha.setContentsMargins(0, 0, 0, 0)
        self.capa_derecha.setSpacing(0)
        self.titulo_previa = QLabel()                # (sin mostrar: el nombre ya va en el visor)
        self.capa_derecha.addWidget(self.visor, 1)   # (encima, las pestañas de las plantillas abiertas)

        derecha.setMinimumWidth(180)
        self.divisor = QSplitter(Qt.Orientation.Horizontal)
        self.divisor.addWidget(izquierda)
        self.divisor.addWidget(derecha)
        self.divisor.setStretchFactor(0, 1)
        self.divisor.setStretchFactor(1, 1)
        self.divisor.setChildrenCollapsible(False)
        self._repartido = False

        capa = QVBoxLayout(self)
        capa.setContentsMargins(4, 4, 4, 4)
        capa.addWidget(self.divisor, 1)

        self._temporizador = QTimer(self, singleShot=True, interval=RETARDO_PREVIA_MS)
        self._temporizador.timeout.connect(self.actualizar_previa)
        self._botones()

    @property
    def espacios(self) -> Espacios:
        return self._espacios()

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        if not self._repartido and self.width() > 0:      # mitad formulario, mitad vista previa
            self._repartido = True
            self.divisor.setSizes([self.width() // 2, self.width() // 2])

    @property
    def efectivas(self) -> dict[str, Any]:
        return fusionar(self.base, self.propias)

    # ========================================================== páginas
    def _pagina_secciones(self) -> QWidget:
        pagina = QWidget()
        self.lista_secciones = QListWidget()
        self.lista_secciones.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.lista_secciones.setToolTip("Marca las secciones que salen; arrástralas para ordenarlas")
        self.lista_secciones.itemChanged.connect(lambda _i: self._secciones_cambiadas())
        self.lista_secciones.model().rowsMoved.connect(lambda *_a: self._secciones_cambiadas())
        self.lista_secciones.currentItemChanged.connect(lambda *_a: self._mostrar_titulo())
        self.btn_subir = QPushButton("Subir")
        self.btn_bajar = QPushButton("Bajar")
        self.btn_subir.clicked.connect(lambda: self._mover_seccion(-1))
        self.btn_bajar.clicked.connect(lambda: self._mover_seccion(1))
        self.titulo_seccion = QLineEdit()
        self.titulo_seccion.setPlaceholderText("Título de la sección en el documento")
        self.titulo_seccion.textEdited.connect(self._titulo_cambiado)
        botones = QHBoxLayout()
        botones.addWidget(self.btn_subir)
        botones.addWidget(self.btn_bajar)
        botones.addStretch(1)
        capa = QVBoxLayout(pagina)
        capa.addWidget(_texto("Qué secciones del CV salen en el documento convertido y en qué orden "
                              "(el nombre va siempre arriba):"))
        capa.addWidget(self.lista_secciones, 1)
        capa.addLayout(botones)
        formulario = QFormLayout()
        formulario.addRow("Título:", self.titulo_seccion)
        capa.addLayout(formulario)
        return pagina

    def _pagina_idiomas(self) -> QWidget:
        pagina = QWidget()
        self.cabecera_idioma = QLineEdit()
        self.cabecera_idioma.setPlaceholderText("(vacía)")
        self.cabecera_idioma.textEdited.connect(
            lambda texto: self._cambiar("salida.tabla_idiomas.cabecera_idioma", texto))
        self.tabla_columnas = _tabla(["Columna de la tabla", "Título en el documento"])
        self.tabla_columnas.setRowCount(len(CAMPOS_NIVEL))
        for fila, campo in enumerate(CAMPOS_NIVEL):
            marca = QTableWidgetItem(NOMBRES_CAMPO[campo])
            marca.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            marca.setData(Qt.ItemDataRole.UserRole, campo)
            self.tabla_columnas.setItem(fila, 0, marca)
            self.tabla_columnas.setItem(fila, 1, QTableWidgetItem(""))
        self.tabla_columnas.itemChanged.connect(lambda _i: self._columnas_cambiadas())
        self.tabla_columnas.setMaximumHeight(130)

        self.tabla_niveles = _tabla(["Texto en el CV", "Nivel (A1 … C2)"])
        self.tabla_niveles.itemChanged.connect(lambda _i: self._niveles_cambiados())
        self.tabla_renombrar = _tabla(["Idioma en el CV", "Nombre en el documento"])
        self.tabla_renombrar.itemChanged.connect(lambda _i: self._renombrar_cambiado())

        def botones(tabla: QTableWidget, al_cambiar) -> QHBoxLayout:
            fila = QHBoxLayout()
            anadir, quitar_ = QPushButton("Añadir"), QPushButton("Quitar")
            anadir.clicked.connect(lambda: (tabla.insertRow(tabla.rowCount()),
                                            tabla.setCurrentCell(tabla.rowCount() - 1, 0),
                                            tabla.editItem(tabla.item(tabla.rowCount() - 1, 0))
                                            if tabla.item(tabla.rowCount() - 1, 0) else None))
            quitar_.clicked.connect(lambda: (tabla.removeRow(tabla.currentRow())
                                             if tabla.currentRow() >= 0 else None, al_cambiar()))
            fila.addWidget(anadir)
            fila.addWidget(quitar_)
            fila.addStretch(1)
            return fila

        tabla_g = QGroupBox("Tabla de idiomas")
        capa_t = QFormLayout(tabla_g)
        capa_t.addRow("Cabecera de la columna de idiomas:", self.cabecera_idioma)
        capa_t.addRow(self.tabla_columnas)
        niveles_g = QGroupBox("Equivalencias de nivel (se aplican a todas las columnas)")
        capa_n = QVBoxLayout(niveles_g)
        capa_n.addWidget(_texto("Ej.: «Nativo» -> C2. Los niveles A1…C2 escritos en el CV se usan tal cual."))
        capa_n.addWidget(self.tabla_niveles)
        capa_n.addLayout(botones(self.tabla_niveles, self._niveles_cambiados))
        renombrar_g = QGroupBox("Nombre de los idiomas")
        capa_r = QVBoxLayout(renombrar_g)
        capa_r.addWidget(self.tabla_renombrar)
        capa_r.addLayout(botones(self.tabla_renombrar, self._renombrar_cambiado))
        capa = QVBoxLayout(pagina)
        capa.addWidget(tabla_g)
        capa.addWidget(niveles_g, 2)
        capa.addWidget(renombrar_g, 1)
        return pagina

    def _pagina_formato(self) -> QWidget:
        pagina = QWidget()
        self.nombre_iniciales = QRadioButton("Iniciales (anonimizado, p. ej. A.M.G.F)")
        self.nombre_completo = QRadioButton("Nombre completo")
        grupo = QButtonGroup(pagina)
        grupo.addButton(self.nombre_iniciales)
        grupo.addButton(self.nombre_completo)
        self.nombre_completo.toggled.connect(
            lambda c: self._cambiar("nombre.mostrar", "completo" if c else "iniciales"))
        self.btn_color = QPushButton()
        self.btn_color.clicked.connect(self._elegir_color)
        self.tamano_titulo = QSpinBox()
        self.tamano_titulo.setRange(8, 32)
        self.tamano_titulo.valueChanged.connect(lambda v: self._cambiar("salida.tamano_titulo", v))
        self.tamano_skills = QSpinBox()
        self.tamano_skills.setRange(7, 24)
        self.tamano_skills.valueChanged.connect(lambda v: self._cambiar("salida.tamano_skills", v))
        self.puesto_mayusculas = QCheckBox("Puesto en mayúsculas")
        self.puesto_mayusculas.toggled.connect(lambda v: self._cambiar("salida.puesto_en_mayusculas", v))
        capa = QFormLayout(pagina)
        capa.addRow("Nombre del candidato:", self.nombre_iniciales)
        capa.addRow("", self.nombre_completo)
        capa.addRow("Color de títulos y destacados:", self.btn_color)
        capa.addRow("Tamaño de los títulos:", self.tamano_titulo)
        capa.addRow("Tamaño de los skills:", self.tamano_skills)
        capa.addRow("", self.puesto_mayusculas)
        return pagina

    def _pagina_experiencia(self) -> QWidget:
        pagina = QWidget()
        self.ordenar = QCheckBox("Ordenar de la más reciente a la más antigua")
        self.unir = QCheckBox("Unir etapas seguidas de la misma empresa y puesto")
        self.ubicacion = QCheckBox("Si una experiencia no tiene ubicación, usar la del candidato")
        self.maximo_skills = QSpinBox()
        self.maximo_skills.setRange(0, 100)
        self.maximo_skills.setSpecialValueText("sin límite")
        for caja, ruta in ((self.ordenar, "experiencia.ordenar_por_fecha"),
                           (self.unir, "experiencia.unir_misma_empresa_y_puesto"),
                           (self.ubicacion, "experiencia.ubicacion_del_candidato")):
            caja.toggled.connect(lambda v, r=ruta: self._cambiar(r, v))
        self.maximo_skills.valueChanged.connect(lambda v: self._cambiar("competencias.maximo", v))
        capa = QFormLayout(pagina)
        capa.addRow(QLabel("<b>Experiencia</b>"))
        capa.addRow(self.ordenar)
        capa.addRow(self.unir)
        capa.addRow(self.ubicacion)
        capa.addRow(QLabel("<b>Skills</b>"))
        capa.addRow("Máximo de líneas:", self.maximo_skills)
        return pagina

    ZONAS_MARGEN = (("cabecera", "Cabecera", ("superior", "cabecera")),
                    ("laterales", "Laterales", ("izquierdo", "derecho")),
                    ("pie", "Pie de página", ("inferior", "pie")))
    NOMBRE_MEDIDA = {"superior": "Margen", "cabecera": "Borde",
                     "izquierdo": "Izquierdo", "derecho": "Derecho",
                     "inferior": "Margen", "pie": "Borde"}
    AYUDA_MEDIDA = {"superior": "Margen superior: dónde empieza el cuerpo",
                    "cabecera": "Distancia de la cabecera al borde de arriba",
                    "izquierdo": "Margen izquierdo", "derecho": "Margen derecho",
                    "inferior": "Margen inferior: dónde acaba el cuerpo",
                    "pie": "Distancia del pie al borde de abajo"}

    def _pagina_margenes(self) -> QWidget:
        """Márgenes: el ojo (ver la zona elegida) y Cabecera · Laterales · Pie de página."""
        self.cuadros_zona: dict[str, tuple[QVBoxLayout, QWidget]] = {}
        self.campos_cabecera: dict[tuple[str, int], QLineEdit] = {}
        self._restablecer: list[tuple[QToolButton, Callable[[], bool]]] = []
        self.margenes: dict[str, QDoubleSpinBox] = {}
        self.btn_restablecer_margen: dict[str, QToolButton] = {}
        self._separadores: dict[str, QFrame] = {}
        self._selectores: dict[str, tuple[QHBoxLayout, QWidget]] = {}
        # Zonas de selección múltiple (al menos una): las marcadas se ven una debajo de otra.
        # Sin marcar (y sin el ratón encima), solo el icono: así queda sitio para el editor.
        self.btn_ojo = _boton_icono(icono_ojo(), "Ver en la vista previa las zonas elegidas (en naranja) y "
                                    "lo que hay dentro (en amarillo)")
        self.btn_ojo.setCheckable(True)
        self.btn_ojo.toggled.connect(lambda marcado: self._resaltado_elegido(self.btn_ojo, marcado))
        barra = QHBoxLayout()
        barra.setSpacing(4)
        barra.addWidget(self.btn_ojo)
        self.btn_zona: dict[str, _BotonZona] = {}
        self.paginas_zona: dict[str, QWidget] = {}
        contenido = QWidget()
        capa_contenido = QVBoxLayout(contenido)
        capa_contenido.setContentsMargins(0, 0, 0, 0)
        for zona, titulo, _medidas in self.ZONAS_MARGEN:
            numero = [z for z, _t, _m in self.ZONAS_MARGEN].index(zona) + 1
            boton = _BotonZona(icono_editor(zona), f"{numero} · {titulo}")
            boton.setChecked(zona == "cabecera")
            boton.toggled.connect(lambda marcado, z=zona: self._zona_marcada(z, marcado))
            barra.addWidget(boton)
            self.btn_zona[zona] = boton
            pagina_zona = self.paginas_zona[zona] = self._pagina_zona(zona)
            pagina_zona.setVisible(zona == "cabecera")
            capa_contenido.addWidget(pagina_zona)
        barra.addStretch(1)
        capa_contenido.addStretch(1)
        self._colocar_separadores()
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QFrame.Shape.NoFrame)
        desplazable.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        contenido.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)   # al ancho del panel
        desplazable.setWidget(contenido)
        pagina = QWidget()
        capa = QVBoxLayout(pagina)
        capa.setContentsMargins(0, 4, 0, 0)
        capa.addLayout(barra)
        capa.addWidget(desplazable, 1)
        return pagina

    def zonas_elegidas(self) -> list[str]:
        return [z for z, _t, _m in self.ZONAS_MARGEN if self.btn_zona[z].isChecked()]

    def _zona_marcada(self, zona: str, marcado: bool) -> None:
        if not marcado and not self.zonas_elegidas():      # siempre al menos una
            boton = self.btn_zona[zona]
            boton.blockSignals(True)
            boton.setChecked(True)
            boton.blockSignals(False)
            boton.actualizar()
            return
        self.paginas_zona[zona].setVisible(marcado)
        self._colocar_separadores()
        self.actualizar_resaltados()

    def _pagina_zona(self, zona: str) -> QWidget:
        """Cabecera, laterales o pie: sus medidas y sus textos e imágenes (estos, al cargar)."""
        pagina = QWidget()
        capa = QVBoxLayout(pagina)
        # Separador con el bloque de arriba (el primero a la vista no lo lleva)
        separador = QFrame()
        separador.setFixedHeight(2)
        separador.setStyleSheet("background: #3A5568; border: none;")
        capa.addWidget(separador)
        self._separadores[zona] = separador
        # Título y, a su derecha, «Primera página | Páginas restantes» (al cargar, si hace falta)
        numero = [z for z, _t, _m in self.ZONAS_MARGEN].index(zona) + 1
        titulo = QLabel(f"{numero} · {dict((z, t) for z, t, _m in self.ZONAS_MARGEN)[zona]}")
        titulo.setStyleSheet("font-size: 13pt; font-weight: bold; color: #4FAED6;")
        fila_titulo = QHBoxLayout()
        fila_titulo.addWidget(titulo)
        fila_titulo.addSpacing(12)
        selector = QWidget()
        QHBoxLayout(selector).setContentsMargins(0, 0, 0, 0)
        fila_titulo.addWidget(selector)
        fila_titulo.addStretch(1)
        self._selectores[zona] = (fila_titulo, selector)
        capa.addLayout(fila_titulo)
        explicacion = {"cabecera": "Lo que se repite arriba de cada página.",
                       "laterales": "Los márgenes izquierdo y derecho y lo que va escrito en ellos.",
                       "pie": "Lo que se repite abajo de cada página."}[zona]
        capa.addWidget(_texto(explicacion + " Cada campo tiene su rotulador (resaltarlo en la vista "
                              "previa) y un botón para volver al original."))
        contenido = QWidget()                        # «Contenido» (se rellena al cargar)
        capa.addWidget(contenido)
        self.cuadros_zona[zona] = (capa, contenido)
        medidas = QGroupBox("Medidas (cm)")
        medidas.setStyleSheet("QGroupBox { font-weight: bold; } QGroupBox * { font-weight: normal; }")
        formulario = QFormLayout(medidas)
        claves = next(m for z, _t, m in self.ZONAS_MARGEN if z == zona)
        if zona == "laterales":
            self.chk_simetria = QCheckBox("Simetría: los dos lados iguales")
            self.chk_simetria.setToolTip("Activada, el margen derecho es siempre igual que el izquierdo")
            self.chk_simetria.toggled.connect(self._simetria_cambiada)
            formulario.addRow(self.chk_simetria)
        for clave in claves:
            caja = QDoubleSpinBox()
            caja.setRange(0.0, 10.0)
            caja.setSingleStep(0.1)
            caja.setDecimals(2)
            caja.setSuffix(" cm")
            caja.setFixedWidth(96)                   # (un número: no hace falta más)
            caja.valueChanged.connect(lambda valor, c=clave: self._margen_cambiado(c, valor))
            self.margenes[clave] = caja
            fila, boton = self._fila(caja, lambda c=clave: self._restablecer_margen(c), estirar=False)
            self.btn_restablecer_margen[clave] = boton
            etiqueta = QLabel(self.NOMBRE_MEDIDA[clave])
            etiqueta.setToolTip(self.AYUDA_MEDIDA[clave])
            caja.setToolTip(self.AYUDA_MEDIDA[clave])
            formulario.addRow(etiqueta, fila)
        capa.addWidget(medidas)
        capa.addStretch(1)
        return pagina

    def _colocar_separadores(self) -> None:
        visibles = [z for z, _t, _m in self.ZONAS_MARGEN if self.btn_zona[z].isChecked()]
        for z, separador in self._separadores.items():
            separador.setVisible(bool(visibles) and z != visibles[0])

    # ---------------------------------------------------- resaltar
    def _botones_resaltar(self) -> list[QToolButton]:
        return [self.btn_resaltar, self.btn_ojo] + [b for b, _e in self._resaltar_fijos + self._resaltar_campos]

    def _resaltado_elegido(self, boton: QToolButton, marcado: bool) -> None:
        """Solo un resaltado a la vez: al marcar uno se desmarcan los demás."""
        if marcado:
            for otro in self._botones_resaltar():
                if otro is not boton and otro.isChecked():
                    otro.blockSignals(True)
                    otro.setChecked(False)
                    otro.blockSignals(False)
        self.actualizar_resaltados()

    def _simetria_cambiada(self, activa: bool) -> None:
        self.margenes["derecho"].setEnabled(not activa and self.estructura is not None)
        if activa and not self._cargando:                     # el derecho pasa a ser igual que el izquierdo
            self._margen_cambiado("izquierdo", self.margenes["izquierdo"].value())

    def _fila(self, campo: QWidget, restablecer: Callable[[], None],
              elemento: tuple | None = None, extras: list[QWidget] | None = None,
              estirar: bool = True) -> tuple[QWidget, QToolButton]:
        """Un campo y, a su derecha, su rotulador (resaltar solo ese elemento) y «volver al original»."""
        fila = QWidget()
        capa = QHBoxLayout(fila)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(2)
        capa.addWidget(campo, 1 if estirar else 0)
        for extra in extras or []:
            capa.addWidget(extra)
        if elemento is not None:
            rotulador = _boton_icono(icono_editor("resaltar"), "Resaltar solo este elemento en la vista previa")
            rotulador.setIconSize(QSize(16, 16))
            rotulador.setCheckable(True)
            rotulador.toggled.connect(lambda marcado, b=rotulador: self._resaltado_elegido(b, marcado))
            (self._resaltar_fijos if elemento[0] == "margen" else self._resaltar_campos).append((rotulador, elemento))
            capa.addWidget(rotulador)
        boton = _boton_icono(icono_editor("restablecer"), "Volver al valor original de la plantilla")
        boton.setIconSize(QSize(16, 16))
        boton.clicked.connect(lambda _marcado=False: restablecer())   # (clicked pasa un bool)
        capa.addWidget(boton)
        if not estirar:
            capa.addStretch(1)
        return fila, boton

    def _actualizar_restablecer(self) -> None:
        for boton, cambiado in getattr(self, "_restablecer", []):
            boton.setEnabled(cambiado())
        if hasattr(self, "btn_restablecer_margen") and self.estructura is not None:
            for clave, boton in self.btn_restablecer_margen.items():
                boton.setEnabled(leer(self.propias, f"documento.margenes.{clave}") is not None)

    def _rellenar_documento(self) -> None:
        """Cabecera, pie y márgenes: los de la plantilla, con los cambios de sus reglas."""
        try:
            self.estructura = leer_estructura(self.plantilla) if self.plantilla else None
        except Exception:  # noqa: BLE001 - un Word que python-docx no abre: sin esa parte
            self.estructura = None
        ajustes = leer(self.efectivas, "documento", {}) or {}
        margenes = ajustes.get("margenes") or {}
        for clave, caja in self.margenes.items():
            original = self.estructura.margenes.get(clave, 0.0) if self.estructura else 0.0
            caja.blockSignals(True)
            caja.setValue(float(margenes.get(clave, original)))
            caja.blockSignals(False)
            caja.setEnabled(self.estructura is not None)
        simetria = abs(self.margenes["izquierdo"].value() - self.margenes["derecho"].value()) < 0.005
        self.chk_simetria.blockSignals(True)
        self.chk_simetria.setChecked(simetria)
        self.chk_simetria.blockSignals(False)
        self.chk_simetria.setEnabled(self.estructura is not None)
        self.margenes["derecho"].setEnabled(self.estructura is not None and not simetria)
        self.campos_cabecera = {}
        self._restablecer = []
        self._resaltar_campos = []
        # Cabecera y pie (sin lo que va en el margen) y, en Laterales, los textos del margen.
        # Si la plantilla tiene la primera página distinta, sus elementos van aparte.
        variantes = ["_primera", ""] if self.estructura is not None and self.estructura.primera_distinta else [""]
        grupos: dict[tuple[str, str], QGroupBox] = {}
        if not hasattr(self, "_secciones_vista"):
            self._secciones_vista: set[str] = {sec for sec, _n in SECCIONES_CONTENIDO}
        self.casillas_numeracion: dict[str, QCheckBox] = {}
        self._cuentas_seccion: dict[tuple, QLabel] = {}
        # Cada grupo: secciones Textos, Tablas e Imágenes (con su icono)
        formularios: dict[tuple[str, str], dict[str, QFormLayout]] = {}
        for destino in ("cabecera", "laterales", "pie"):
            for v in variantes:
                grupo = grupos[(destino, v)] = QGroupBox()
                grupo.setObjectName("grupo_contenido")
                grupo.setStyleSheet("#grupo_contenido { background: rgba(42, 123, 163, 38); border: 1px solid "
                                    "#2A7BA3; border-radius: 6px; }")
                capa_grupo = QVBoxLayout(grupo)
                formularios[(destino, v)] = {}
                if destino == "pie":                  # numerar las páginas (campo de Word)
                    capa_grupo.addLayout(self._fila_numeracion("pie" + v))
                # Textos · Tablas · Imágenes: botones en una línea (varios a la vez, al menos uno)
                botonera = QHBoxLayout()
                botonera.setSpacing(4)
                capa_grupo.addLayout(botonera)
                secciones_widgets: dict[str, QWidget] = {}
                botones_seccion: dict[str, QToolButton] = {}
                for seccion, nombre in SECCIONES_CONTENIDO:
                    boton_seccion = QToolButton()
                    boton_seccion.setText(nombre)
                    boton_seccion.setIcon(icono_editor(f"sec_{seccion}"))
                    boton_seccion.setIconSize(QSize(15, 15))
                    boton_seccion.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                    boton_seccion.setCheckable(True)
                    boton_seccion.setChecked(seccion in self._secciones_vista)
                    boton_seccion.setStyleSheet(ESTILO_SELECTOR)
                    boton_seccion.setCursor(Qt.CursorShape.PointingHandCursor)
                    botonera.addWidget(boton_seccion)
                    botones_seccion[seccion] = boton_seccion
                    contenedor = QWidget()
                    contenedor.setVisible(seccion in self._secciones_vista)
                    secciones_widgets[seccion] = contenedor
                    capa_seccion = QVBoxLayout(contenedor)
                    capa_seccion.setContentsMargins(0, 6, 0, 0)
                    rotulo = QLabel(nombre)                # «Imágenes (2)»: el número, al cargar
                    rotulo.setStyleSheet("font-weight: bold; color: #9FC7DA; background: transparent;")
                    self._cuentas_seccion[((destino, v), seccion)] = (rotulo, nombre)
                    titulo_seccion = QHBoxLayout()
                    titulo_seccion.addWidget(rotulo)
                    linea_seccion = QFrame()
                    linea_seccion.setFixedHeight(1)
                    linea_seccion.setStyleSheet("background: #4F7C93; border: none;")
                    titulo_seccion.addWidget(linea_seccion, 1, Qt.AlignmentFlag.AlignVCenter)
                    capa_seccion.addLayout(titulo_seccion)
                    capa_grupo.addWidget(contenedor)
                    formulario_seccion = QFormLayout()
                    capa_seccion.addLayout(formulario_seccion)
                    formulario_seccion.setContentsMargins(4, 0, 0, 0)
                    formulario_seccion.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
                    formulario_seccion.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    formularios[(destino, v)][seccion] = formulario_seccion
                for seccion, boton_seccion in botones_seccion.items():
                    boton_seccion.toggled.connect(
                        lambda marcado, sec=seccion, bs=botones_seccion, sw=secciones_widgets:
                        self._seccion_marcada(sec, marcado, bs, sw))
                botonera.addStretch(1)
        cuenta = {(k, sec): 0 for k in grupos for sec, _n in SECCIONES_CONTENIDO}
        imagenes = {k: 0 for k in grupos}
        if not hasattr(self, "_variante_vista"):
            self._variante_vista: dict[str, str] = {}
        self._grupos_variante: dict[tuple[str, str], QGroupBox] = {}
        self.btn_restaurar_bloque: dict[str, QPushButton] = {}
        self._elementos_vista: list[dict[str, Any]] = []
        flujos: dict[tuple[str, str], _CapaFlujo] = {}
        if not hasattr(self, "_seleccion"):
            self._seleccion: set[tuple[str, str]] = set()
        vistos: set[tuple[str, str]] = set()
        for zona in [b + v for v in variantes for b in ("cabecera", "pie")]:
            variante = "_primera" if zona.endswith("_primera") else ""
            lineas = {l.id: l for l in (getattr(self.estructura, zona) if self.estructura else [])}
            cambios = {int(k): str(v) for k, v in (ajustes.get(zona) or {}).items()}
            ajustes_zona = (ajustes.get("zonas") or {}).get(zona) or {}
            nuevos = ajustes_zona.get("nuevos") or {}
            quitados = {str(x) for x in ajustes_zona.get("quitados") or []}
            for clave in self._orden_zona(zona):
                linea, nuevo = lineas.get(clave), nuevos.get(clave)
                if linea is None and nuevo is None:
                    continue
                lateral = linea.en_cuadro if linea is not None else bool(nuevo.get("lateral"))
                destino = "laterales" if lateral else zona.removesuffix("_primera")
                grupo_clave = (destino, variante)
                es_imagen = linea.imagen if linea is not None else nuevo.get("tipo") == "imagen"
                es_tabla_nueva = linea is None and nuevo.get("tipo") == "tabla"
                seccion = "imagen" if es_imagen else ("tabla" if es_tabla_nueva or linea is not None and linea.en_tabla
                                                      else "texto")
                cuenta[(grupo_clave, seccion)] += 1
                formulario = formularios[grupo_clave][seccion]
                quitado = clave in quitados
                vistos.add((zona, clave))
                casilla = QCheckBox()
                casilla.setStyleSheet(ESTILO_CASILLA)
                casilla.setToolTip("Seleccionar (para quitar, resaltar o restaurar varios a la vez)")
                casilla.setChecked((zona, clave) in self._seleccion)
                registro = {"zona": zona, "clave": clave, "grupo": grupo_clave, "seccion": seccion,
                            "original": linea is not None, "quitado": quitado, "casilla": casilla, "marco": None}
                fila = QWidget()
                fila.setObjectName("fila_elemento")
                capa_fila = QHBoxLayout(fila)
                capa_fila.setContentsMargins(4, 3, 4, 3)
                registro["fila"] = fila
                if es_imagen:
                    n = imagenes[grupo_clave]
                    imagenes[grupo_clave] += 1
                    registro["elemento"] = ("imagen", destino, n)
                    if linea is not None:
                        datos, ver, editar, ayuda = self._imagen_original(zona, linea)
                    else:
                        datos, ver, editar, ayuda = self._imagen_nueva(zona, clave, nuevo)
                    # Tarjeta cuadrada: la imagen y, debajo, Seleccionar · Ver · Editar
                    casilla = _boton_accion("seleccionar", "Seleccionar (para quitar, resaltar o restaurar "
                                            "varias a la vez)", marcable=True)
                    casilla.setChecked((zona, clave) in self._seleccion)
                    registro["casilla"] = casilla
                    tarjeta, miniatura = _tarjeta_imagen(datos, ayuda, _marca_origen(linea is not None), casilla,
                                                         ver, None if quitado else editar)
                    if quitado:
                        miniatura.setEnabled(False)
                        miniatura.setToolTip("Quitada de la plantilla")
                    registro["marco"] = miniatura
                    registro["fila"] = tarjeta
                    registro["tarjeta"] = True
                    flujo = flujos.get(grupo_clave)
                    if flujo is None:
                        contenedor_flujo = QWidget()
                        flujo = flujos[grupo_clave] = _CapaFlujo(contenedor_flujo)
                        formulario.addRow(contenedor_flujo)
                    flujo.addWidget(tarjeta)
                elif es_tabla_nueva:
                    capa_fila.addWidget(casilla, 0, Qt.AlignmentFlag.AlignVCenter)
                    capa_fila.addWidget(_marca_origen(False), 0, Qt.AlignmentFlag.AlignVCenter)
                    capa_fila.addWidget(self._editor_tabla(zona, clave, nuevo), 1)
                    registro["elemento"] = ("tabla", destino, clave)
                else:
                    capa_fila.addWidget(casilla, 0, Qt.AlignmentFlag.AlignVCenter)
                    capa_fila.addWidget(_marca_origen(linea is not None), 0, Qt.AlignmentFlag.AlignVCenter)
                    if quitado:
                        etiqueta = QLabel(linea.texto)
                        etiqueta.setStyleSheet("color: #7F93A1; text-decoration: line-through;")
                        etiqueta.setToolTip("Quitado de la plantilla")
                        capa_fila.addWidget(etiqueta, 1)
                        registro["elemento"] = ("texto", destino, linea.texto)
                    else:
                        if linea is not None:
                            campo = QLineEdit(cambios.get(linea.indice, linea.texto))
                            campo.setToolTip(f"Original: {linea.texto}")
                            campo.textEdited.connect(lambda texto, z=zona, l=linea: self._linea_cambiada(z, l, texto))
                            self.campos_cabecera[(zona, linea.indice)] = campo
                        else:
                            campo = QLineEdit(str(nuevo.get("texto", "")))
                            campo.setPlaceholderText("Texto nuevo")
                            campo.textEdited.connect(lambda texto, z=zona, c=clave: self._texto_nuevo(z, c, texto))
                            self.campos_cabecera[(zona, clave)] = campo
                        registro["elemento"] = ("texto", destino, campo.text())
                        capa_fila.addWidget(campo, 1)
                        capa_fila.addWidget(self._boton_formato(zona, clave, linea, nuevo))
                casilla.toggled.connect(lambda marcado, r=registro: self._seleccion_cambiada(r, marcado))
                self._elementos_vista.append(registro)
                if not registro.get("tarjeta"):
                    formulario.addRow(fila)
        self._seleccion &= vistos
        # Por sección: «sin …» si no hay nada; y la línea de acciones: añadir (textos e imágenes) y, para
        # lo seleccionado, quitar, resaltar y restaurar.
        self._acciones_seccion: dict[tuple, dict[str, QToolButton]] = {}
        for destino, variante in grupos:
            for seccion, _nombre in SECCIONES_CONTENIDO:
                total = cuenta[((destino, variante), seccion)]
                rotulo, nombre = self._cuentas_seccion[((destino, variante), seccion)]
                rotulo.setText(f"{nombre} ({total})")
                barra = QHBoxLayout()
                if True:
                    tipo = seccion
                    b = QPushButton({"texto": "Texto", "imagen": "Imagen", "tabla": "Tabla"}[tipo])
                    b.setIcon(icono_editor(tipo))
                    b.setIconSize(QSize(18, 18))
                    b.setToolTip({"texto": "Añadir un texto al final de esta zona (con el formato del último texto)",
                                  "imagen": "Añadir una imagen al final de esta zona",
                                  "tabla": "Añadir una tabla (2 × 2) al final de esta zona"}[tipo])
                    b.setEnabled(self.estructura is not None and (destino != "laterales" or tipo == "texto" and any(
                        self._ids_vista(z + variante, "laterales") for z in ("cabecera", "pie"))))
                    if destino == "laterales" and tipo != "texto":
                        b.setToolTip("En los laterales solo se pueden añadir textos")
                    b.clicked.connect(lambda _=False, d=destino, t=tipo, v=variante: self._anadir_elemento(d, t, v))
                    barra.addWidget(b)
                clave_seccion = ((destino, variante), seccion)
                quitar_b = _boton_icono(icono_bloque("cerrar", "#E5534B"), "Quitar lo seleccionado (lo nuevo se elimina)")
                quitar_b.clicked.connect(lambda _=False, k=clave_seccion: self._quitar_seleccion(k))
                resaltar_b = _boton_icono(icono_editor("resaltar"), "Resaltar lo seleccionado en la vista previa")
                resaltar_b.setCheckable(True)
                resaltar_b.toggled.connect(lambda marcado, b=resaltar_b: self._resaltado_elegido(b, marcado))
                self._resaltar_campos.append((resaltar_b, ("seleccion",) + clave_seccion))
                restaurar_b = _boton_icono(icono_editor("restablecer"), "Volver al original lo seleccionado "
                                           "(lo nuevo no tiene original)")
                restaurar_b.clicked.connect(lambda _=False, k=clave_seccion: self._restaurar_seleccion(k))
                barra.addSpacing(6)
                for boton in (quitar_b, resaltar_b, restaurar_b):
                    boton.setIconSize(QSize(15, 15))
                    barra.addWidget(boton)
                barra.addStretch(1)
                self._acciones_seccion[clave_seccion] = {"quitar": quitar_b, "resaltar": resaltar_b,
                                                         "restaurar": restaurar_b}
                formularios[(destino, variante)][seccion].addRow(barra)
        self._actualizar_acciones()
        for destino in ("cabecera", "laterales", "pie"):
            caja = QWidget()
            capa_caja = QVBoxLayout(caja)
            capa_caja.setContentsMargins(0, 0, 0, 0)
            # «Contenido» y, a su derecha, restaurar todo lo cambiado del bloque
            cabecera_contenido = QHBoxLayout()
            rotulo_contenido = QLabel("Contenido")
            rotulo_contenido.setStyleSheet("font-weight: bold;")
            cabecera_contenido.addWidget(rotulo_contenido)
            cabecera_contenido.addStretch(1)
            restaurar = QPushButton("Restaurar")
            restaurar.setIcon(icono_editor("restablecer"))
            restaurar.setToolTip("Volver al valor inicial todo lo cambiado en este bloque: textos, imágenes, "
                                 "formato y elementos quitados (los elementos nuevos se quedan)")
            restaurar.setEnabled(bool(self._cambios_bloque(destino)))
            restaurar.clicked.connect(lambda _=False, d=destino: self._restaurar_bloque(d))
            self.btn_restaurar_bloque[destino] = restaurar
            cabecera_contenido.addWidget(restaurar)
            capa_caja.addLayout(cabecera_contenido)
            fila_titulo, hueco = self._selectores[destino]
            nuevo_hueco = QWidget()
            if len(variantes) > 1:                    # Primera página | Páginas restantes (junto al título)
                elegida = self._variante_vista.setdefault(destino, "_primera")
                selector = QHBoxLayout(nuevo_hueco)
                selector.setContentsMargins(0, 0, 0, 0)
                selector.setSpacing(4)
                excluyentes = QButtonGroup(nuevo_hueco)
                for v, texto in (("_primera", "Primera página"), ("", "Páginas restantes")):
                    b = QToolButton()
                    b.setText(texto)
                    b.setCheckable(True)
                    b.setChecked(v == elegida)
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.setStyleSheet(ESTILO_SELECTOR)
                    b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)   # (sin recortar)
                    b.setMinimumWidth(b.fontMetrics().horizontalAdvance(texto) + 34)
                    excluyentes.addButton(b)
                    b.toggled.connect(lambda marcado, d=destino, v=v: marcado and self._ver_variante(d, v))
                    selector.addWidget(b)
            fila_titulo.replaceWidget(hueco, nuevo_hueco)
            hueco.hide()
            hueco.deleteLater()
            self._selectores[destino] = (fila_titulo, nuevo_hueco)
            for v in variantes:
                capa_caja.addWidget(grupos[(destino, v)])
                grupos[(destino, v)].setVisible(len(variantes) == 1 or v == self._variante_vista[destino])
                self._grupos_variante[(destino, v)] = grupos[(destino, v)]
            capa_pagina, viejo = self.cuadros_zona[destino]
            capa_pagina.replaceWidget(viejo, caja)
            viejo.hide()                          # (deleteLater tarda: que no se vea mientras)
            viejo.deleteLater()
            self.cuadros_zona[destino] = (capa_pagina, caja)
        self._actualizar_restablecer()

    def _imagen_original(self, zona: str, linea: Linea):
        """(datos, ver, editar, ayuda) de una imagen de la plantilla."""
        ruta = f"documento.imagenes.{zona}.{linea.indice}"
        nueva = leer(self.propias, ruta)
        datos = base64.b64decode(nueva) if nueva else linea.datos_imagen

        def ver() -> None:
            DialogoImagen(datos, cambiada=bool(nueva), original=True, parent=self, solo_ver=True).pedir()

        def editar() -> None:
            accion = DialogoImagen(datos, cambiada=bool(nueva), original=True, parent=self).pedir()
            if accion == "cambiar":
                self._cambiar_imagen(ruta)
            elif accion == "original":
                self._restablecer_ruta(ruta)
        return datos, ver, editar, "Imagen cambiada" if nueva else "Imagen de la plantilla"

    # ------------------------------------------- elementos: formato, añadir, quitar, orden
    def _ruta_zona(self, zona: str, *resto: str) -> str:
        return ".".join(("documento", "zonas", zona) + resto)

    def _orden_zona(self, zona: str) -> list[str]:
        """Elementos de la zona (de su parte del Word) en orden: los de la plantilla y los nuevos."""
        lineas = [l.id for l in (getattr(self.estructura, zona) if self.estructura else [])]
        ajustes = leer(self.efectivas, self._ruta_zona(zona), {}) or {}
        nuevos = list((ajustes.get("nuevos") or {}))
        orden = [str(x) for x in ajustes.get("orden") or lineas + nuevos]
        return orden + [k for k in lineas + nuevos if k not in orden]

    def _ids_vista(self, zona: str, destino: str) -> list[str]:
        """Los elementos de la parte ``zona`` que se ven en ``destino`` (laterales o no)."""
        lineas = {l.id: l for l in (getattr(self.estructura, zona) if self.estructura else [])}
        nuevos = leer(self.efectivas, self._ruta_zona(zona, "nuevos"), {}) or {}
        ids = []
        for k in self._orden_zona(zona):
            lateral = lineas[k].en_cuadro if k in lineas else bool((nuevos.get(k) or {}).get("lateral"))
            if (destino == "laterales") == lateral:
                ids.append(k)
        return ids

    def _cambiar_zona(self, zona: str, cambio: Callable[[dict[str, Any]], None]) -> None:
        """Cambia los ajustes de la zona (en las reglas propias) y rehace el formulario."""
        ajustes = copy.deepcopy(leer(self.propias, self._ruta_zona(zona), {}) or {})
        cambio(ajustes)
        ajustes = {k: v for k, v in ajustes.items() if v}
        if ajustes:
            poner(self.propias, self._ruta_zona(zona), ajustes)
        else:
            quitar(self.propias, self._ruta_zona(zona))
        self._marcar_modificado()
        self._rellenar()

    def _acciones_elemento(self, zona: str, destino: str, clave: str, nuevo: bool, quitado: bool) -> QToolButton:
        """Quitar el elemento (X); si ya está quitado, volver a ponerlo."""
        if quitado:
            boton = _boton_icono(icono_editor("restablecer"), "Volver a ponerlo en la plantilla")
            boton.clicked.connect(lambda _=False: self._quitar_elemento(zona, clave, False))
        else:
            boton = _boton_icono(icono_bloque("cerrar", "#E5534B"),
                                 "Eliminar este elemento nuevo" if nuevo else "Quitar este elemento de la plantilla")
            boton.clicked.connect(lambda _=False: self._eliminar_nuevo(zona, clave) if nuevo
                                  else self._quitar_elemento(zona, clave, True))
        boton.setIconSize(QSize(14, 14))
        return boton

    def _mover_elemento(self, zona: str, destino: str, clave: str, paso: int) -> None:
        vista = self._ids_vista(zona, destino)
        i = vista.index(clave)
        j = i + paso
        if not 0 <= j < len(vista):
            return
        otro = vista[j]
        orden = self._orden_zona(zona)
        a, b = orden.index(clave), orden.index(otro)
        orden[a], orden[b] = orden[b], orden[a]
        originales = [l.id for l in getattr(self.estructura, zona)]
        nuevos = list(leer(self.efectivas, self._ruta_zona(zona, "nuevos"), {}) or {})

        def cambio(ajustes: dict[str, Any]) -> None:
            ajustes["orden"] = orden if orden != originales + nuevos else None
        self._cambiar_zona(zona, cambio)

    def _quitar_elemento(self, zona: str, clave: str, quitar_: bool) -> None:
        def cambio(ajustes: dict[str, Any]) -> None:
            quitados = [str(x) for x in ajustes.get("quitados") or [] if str(x) != clave]
            ajustes["quitados"] = quitados + [clave] if quitar_ else quitados
        self._cambiar_zona(zona, cambio)

    def _eliminar_nuevo(self, zona: str, clave: str) -> None:
        def cambio(ajustes: dict[str, Any]) -> None:
            (ajustes.get("nuevos") or {}).pop(clave, None)
            (ajustes.get("formato") or {}).pop(clave, None)
            if ajustes.get("orden"):
                ajustes["orden"] = [k for k in ajustes["orden"] if k != clave]
        self._cambiar_zona(zona, cambio)

    def _cambios_bloque(self, destino: str) -> list[str]:
        """Rutas de las reglas propias que cambian elementos originales del bloque ``destino``."""
        if self.estructura is None:
            return []
        rutas = []
        for zona in ("cabecera", "pie", "cabecera_primera", "pie_primera"):
            for linea in getattr(self.estructura, zona):
                lateral = "laterales" if linea.en_cuadro else zona.removesuffix("_primera")
                if lateral != destino:
                    continue
                for ruta in (f"documento.{zona}.{linea.indice}", f"documento.imagenes.{zona}.{linea.indice}",
                             self._ruta_zona(zona, "formato", linea.id)):
                    if leer(self.propias, ruta) is not None:
                        rutas.append(ruta)
                if linea.id in [str(x) for x in leer(self.propias, self._ruta_zona(zona, "quitados"), []) or []]:
                    rutas.append(self._ruta_zona(zona, "quitados", linea.id))
        return rutas

    def _restaurar_bloque(self, destino: str) -> None:
        rutas = self._cambios_bloque(destino)
        if not rutas:
            return
        nombre = dict((z, t) for z, t, _m in self.ZONAS_MARGEN)[destino]
        if QMessageBox.question(
                self, "Restaurar", f"¿Volver al valor inicial todo lo cambiado en «{nombre}» "
                f"({len(rutas)} cambio(s): textos, imágenes, formato y elementos quitados)?\n\n"
                "Los elementos nuevos que hayas añadido se quedan.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        for ruta in rutas:
            partes = ruta.split(".")
            if partes[-2] == "quitados":
                lista = [str(x) for x in leer(self.propias, ".".join(partes[:-1]), []) or [] if str(x) != partes[-1]]
                if lista:
                    poner(self.propias, ".".join(partes[:-1]), lista)
                else:
                    quitar(self.propias, ".".join(partes[:-1]))
            else:
                quitar(self.propias, ruta)
        self._marcar_modificado()
        self._rellenar()

    # ----------------------------------------------------------- selección
    def _seleccion_cambiada(self, registro: dict[str, Any], marcado: bool) -> None:
        clave = (registro["zona"], registro["clave"])
        (self._seleccion.add if marcado else self._seleccion.discard)(clave)
        self._actualizar_acciones()
        self.actualizar_resaltados()

    def _seleccionados(self, clave_seccion: tuple) -> list[dict[str, Any]]:
        grupo, seccion = clave_seccion
        return [r for r in self._elementos_vista if r["grupo"] == grupo and r["seccion"] == seccion
                and (r["zona"], r["clave"]) in self._seleccion]

    def _actualizar_acciones(self) -> None:
        for clave_seccion, botones in getattr(self, "_acciones_seccion", {}).items():
            elegidos = self._seleccionados(clave_seccion)
            botones["quitar"].setEnabled(any(not r["quitado"] for r in elegidos))
            botones["resaltar"].setEnabled(bool(elegidos) or botones["resaltar"].isChecked())
            botones["restaurar"].setEnabled(any(self._cambios_elemento(r["zona"], r["clave"]) for r in elegidos))
        for registro in self._elementos_vista:
            elegido = registro["casilla"].isChecked()
            if registro["marco"] is not None:          # imagen: su borde (y la fila, como un texto)
                _iluminar(registro["marco"], elegido)
            if registro.get("tarjeta"):
                registro["fila"].setStyleSheet(
                    "#fila_elemento { border: 2px solid #4FAED6; border-radius: 6px; background: #16314A; }"
                    if elegido else "#fila_elemento { border: 1px solid #3A5568; border-radius: 6px;"
                    " background: rgba(0, 0, 0, 40); }")
            else:
                registro["fila"].setStyleSheet(
                    "#fila_elemento { border: 2px solid #4FAED6; border-radius: 4px; background: #16314A; }"
                    if elegido else "#fila_elemento { border: 2px solid transparent; }")

    def _cambios_elemento(self, zona: str, clave: str) -> list[str]:
        """Rutas de las reglas propias que cambian un elemento original (vacío si es nuevo)."""
        if not clave.isdigit():
            return []
        rutas = [ruta for ruta in (f"documento.{zona}.{clave}", f"documento.imagenes.{zona}.{clave}",
                                   self._ruta_zona(zona, "formato", clave)) if leer(self.propias, ruta) is not None]
        if clave in [str(x) for x in leer(self.propias, self._ruta_zona(zona, "quitados"), []) or []]:
            rutas.append(self._ruta_zona(zona, "quitados", clave))
        return rutas

    def _quitar_rutas(self, rutas: list[str]) -> None:
        for ruta in rutas:
            partes = ruta.split(".")
            if partes[-2] == "quitados":
                lista = [str(x) for x in leer(self.propias, ".".join(partes[:-1]), []) or [] if str(x) != partes[-1]]
                if lista:
                    poner(self.propias, ".".join(partes[:-1]), lista)
                else:
                    quitar(self.propias, ".".join(partes[:-1]))
            else:
                quitar(self.propias, ruta)

    def _restaurar_seleccion(self, clave_seccion: tuple) -> None:
        rutas = [ruta for r in self._seleccionados(clave_seccion) for ruta in self._cambios_elemento(r["zona"], r["clave"])]
        if not rutas:
            return
        self._quitar_rutas(rutas)
        self._marcar_modificado()
        self._rellenar()

    def _quitar_seleccion(self, clave_seccion: tuple) -> None:
        """Quita de la plantilla lo seleccionado; lo nuevo se elimina. Un solo paso de deshacer."""
        elegidos = [r for r in self._seleccionados(clave_seccion) if not r["quitado"]]
        if not elegidos:
            return
        for registro in elegidos:
            zona, clave = registro["zona"], registro["clave"]
            ruta = self._ruta_zona(zona)
            ajustes = copy.deepcopy(leer(self.propias, ruta, {}) or {})
            if registro["original"]:
                ajustes["quitados"] = [str(x) for x in ajustes.get("quitados") or [] if str(x) != clave] + [clave]
            else:
                (ajustes.get("nuevos") or {}).pop(clave, None)
                (ajustes.get("formato") or {}).pop(clave, None)
                if ajustes.get("orden"):
                    ajustes["orden"] = [k for k in ajustes["orden"] if k != clave]
                self._seleccion.discard((zona, clave))
            ajustes = {k: v for k, v in ajustes.items() if v}
            if ajustes:
                poner(self.propias, ruta, ajustes)
            else:
                quitar(self.propias, ruta)
        self._marcar_modificado()
        self._rellenar()

    def _seccion_marcada(self, seccion: str, marcado: bool, botones: dict, contenedores: dict) -> None:
        """Textos, Tablas o Imágenes: se ven las marcadas (siempre al menos una)."""
        if not marcado and not any(b.isChecked() for b in botones.values()):
            botones[seccion].blockSignals(True)
            botones[seccion].setChecked(True)
            botones[seccion].blockSignals(False)
            return
        contenedores[seccion].setVisible(marcado)
        (self._secciones_vista.add if marcado else self._secciones_vista.discard)(seccion)

    def _fila_numeracion(self, zona: str) -> QHBoxLayout:
        """«Numerar las páginas» (un número de página automático al final del pie) y su formato."""
        actual = leer(self.efectivas, self._ruta_zona(zona, "numeracion"), None)
        defecto = dict(self.estructura.formato_defecto) if self.estructura is not None else {}
        fila = QHBoxLayout()
        casilla = QCheckBox("Numerar las páginas")
        casilla.setToolTip("Añade al pie el número de página (Word lo pone en cada página), con la fuente "
                           "del documento y alineado a la derecha; el formato se puede cambiar con «Aa»")
        casilla.setChecked(bool(actual))
        casilla.setEnabled(self.estructura is not None)
        formato = QToolButton()
        formato.setText("Aa")
        formato.setToolTip("Formato del número de página")
        formato.setStyleSheet("QToolButton { font-weight: bold; padding: 0 4px; }")
        formato.setEnabled(bool(actual))
        casilla.toggled.connect(lambda marcado: self._cambiar_zona(
            zona, lambda a: a.update(numeracion={"formato": defecto} if marcado else None)))

        def editar() -> None:
            propio = (leer(self.efectivas, self._ruta_zona(zona, "numeracion"), {}) or {}).get("formato") or {}
            dialogo = DialogoFormato({**defecto, **propio}, defecto, self)
            if dialogo.exec():
                elegido = dialogo.formato()
                if not elegido.get("fuente"):
                    elegido["fuente"] = defecto.get("fuente", "")
                self._cambiar_zona(zona, lambda a: a.update(numeracion={"formato": elegido}))
        formato.clicked.connect(lambda _=False: editar())
        self.casillas_numeracion[zona] = casilla
        fila.addWidget(casilla)
        fila.addWidget(formato)
        fila.addStretch(1)
        return fila

    def _ver_variante(self, destino: str, variante: str) -> None:
        """Primera página o páginas restantes: se ve una de las dos."""
        self._variante_vista[destino] = variante
        for (d, v), grupo in self._grupos_variante.items():
            if d == destino:
                grupo.setVisible(v == variante)

    def _anadir_elemento(self, destino: str, tipo: str, variante: str = "") -> None:
        """Un texto o una imagen nuevos, al final de la zona ``destino`` (``variante``: "_primera"
        para la primera página, si la plantilla la tiene distinta)."""
        # Los laterales están en cuadros de texto de la cabecera (o del pie): van en esa parte.
        if destino == "laterales":
            zona = next((z + variante for z in ("cabecera", "pie") if self._ids_vista(z + variante, "laterales")),
                        "cabecera" + variante)
        else:
            zona = destino + variante
        vista = self._ids_vista(zona, destino)
        lineas = {l.id: l for l in getattr(self.estructura, zona)}
        nuevo: dict[str, Any] = {"tipo": tipo}
        if destino == "laterales":
            nuevo["lateral"] = True
        if tipo == "imagen":
            from PySide6.QtWidgets import QFileDialog

            fichero, _ = QFileDialog.getOpenFileName(self, "Añadir imagen", str(Path.home()),
                                                     "Imágenes (*.png *.jpg *.jpeg *.bmp)")
            if not fichero:
                return
            datos = Path(fichero).read_bytes()
            if not QPixmap().loadFromData(datos):
                QMessageBox.warning(self, "Editor de plantillas", "Ese fichero no es una imagen que se pueda usar.")
                return
            nuevo.update(datos=base64.b64encode(datos).decode("ascii"), alto=1.0)
        elif tipo == "tabla":
            nuevo["celdas"] = [["", ""], ["", ""]]
        else:
            nuevo["texto"] = "Texto nuevo"
            base = next((k for k in reversed(vista) if k in lineas and not lineas[k].imagen), None)
            if base is not None:
                nuevo["base"] = base
        existentes = set(leer(self.efectivas, self._ruta_zona(zona, "nuevos"), {}) or {})
        n = 1
        while f"n{n}" in existentes:
            n += 1
        clave = f"n{n}"
        orden = self._orden_zona(zona)
        posicion = orden.index(vista[-1]) + 1 if vista else len(orden)

        def cambio(ajustes: dict[str, Any]) -> None:
            ajustes.setdefault("nuevos", {})[clave] = nuevo
            ajustes["orden"] = orden[:posicion] + [clave] + orden[posicion:]
        self._cambiar_zona(zona, cambio)
        campo = self.campos_cabecera.get((zona, clave))
        if campo is not None:
            campo.setFocus()
            campo.selectAll()

    def _texto_nuevo(self, zona: str, clave: str, texto: str) -> None:
        if self._cargando:
            return
        poner(self.propias, self._ruta_zona(zona, "nuevos", clave, "texto"), texto)
        self._marcar_modificado()

    def _imagen_nueva(self, zona: str, clave: str, nuevo: dict[str, Any]):
        """(datos, ver, editar, ayuda) de una imagen nueva; al editarla también se cambia su alto."""
        datos = base64.b64decode(nuevo.get("datos", "") or b"")

        def ver() -> None:
            DialogoImagen(datos, cambiada=False, original=False, parent=self, solo_ver=True).pedir()

        def editar() -> None:
            dialogo = DialogoImagen(datos, cambiada=False, original=False, parent=self,
                                    alto=float(nuevo.get("alto", 1.0)))
            accion = dialogo.pedir()
            cambios: dict[str, Any] = {}
            if dialogo.alto is not None and round(dialogo.alto, 2) != round(float(nuevo.get("alto", 1.0)), 2):
                cambios["alto"] = round(dialogo.alto, 2)
            if accion == "cambiar":
                fichero = self._elegir_imagen()
                if fichero is not None:
                    cambios["datos"] = base64.b64encode(fichero).decode("ascii")
            if cambios:
                self._cambiar_zona(zona, lambda a: a.setdefault("nuevos", {}).setdefault(clave, {}).update(cambios))
        return datos, ver, editar, "Imagen nueva"

    def _editor_tabla(self, zona: str, clave: str, nuevo: dict[str, Any]) -> QWidget:
        """Una tabla nueva: sus celdas (editables) y cuántas filas y columnas tiene."""
        celdas = [list(map(str, f)) for f in (nuevo.get("celdas") or [[""]])]
        filas, columnas = len(celdas), max(len(f) for f in celdas)
        tabla = QTableWidget(filas, columnas)
        tabla.horizontalHeader().hide()
        tabla.verticalHeader().hide()
        tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabla.verticalHeader().setDefaultSectionSize(24)
        tabla.setFixedHeight(24 * filas + 4)
        tabla.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for i, fila in enumerate(celdas):
            for j in range(columnas):
                tabla.setItem(i, j, QTableWidgetItem(fila[j] if j < len(fila) else ""))

        def guardar_celdas() -> None:
            if self._cargando:
                return
            valores = [[(tabla.item(i, j).text() if tabla.item(i, j) else "") for j in range(tabla.columnCount())]
                       for i in range(tabla.rowCount())]
            poner(self.propias, self._ruta_zona(zona, "nuevos", clave, "celdas"), valores)
            self._marcar_modificado()
        tabla.itemChanged.connect(lambda _i: guardar_celdas())

        def medidas(f: int, c: int) -> None:
            actuales = [[(tabla.item(i, j).text() if tabla.item(i, j) else "") for j in range(tabla.columnCount())]
                        for i in range(tabla.rowCount())]
            nuevas = [[actuales[i][j] if i < len(actuales) and j < len(actuales[i]) else "" for j in range(c)]
                      for i in range(f)]
            self._cambiar_zona(zona, lambda a: a.setdefault("nuevos", {}).setdefault(clave, {}).update(celdas=nuevas))
        num_filas, num_columnas = QSpinBox(), QSpinBox()
        for caja, valor, ayuda in ((num_filas, filas, "Filas"), (num_columnas, columnas, "Columnas")):
            caja.setRange(1, 10)
            caja.setValue(valor)
            caja.setToolTip(ayuda)
            caja.setFixedWidth(52)
        num_filas.valueChanged.connect(lambda f: medidas(f, num_columnas.value()))
        num_columnas.valueChanged.connect(lambda c: medidas(num_filas.value(), c))
        caja = QWidget()
        capa = QHBoxLayout(caja)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(tabla, 1)
        lado = QFormLayout()
        lado.addRow("Filas", num_filas)
        lado.addRow("Col.", num_columnas)
        capa.addLayout(lado)
        return caja

    def _alto_imagen_nueva(self, zona: str, clave: str, nuevo: dict[str, Any]) -> QDoubleSpinBox:
        alto = QDoubleSpinBox()
        alto.setRange(0.2, 10.0)
        alto.setSingleStep(0.1)
        alto.setSuffix(" cm")
        alto.setFixedWidth(90)
        alto.setValue(float(nuevo.get("alto", 1.0)))
        alto.setToolTip("Alto de la imagen (el ancho sigue su proporción)")
        alto.valueChanged.connect(lambda v: self._cargando or self._cambiar_zona(
            zona, lambda a: a.setdefault("nuevos", {}).setdefault(clave, {}).update(alto=round(v, 2))))
        return alto

    def _boton_formato(self, zona: str, clave: str, linea: Linea | None, nuevo: dict | None) -> QToolButton:
        """«Aa»: el formato del texto (fuente, tamaño, color, negrita, cursiva y alineación)."""
        lineas = {l.id: l for l in getattr(self.estructura, zona)} if self.estructura else {}
        if linea is not None:
            original = dict(linea.formato)
        else:
            base = lineas.get(str((nuevo or {}).get("base", "")))
            original = dict(base.formato) if base is not None else {
                "fuente": "", "tamano": 10.0, "color": "#000000", "negrita": False, "cursiva": False,
                "alineacion": "izquierda"}
        propio = leer(self.efectivas, self._ruta_zona(zona, "formato", clave), {}) or {}
        boton = QToolButton()
        boton.setText("Aa")
        boton.setToolTip("Formato del texto" + (" (cambiado)" if propio else ""))
        boton.setStyleSheet("QToolButton { font-weight: bold; padding: 0 4px; }"
                            + ("QToolButton { color: #FF8C00; }" if propio else ""))
        boton.clicked.connect(lambda _=False: self._editar_formato(zona, clave, original, propio))
        return boton

    def _editar_formato(self, zona: str, clave: str, original: dict, propio: dict) -> None:
        dialogo = DialogoFormato({**original, **propio}, original, self)
        if not dialogo.exec():
            return
        elegido = dialogo.formato()
        cambios = {k: v for k, v in elegido.items() if v != original.get(k)}

        def cambio(ajustes: dict[str, Any]) -> None:
            formatos = ajustes.setdefault("formato", {})
            if cambios:
                formatos[clave] = cambios
            else:
                formatos.pop(clave, None)
        self._cambiar_zona(zona, cambio)

    def _elegir_imagen(self) -> bytes | None:
        from PySide6.QtWidgets import QFileDialog

        fichero, _ = QFileDialog.getOpenFileName(self, "Elegir imagen", str(Path.home()),
                                                 "Imágenes (*.png *.jpg *.jpeg *.bmp)")
        if not fichero:
            return None
        datos = Path(fichero).read_bytes()
        if not QPixmap().loadFromData(datos):
            QMessageBox.warning(self, "Editor de plantillas", "Ese fichero no es una imagen que se pueda usar.")
            return None
        return datos

    def _cambiar_imagen(self, ruta: str) -> None:
        datos = self._elegir_imagen()
        if datos is None:
            return
        poner(self.propias, ruta, base64.b64encode(datos).decode("ascii"))
        self._marcar_modificado()
        self._rellenar()

    def _restablecer_ruta(self, ruta: str) -> None:
        quitar(self.propias, ruta)
        self._marcar_modificado()
        self._rellenar()

    def _restablecer_texto(self, campo: QLineEdit, ruta: str, linea: Linea) -> None:
        campo.setText(linea.texto)
        self._restablecer_ruta(ruta)

    def _restablecer_margen(self, clave: str) -> None:
        if clave in ("izquierdo", "derecho") and self.chk_simetria.isChecked():   # con simetría, los dos
            quitar(self.propias, "documento.margenes.izquierdo")
            quitar(self.propias, "documento.margenes.derecho")
        self._restablecer_ruta(f"documento.margenes.{clave}")

    def _cambiar_documento(self, ruta: str, valor: Any, original: Any) -> None:
        """Un ajuste de cabecera, pie o márgenes: se guarda solo si difiere de la plantilla."""
        if self._cargando:
            return
        if valor == original:
            quitar(self.propias, ruta)
        else:
            poner(self.propias, ruta, valor)
        self._marcar_modificado()
        self._actualizar_restablecer()

    def _margen_cambiado(self, clave: str, valor: float) -> None:
        claves = [clave]
        if clave in ("izquierdo", "derecho") and self.chk_simetria.isChecked():   # el otro lado, igual
            otra = "derecho" if clave == "izquierdo" else "izquierdo"
            caja = self.margenes[otra]
            caja.blockSignals(True)
            caja.setValue(valor)
            caja.blockSignals(False)
            claves.append(otra)
        if self._cargando:
            return
        for c in claves:                       # (un solo paso de deshacer para los dos lados)
            original = self.estructura.margenes.get(c) if self.estructura else None
            original = round(original, 2) if original is not None else None
            if round(valor, 2) == original:
                quitar(self.propias, f"documento.margenes.{c}")
            else:
                poner(self.propias, f"documento.margenes.{c}", round(valor, 2))
        self._marcar_modificado()
        self._actualizar_restablecer()
        self.actualizar_resaltados()

    def _linea_cambiada(self, zona: str, linea: Linea, texto: str) -> None:
        self._cambiar_documento(f"documento.{zona}.{linea.indice}", texto, linea.texto)

    def _pagina_avanzado(self) -> QWidget:
        pagina = QWidget()
        self.yaml = QPlainTextEdit()
        self.yaml.setPlaceholderText("Sin reglas propias: se usan las generales.")
        aplicar = QPushButton("Aplicar el YAML")
        aplicar.clicked.connect(self._aplicar_yaml)
        capa = QVBoxLayout(pagina)
        capa.addWidget(_texto("Reglas propias de la plantilla en YAML (solo lo que cambia respecto a las "
                              "generales; ver reglas_por_defecto.yaml para todas las claves):"))
        capa.addWidget(self.yaml, 1)
        capa.addWidget(aplicar, 0, Qt.AlignmentFlag.AlignRight)
        return pagina

    # ======================================================== plantilla
    def _preguntar_si_hay_cambios(self) -> bool:
        if not self.modificado or self.plantilla is None:
            return True
        respuesta = QMessageBox.question(
            self, "Editor de plantillas", f"Hay cambios sin guardar en las reglas de «{self.plantilla.name}».\n"
            "¿Guardarlos?", QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel)
        if respuesta == QMessageBox.StandardButton.Cancel:
            return False
        if respuesta == QMessageBox.StandardButton.Save:
            self.guardar()
        return True

    def cargar(self, plantilla: Path | None, preguntar: bool = True) -> bool:
        """Abre una plantilla y sus reglas. False si el usuario cancela por cambios sin guardar."""
        if preguntar and plantilla != self.plantilla and not self._preguntar_si_hay_cambios():
            return False
        self.plantilla = plantilla
        try:
            self.base = self.config.cargar_reglas(plantilla="")   # sin las de ninguna plantilla
        except Exception:  # noqa: BLE001 - un fichero de reglas propio roto: se avisa en el Conversor
            from cv_transform.reglas import reglas_por_defecto
            self.base = reglas_por_defecto()
        self.propias = {}
        if plantilla is not None and ruta_reglas(plantilla).exists():
            try:
                self.propias = leer_fichero_reglas(ruta_reglas(plantilla))
            except (ValueError, yaml.YAMLError, OSError) as e:
                QMessageBox.warning(self, "Editor de plantillas",
                                    f"Las reglas de «{plantilla.name}» no se pueden leer:\n{e}")
        self.modificado = False
        self._guardado = copy.deepcopy(self.propias)
        self._historial, self._posicion = [copy.deepcopy(self.propias)], 0
        self._rellenar()
        self._botones()
        self.programar_previa(inmediata=True)
        return True

    # =========================================================== cambios
    def _cambiar(self, ruta: str, valor: Any) -> None:
        """Guarda un valor en las reglas propias, o lo quita si coincide con el general."""
        if self._cargando:
            return
        if leer(self.base, ruta) == valor:
            quitar(self.propias, ruta)
        else:
            poner(self.propias, ruta, copy.deepcopy(valor))
        self._marcar_modificado()

    # ---------------------------------------------------- deshacer / rehacer
    def _apuntar(self) -> None:
        """Guarda el estado de las reglas (tras un cambio) para poder deshacerlo."""
        del self._historial[self._posicion + 1:]
        if not self._historial or self._historial[-1] != self.propias:
            self._historial.append(copy.deepcopy(self.propias))
        self._posicion = len(self._historial) - 1

    def _ir_a(self, posicion: int) -> None:
        if not 0 <= posicion < len(self._historial):
            return
        self._posicion = posicion
        self.propias = copy.deepcopy(self._historial[posicion])
        self.modificado = self.propias != self._guardado
        self._rellenar()
        self._mostrar_yaml()
        self._botones()
        self.programar_previa()

    def deshacer(self) -> None:
        self._ir_a(self._posicion - 1)

    def rehacer(self) -> None:
        self._ir_a(self._posicion + 1)

    def _marcar_modificado(self) -> None:
        self._apuntar()
        self.modificado = self.propias != self._guardado
        self._mostrar_yaml()
        self._botones()
        self.programar_previa()

    def _secciones_cambiadas(self) -> None:
        if self._cargando:
            return
        orden = [self.lista_secciones.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(self.lista_secciones.count())
                 if self.lista_secciones.item(i).checkState() == Qt.CheckState.Checked]
        self._cambiar("salida.secciones", orden)

    def _mover_seccion(self, paso: int) -> None:
        fila = self.lista_secciones.currentRow()
        destino = fila + paso
        if fila < 0 or not 0 <= destino < self.lista_secciones.count():
            return
        item = self.lista_secciones.takeItem(fila)
        self.lista_secciones.insertItem(destino, item)
        self.lista_secciones.setCurrentRow(destino)
        self._secciones_cambiadas()

    def _mostrar_titulo(self) -> None:
        item = self.lista_secciones.currentItem()
        clave = item.data(Qt.ItemDataRole.UserRole) if item else None
        tiene_titulo = clave in leer(self.efectivas, "salida.titulos", {})
        self.titulo_seccion.setEnabled(bool(tiene_titulo))
        self.titulo_seccion.setText(leer(self.efectivas, f"salida.titulos.{clave}", "") if tiene_titulo else "")
        self.titulo_seccion.setPlaceholderText("Título de la sección en el documento" if tiene_titulo
                                               else "Esta sección no lleva título")

    def _titulo_cambiado(self, texto: str) -> None:
        item = self.lista_secciones.currentItem()
        if item is not None:
            self._cambiar(f"salida.titulos.{item.data(Qt.ItemDataRole.UserRole)}", texto)

    def _columnas_cambiadas(self) -> None:
        if self._cargando:
            return
        campos, titulos = [], []
        for fila in range(self.tabla_columnas.rowCount()):
            marca = self.tabla_columnas.item(fila, 0)
            if marca.checkState() == Qt.CheckState.Checked:
                campos.append(marca.data(Qt.ItemDataRole.UserRole))
                titulo = self.tabla_columnas.item(fila, 1)
                titulos.append(titulo.text() if titulo else "")
        self._cargando = True
        try:
            self._cambiar_sin_guardia("salida.tabla_idiomas.campos", campos)
            self._cambiar_sin_guardia("salida.tabla_idiomas.columnas", titulos)
        finally:
            self._cargando = False
        self._marcar_modificado()

    def _cambiar_sin_guardia(self, ruta: str, valor: Any) -> None:
        if leer(self.base, ruta) == valor:
            quitar(self.propias, ruta)
        else:
            poner(self.propias, ruta, copy.deepcopy(valor))

    def _mapa_de(self, tabla: QTableWidget) -> dict[str, str]:
        mapa = {}
        for fila in range(tabla.rowCount()):
            a, b = tabla.item(fila, 0), tabla.item(fila, 1)
            if a is not None and a.text().strip():
                mapa[a.text().strip()] = b.text().strip() if b else ""
        return mapa

    def _cambiar_mapa(self, ruta: str, mapa: dict[str, str]) -> None:
        """Mapas (niveles, nombres): lo que difiere del general; lo quitado se anula con ''."""
        base = leer(self.base, ruta, {}) or {}
        diferencias = {k: v for k, v in mapa.items() if str(base.get(k, "")) != v}
        diferencias.update({k: "" for k in base if k not in mapa})
        if diferencias:
            poner(self.propias, ruta, diferencias)
        else:
            quitar(self.propias, ruta)
        self._marcar_modificado()

    def _niveles_cambiados(self) -> None:
        if not self._cargando:
            mapa = self._mapa_de(self.tabla_niveles)
            self._cambiar_mapa("idiomas.niveles", {k: v.upper() if v.upper() in NIVELES_MCER else v
                                                   for k, v in mapa.items()})

    def _renombrar_cambiado(self) -> None:
        if not self._cargando:
            self._cambiar_mapa("idiomas.renombrar", self._mapa_de(self.tabla_renombrar))

    def _elegir_color(self) -> None:
        actual = QColor("#" + str(leer(self.efectivas, "salida.color", "385623")))
        color = QColorDialog.getColor(actual, self, "Color de títulos y destacados")
        if color.isValid():
            self._cambiar("salida.color", color.name()[1:].upper())
            self._pintar_color()

    def _pintar_color(self) -> None:
        color = "#" + str(leer(self.efectivas, "salida.color", "385623"))
        self.btn_color.setText(color.upper())
        self.btn_color.setStyleSheet(f"QPushButton {{ background: {color}; color: white; font-weight: bold; }}")

    def _aplicar_yaml(self) -> None:
        try:
            datos = yaml.safe_load(self.yaml.toPlainText()) or {}
            if not isinstance(datos, dict):
                raise ValueError("debe ser un diccionario YAML")
            fusionar(self.base, datos)
        except (yaml.YAMLError, ValueError) as e:
            QMessageBox.warning(self, "Editor de plantillas", f"El YAML no es válido:\n{e}")
            return
        self.propias = datos
        self._apuntar()
        self.modificado = self.propias != self._guardado
        self._rellenar()
        self._botones()
        self.programar_previa()

    def _usar_generales(self) -> None:
        self.propias = {}
        self._rellenar()
        self._marcar_modificado()

    # ========================================================== rellenar
    def _rellenar(self) -> None:
        """Pone en el formulario las reglas efectivas (generales + propias)."""
        self._cargando = True
        try:
            r = self.efectivas
            activas = [s for s in leer(r, "salida.secciones", list(SECCIONES_SALIDA)) if s in NOMBRES_SECCION]
            self.lista_secciones.clear()
            for clave in activas + [s for s in SECCIONES_SALIDA if s not in activas]:
                item = QListWidgetItem(NOMBRES_SECCION[clave])
                item.setData(Qt.ItemDataRole.UserRole, clave)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
                item.setCheckState(Qt.CheckState.Checked if clave in activas else Qt.CheckState.Unchecked)
                self.lista_secciones.addItem(item)
            self.lista_secciones.setCurrentRow(0)
            self._mostrar_titulo()

            self.cabecera_idioma.setText(str(leer(r, "salida.tabla_idiomas.cabecera_idioma", "") or ""))
            campos = list(leer(r, "salida.tabla_idiomas.campos", list(CAMPOS_NIVEL)))
            titulos = list(leer(r, "salida.tabla_idiomas.columnas", []))
            for fila, campo in enumerate(CAMPOS_NIVEL):
                activa = campo in campos
                self.tabla_columnas.item(fila, 0).setCheckState(Qt.CheckState.Checked if activa
                                                                else Qt.CheckState.Unchecked)
                indice = campos.index(campo) if activa else -1
                texto = titulos[indice] if 0 <= indice < len(titulos) else NOMBRES_CAMPO[campo]
                self.tabla_columnas.item(fila, 1).setText(texto)
            for tabla, ruta in ((self.tabla_niveles, "idiomas.niveles"), (self.tabla_renombrar, "idiomas.renombrar")):
                mapa = {k: v for k, v in (leer(r, ruta, {}) or {}).items() if str(v)}
                tabla.setRowCount(0)
                for clave, valor in mapa.items():
                    fila = tabla.rowCount()
                    tabla.insertRow(fila)
                    tabla.setItem(fila, 0, QTableWidgetItem(str(clave)))
                    tabla.setItem(fila, 1, QTableWidgetItem(str(valor)))

            completo = leer(r, "nombre.mostrar", "iniciales") == "completo"
            self.nombre_completo.setChecked(completo)
            self.nombre_iniciales.setChecked(not completo)
            self._pintar_color()
            self.tamano_titulo.setValue(int(leer(r, "salida.tamano_titulo", 14)))
            self.tamano_skills.setValue(int(leer(r, "salida.tamano_skills", 11)))
            self.puesto_mayusculas.setChecked(bool(leer(r, "salida.puesto_en_mayusculas", True)))
            self.ordenar.setChecked(bool(leer(r, "experiencia.ordenar_por_fecha", True)))
            self.unir.setChecked(bool(leer(r, "experiencia.unir_misma_empresa_y_puesto", True)))
            self.ubicacion.setChecked(bool(leer(r, "experiencia.ubicacion_del_candidato", False)))
            self.maximo_skills.setValue(int(leer(r, "competencias.maximo", 0) or 0))
            self._rellenar_documento()
            self._mostrar_yaml()
        finally:
            self._cargando = False

    def _mostrar_yaml(self) -> None:
        self.yaml.setPlainText(yaml.safe_dump(self.propias, allow_unicode=True, sort_keys=False)
                               if self.propias else "")

    def _botones(self) -> None:
        hay = self.plantilla is not None
        self.estado_cambiado.emit()
        for w in (self.partes, self.btn_usar, self.btn_general):
            w.setEnabled(hay)
        self.btn_guardar.setEnabled(hay and self.modificado)
        self.btn_deshacer.setEnabled(hay and self._posicion > 0)
        self.btn_rehacer.setEnabled(hay and self._posicion < len(self._historial) - 1)
        if not hay:
            self.estado.setText("Añade un Word «P_…» a Lectura › Plantillas para editar sus reglas.")
            return
        propias = "con reglas propias" if self.propias else "con las reglas generales"
        en_uso = " · en uso en el Conversor" if str(self.plantilla) == self.config.plantilla else ""
        cambios = " · cambios sin guardar" if self.modificado else ""
        self.estado.setText(f"«{self.plantilla.name}» {propias}{en_uso}{cambios}")

    # =========================================================== guardar
    def guardar(self) -> bool:
        if self.plantilla is None:
            return False
        destino = ruta_reglas(self.plantilla)
        try:
            if self.propias:
                destino.write_text("# Reglas propias de la plantilla (Editor de plantillas de Kapito).\n"
                                   + yaml.safe_dump(self.propias, allow_unicode=True, sort_keys=False),
                                   encoding="utf-8")
            else:
                destino.unlink(missing_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "Editor de plantillas", f"No se han podido guardar las reglas:\n{e}")
            return False
        self.modificado = False
        self._guardado = copy.deepcopy(self.propias)
        self._botones()
        self.reglas_guardadas.emit(self.plantilla)
        return True

    # ======================================================= vista previa
    def programar_previa(self, inmediata: bool = False) -> None:
        self._temporizador.start(0 if inmediata else RETARDO_PREVIA_MS)

    def _carpeta_temporal(self) -> Path:
        if self._temporal is None or not self._temporal.is_dir():
            self._temporal = Path(tempfile.mkdtemp(prefix=PREFIJO_TEMPORAL))
        return self._temporal

    def actualizar_previa(self) -> None:
        """La plantilla con estas reglas (sin guardar) rellenada con un CV de ejemplo inventado: se
        ven cabecera, pie, márgenes y cuerpo sin usar los datos de ningún candidato real."""
        if self.plantilla is None:
            self.visor.mostrar_aviso(self.visor.texto_vacio)
            return
        reglas = self.efectivas
        self._numero += 1
        docx = self._carpeta_temporal() / f"editor_{self._numero}.docx"
        try:
            GeneradorHI(reglas).generar(cv_de_ejemplo(), docx, self.plantilla)
        except Exception as e:  # noqa: BLE001 - se muestra al usuario
            self.visor.mostrar_aviso(f"No se ha podido generar la vista previa:\n{e}")
            return
        for viejo in self._carpeta_temporal().glob("editor_*"):
            if viejo.stem not in (docx.stem, self.visor.ruta.stem if self.visor.ruta else ""):
                try:
                    viejo.unlink(missing_ok=True)
                except OSError:                    # (Word aún lo tiene abierto: se borrará después)
                    pass
        self._numero += 1
        pdf = self._carpeta_temporal() / f"editor_{self._numero}.pdf"
        if self.pdf.pedir(self._clave, docx, pdf):
            if self.visor.ruta is None:
                self.visor.mostrar_aviso("Preparando la vista previa con Microsoft Word…")
        else:
            self.visor.cargar(docx, f"{self._titulo_visor()} (texto)", abrir=docx)
        self._docx_previa = docx

    def _titulo_visor(self) -> str:
        return f"{self.plantilla.name} · con un CV de ejemplo" if self.plantilla else ""

    def margenes_efectivos(self) -> dict[str, float]:
        """Márgenes de la plantilla con los cambios de sus reglas (cm)."""
        base = dict(self.estructura.margenes) if self.estructura else {}
        base.update({k: float(v) for k, v in (leer(self.efectivas, "documento.margenes", {}) or {}).items()})
        return base

    def actualizar_resaltados(self) -> None:
        """Recuadros sobre la vista previa según el resaltado marcado: toda la parte (arriba), la
        zona de márgenes elegida (ojo) o un elemento (el rotulador de su campo)."""
        if not hasattr(self, "visor"):
            return
        pdf = self.visor.documento_pdf()
        for b in self._botones_resaltar():
            b.setEnabled(pdf is not None or b.isChecked())
        activo = next((b for b in self._botones_resaltar() if b.isChecked()), None)
        if activo is None or pdf is None:
            self.visor.poner_resaltados([])
            return
        margenes = self.margenes_efectivos()
        try:
            if activo is self.btn_resaltar:
                parte = ("cuerpo", "margenes")[max(0, self.partes.currentIndex())]
                zonas = zonas_documento(pdf, margenes, parte)
            elif activo is self.btn_ojo:
                zonas = [z for zona in self.zonas_elegidas() for z in zonas_documento(pdf, margenes, zona)]
            else:
                elemento = next(e for b, e in self._resaltar_fijos + self._resaltar_campos if b is activo)
                if elemento[0] == "seleccion":                # lo seleccionado de una sección
                    elementos = [r["elemento"] for r in self._seleccionados(elemento[1:])]
                else:
                    elementos = [elemento]
                zonas = [z for e in elementos for z in zonas_documento(pdf, margenes, "", e)]
            self.visor.poner_resaltados(zonas)
        except Exception:  # noqa: BLE001 - un PDF raro: sin resaltados
            self.visor.poner_resaltados([])

    def _pdf_listo(self, clave: str, pdf: Path) -> None:
        if clave == self._clave:
            docx = getattr(self, "_docx_previa", None)
            self.visor.cargar(pdf, self._titulo_visor(), abrir=docx)

    def _pdf_fallido(self, clave: str, _mensaje: str) -> None:
        docx = getattr(self, "_docx_previa", None)
        if clave == self._clave and docx is not None and docx.exists():
            self.visor.cargar(docx, f"{docx.name} (texto)", abrir=docx)

    def cerrar(self) -> None:
        self._temporizador.stop()
        self._temporizador.timeout.disconnect()       # (que no genere otra vista previa al cerrar)
        self.visor.mostrar_aviso("")
        if self._temporal is not None:
            shutil.rmtree(self._temporal, ignore_errors=True)
            self._temporal = None


class EditorPlantillas(QWidget):
    """Bloque «Editor de plantillas»: varias plantillas abiertas a la vez. Sus pestañas (con «•» si
    hay cambios sin guardar) van encima de la vista previa; «+» abre otra de Kapito › Plantillas
    y arrastrar una plantilla aquí también la abre."""

    reglas_guardadas = Signal(object)      # Path de la plantilla
    usar_en_conversor = Signal(object)     # Path de la plantilla
    plantilla_anadida = Signal(object)     # Path de una plantilla nueva (añadida a Kapito › Plantillas)

    def __init__(self, config: Configuracion, espacios: Callable[[], Espacios], pdf: ConversorPdf,
                 original: Callable[[], Path | None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config, self._espacios, self.pdf, self._original = config, espacios, pdf, original
        self.setAcceptDrops(True)
        self.barra = QTabBar()
        self.barra.setDocumentMode(True)
        self.barra.setTabsClosable(True)
        self.barra.setMovable(True)
        self.barra.setExpanding(False)
        self.barra.tabCloseRequested.connect(self.cerrar_pestana)
        self.barra.currentChanged.connect(self._pestana_elegida)
        self.barra.tabMoved.connect(self._pestana_movida)
        self.btn_abrir = QToolButton()
        self.btn_abrir.setText("+")
        self.btn_abrir.setToolTip("Abrir otra plantilla en una pestaña")
        self.btn_abrir.setAutoRaise(True)
        self.btn_abrir.setStyleSheet("QToolButton { font-size: 14pt; font-weight: bold; padding: 0 8px; }"
                                     "QToolButton::menu-indicator { image: none; width: 0; }")
        self.btn_abrir.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_abrir = QMenu(self.btn_abrir)
        self.menu_abrir.aboutToShow.connect(self._rellenar_menu)
        self.btn_abrir.setMenu(self.menu_abrir)
        self.cabecera_pestanas = QWidget()           # pestañas + «+»: en la barra del visor
        capa_pestanas = QHBoxLayout(self.cabecera_pestanas)
        capa_pestanas.setContentsMargins(0, 0, 0, 0)
        capa_pestanas.setSpacing(0)
        capa_pestanas.addWidget(self.barra, 1)
        capa_pestanas.addWidget(self.btn_abrir)
        # Barra de iconos del bloque (siempre visible): guardar · nueva · deshacer · rehacer · reglas.
        self.btn_guardar = _boton_icono(icono_editor("guardar"), "Guardar (Ctrl+S): las reglas junto a la "
                                        "plantilla (P_x.reglas.yaml)")
        self.btn_nueva = _boton_icono(icono_doc_accion("+"), "Añadir una plantilla nueva (un Word) y abrirla")
        self.btn_deshacer = _boton_icono(icono_editor("deshacer"), "Deshacer (Ctrl+Z)")
        self.btn_rehacer = _boton_icono(icono_editor("rehacer"), "Rehacer (Ctrl+Mayús+Z)")
        self.btn_general = QPushButton("Usar reglas generales")
        self.btn_general.setToolTip("Quita las reglas propias de esta plantilla (vuelve al Word tal cual)")
        self.btn_usar = QPushButton("Usar en el Conversor")
        self.btn_guardar.clicked.connect(lambda: self.actual and self.actual.guardar())
        self.btn_nueva.clicked.connect(self.nueva_plantilla)
        self.btn_deshacer.clicked.connect(lambda: self.actual and self.actual.deshacer())
        self.btn_rehacer.clicked.connect(lambda: self.actual and self.actual.rehacer())
        self.btn_general.clicked.connect(lambda: self.actual and self.actual._usar_generales())
        self.btn_usar.clicked.connect(lambda: self.actual and self.actual.plantilla
                                      and self.usar_en_conversor.emit(self.actual.plantilla))
        self.herramientas = QHBoxLayout()
        self.herramientas.setContentsMargins(4, 4, 4, 0)
        self.herramientas.setSpacing(2)
        for b in (self.btn_guardar, self.btn_nueva, self.btn_deshacer, self.btn_rehacer):
            self.herramientas.addWidget(b)
        self.herramientas.addSpacing(8)
        self.herramientas.addWidget(self.btn_general)
        self.herramientas.addWidget(self.btn_usar)
        self.herramientas.addStretch(1)
        self.pila = QStackedWidget()
        self.vacio = _texto("No hay plantillas abiertas. Añade un Word «P_…» a Kapito › Plantillas, "
                            "o ábrela con «+».")
        self.vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addLayout(self.herramientas)
        capa.addWidget(self.pila, 1)
        capa.addWidget(self.vacio, 1)
        self.poner_plantillas()

    @property
    def espacios(self) -> Espacios:
        return self._espacios()

    # ----------------------------------------------------------- pestañas
    def editores(self) -> list[EditorPlantilla]:
        return [self.pila.widget(i) for i in range(self.pila.count())]

    @property
    def actual(self) -> EditorPlantilla | None:
        return self.pila.currentWidget()

    @property
    def plantilla(self) -> Path | None:
        return self.actual.plantilla if self.actual is not None else None

    def indice(self, editor: EditorPlantilla) -> int:
        return self.pila.indexOf(editor)

    def __getattr__(self, nombre: str):
        # Lo demás (formulario, visor, guardar…) es de la plantilla de la pestaña activa.
        if nombre.startswith("_") or nombre == "pila":
            raise AttributeError(nombre)
        try:
            actual = object.__getattribute__(self, "pila").currentWidget()
        except AttributeError:
            actual = None
        if actual is None:
            raise AttributeError(nombre)
        return getattr(actual, nombre)

    def _editor_de(self, plantilla: Path) -> EditorPlantilla | None:
        return next((e for e in self.editores() if e.plantilla is not None
                     and Path(e.plantilla) == Path(plantilla)), None)

    def cargar(self, plantilla: Path | None, preguntar: bool = True) -> bool:
        """Abre la plantilla en su pestaña (o activa la que ya tiene)."""
        if plantilla is None:
            return False
        editor = self._editor_de(plantilla)
        if editor is None:
            editor = EditorPlantilla(self.config, self._espacios, self.pdf, self._original)
            editor.reglas_guardadas.connect(self.reglas_guardadas)
            editor.usar_en_conversor.connect(self.usar_en_conversor)
            editor.nueva_pedida.connect(self.nueva_plantilla)
            editor.estado_cambiado.connect(lambda e=editor: (self._rotular(e), self._sincronizar()))
            self.pila.addWidget(editor)
            self.barra.addTab(Path(plantilla).name)
            editor.cargar(Path(plantilla), preguntar=False)
        self.barra.setCurrentIndex(self.indice(editor))
        self._pestana_elegida(self.indice(editor))
        self._rotular(editor)
        return True

    def _pestana_elegida(self, indice: int) -> None:
        if not 0 <= indice < self.pila.count():
            self._colocar_pestanas()
            return
        self.pila.setCurrentIndex(indice)
        self._colocar_pestanas()

    def _pestana_movida(self, desde: int, hasta: int) -> None:
        editor = self.pila.widget(desde)
        self.pila.removeWidget(editor)
        self.pila.insertWidget(hasta, editor)
        self.pila.setCurrentIndex(self.barra.currentIndex())

    def _colocar_pestanas(self) -> None:
        """Las pestañas (y «+»), en la barra del visor de la plantilla activa, junto a las lupas.
        Sin plantillas abiertas, al final de la barra de iconos."""
        actual = self.actual
        hay = actual is not None
        self.pila.setVisible(hay)
        self.vacio.setVisible(not hay)
        if hay:
            actual.visor.poner_en_barra(self.cabecera_pestanas)
        else:
            self.herramientas.addWidget(self.cabecera_pestanas)
        self.cabecera_pestanas.show()
        self._sincronizar()

    def _sincronizar(self) -> None:
        """Los botones de la barra, según la plantilla activa."""
        actual = self.actual
        hay = actual is not None and actual.plantilla is not None
        self.btn_guardar.setEnabled(hay and actual.modificado)
        self.btn_deshacer.setEnabled(hay and actual._posicion > 0)
        self.btn_rehacer.setEnabled(hay and actual._posicion < len(actual._historial) - 1)
        self.btn_general.setEnabled(hay)
        self.btn_usar.setEnabled(hay)

    def _rotular(self, editor: EditorPlantilla) -> None:
        i = self.indice(editor)
        if i >= 0 and editor.plantilla is not None:
            self.barra.setTabText(i, editor.plantilla.name + (" •" if editor.modificado else ""))
            self.barra.setTabToolTip(i, str(editor.plantilla) + ("\nCambios sin guardar" if editor.modificado else ""))

    def cerrar_pestana(self, indice: int) -> None:
        editor = self.pila.widget(indice)
        if editor is None or not editor._preguntar_si_hay_cambios():
            return
        if editor.isAncestorOf(self.cabecera_pestanas):
            self.herramientas.addWidget(self.cabecera_pestanas)  # se queda la barra, no se va con él
        self.barra.removeTab(indice)
        self.pila.removeWidget(editor)
        editor.cerrar()
        editor.deleteLater()
        self._pestana_elegida(self.barra.currentIndex())

    def _rellenar_menu(self) -> None:
        self.menu_abrir.clear()
        abiertas = {str(e.plantilla) for e in self.editores()}
        plantillas = self.espacios.lectura.plantillas_disponibles()
        for p in plantillas:
            accion = self.menu_abrir.addAction(p.name, lambda p=p: self.cargar(p))
            if str(p) in abiertas:
                accion.setText(f"{p.name}  (abierta)")
        if not plantillas:
            nada = self.menu_abrir.addAction("No hay plantillas en Kapito › Plantillas")
            nada.setEnabled(False)
        self.menu_abrir.addSeparator()
        self.menu_abrir.addAction("Añadir una plantilla nueva…", self.nueva_plantilla)

    def nueva_plantilla(self) -> None:
        """Copia un Word a Kapito › Plantillas (con P_) y lo abre en una pestaña."""
        from PySide6.QtWidgets import QFileDialog

        ruta, _ = QFileDialog.getOpenFileName(self, "Añadir una plantilla nueva", str(Path.home()),
                                              "Plantillas Word (*.docx)")
        if not ruta:
            return
        resultado = self.espacios.lectura.anadir([Path(ruta)], self.espacios.lectura.plantillas)
        if resultado.anadidos:
            self.cargar(resultado.anadidos[0])
            self.plantilla_anadida.emit(resultado.anadidos[0])

    def poner_plantillas(self) -> None:
        """Al cambiar Kapito › Plantillas: cierra las que ya no existen; sin ninguna abierta, abre la primera."""
        for editor in self.editores():
            if editor.plantilla is None or not editor.plantilla.exists():
                editor.modificado = False
                self.cerrar_pestana(self.indice(editor))
        if not self.editores():
            disponibles = self.espacios.lectura.plantillas_disponibles()
            if disponibles:
                self.cargar(disponibles[0])
        self._colocar_pestanas()

    # ----------------------------------------------- lo que pide la ventana
    def _preguntar_si_hay_cambios(self) -> bool:
        """Al salir: pregunta por cada plantilla con cambios sin guardar."""
        for editor in self.editores():
            if editor.modificado:
                self.barra.setCurrentIndex(self.indice(editor))
                if not editor._preguntar_si_hay_cambios():
                    return False
        return True

    def _botones(self) -> None:
        for editor in self.editores():
            editor._botones()

    def programar_previa(self, inmediata: bool = False) -> None:
        for editor in self.editores():
            editor.programar_previa(inmediata)

    def cerrar(self) -> None:
        for editor in self.editores():
            editor.cerrar()

    # ---------------------------------------------------------- arrastrar
    def _plantillas_soltadas(self, mime) -> list[Path]:
        from .arrastre import rutas_internas

        return [r for r in rutas_internas(mime) if self.espacios.lectura.es_plantilla(r)
                and r.suffix.lower() == ".docx"]

    def dragEnterEvent(self, evento) -> None:
        if self._plantillas_soltadas(evento.mimeData()):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dropEvent(self, evento) -> None:
        for p in self._plantillas_soltadas(evento.mimeData()):
            self.cargar(p)
        evento.acceptProposedAction()
