"""Conversor: zona de trabajo para pasar un CV al formato HI y guardarlo en el Espacio Kapito.

Formulario de conversión (arriba):
  1. Documento original (del Espacio de Lectura; sigue a la selección).
  2. Plantilla Word (del Espacio de Trabajo, la configurada o cualquier otra).
  3. Revisar el documento final y «Generar»: se guarda en el Espacio Kapito.

Vista de documentos (abajo):  Original ⊕ Plantilla → Convertido
El original y la plantilla solo se ven si se pide (botón del ojo), para
comprobar que son los correctos. En su lugar están los datos extraídos del
original, editables: lo que se cambia ahí se ve en el convertido al momento.

El convertido es una vista previa real: se genera el Word en una carpeta
temporal y Microsoft Word lo pasa a PDF en segundo plano (sin Word, se ve como
texto). La carpeta temporal se borra al cerrar.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSplitter,
    QSplitterHandle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cv_transform.modelo import CV

from ..config import Configuracion
from ..espacios import Espacios, nombre_convertido
from ..servicios import generar
from .arrastre import rutas_externas, rutas_internas
from .editor_cv import EditorCV
from .capas import CapaFlujo
from .iconos import icono_bloque, icono_editor, icono_vista, icono_zona_seccion
from .marca import HIELO_600, TINTA
from .pdf_word import ConversorPdf
from .visor import VisorDocumento

# Columnas: 1 · Doc Candidato (hielo oscuro), 2 · Doc Plantilla (hielo medio), 3 · Doc Kapito (hielo claro)
COLOR_CANDIDATO = "#2E7FA6"
COLOR_PLANTILLA = "#4FAED6"
COLOR_CONVERTIDO = "#A9DEF2"
COLOR_ORIGINAL = COLOR_DATOS = COLOR_CANDIDATO          # (nombres anteriores)
PASO_ELEGIDO = "#2B5F78"                                  # paso con su documento elegido (hielo oscurecido)
# Zonas de sección (Ajustar secciones): un color por sección de la plantilla
SECCIONES_ZONA = ("contacto", "perfil", "experiencia", "proyectos", "formacion", "idiomas", "competencias")
# Orden de los botones de sección en «Ajustar secciones»
ORDEN_ZONAS = ("contacto", "perfil", "experiencia", "formacion", "proyectos", "competencias", "idiomas")
NOMBRES_ZONA = {"contacto": "Contacto", "perfil": "Perfil", "experiencia": "Experiencia", "proyectos": "Proyectos", "formacion": "Formación",
                "idiomas": "Idiomas", "competencias": "Competencias"}
COLORES_ZONA = {"contacto": "#E5534B", "perfil": "#FF8C00", "experiencia": "#F5C518", "proyectos": "#2DD4BF", "formacion": "#3FB950",
                "idiomas": "#58A6FF", "competencias": "#A371F7"}
VERDE_HECHO = "#2FA14A"
EXAMINAR = "__examinar__"
RETARDO_PREVIA_MS = 700
PREFIJO_TEMPORAL = "kapito_previa_"


def limpiar_temporales_antiguos(horas: int = 24) -> None:
    """Borra vistas previas de sesiones anteriores que quedaran (p. ej. tras un cierre forzado)."""
    limite = time.time() - horas * 3600
    for carpeta in Path(tempfile.gettempdir()).glob(PREFIJO_TEMPORAL + "*"):
        try:
            if carpeta.is_dir() and carpeta.stat().st_mtime < limite:
                shutil.rmtree(carpeta, ignore_errors=True)
        except OSError:
            pass


# ======================================================== vista de documentos
class _Asa(QSplitterHandle):
    """Separador entre columnas con el símbolo del paso: ⊕ (se combina con) o → (da como resultado)."""

    def paintEvent(self, _evento) -> None:
        divisor = self.splitter()
        siguiente = divisor.widget(divisor.indexOf(self))
        simbolo = siguiente.property("simbolo") if siguiente is not None else None
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        if simbolo == "mas":
            p.setPen(QPen(QColor(HIELO_600), 2.5))
            p.setBrush(QColor(TINTA))
            p.drawEllipse(c, 10, 10)
            p.drawLine(QPointF(c.x() - 6, c.y()), QPointF(c.x() + 6, c.y()))
            p.drawLine(QPointF(c.x(), c.y() - 6), QPointF(c.x(), c.y() + 6))
        elif simbolo == "flecha":
            flecha = QPainterPath()
            x, y = c.x() - 9, c.y()
            flecha.moveTo(x, y - 4)
            flecha.lineTo(x + 8, y - 4)
            flecha.lineTo(x + 8, y - 10)
            flecha.lineTo(x + 18, y)
            flecha.lineTo(x + 8, y + 10)
            flecha.lineTo(x + 8, y + 4)
            flecha.lineTo(x, y + 4)
            flecha.closeSubpath()
            p.setPen(QPen(QColor(TINTA), 1.5))
            p.setBrush(QColor(HIELO_600))
            p.drawPath(flecha)
        else:
            p.setPen(QPen(self.palette().mid().color(), 1))
            p.drawLine(QPointF(c.x(), 8), QPointF(c.x(), self.height() - 8))
        p.end()


class DivisorSimbolos(QSplitter):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setHandleWidth(26)
        self.setChildrenCollapsible(False)

    def createHandle(self) -> QSplitterHandle:
        return _Asa(self.orientation(), self)


class Columna(QFrame):
    """Columna de la vista de documentos con su título de color."""

    def __init__(self, titulo: str, color: str, contenido: QWidget, simbolo: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("columna_conversor")
        self.setProperty("simbolo", simbolo)
        self.setStyleSheet(f"#columna_conversor {{ border: 2px solid {color}; border-radius: 4px; }}")
        self.titulo = QLabel(titulo)
        self.titulo.setStyleSheet(f"color: {color}; font-weight: bold; font-size: 11pt; padding: 3px 6px;")
        self.contenido = contenido
        capa = QVBoxLayout(self)
        capa.setContentsMargins(2, 2, 2, 2)
        capa.setSpacing(0)
        self.fila_titulo = QHBoxLayout()
        self.fila_titulo.addWidget(self.titulo)
        self.fila_titulo.addStretch(1)
        capa.addLayout(self.fila_titulo)
        capa.addWidget(contenido, 1)
        self.setMinimumWidth(180)


# ================================================================ formulario
ESTILO_FORMULARIO = f"""
#formulario_conversor {{ border: 1px solid palette(mid); border-radius: 4px; }}
QLabel[paso="true"] {{
    background: white; color: {TINTA}; font-weight: bold;
    border-radius: 11px; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px;
    qproperty-alignment: AlignCenter;
}}
QLabel[paso="true"][estado="elegido"] {{ background: {PASO_ELEGIDO}; color: white; }}
QLabel[paso="true"][estado="completo"] {{ background: {HIELO_600}; color: {TINTA}; }}
QComboBox[soltando="true"] {{ border: 2px solid {HIELO_600}; background: rgba(79, 174, 214, 0.28); }}
QPushButton#btn_generar {{
    background: {HIELO_600}; color: {TINTA}; font-weight: bold; padding: 5px 16px;
    border: 1px solid {TINTA}; border-radius: 4px;
}}
QPushButton#btn_generar:hover {{ background: #6CC0E3; }}
QPushButton#btn_generar:disabled {{ background: palette(button); color: palette(mid); border-color: palette(mid); }}
"""


class ReceptorArrastre(QObject):
    """Hace que un campo acepte documentos arrastrados (desde Lectura o el Explorador), como las
    referencias del editor de Unity: se resalta al pasar por encima si lo que llega le sirve.

    ``elegir(rutas, externas)`` devuelve la ruta que acepta (o None); ``soltar(ruta, externa)`` la usa."""

    def __init__(self, campo: QWidget, elegir, soltar) -> None:
        super().__init__(campo)
        self.campo, self.elegir, self.soltar = campo, elegir, soltar
        campo.setAcceptDrops(True)
        campo.installEventFilter(self)

    def _ruta(self, mime) -> tuple[Path | None, bool]:
        internas = rutas_internas(mime)
        if internas:
            return self.elegir(internas, False), False
        return self.elegir(rutas_externas(mime), True), True

    def _resaltar(self, activo: bool) -> None:
        self.campo.setProperty("soltando", activo)
        self.campo.style().unpolish(self.campo)
        self.campo.style().polish(self.campo)

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:
        tipo = evento.type()
        if tipo in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            ruta, _externa = self._ruta(evento.mimeData())
            if ruta is not None:
                evento.acceptProposedAction()
                self._resaltar(True)
            else:
                evento.ignore()
            return True
        if tipo == QEvent.Type.DragLeave:
            self._resaltar(False)
            return False
        if tipo == QEvent.Type.Drop:
            self._resaltar(False)
            ruta, externa = self._ruta(evento.mimeData())
            if ruta is None:
                evento.ignore()
                return True
            evento.acceptProposedAction()
            self.soltar(ruta, externa)
            return True
        return False


def _paso(numero: int) -> QLabel:
    etiqueta = QLabel(str(numero))
    etiqueta.setProperty("paso", True)
    etiqueta.setProperty("estado", "vacio")
    return etiqueta


def _marcar(paso: QLabel, estado: str) -> None:
    """«vacio» (blanco: falta su documento), «elegido» (hielo oscuro) o «completo» (azul: los tres)."""
    if paso.property("estado") != estado:
        paso.setProperty("estado", estado)
        paso.style().unpolish(paso)
        paso.style().polish(paso)


def _boton_zona(icono, ayuda: str, funcion) -> QToolButton:
    b = QToolButton()
    b.setIcon(icono)
    b.setIconSize(QSize(16, 16))
    b.setFixedSize(30, 26)
    b.setToolTip(ayuda)
    b.setStyleSheet("QToolButton { border: 1px solid #3A5568; border-radius: 4px; }"
                    "QToolButton:hover { border-color: #4FAED6; }")
    b.clicked.connect(lambda _=False: funcion())
    return b


def _botones_vista(columna: "Columna", ayuda_documento: str, ayuda_codigo: str) -> tuple[QToolButton, QToolButton]:
    """[folio] ver el documento · [</>] su código (lo que hay configurado detrás), en el título."""
    grupo = QButtonGroup(columna)
    botones = []
    for tipo, ayuda in (("documento", ayuda_documento), ("codigo", ayuda_codigo)):
        b = QToolButton()
        b.setIcon(icono_vista(tipo))
        b.setIconSize(QSize(16, 16))
        b.setFixedSize(30, 26)
        b.setCheckable(True)
        b.setToolTip(ayuda)
        b.setStyleSheet("QToolButton { border: 1px solid #3A5568; border-radius: 4px; }"
                        "QToolButton:checked { background: #2A7BA3; border-color: #6CD4FF; }")
        grupo.addButton(b)
        columna.fila_titulo.addWidget(b)
        botones.append(b)
    return botones[0], botones[1]


class PanelConversor(QWidget):
    original_elegido = Signal(object)     # Path elegido en el paso 1
    plantilla_cambiada = Signal()
    plantilla_anadida = Signal(object)    # Path copiado a Lectura › Plantillas
    original_externo = Signal(object)     # Path de un CV soltado desde fuera de Kapito
    exportar_pdf = Signal(object)         # Path del Word generado
    descargar = Signal(object)            # Path del Word generado (guardar una copia)
    generar_pedido = Signal(str)          # nombre del Word a crear en el Espacio Kapito
    zonas_aplicadas = Signal(object, object)   # Path del CV, textos por sección (o None: por títulos)

    def __init__(self, config: Configuracion, espacios: Callable[[], Espacios],
                 datos: Callable[[], tuple[CV | None, str]], parent: QWidget | None = None) -> None:
        """``datos`` devuelve los datos a convertir (lo editado) o None y el motivo."""
        super().__init__(parent)
        self.config = config
        self._espacios = espacios
        self._datos = datos
        self.original: Path | None = None
        self.generado: Path | None = None
        limpiar_temporales_antiguos()
        self._carpeta_temporal: Path | None = None    # se crea con la primera vista previa
        self._numero = 0
        self._plantilla_pdf: tuple[str, float, Path] | None = None   # (ruta, fecha, pdf) ya convertida
        self.pdf = ConversorPdf(self)
        self.pdf.listo.connect(self._pdf_listo)
        self.pdf.fallido.connect(self._pdf_fallido)

        # ------------------------------------------------- formulario
        formulario = QFrame()
        formulario.setObjectName("formulario_conversor")
        self.setStyleSheet(ESTILO_FORMULARIO)
        titulo = QLabel("Formulario de conversión")
        titulo.setStyleSheet("font-weight: bold; font-size: 11pt;")

        self.paso1, self.paso2, self.paso3 = _paso(1), _paso(2), _paso(3)
        self.combo_original = QComboBox()
        self.combo_original.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo_original.setToolTip("Documento del Espacio de Lectura que se va a convertir")
        self.combo_original.activated.connect(self._original_activado)

        self.combo_plantilla = QComboBox()
        self.combo_plantilla.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo_plantilla.setToolTip("Plantilla Word del formato HI (cabecera, logos y estilos)")
        self.combo_plantilla.activated.connect(self._plantilla_activada)
        # Arrastrar un CV o una plantilla (de Lectura o del Explorador) a su campo.
        self.combo_original.setToolTip(self.combo_original.toolTip() + " · arrastra aquí un CV")
        self.combo_plantilla.setToolTip(self.combo_plantilla.toolTip() + " · arrastra aquí una plantilla")
        ReceptorArrastre(self.combo_original, self._elegir_cv, self._soltar_cv)
        ReceptorArrastre(self.combo_plantilla, self._elegir_plantilla, self._soltar_plantilla)

        self.nombre_salida = QLineEdit()
        self.nombre_salida.setPlaceholderText("Nombre del Word convertido")
        self.nombre_salida.setToolTip("Nombre del Word convertido; se guarda junto al CV, con el prefijo K_")
        self.nombre_salida.textEdited.connect(lambda _t: setattr(self, "_nombre_a_mano", True))
        self.nombre_salida.textChanged.connect(lambda _t: self._actualizar_pasos())
        self._nombre_a_mano = False
        self.estado_previa = QLabel()
        self.estado_previa.setStyleSheet("color: #9FB0BC;")
        self.estado_previa.hide()                    # (los avisos van en la barra de estado)
        self.btn_generar = QPushButton("CV » Kapito")
        self.btn_generar.setObjectName("btn_generar")
        self.btn_generar.setToolTip("Crea el Doc Kapito (el Word convertido) en la carpeta de su CV (Ctrl+G); "
                                    "se activa con los tres pasos elegidos")
        self.btn_generar.clicked.connect(self._generar)
        self.btn_abrir_generado = QPushButton("Abrir")
        self.btn_abrir_generado.setToolTip("Abrir en Word el documento generado")
        self.btn_abrir_generado.clicked.connect(self._abrir_generado)
        self.btn_abrir_generado.setVisible(False)
        self.btn_pdf_generado = QPushButton("PDF…")
        self.btn_pdf_generado.setToolTip("Exportar el documento generado a PDF")
        self.btn_pdf_generado.clicked.connect(lambda: self.generado and self.exportar_pdf.emit(self.generado))
        self.btn_pdf_generado.setVisible(False)
        self.btn_descargar_generado = QPushButton("Descargar…")
        self.btn_descargar_generado.setToolTip("Guardar una copia del Word generado donde quieras")
        self.btn_descargar_generado.clicked.connect(lambda: self.generado and self.descargar.emit(self.generado))
        self.btn_descargar_generado.setVisible(False)

        rejilla = self._rejilla = QGridLayout(formulario)
        rejilla.setContentsMargins(10, 8, 10, 8)
        rejilla.setHorizontalSpacing(8)
        rejilla.addWidget(titulo, 0, 0, 1, 5)
        rejilla.addWidget(self.paso1, 1, 0)
        rejilla.addWidget(QLabel("Doc Candidato (CV)"), 1, 1)
        rejilla.addWidget(self.combo_original, 1, 2)
        rejilla.addWidget(self.paso2, 2, 0)
        rejilla.addWidget(QLabel("Doc Plantilla"), 2, 1)
        rejilla.addWidget(self.combo_plantilla, 2, 2)
        rejilla.addWidget(self.paso3, 3, 0)
        rejilla.addWidget(QLabel("Doc Kapito"), 3, 1)
        rejilla.addWidget(self.nombre_salida, 3, 2)
        # A la derecha del bloque: ajustar las secciones (arriba) y generar (abajo).
        self.btn_secciones = QToolButton()
        self.btn_secciones.setIcon(icono_vista("secciones"))
        self.btn_secciones.setIconSize(QSize(16, 16))
        self.btn_secciones.setFixedSize(30, 26)
        self.btn_secciones.setStyleSheet("QToolButton { border: 1px solid #3A5568; border-radius: 4px; }"
                                         "QToolButton:checked { background: #2A7BA3; border-color: #6CD4FF; }")
        self.btn_secciones.setCheckable(True)
        self.btn_secciones.setToolTip("Encuadrar en el CV las zonas de cada sección de la plantilla (perfil, "
                                      "experiencia, idiomas…) para que la extracción sea exacta")
        self.btn_secciones.toggled.connect(self._ajustar_secciones)
        fila_generar = self._fila_generar = QHBoxLayout()
        fila_generar.addStretch(1)
        fila_generar.addWidget(self.btn_generar)
        rejilla.addLayout(fila_generar, 3, 4)
        # Campos más cortos: 14 partes de 50 (antes 2 de 5, y antes casi todo el ancho).
        rejilla.setColumnStretch(2, 8)       # (campos cortos: 8 partes de 50)
        rejilla.setColumnStretch(3, 28)
        rejilla.setColumnStretch(4, 14)

        # ------------------------------------------- vista de documentos
        self.visor_original = VisorDocumento(texto_vacio="Elige el documento original (paso 1).")
        self.editor = EditorCV()
        self.visor_plantilla = VisorDocumento(texto_vacio="Elige una plantilla (paso 2).")
        self.visor_convertido = VisorDocumento(texto_vacio="Elige el documento original (paso 1).")
        self.codigo_plantilla = QPlainTextEdit()          # lo configurado detrás: sus reglas (YAML)
        self.codigo_plantilla.setReadOnly(True)
        self.codigo_plantilla.setStyleSheet("font-family: Consolas, 'Courier New', monospace; font-size: 9pt;")
        self.codigo_plantilla.setToolTip("Reglas con las que se convierte con esta plantilla (se cambian en el "
                                         "Editor de plantillas)")
        # 1 · Doc Candidato (CV): el documento [folio] o sus datos extraídos, editables [</>]
        self.pila_candidato = QStackedWidget()
        self.pila_candidato.addWidget(self.visor_original)
        self.pila_candidato.addWidget(self.editor)
        self.pila_plantilla = QStackedWidget()
        self.pila_plantilla.addWidget(self.visor_plantilla)
        self.pila_plantilla.addWidget(self.codigo_plantilla)
        self.col_datos = Columna("1 · Doc Candidato (CV)", COLOR_CANDIDATO, self.pila_candidato)
        self.col_original = self.col_datos                # (una sola columna para el CV)
        self.col_plantilla = Columna("2 · Doc Plantilla", COLOR_PLANTILLA, self.pila_plantilla, "mas")
        self.col_convertido = Columna("3 · Doc Kapito", COLOR_CONVERTIDO, self.visor_convertido, "flecha")
        self.ver_original, self.codigo_original = _botones_vista(
            self.col_datos, "Ver el CV del candidato", "Ver los datos extraídos del CV (editables)")
        self.ver_plantilla, self.ver_codigo_plantilla = _botones_vista(
            self.col_plantilla, "Ver la plantilla", "Ver las reglas configuradas para esta plantilla")
        # «Ajustar secciones»: en la barra del visor del CV, junto a «ajustar a la página»
        self.visor_original.poner_junto_a_ajustar(self.btn_secciones)
        self.barra_zonas = self._barra_zonas()
        self.col_datos.layout().insertWidget(1, self.barra_zonas)
        self.barra_zonas.hide()
        self._zonas: dict = {}
        self._historial_zonas: list[dict] = []
        self._pos_zonas = -1
        self.visor_original.cargado.connect(self._original_cargado)
        for teclas, funcion in (((QKeySequence.StandardKey.Delete,), self._quitar_zona),
                                ((QKeySequence("Ctrl+Z"),), self._deshacer_zonas),
                                ((QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")), self._rehacer_zonas)):
            for tecla in teclas:
                atajo = QShortcut(QKeySequence(tecla), self.pila_candidato)
                atajo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                atajo.activated.connect(funcion)
        self.divisor = DivisorSimbolos()
        for col in (self.col_datos, self.col_plantilla, self.col_convertido):
            self.divisor.addWidget(col)
            self.divisor.setStretchFactor(self.divisor.indexOf(col), 1)

        titulo_vista = QLabel("Vista de documentos")
        titulo_vista.setStyleSheet("font-weight: bold; font-size: 11pt;")
        capa = QVBoxLayout(self)
        capa.setContentsMargins(4, 4, 4, 4)
        capa.addWidget(formulario)
        capa.addSpacing(4)
        capa.addWidget(titulo_vista)
        capa.addWidget(self.divisor, 1)

        self._temporizador = QTimer(self, singleShot=True, interval=RETARDO_PREVIA_MS)
        self._temporizador.timeout.connect(self.actualizar_previa)
        self.editor.modificado.connect(self.programar_previa)

        (self.ver_original if config.conversor_ver("original") else self.codigo_original).setChecked(True)
        (self.ver_plantilla if config.conversor_ver("plantilla", True) else self.ver_codigo_plantilla).setChecked(True)
        self.ver_original.toggled.connect(lambda v: self._ver("original", v))
        self.ver_plantilla.toggled.connect(lambda v: self._ver("plantilla", v))
        self._columnas_visibles()
        self.poner_plantillas()
        self._mostrar_plantilla()
        self._actualizar_pasos()

    def poner_acciones(self, reextraer, generar_todos) -> None:
        """(Ya no hay botones de «Volver a extraer» ni «Generar todos» en el formulario: siguen en los
        menús y con sus atajos.)"""

    # ============================================================ estado
    @property
    def _temporal(self) -> Path:
        if self._carpeta_temporal is None or not self._carpeta_temporal.is_dir():
            self._carpeta_temporal = Path(tempfile.mkdtemp(prefix=PREFIJO_TEMPORAL))
        return self._carpeta_temporal

    @property
    def espacios(self) -> Espacios:
        return self._espacios()

    def _actualizar_pasos(self) -> None:
        """Pasos: blanco si falta su documento, hielo oscuro si está; con los tres, todos en azul y se
        activa «CV » Kapito»."""
        elegidos = [self.original is not None, bool(self.config.plantilla), bool(self.nombre_salida.text().strip())]
        completo = all(elegidos)
        for paso, elegido in zip((self.paso1, self.paso2, self.paso3), elegidos):
            _marcar(paso, "completo" if completo else "elegido" if elegido else "vacio")
        cv, _motivo = self._datos()
        self.btn_generar.setEnabled(completo and cv is not None)

    def _columnas_visibles(self) -> None:
        """Cada columna muestra su documento [folio] o su código [</>]."""
        self.pila_candidato.setCurrentIndex(0 if self.ver_original.isChecked() else 1)
        self.pila_plantilla.setCurrentIndex(0 if self.ver_plantilla.isChecked() else 1)
        if not self.ver_plantilla.isChecked():
            self._mostrar_codigo_plantilla()
        # Mismo ancho para todas las columnas visibles (el editor pediría casi todo el sitio).
        self.divisor.setSizes([1000 if self.divisor.widget(i).isVisibleTo(self) else 0
                               for i in range(self.divisor.count())])
        self.divisor.update()
        for i in range(self.divisor.count()):
            self.divisor.handle(i).update()

    def _ver(self, que: str, ver: bool) -> None:
        self.config.poner_conversor_ver(que, ver)
        self._columnas_visibles()
        if que == "plantilla" and ver:
            self._mostrar_plantilla()
        if que == "original" and ver:
            self._mostrar_original()

    # ============================================== zonas de sección
    def _secciones_plantilla(self) -> list[str]:
        try:
            secciones = (self.config.cargar_reglas().get("salida") or {}).get("secciones")
        except Exception:  # noqa: BLE001
            secciones = None
        # Contacto siempre (es la cabecera del CV: nombre, ubicación, LinkedIn…)
        return ["contacto"] + [s for s in (secciones or SECCIONES_ZONA) if s in NOMBRES_ZONA and s != "contacto"]

    def _barra_zonas(self) -> QWidget:
        """Sobre el CV: las secciones de la plantilla (elige una y arrastra para dibujar su zona) y
        detectar, aplicar, por títulos o cancelar."""
        barra = QFrame()
        barra.setObjectName("barra_zonas")
        barra.setStyleSheet("#barra_zonas { background: rgba(42, 123, 163, 40); border: 1px solid #2A7BA3;"
                            " border-radius: 4px; }")
        capa = QVBoxLayout(barra)
        capa.setContentsMargins(6, 4, 6, 4)
        capa.setSpacing(4)
        caja_chips = QWidget()
        caja_chips.setStyleSheet("background: transparent;")
        self.fila_chips = CapaFlujo(caja_chips, espacio=4)
        capa.addWidget(caja_chips)
        ayuda = QLabel("Elige una sección; con «+» arrastra sobre el CV para añadir su zona. Mueve o "
                       "redimensiona los recuadros desde sus bordes; Supr o clic derecho quita el elegido.")
        ayuda.setWordWrap(True)
        ayuda.setStyleSheet("color: #9FB0BC; background: transparent;")
        capa.addWidget(ayuda)
        acciones = QHBoxLayout()
        acciones.setSpacing(3)
        self.btn_zona_auto = _boton_zona(icono_vista("secciones"), "Automático: las zonas que propone Kapito "
                                         "(por los títulos y el contenido del CV)", self._detectar_zonas)
        self.btn_zona_anadir = _boton_zona(icono_bloque("anadir", "#3FB950"), "Añadir una zona a la sección "
                                           "elegida: arrastra sobre el CV", self._anadir_zona)
        self.btn_zona_quitar = _boton_zona(icono_bloque("cerrar", "#E5534B"), "Quitar la zona elegida (Supr)",
                                           self._quitar_zona)
        self.btn_zona_deshacer = _boton_zona(icono_editor("deshacer"), "Deshacer (Ctrl+Z)", self._deshacer_zonas)
        self.btn_zona_rehacer = _boton_zona(icono_editor("rehacer"), "Rehacer (Ctrl+Y)", self._rehacer_zonas)
        for b in (self.btn_zona_auto, self.btn_zona_anadir, self.btn_zona_quitar):
            acciones.addWidget(b)
        acciones.addSpacing(8)
        acciones.addWidget(self.btn_zona_deshacer)
        acciones.addWidget(self.btn_zona_rehacer)
        acciones.addStretch(1)
        for texto, ayuda_b, funcion in (
                ("Auto", "Sin zonas a mano: las secciones se reconocen solas (por sus títulos y contenido)",
                 self._quitar_zonas),
                ("Cancelar", "Salir sin cambiar nada", lambda: self.btn_secciones.setChecked(False))):
            b = QPushButton(texto)
            b.setToolTip(ayuda_b)
            b.clicked.connect(lambda _=False, f=funcion: f())
            acciones.addWidget(b)
        self.btn_aplicar_zonas = QPushButton("Aplicar")
        self.btn_aplicar_zonas.setObjectName("btn_generar")
        self.btn_aplicar_zonas.setToolTip("Guardar las zonas y volver a extraer el CV con ellas")
        self.btn_aplicar_zonas.clicked.connect(self._aplicar_zonas)
        acciones.addWidget(self.btn_aplicar_zonas)
        capa.addLayout(acciones)
        self._chips: dict[str, QToolButton] = {}
        return barra

    def _poner_chips(self) -> None:
        while self.fila_chips.count():
            item = self.fila_chips.takeAt(0)
            if item.widget():
                item.widget().hide()                  # (deleteLater tarda: que no se vea mientras)
                item.widget().deleteLater()
        self._chips = {}
        en_plantilla = self._secciones_plantilla()
        for clave in [c for c in ORDEN_ZONAS if c in en_plantilla]:
            color = COLORES_ZONA.get(clave, "#4FAED6")
            b = QToolButton()                          # icono de la sección y cuántas zonas tiene
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            # Dentro: el icono a la izquierda y el número de zonas a la derecha
            b.setFixedSize(60, 32)
            capa_b = QHBoxLayout(b)
            capa_b.setContentsMargins(6, 0, 8, 0)
            icono_b = QLabel()
            icono_b.setPixmap(icono_zona_seccion(clave, color).pixmap(20, 20))
            numero_b = QLabel("0")
            numero_b.setObjectName("numero_zonas")
            for etiqueta in (icono_b, numero_b):
                etiqueta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                etiqueta.setStyleSheet("background: transparent; border: none; color: white; font-weight: bold;")
            capa_b.addWidget(icono_b)
            capa_b.addStretch(1)
            capa_b.addWidget(numero_b)
            c = QColor(color)
            b.setStyleSheet(f"QToolButton {{ border: 2px solid {color}; border-radius: 5px; padding: 2px 5px;"
                            f" color: white; font-weight: bold; }}"
                            f"QToolButton:checked {{ background: rgba({c.red()}, {c.green()}, {c.blue()}, 110);"
                            " border-width: 3px; }")
            b.setToolTip(f"Dibujar una zona de «{NOMBRES_ZONA[clave]}»")
            b.toggled.connect(lambda marcado, c=clave: self._chip_elegido(c, marcado))
            self.fila_chips.addWidget(b)
            self._chips[clave] = b
        self._contar_zonas()

    def _contar_zonas(self) -> None:
        for clave, b in self._chips.items():
            n = len(self._zonas.get(clave, []))
            b.findChild(QLabel, "numero_zonas").setText(str(n))
            b.setToolTip(f"{NOMBRES_ZONA[clave]}: {n} zona{'s' if n != 1 else ''} (elígela y pulsa «+» para "
                         "añadir otra)")

    def _chip_elegido(self, clave: str, marcado: bool) -> None:
        """Sección elegida: «+» añade una zona suya; al elegir una zona, se elige su sección."""
        if marcado:
            for otra, b in self._chips.items():
                if otra != clave and b.isChecked():
                    b.blockSignals(True)
                    b.setChecked(False)
                    b.blockSignals(False)
        self.visor_original.dibujar_zona(None)
        self._botones_zonas()

    def _seccion_elegida(self) -> str | None:
        return next((c for c, b in self._chips.items() if b.isChecked()), None)

    def _zona_tocada(self, clave: str) -> None:
        chip = self._chips.get(clave)
        if chip is not None and not chip.isChecked():
            chip.blockSignals(True)
            chip.setChecked(True)
            chip.blockSignals(False)
            self._chip_elegido(clave, True)
        self._botones_zonas()

    def _botones_zonas(self) -> None:
        self.btn_zona_anadir.setEnabled(self._seccion_elegida() is not None)
        self.btn_zona_quitar.setEnabled(self.visor_original.zona_elegida() is not None)
        self.btn_zona_deshacer.setEnabled(self._pos_zonas > 0)
        self.btn_zona_rehacer.setEnabled(self._pos_zonas < len(self._historial_zonas) - 1)

    def _anadir_zona(self) -> None:
        clave = self._seccion_elegida()
        if clave is not None:
            self.visor_original.dibujar_zona(clave)

    def _quitar_zona(self) -> None:
        if self.barra_zonas.isVisible():
            self.visor_original.quitar_zona_elegida()
            self._botones_zonas()

    # Deshacer / rehacer de las zonas
    def _apuntar_zonas(self, reiniciar: bool = False) -> None:
        import copy

        if reiniciar:
            self._historial_zonas, self._pos_zonas = [], -1
        self._historial_zonas = self._historial_zonas[:self._pos_zonas + 1] + [copy.deepcopy(self._zonas)]
        self._pos_zonas = len(self._historial_zonas) - 1
        self._botones_zonas()

    def _ir_zonas(self, paso: int) -> None:
        import copy

        nueva = self._pos_zonas + paso
        if not self.barra_zonas.isVisible() or not 0 <= nueva < len(self._historial_zonas):
            return
        self._pos_zonas = nueva
        self._zonas = copy.deepcopy(self._historial_zonas[nueva])
        self.visor_original.elegir_zona(None)
        self._editar()
        self._botones_zonas()

    def _deshacer_zonas(self) -> None:
        self._ir_zonas(-1)

    def _rehacer_zonas(self) -> None:
        self._ir_zonas(1)

    def _ajustar_secciones(self, activo: bool) -> None:
        if not activo:
            self.visor_original.terminar_zonas()
            self.barra_zonas.hide()
            return
        if self.original is None:
            self.btn_secciones.setChecked(False)
            return
        self.ver_original.setChecked(True)               # las zonas se ajustan sobre el CV
        self._mostrar_original()
        if self.visor_original.documento_pdf() is not None:
            self._empezar_zonas()

    def _original_cargado(self) -> None:
        if self.btn_secciones.isChecked() and not self.barra_zonas.isVisible():
            self._empezar_zonas()

    def _empezar_zonas(self) -> None:
        from cv_transform.zonas import de_json

        guardadas = de_json(self.config.zonas(self.original))
        self._zonas = guardadas or self._zonas_automaticas()
        self._poner_chips()
        self.barra_zonas.show()
        self._editar()
        self._apuntar_zonas(reiniciar=True)

    def _editar(self) -> None:
        self.visor_original.editar_zonas(self._zonas, COLORES_ZONA, NOMBRES_ZONA, self._zonas_editadas)
        self.visor_original._al_elegir_zona = self._zona_tocada
        self._contar_zonas()

    def _zonas_editadas(self, zonas: dict) -> None:
        self._zonas = zonas
        self._contar_zonas()
        self._apuntar_zonas()

    def _zonas_automaticas(self) -> dict:
        from cv_transform.extractores.reglas import ExtractorReglas
        from cv_transform.zonas import zonas_automaticas

        pdf = self.visor_original.documento_pdf()
        if pdf is None or self.original is None:
            return {}
        try:
            extractor = ExtractorReglas(self.config.cargar_reglas())
            secciones = extractor.secciones_por_titulos(extractor.leer(self.original))
            zonas = zonas_automaticas(pdf, secciones)
        except Exception:  # noqa: BLE001 - sin propuesta: se dibujan a mano
            return {}
        return {k: v for k, v in zonas.items() if k in self._secciones_plantilla()}

    def _detectar_zonas(self) -> None:
        self._zonas = self._zonas_automaticas()
        self.visor_original.elegir_zona(None)
        self._editar()
        self._apuntar_zonas()

    def _quitar_zonas(self) -> None:
        if self.original is not None:
            self.config.poner_zonas(self.original, None)
            self.zonas_aplicadas.emit(self.original, None)
        self.btn_secciones.setChecked(False)

    def _aplicar_zonas(self) -> None:
        from cv_transform.zonas import a_json, textos_en_zonas

        pdf = self.visor_original.documento_pdf()
        if self.original is None or pdf is None:
            return
        zonas = {k: v for k, v in self._zonas.items() if v}
        self.config.poner_zonas(self.original, a_json(zonas))
        self.zonas_aplicadas.emit(self.original, textos_en_zonas(pdf, zonas) if zonas else None)
        self.btn_secciones.setChecked(False)

    # ======================================================= paso 1
    def poner_documentos(self, documentos: list[Path], raiz: Path) -> None:
        """Documentos del Espacio de Lectura que se pueden elegir como original."""
        actuales = [self.combo_original.itemData(i) for i in range(self.combo_original.count())]
        nuevos = [str(d) for d in documentos]
        if actuales == nuevos:
            return
        self.combo_original.blockSignals(True)
        self.combo_original.clear()
        for d in documentos:
            self.combo_original.addItem(d.relative_to(raiz).as_posix().replace("/", "  ›  "), str(d))
        self.combo_original.blockSignals(False)
        self._seleccionar_en_combo()

    def _seleccionar_en_combo(self) -> None:
        i = self.combo_original.findData(str(self.original)) if self.original else -1
        if i < 0 and self.original is not None:
            self.combo_original.addItem(self.original.name, str(self.original))
            i = self.combo_original.count() - 1
        self.combo_original.setCurrentIndex(i)

    def poner_original(self, ruta: Path | None) -> None:
        """Documento a convertir (normalmente, el seleccionado en el Espacio de Lectura)."""
        cambia = ruta != self.original
        if cambia and self.btn_secciones.isChecked():
            self.btn_secciones.setChecked(False)          # (las zonas son de otro CV)
        self.original = ruta
        self._seleccionar_en_combo()
        if cambia:
            self.generado = None
            self.btn_abrir_generado.setVisible(False)
            self.btn_pdf_generado.setVisible(False)
            self.btn_descargar_generado.setVisible(False)
            self._nombre_a_mano = False
            self._proponer_nombre()
        self._mostrar_original()
        self._actualizar_pasos()
        self.programar_previa(inmediata=cambia)

    def _elegir_cv(self, rutas: list[Path], externas: bool) -> Path | None:
        lectura = self.espacios.lectura
        return next((r for r in rutas if r.suffix.lower() in (".pdf", ".docx")
                     and (externas or lectura.es_cv(r))), None)

    def _soltar_cv(self, ruta: Path, externa: bool) -> None:
        if externa:
            self.original_externo.emit(ruta)
        elif ruta != self.original:
            self.original_elegido.emit(ruta)

    def _elegir_plantilla(self, rutas: list[Path], externas: bool) -> Path | None:
        lectura = self.espacios.lectura
        return next((r for r in rutas if r.suffix.lower() == ".docx"
                     and (externas or lectura.es_plantilla(r))), None)

    def _soltar_plantilla(self, ruta: Path, externa: bool) -> None:
        plantilla = self.importar_plantilla(ruta) if externa else ruta
        if plantilla is not None:
            self.cambiar_plantilla(plantilla)

    def importar_plantilla(self, ruta: Path) -> Path | None:
        """Copia un Word de fuera a Lectura › Plantillas (con su prefijo P_) y lo devuelve."""
        lectura = self.espacios.lectura
        copia = lectura.anadir([Path(ruta)], lectura.plantillas).anadidos
        if copia:
            self.plantilla_anadida.emit(copia[0])
        return copia[0] if copia else None

    def _proponer_nombre(self) -> None:
        """«K_<CV> (<plantilla>).docx», salvo que el usuario lo haya escrito a mano."""
        if not self._nombre_a_mano:
            self.nombre_salida.setText(nombre_convertido(self.original, self.config.plantilla)
                                       if self.original else "")

    def _original_activado(self, indice: int) -> None:
        ruta = Path(self.combo_original.itemData(indice))
        if ruta != self.original:
            self.original_elegido.emit(ruta)

    def _mostrar_original(self) -> None:
        if not self.ver_original.isChecked():
            return
        ruta = self.original
        if ruta is None:
            self.visor_original.cargar(None)
        elif ruta.suffix.lower() == ".docx" and self.pdf.activo:
            self.visor_original.mostrar_aviso("Abriendo el Word con Microsoft Word…", ruta.name)
            self.pdf.pedir("original", ruta, self._temporal / "original.pdf")
        else:
            self.visor_original.cargar(ruta)

    # ======================================================= paso 2
    def poner_plantillas(self) -> None:
        """Plantillas: la elegida y las de Lectura › Plantillas; «Examinar…» añade otra."""
        try:
            disponibles = self.espacios.lectura.plantillas_disponibles()
        except OSError:
            disponibles = []
        actual = self.config.plantilla
        if not actual and disponibles:              # sin plantilla elegida: la primera de Plantillas
            actual = self.config.plantilla = str(disponibles[0])
            self.plantilla_cambiada.emit()
        candidatas: list[Path] = ([Path(actual)] if actual else []) + disponibles
        firma = [str(c) for c in candidatas]
        if firma == getattr(self, "_firma_plantillas", None):
            return                                  # nada nuevo (se llama con cada cambio en Lectura)
        self._firma_plantillas = firma
        self.combo_plantilla.blockSignals(True)
        self.combo_plantilla.clear()
        vistas: set[str] = set()
        for c in candidatas:
            clave = str(c).lower()
            if clave in vistas:
                continue
            vistas.add(clave)
            self.combo_plantilla.addItem(c.name, str(c))
            self.combo_plantilla.setItemData(self.combo_plantilla.count() - 1, str(c), Qt.ItemDataRole.ToolTipRole)
        if not candidatas:
            self.combo_plantilla.addItem("(sin plantilla: Word sin cabecera ni logos)", "")
        self.combo_plantilla.addItem("Examinar…", EXAMINAR)
        self.combo_plantilla.setCurrentIndex(0)
        self.combo_plantilla.blockSignals(False)
        self._actualizar_pasos()

    def _plantilla_activada(self, indice: int) -> None:
        dato = self.combo_plantilla.itemData(indice)
        if dato == EXAMINAR:
            ruta, _ = QFileDialog.getOpenFileName(self, "Plantilla Word", str(Path.home()), "Word (*.docx)")
            if not ruta:
                self.combo_plantilla.setCurrentIndex(0)
                return
            # Las plantillas viven en Lectura › Plantillas: se copia allí (con su prefijo P_).
            copia = self.importar_plantilla(Path(ruta))
            if copia is None:
                self.combo_plantilla.setCurrentIndex(0)
                return
            dato = str(copia)
        if dato and dato != self.config.plantilla:
            self.cambiar_plantilla(Path(dato))
        elif not dato:
            self.combo_plantilla.setCurrentIndex(0)

    def cambiar_plantilla(self, ruta: Path) -> None:
        self.config.plantilla = str(ruta)
        self._firma_plantillas = None
        self._proponer_nombre()
        self.poner_plantillas()
        self.plantilla_cambiada.emit()
        self._mostrar_plantilla()
        if not self.ver_plantilla.isChecked():
            self._mostrar_codigo_plantilla()
        self.programar_previa(inmediata=True)

    def _mostrar_codigo_plantilla(self) -> None:
        import yaml

        try:
            reglas = self.config.cargar_reglas()
            texto = yaml.safe_dump(reglas, allow_unicode=True, sort_keys=False, width=100)
        except Exception as e:  # noqa: BLE001 - se muestra el motivo
            texto = f"# No se han podido leer las reglas: {e}"
        nombre = Path(self.config.plantilla).name if self.config.plantilla else "(sin plantilla)"
        self.codigo_plantilla.setPlainText(f"# Reglas de conversión con {nombre}\n" + texto)

    def _mostrar_plantilla(self) -> None:
        if not self.ver_plantilla.isChecked():
            return
        plantilla = self.config.plantilla
        if not plantilla:
            self.visor_plantilla.mostrar_aviso("No hay plantilla: el Word se genera sin cabecera ni logos.")
            return
        ruta = Path(plantilla)
        if not self.pdf.activo:
            self.visor_plantilla.cargar(ruta, f"{ruta.name} (texto)")
            return
        fecha = ruta.stat().st_mtime if ruta.exists() else 0.0
        if self._plantilla_pdf and self._plantilla_pdf[:2] == (str(ruta), fecha) and self._plantilla_pdf[2].exists():
            self.visor_plantilla.cargar(self._plantilla_pdf[2], ruta.name, abrir=ruta)
            return
        self.visor_plantilla.mostrar_aviso("Abriendo la plantilla con Microsoft Word…", ruta.name)
        self._numero += 1
        pdf = self._temporal / f"plantilla_{self._numero}.pdf"
        self._plantilla_pdf = (str(ruta), fecha, pdf)
        self.pdf.pedir("plantilla", ruta, pdf)

    # ======================================================= paso 3
    def programar_previa(self, inmediata: bool = False) -> None:
        self._temporizador.start(0 if inmediata else RETARDO_PREVIA_MS)

    def actualizar_previa(self) -> None:
        """Genera el Word convertido en la carpeta temporal y lo muestra."""
        self._actualizar_pasos()
        if self.original is None:
            self.visor_convertido.mostrar_aviso("Elige el documento original (paso 1).")
            self.estado_previa.setText("")
            return
        cv, motivo = self._datos()
        if cv is None:
            self.visor_convertido.mostrar_aviso(motivo or "Esperando a los datos del documento…")
            self.estado_previa.setText(motivo.splitlines()[0] if motivo else "")
            return
        self._numero += 1
        docx = self._temporal / f"previa_{self._numero}.docx"
        try:
            generar(cv, docx, self.config.plantilla, self.config.cargar_reglas())
        except Exception as e:  # noqa: BLE001 - se muestra al usuario
            self.visor_convertido.mostrar_aviso(f"No se ha podido generar la vista previa:\n{e}")
            self.estado_previa.setText("Error al generar la vista previa")
            return
        self._borrar_previas_antiguas(docx)
        nombre = self.nombre_salida.text() or docx.name
        if self.pdf.pedir("convertido", docx, docx.with_suffix(".pdf")):
            self.estado_previa.setText("Preparando la vista previa con Microsoft Word…")
            if self.visor_convertido.ruta is None:
                self.visor_convertido.mostrar_aviso("Preparando la vista previa…", nombre)
        else:
            self._previa_texto(docx, "Vista previa como texto (sin Microsoft Word no se ve la maquetación)")

    def _previa_texto(self, docx: Path, motivo: str) -> None:
        nombre = self.nombre_salida.text() or docx.name
        self.visor_convertido.cargar(docx, f"{nombre} · vista previa (texto)", abrir=docx)
        self.estado_previa.setText(motivo)

    def _borrar_previas_antiguas(self, actual: Path) -> None:
        for f in self._temporal.glob("previa_*"):
            if f.stem != actual.stem and f.stem != (self.visor_convertido.ruta.stem
                                                    if self.visor_convertido.ruta else ""):
                f.unlink(missing_ok=True)

    def _pdf_listo(self, clave: str, pdf: Path) -> None:
        if clave == "convertido":
            nombre = self.nombre_salida.text() or pdf.name
            self.visor_convertido.cargar(pdf, f"{nombre} · vista previa", abrir=pdf.with_suffix(".docx"))
            self.estado_previa.setText("Vista previa actualizada. Revisa el documento y pulsa «Generar».")
        elif clave == "plantilla":
            plantilla = Path(self.config.plantilla) if self.config.plantilla else None
            self.visor_plantilla.cargar(pdf, plantilla.name if plantilla else pdf.name, abrir=plantilla)
        elif clave == "original" and self.original is not None:
            self.visor_original.cargar(pdf, self.original.name, abrir=self.original)

    def _pdf_fallido(self, clave: str, mensaje: str) -> None:
        if clave == "convertido":
            ultimo = sorted(self._temporal.glob("previa_*.docx"), key=lambda p: p.stat().st_mtime) \
                if self._carpeta_temporal else []
            if ultimo:
                self._previa_texto(ultimo[-1], f"Word no ha podido preparar la vista previa ({mensaje}); "
                                               "se muestra como texto")
        elif clave == "plantilla" and self.config.plantilla:
            self.visor_plantilla.cargar(Path(self.config.plantilla), "Plantilla (texto)")
        elif clave == "original" and self.original is not None:
            self.visor_original.cargar(self.original)

    def _generar(self) -> None:
        nombre = self.nombre_salida.text().strip()
        if not nombre and self.original is not None:
            nombre = f"{self.original.stem}_HI.docx"
        self.generar_pedido.emit(nombre)

    def marcar_generado(self, salida: Path) -> None:
        self.generado = salida
        self.nombre_salida.setText(salida.name)
        self.estado_previa.setText(f"✓ Generado junto al CV, en «{salida.parent.name}»: {salida.name}")
        self._actualizar_pasos()

    def _abrir_generado(self) -> None:
        if self.generado and self.generado.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.generado)))

    # ========================================================== cierre
    def cerrar(self) -> None:
        """Cierra Word (si se abrió) y borra las vistas previas (llevan datos personales)."""
        self._temporizador.stop()
        self.pdf.cerrar()
        for visor in (self.visor_original, self.visor_plantilla, self.visor_convertido):
            visor.mostrar_aviso("")
        if self._carpeta_temporal is not None:
            shutil.rmtree(self._carpeta_temporal, ignore_errors=True)
            self._carpeta_temporal = None

