"""Panel de Espacios de Trabajo: candidatos, sus CVs y convertidos, y las plantillas.

Con el ojo se elige qué se ve:
- Ver Docs: los CVs de todos los candidatos (icono de Word o PDF).
- Ver Plantillas: las plantillas del conversor.
- Ver Kapito: los Word generados con el conversor (icono con la foca de Kapito).
- Ver Todo: las carpetas de Kapito, como en el Explorador de Windows: Candidatos (una
  carpeta por candidato, «0001-Juan_Perez», con su CV_ y sus K_) y Plantillas (cada
  plantilla con sus reglas). Arriba, la ruta (Kapito » Candidatos » …): cada tramo lleva
  a esa carpeta y admite soltar documentos. Doble clic (o Intro) entra; Retroceso o Alt+↑ sube.
No se crean carpetas: se añaden y eliminan candidatos (y plantillas).

Estado de cada documento con un icono (el texto, al pasar el ratón): error,
aviso, revisar, correcto, procesando. Un clic en un documento con error pide su
informe. Buscador por nombre y filtros por carpetas y fechas.

Atajos: Ctrl+C / Ctrl+V copian y pegan (también con el Explorador de Windows),
Ctrl+Z / Ctrl+Shift+Z deshacen y rehacen, Ctrl+R renombra, Supr quita.
"""

from __future__ import annotations

import datetime as dt
import shutil
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QDate, QEasingCurve, QItemSelectionModel, QMimeData, QVariantAnimation, QModelIndex, QPoint, QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QPen,
    QBrush,
    QColor,
    QDesktopServices,
    QDrag,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QIcon,
    QKeySequence,
    QPalette,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFileIconProvider,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QProxyStyle,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleFactory,
    QStyleOptionToolButton,
    QStyleOptionViewItem,
    QStylePainter,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from shiboken6 import isValid

from ..caducidad import DIAS_AVISO, dias_restantes
from ..espacios import (
    EntradaPapelera,
    ErrorEspacio,
    Espacios,
    fecha_entrada,
    nombre_convertido,
    ruta_libre,
    ruta_reglas,
)
from ..filtros import FiltroDocumentos, dentro_de
from .arrastre import mime_documentos, rutas_externas, rutas_internas
from .calendario import CalendarioIntervalo
from .historial import OperacionHecha
from .iconos import (
    icono_buscar,
    icono_candidato,
    icono_fichero,
    icono_seccion,
    icono_ojo,
    icono_carpeta,
    icono_descargar,
    icono_dividir,
    icono_carpeta_candidato,
    icono_doc_accion,
    icono_calendario,
    icono_prohibido,
    icono_estado,
    icono_filtro,
    icono_subir,
)

RUTA = Qt.ItemDataRole.UserRole
TIPO = Qt.ItemDataRole.UserRole + 1
CLAVE = Qt.ItemDataRole.UserRole + 2      # valor para ordenar cada columna
CARPETA, DOCUMENTO = "carpeta", "documento"
PADRE = "padre"            # fila «..»: volver a la carpeta de arriba
FILTRO_DIALOGO = "Documentos (*.pdf *.docx)"
FORMATO_FECHA = "%d/%m/%Y"
FORMATO_FECHA_HORA = "%d/%m/%Y %H:%M"
NOMBRE_RAIZ = "Kapito"
REGLAS = "reglas"          # fila de las reglas de una plantilla (debajo de ella)
SEPARADOR_RUTA = "»"

# Columnas comunes a las tres vistas
COL_NOMBRE, COL_ESTADO, COL_FECHA = 0, 1, 2
COL_DOCS = 3          # árboles: nº de documentos de la carpeta
COL_CARPETA = 3       # tabla: carpeta del documento (en resultados de búsqueda)

# Qué muestra el espacio (el ojo): listas de un tipo de documento, o las carpetas.
MODOS = {"todo": ("Todo", "Carpetas de Kapito: Candidatos (con sus CVs y convertidos) y Plantillas"),
         "docs": ("Candidatos", "CVs de los candidatos (Word y PDF)"),
         "plantillas": ("Plantillas", "Plantillas Word del conversor"),
         "kapito": ("Convertidos", "Word generados con el conversor")}
MODOS_ANTERIORES = {"lectura": "docs", "todos": "todo"}

# Estado (comienzo del texto que da la ventana) -> icono y orden al ordenar por estado.
ESTADOS = {
    "Convertido": ("ok", 5),
    "Error": ("error", 0),
    "Aviso": ("aviso", 1),
    "Revisar": ("revisar", 2),
    "Procesando": ("procesando", 3),
    "Pendiente": ("pendiente", 4),
    "Listo": ("ok", 5),
    "Generado": ("ok", 5),
}


def fecha_documento(ruta: Path) -> dt.datetime | None:
    """Fecha en que el documento entró en el espacio (no cambia al moverlo ni editarlo)."""
    return fecha_entrada(ruta)


NARANJA_CADUCA = QColor(232, 140, 40, 105)   # fila de un CV que caduca en menos de un mes
ROJO_MARCADO = QColor(224, 68, 62, 110)       # fila marcada para llevar a la papelera
CADUCA = Qt.ItemDataRole.UserRole + 3         # la fila es de un documento que caduca pronto


def mostrar_en_explorador(ruta: Path) -> None:
    """Abre el Explorador de Windows con el fichero seleccionado (en otros sistemas, su carpeta)."""
    import subprocess
    import sys

    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{Path(ruta)}"')
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent)))


def tipo_estado(estado: str) -> str:
    """'Error: …' -> 'error'; '' si no hay estado."""
    clave = next((k for k in ESTADOS if estado.startswith(k)), None)
    return ESTADOS[clave][0] if clave else ""


class Elemento(QTreeWidgetItem):
    """Fila ordenable: carpetas siempre antes que documentos; fechas por su valor real."""

    def __lt__(self, otro: QTreeWidgetItem) -> bool:
        arbol = self.treeWidget()
        col = arbol.sortColumn() if arbol else 0
        ascendente = (arbol.header().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder) if arbol else True
        if self.data(0, TIPO) == PADRE:           # «..» siempre la primera, en cualquier orden
            return ascendente
        if otro.data(0, TIPO) == PADRE:
            return not ascendente
        es_carpeta, otro_carpeta = self.data(0, TIPO) == CARPETA, otro.data(0, TIPO) == CARPETA
        if es_carpeta != otro_carpeta:
            return es_carpeta if ascendente else otro_carpeta
        a, b = self.data(col, CLAVE), otro.data(col, CLAVE)
        if a is None or b is None or type(a) is not type(b):
            return self.text(col).lower() < otro.text(col).lower()
        return a < b


# ================================================================ vistas
class DelegadoIconoCentrado(QStyledItemDelegate):
    """Columna de estado: solo el icono, centrado en la celda."""

    def paint(self, pintor, opcion, indice) -> None:
        opt = QStyleOptionViewItem(opcion)
        self.initStyleOption(opt, indice)
        icono = QIcon(opt.icon)        # copia: en PySide «opt.icon» es el mismo objeto que se vacía abajo
        opt.icon = QIcon()
        opt.text = ""
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        estilo = opt.widget.style() if opt.widget is not None else QApplication.style()
        estilo.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, pintor, opt.widget)
        if not icono.isNull():
            # El tamaño, de la opción ya rellenada (la que llega puede traerlo vacío, -1 × -1) o,
            # si no, del de los iconos de la vista; nunca más alto que la fila.
            tam = opt.decorationSize if opt.decorationSize.isValid() else QSize(18, 18)
            vista = opt.widget
            if not opt.decorationSize.isValid() and vista is not None and hasattr(vista, "iconSize"):
                tam = vista.iconSize()
            lado = min(tam.width(), tam.height(), opcion.rect.height() - 2)
            caja = QRect(0, 0, lado, lado)
            caja.moveCenter(opcion.rect.center())
            icono.paint(pintor, caja)


COLOR_ESQUEMA = QColor("#4E7A93")     # líneas que unen cada documento con su carpeta


class EstiloArbol(QProxyStyle):
    """Líneas de esquema en los árboles: de cada carpeta baja una línea y de ella sale una
    rama hacia cada documento o subcarpeta (Qt con el estilo Fusion no las dibuja)."""

    def drawPrimitive(self, elemento, opcion, pintor, widget=None) -> None:
        if elemento != QStyle.PrimitiveElement.PE_IndicatorBranch:
            super().drawPrimitive(elemento, opcion, pintor, widget)
            return
        r, estado = opcion.rect, opcion.state
        S = QStyle.StateFlag
        x, y = r.center().x(), r.center().y()
        pintor.save()
        pintor.setPen(QPen(COLOR_ESQUEMA, 1))
        con_hijos = bool(estado & S.State_Children)
        hueco = 6 if con_hijos else 0                     # la flecha de desplegar va en medio
        if estado & S.State_Item:
            pintor.drawLine(x + hueco, y, r.right(), y)                 # rama hacia el elemento
            pintor.drawLine(x, r.top(), x, y - hueco)                   # desde arriba
            if estado & S.State_Sibling:
                pintor.drawLine(x, y + hueco, x, r.bottom())            # y sigue a los de abajo
        elif estado & S.State_Sibling:
            pintor.drawLine(x, r.top(), x, r.bottom())                  # pasa de largo
        pintor.restore()
        if con_hijos:
            super().drawPrimitive(elemento, opcion, pintor, widget)     # la flecha


class VistaDocumentos(QTreeWidget):
    """Árbol o tabla desde la que se arrastran documentos y sobre la que se sueltan.

    ``soltado`` lleva la carpeta destino (None = la carpeta actual del panel).
    Con ``destino_fijo`` todo lo que se suelta va a la carpeta actual.
    """

    soltado = Signal(object, object)   # Path | None, QMimeData
    activar = Signal(object)           # QTreeWidgetItem (Intro)
    subir = Signal()                   # Retroceso

    def __init__(self, columnas: list[str], destino_fijo: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.destino_fijo = destino_fijo
        self._resaltado: QTreeWidgetItem | None = None
        self.setColumnCount(len(columnas))
        self.setHeaderLabels(columnas)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._ancla: QTreeWidgetItem | None = None      # último pulsado (inicio de un intervalo con Mayús)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setUniformRowHeights(True)
        self.setExpandsOnDoubleClick(False)          # doble clic en una carpeta = entrar
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setIconSize(QSize(18, 18))
        cabecera = self.header()
        cabecera.setStretchLastSection(False)
        cabecera.setSectionResizeMode(COL_NOMBRE, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(columnas)):
            cabecera.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.setSortingEnabled(True)
        self.sortByColumn(COL_NOMBRE, Qt.SortOrder.AscendingOrder)
        self.setItemDelegateForColumn(COL_ESTADO, DelegadoIconoCentrado(self))
        self.headerItem().setTextAlignment(COL_ESTADO, Qt.AlignmentFlag.AlignCenter)

    def mousePressEvent(self, evento) -> None:
        """Mayús + clic: selecciona del anterior al pulsado, ambos incluidos, si son de la misma
        carpeta; si no, solo el pulsado (no mezcla carpetas). Ctrl + clic: añade o quita uno."""
        item = self.itemAt(evento.position().toPoint())
        mods = evento.modifiers()
        izquierdo = evento.button() == Qt.MouseButton.LeftButton
        if (izquierdo and item is not None and mods & Qt.KeyboardModifier.ShiftModifier
                and not mods & Qt.KeyboardModifier.ControlModifier):
            ancla = self._ancla if self._ancla is not None and isValid(self._ancla) else None
            padre = item.parent() or self.invisibleRootItem()
            self.clearSelection()
            if ancla is not None and (ancla.parent() or self.invisibleRootItem()) is padre:
                i, j = sorted((padre.indexOfChild(ancla), padre.indexOfChild(item)))
                for k in range(i, j + 1):
                    hijo = padre.child(k)
                    if hijo.data(0, TIPO) in (DOCUMENTO, CARPETA):
                        hijo.setSelected(True)
                self.selectionModel().setCurrentIndex(self.indexFromItem(item),
                                                      QItemSelectionModel.SelectionFlag.NoUpdate)
            else:
                self.setCurrentItem(item)
                self._ancla = item
            evento.accept()
            return
        super().mousePressEvent(evento)
        if izquierdo and item is not None:
            self._ancla = item

    def clear(self) -> None:
        self._ancla = None
        super().clear()

    def documentos_seleccionados(self) -> list[Path]:
        return [Path(i.data(0, RUTA)) for i in self.selectedItems() if i.data(0, TIPO) == DOCUMENTO]

    def rutas_seleccionadas(self) -> list[Path]:
        return [Path(i.data(0, RUTA)) for i in self.selectedItems() if i.data(0, TIPO) != PADRE]

    def keyPressEvent(self, evento) -> None:
        if evento.key() == Qt.Key.Key_Backspace:
            self.subir.emit()
            return
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self.activar.emit(self.currentItem())
            return
        super().keyPressEvent(evento)

    def startDrag(self, _acciones) -> None:
        rutas = self.documentos_seleccionados()
        if not rutas:
            return
        drag = QDrag(self)
        drag.setMimeData(mime_documentos(rutas))
        item = self.currentItem()
        if item is not None and not item.icon(0).isNull():
            drag.setPixmap(item.icon(0).pixmap(32, 32))
            drag.setHotSpot(QPoint(16, 16))
        drag.exec(Qt.DropAction.MoveAction)

    # -------------------------------------------------------- soltar
    def _carpeta_en(self, pos: QPoint) -> tuple[Path | None, QTreeWidgetItem | None]:
        if self.destino_fijo:
            return None, None
        item = self.itemAt(pos)
        if item is not None and item.data(0, TIPO) == DOCUMENTO:
            item = item.parent()
        if item is None:
            return None, None
        return Path(item.data(0, RUTA)), item

    def _resaltar(self, item: QTreeWidgetItem | None) -> None:
        if self._resaltado is item:
            return
        if self._resaltado is not None:
            for col in range(self.columnCount()):
                self._resaltado.setBackground(col, QBrush())
        self._resaltado = item
        if item is not None:
            color = self.palette().color(QPalette.ColorRole.Highlight)
            color.setAlpha(90)
            for col in range(self.columnCount()):
                item.setBackground(col, QBrush(color))

    @staticmethod
    def _acepta(evento) -> bool:
        m = evento.mimeData()
        return bool(rutas_internas(m) or rutas_externas(m))

    def dragEnterEvent(self, evento: QDragEnterEvent) -> None:
        if self._acepta(evento):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento: QDragMoveEvent) -> None:
        if not self._acepta(evento):
            self._resaltar(None)
            evento.ignore()
            return
        _carpeta, item = self._carpeta_en(evento.position().toPoint())
        self._resaltar(item)
        evento.acceptProposedAction()

    def dragLeaveEvent(self, evento) -> None:
        self._resaltar(None)
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento: QDropEvent) -> None:
        carpeta, _item = self._carpeta_en(evento.position().toPoint())
        self._resaltar(None)
        if not self._acepta(evento):
            evento.ignore()
            return
        evento.acceptProposedAction()
        self.soltado.emit(carpeta, evento.mimeData())


ESTILO_MODOS = """
QToolButton#modo_espacio { border: 1px solid palette(mid); padding: 3px 6px; background: palette(button); }
QToolButton#modo_espacio:checked { background: #4FAED6; color: #123B4F; font-weight: bold; border-color: #4FAED6; }
QToolButton#modo_espacio:hover:!checked { background: rgba(79, 174, 214, 0.28); }
QToolButton#calendario { border-radius: 4px; }
QToolButton#quitar_filtros { border-radius: 4px; }
QToolButton#quitar_filtros:hover:enabled { background: rgba(224, 68, 62, 0.45); border: 1px solid #FF5A52; }
QToolButton#calendario[activo="true"] { background: #4FAED6; }
"""

# ================================================================== ruta
ESTILO_RUTA = """
#barra_ruta { border: 1px solid palette(mid); border-radius: 4px; background: palette(base); }
#barra_ruta QToolButton { border: none; border-radius: 3px; padding: 2px 6px; }
#barra_ruta QToolButton:hover { background: rgba(79, 174, 214, 0.28); }
#barra_ruta QToolButton:pressed, #barra_ruta QToolButton:down { background: rgba(79, 174, 214, 0.5); }
#barra_ruta QToolButton::menu-indicator { image: none; width: 0; }
#barra_ruta QLabel { color: #8FA3B0; font-weight: bold; }
"""


class SegmentoRuta(QToolButton):
    """Un tramo de la ruta: lleva a esa carpeta y acepta documentos soltados."""

    soltado = Signal(object, object)   # Path, QMimeData

    def __init__(self, carpeta: Path, nombre: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.carpeta = carpeta
        self.nombre = nombre
        self.setText(self.fontMetrics().elidedText(nombre, Qt.TextElideMode.ElideMiddle, 170))
        self.setToolTip(f"Ir a «{nombre}» (suelta aquí documentos para moverlos)")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, evento: QDragEnterEvent) -> None:
        m = evento.mimeData()
        if rutas_internas(m) or rutas_externas(m):
            evento.acceptProposedAction()
            self.setDown(True)
        else:
            evento.ignore()

    def dragLeaveEvent(self, evento) -> None:
        self.setDown(False)
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento: QDropEvent) -> None:
        self.setDown(False)
        evento.acceptProposedAction()
        self.soltado.emit(self.carpeta, evento.mimeData())


class BarraRuta(QFrame):
    """Ruta de la carpeta actual: Espacio de lectura » Candidatos QA » …"""

    navegar = Signal(object)            # Path
    soltado = Signal(object, object)    # Path, QMimeData
    subir = Signal()
    MAX_TRAMOS = 4                      # con más, los del medio van a un menú «…»

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("barra_ruta")
        self.setStyleSheet(ESTILO_RUTA)
        self._raiz: Path | None = None
        self._carpeta: Path | None = None
        self.segmentos: list[SegmentoRuta] = []
        self.btn_subir = QToolButton()
        self.btn_subir.setIcon(icono_subir())
        self.btn_subir.setIconSize(QSize(16, 16))
        self.btn_subir.setToolTip("Subir a la carpeta superior (Retroceso o Alt+↑)")
        self.btn_subir.clicked.connect(self.subir)
        self._tramos = QHBoxLayout()
        self._tramos.setSpacing(0)
        capa = QHBoxLayout(self)
        capa.setContentsMargins(2, 1, 4, 1)
        capa.setSpacing(2)
        capa.addWidget(self.btn_subir)
        capa.addLayout(self._tramos, 1)

    @property
    def nombres(self) -> list[str]:
        """Nombres de la ruta completa, de la raíz a la carpeta actual."""
        if self._raiz is None or self._carpeta is None:
            return []
        return [NOMBRE_RAIZ, *self._carpeta.relative_to(self._raiz).parts]

    def poner(self, raiz: Path, carpeta: Path) -> None:
        if (raiz, carpeta) == (self._raiz, self._carpeta):
            return
        self._raiz, self._carpeta = raiz, carpeta
        while self._tramos.count():
            w = self._tramos.takeAt(0).widget()
            if w is not None:
                w.hide()                         # que no se vea mientras llega su borrado
                w.deleteLater()
        self.segmentos = []
        cadena = [raiz]
        for parte in carpeta.relative_to(raiz).parts:
            cadena.append(cadena[-1] / parte)
        ocultas: list[Path] = []
        if len(cadena) > self.MAX_TRAMOS:
            ocultas = cadena[1:-(self.MAX_TRAMOS - 2)]
            cadena = [cadena[0], None, *cadena[-(self.MAX_TRAMOS - 2):]]
        for n, c in enumerate(cadena):
            if n:
                separador = QLabel(SEPARADOR_RUTA)
                separador.setContentsMargins(3, 0, 3, 0)
                self._tramos.addWidget(separador)
            if c is None:
                self._tramos.addWidget(self._menu_ocultas(ocultas))
                continue
            seg = SegmentoRuta(c, NOMBRE_RAIZ if c == raiz else c.name)
            seg.clicked.connect(lambda _=False, c=c: self.navegar.emit(c))
            seg.soltado.connect(self.soltado)
            if c == carpeta:
                fuente = QFont(seg.font())
                fuente.setBold(True)
                seg.setFont(fuente)
            self.segmentos.append(seg)
            self._tramos.addWidget(seg)
        self._tramos.addStretch(1)
        self.btn_subir.setEnabled(carpeta != raiz)

    def _menu_ocultas(self, ocultas: list[Path]) -> QToolButton:
        boton = QToolButton()
        boton.setText("…")
        boton.setToolTip("Carpetas intermedias")
        boton.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(boton)
        for c in ocultas:
            menu.addAction(c.name, lambda c=c: self.navegar.emit(c))
        boton.setMenu(menu)
        return boton


# =============================================================== filtros
class PanelFiltros(QFrame):
    """Filtro por intervalo de fechas con calendario. (El de carpetas queda guardado, sin mostrar.)"""

    cambiado = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._raiz: Path | None = None

        self.btn_carpetas = QToolButton()
        self.btn_carpetas.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_carpetas.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_carpetas.setIcon(icono_carpeta())
        menu = QMenu(self.btn_carpetas)
        self.lista_carpetas = QListWidget()
        self.lista_carpetas.setMinimumWidth(240)
        self.lista_carpetas.itemChanged.connect(self._carpetas_cambiadas)
        accion = QWidgetAction(menu)
        accion.setDefaultWidget(self.lista_carpetas)
        menu.addAction(accion)
        self.btn_carpetas.setMenu(menu)

        # Un calendario para el intervalo: primer clic, un límite; segundo, el otro (calendario.py).
        hoy = dt.date.today()
        self._desde, self._hasta = (QDate(hoy).addMonths(-1)).toPython(), hoy
        self.chk_fechas = QCheckBox()
        self.chk_fechas.toggled.connect(self._activado)
        self.calendario = CalendarioIntervalo()
        self.calendario.intervalo.connect(self._intervalo_elegido)
        self.btn_limpiar = QPushButton("Quitar filtros")
        self.btn_limpiar.clicked.connect(self.limpiar)

        capa = QGridLayout(self)
        capa.setContentsMargins(6, 6, 6, 6)
        capa.addWidget(self.chk_fechas, 0, 0, 1, 4)
        capa.addWidget(self.calendario, 1, 0, 1, 4, Qt.AlignmentFlag.AlignHCenter)
        self._texto_fechas()
        capa.setColumnStretch(1, 1)
        capa.setColumnStretch(3, 1)
        self._texto_carpetas()

    def _texto_fechas(self) -> None:
        d, h = self._desde.strftime(FORMATO_FECHA), self._hasta.strftime(FORMATO_FECHA)
        self.chk_fechas.setText(f"Añadidos el {d}" if self._desde == self._hasta
                                else f"Añadidos entre el {d} y el {h}")

    def _activado(self, activo: bool) -> None:
        self.calendario.poner(self._desde, self._hasta) if activo else self.calendario.poner(None, None)
        self.cambiado.emit()

    def _intervalo_elegido(self, desde: dt.date, hasta: dt.date) -> None:
        """Elegir en el calendario activa el filtro con ese intervalo."""
        self._desde, self._hasta = desde, hasta
        self._texto_fechas()
        if self.chk_fechas.isChecked():
            self.cambiado.emit()
        else:
            self.chk_fechas.setChecked(True)

    # -------------------------------------------------------- carpetas
    def poner_carpetas(self, raiz: Path, carpetas: list[Path]) -> None:
        """Rellena la lista de carpetas conservando las marcadas que sigan existiendo."""
        marcadas = self.carpetas()
        self._raiz = raiz
        self.lista_carpetas.blockSignals(True)
        self.lista_carpetas.clear()
        for c in carpetas:
            relativa = c.relative_to(raiz).as_posix()
            item = QListWidgetItem(relativa.replace("/", "  ›  "))
            item.setData(RUTA, str(c))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if c in marcadas else Qt.CheckState.Unchecked)
            self.lista_carpetas.addItem(item)
        if not carpetas:
            vacio = QListWidgetItem("(aún no hay carpetas)")
            vacio.setFlags(Qt.ItemFlag.NoItemFlags)
            self.lista_carpetas.addItem(vacio)
        self.lista_carpetas.setFixedHeight(min(320, 8 + 24 * max(1, len(carpetas))))
        self.lista_carpetas.blockSignals(False)
        self._texto_carpetas()

    def carpetas(self) -> frozenset[Path]:
        return frozenset(
            Path(self.lista_carpetas.item(i).data(RUTA)) for i in range(self.lista_carpetas.count())
            if self.lista_carpetas.item(i).checkState() == Qt.CheckState.Checked)

    def marcar_carpetas(self, carpetas: set[Path]) -> None:
        self.lista_carpetas.blockSignals(True)
        for i in range(self.lista_carpetas.count()):
            item = self.lista_carpetas.item(i)
            if item.data(RUTA):
                marcada = Path(item.data(RUTA)) in carpetas
                item.setCheckState(Qt.CheckState.Checked if marcada else Qt.CheckState.Unchecked)
        self.lista_carpetas.blockSignals(False)
        self._carpetas_cambiadas()

    def _carpetas_cambiadas(self, *_args) -> None:
        self._texto_carpetas()
        self.cambiado.emit()

    def _texto_carpetas(self) -> None:
        marcadas = self.carpetas()
        if not marcadas:
            texto = "Todas las carpetas"
        elif len(marcadas) == 1:
            texto = next(iter(marcadas)).name
        else:
            texto = f"{len(marcadas)} carpetas"
        self.btn_carpetas.setText(texto)

    # ----------------------------------------------------------- valor
    def rango(self) -> tuple[dt.date | None, dt.date | None]:
        if not self.chk_fechas.isChecked():
            return None, None
        return self._desde, self._hasta

    def poner_rango(self, desde: dt.date, hasta: dt.date) -> None:
        self.calendario.poner(desde, hasta)
        self._intervalo_elegido(min(desde, hasta), max(desde, hasta))

    def limpiar(self) -> None:
        self.blockSignals(True)
        self.marcar_carpetas(set())
        self.chk_fechas.setChecked(False)
        self.blockSignals(False)
        self.cambiado.emit()


class BotonVista(QToolButton):
    """Botón del ojo: su icono; el activo (y el que tiene el ratón encima) despliega su nombre
    al lado, con una animación suave (y lo recoge igual al dejar de estarlo)."""

    RELLENO, HUECO, LADO_ICONO, ALTO = 8, 6, 18, 30

    def __init__(self, texto: str, icono: QIcon, ayuda: str) -> None:
        super().__init__()
        self.setText(texto)
        self.setIcon(icono)
        self.setIconSize(QSize(self.LADO_ICONO, self.LADO_ICONO))
        self.setToolTip(ayuda)
        self.setCheckable(True)
        self.setObjectName("modo_espacio")
        self._apertura = 0.0                   # 0: solo el icono; 1: con el nombre entero
        self._encima = False
        self._animacion = QVariantAnimation(self, duration=230)
        self._animacion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animacion.valueChanged.connect(self._paso)
        self.toggled.connect(lambda _activo: self._ajustar())

    @property
    def nombre_visible(self) -> bool:
        """¿Se despliega (o está desplegado) el nombre?"""
        return self.isChecked() or self._encima

    def _ajustar(self, encima: bool | None = None) -> None:
        if encima is not None:
            self._encima = encima
        destino = 1.0 if self.nombre_visible else 0.0
        self._animacion.stop()
        if not self.isVisible():
            self._paso(destino)
            return
        self._animacion.setStartValue(self._apertura)
        self._animacion.setEndValue(destino)
        self._animacion.start()

    def _paso(self, valor) -> None:
        self._apertura = float(valor)
        self.updateGeometry()
        self.update()

    def _fuente(self) -> QFont:
        fuente = QFont(self.font())
        fuente.setBold(self.isChecked())
        return fuente

    def sizeHint(self) -> QSize:
        texto = QFontMetrics(self._fuente()).horizontalAdvance(self.text()) + self.HUECO + 2
        return QSize(round(2 * self.RELLENO + self.LADO_ICONO + self._apertura * texto), self.ALTO)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, evento) -> None:
        self._ajustar(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:
        self._ajustar(False)
        super().leaveEvent(evento)

    def paintEvent(self, _evento) -> None:
        pintor = QStylePainter(self)
        opcion = QStyleOptionToolButton()
        self.initStyleOption(opcion)
        opcion.text, opcion.icon = "", QIcon()             # fondo y borde del estilo; el resto, a mano
        pintor.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, opcion)
        y = (self.height() - self.LADO_ICONO) // 2
        self.icon().paint(pintor, QRect(self.RELLENO, y, self.LADO_ICONO, self.LADO_ICONO))
        if self._apertura > 0.02:
            x = self.RELLENO + self.LADO_ICONO + self.HUECO
            pintor.setClipRect(QRect(x, 0, max(0, self.width() - x - self.RELLENO // 2), self.height()))
            pintor.setOpacity(min(1.0, self._apertura * 1.3))
            pintor.setFont(self._fuente())
            pintor.setPen(QColor("#123B4F") if self.isChecked() else self.palette().buttonText().color())
            pintor.drawText(QRect(x, 0, 400, self.height()),
                            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text())
        pintor.end()


LADO_COLUMNA = 30            # celda de los iconos de la columna izquierda (ojo, filtro, lupa)


def _icono_columna(icono: QIcon, ayuda: str) -> QLabel:
    etiqueta = QLabel()
    etiqueta.setPixmap(icono.pixmap(20, 20))
    etiqueta.setFixedSize(LADO_COLUMNA, LADO_COLUMNA)
    etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
    etiqueta.setToolTip(ayuda)
    return etiqueta


def _boton_icono(icono, tooltip: str, checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setIcon(icono)
    b.setIconSize(QSize(24, 24))
    b.setToolTip(tooltip)
    b.setAutoRaise(True)
    b.setCheckable(checkable)
    return b


# ================================================================= panel
class PanelLectura(QWidget):
    documento_seleccionado = Signal(object)   # Path | None
    carpeta_cambiada = Signal(object)         # Path (carpeta en la que se está)
    documentos_movidos = Signal(object)       # dict[Path, Path] (antes -> después)
    documentos_eliminados = Signal(object)    # list[Path] que dejan el espacio
    papelera_cambiada = Signal()              # han vuelto documentos de la papelera
    documentos_anadidos = Signal(object)      # list[Path] copiados al espacio (para procesarlos ya)
    lista_actualizada = Signal()              # han cambiado los documentos visibles
    vista_cambiada = Signal(bool)             # True = vista dividida
    informe_error = Signal(object)            # Path de un documento con error (clic en él)
    exportar_pdf = Signal(object)             # Path de un Word que exportar a PDF
    modo_cambiado = Signal(str)
    mensaje = Signal(str)

    def __init__(self, espacios: Espacios, estado: Callable[[Path], str] | None = None,
                 dividida: bool = True, modo: str = "todo",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.espacios = espacios
        self.estado = estado or (lambda _ruta: "")
        self._iconos = QFileIconProvider()
        self._carpeta: Path = espacios.lectura.raiz      # carpeta en la que se está
        self._documento: Path | None = None
        self._refrescando = False
        self._indice: dict[Path, tuple[list[Path], list[Path]]] = {}
        self._fechas: dict[Path, dt.datetime | None] = {}
        self._items: dict[Path, QTreeWidgetItem] = {}
        self._totales: dict[Path, int] = {}
        self._visibles: set[Path] = set()
        self.historial = QUndoStack(self)
        modo = MODOS_ANTERIORES.get(modo, modo)
        self.modo = modo if modo in MODOS else "todo"

        # ------------------------------------------------ barra superior
        # Añadir · eliminar · renombrar: candidatos (o plantillas) y sus documentos. Eliminar y
        # renombrar actúan sobre lo seleccionado (Mayús: un intervalo de una carpeta; Ctrl: sueltos).
        self.dias_papelera = 30                     # la ventana pone el de la configuración
        self.btn_nueva = _boton_icono(icono_candidato("+"), "")
        self.btn_renombrar = _boton_icono(icono_candidato("editar"), "")
        self.btn_eliminar_carpeta = _boton_icono(icono_candidato("-"), "")
        # Calendario (filtro por fechas): abre su ventana emergente; en azul si el filtro está puesto.
        self.btn_calendario = _boton_icono(icono_calendario(), "Filtrar por fecha de entrada")
        self.btn_calendario.setObjectName("calendario")
        self.btn_calendario.clicked.connect(self.abrir_calendario)
        self.btn_filtros = self.btn_calendario         # (nombre anterior)
        self.btn_dividir = _boton_icono(icono_dividir(), "", checkable=True)
        self.btn_dividir.setVisible(False)          # la vista la decide el ojo
        self.btn_nueva.clicked.connect(self._accion_anadir)
        self.btn_renombrar.clicked.connect(self._accion_renombrar)
        self.btn_eliminar_carpeta.clicked.connect(self.eliminar_seleccion)
        self.btn_descargar = _boton_icono(icono_descargar(), "Descargar el documento seleccionado: "
                                          "guardar una copia como Word o como PDF")
        self.btn_descargar.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_descargar = QMenu(self.btn_descargar)
        self.menu_descargar.aboutToShow.connect(self._menu_descarga)
        self.btn_descargar.setMenu(self.menu_descargar)
        # Fila de filtros (bajo los modos): calendario, el intervalo puesto y quitar filtros.
        self.icono_resumen = QLabel()                 # (el calendario ya es el botón)
        self.icono_resumen.hide()
        self.texto_resumen = QLabel()
        self.btn_quitar_filtros = _boton_icono(icono_prohibido(), "Quitar los filtros")
        self.btn_quitar_filtros.setObjectName("quitar_filtros")
        self.btn_quitar_filtros.clicked.connect(lambda: self.filtros.limpiar())
        barra = QHBoxLayout()
        barra.setSpacing(4)
        barra.addWidget(self.btn_calendario)
        barra.addWidget(self.texto_resumen)
        barra.addWidget(self.btn_quitar_filtros)
        barra.addStretch(1)
        self.btn_descargar.setVisible(False)        # descargar: la zona azul junto a la papelera

        # El ojo y qué se ve: Todo · Candidatos · Plantillas · Convertidos.
        self.botones_modo: dict[str, QToolButton] = {}
        self._grupo_modo = QButtonGroup(self)
        fila_modo = QHBoxLayout()
        fila_modo.setSpacing(0)
        # Recuentos (entre el ojo y los modos): candidatos y documentos de lo que se ve.
        self.num_candidatos = QLabel()
        self.num_documentos = QLabel()
        recuentos = QWidget()
        recuentos.setObjectName("recuentos")
        capa_recuentos = QGridLayout(recuentos)
        capa_recuentos.setContentsMargins(2, 0, 8, 0)
        capa_recuentos.setHorizontalSpacing(4)
        capa_recuentos.setVerticalSpacing(0)
        capa_recuentos.setColumnStretch(1, 1)
        for fila, (icono, etiqueta) in enumerate(((icono_candidato(), self.num_candidatos),
                                                  (icono_fichero("word"), self.num_documentos))):
            imagen = QLabel()
            imagen.setPixmap(icono.pixmap(13, 13))
            etiqueta.setStyleSheet("font-size: 8pt; font-weight: bold;")
            etiqueta.setMinimumWidth(QFontMetrics(etiqueta.font()).horizontalAdvance("00/00") + 2)
            # Iconos pegados a la izquierda y números a la derecha, centrados en su fila.
            capa_recuentos.addWidget(imagen, fila, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            capa_recuentos.addWidget(etiqueta, fila, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            etiqueta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        fila_modo.addWidget(recuentos)
        for clave, (texto, ayuda) in MODOS.items():
            boton = BotonVista(texto, icono_seccion(clave), f"{texto}: {ayuda}")
            boton.setChecked(clave == self.modo)
            self._grupo_modo.addButton(boton)
            boton.clicked.connect(lambda _=False, c=clave: self.poner_modo(c))
            self.botones_modo[clave] = boton
            fila_modo.addWidget(boton)
        fila_modo.addStretch(1)
        for b in (self.btn_nueva, self.btn_eliminar_carpeta, self.btn_renombrar):   # arriba a la derecha
            fila_modo.addWidget(b)
        self.setStyleSheet(ESTILO_MODOS)

        self.ruta = BarraRuta(self)                 # (la ruta ya no se muestra: se navega con «..»)
        self.ruta.hide()
        self.ruta.navegar.connect(self.navegar)
        self.ruta.subir.connect(self.subir)
        self.ruta.soltado.connect(self._soltado)

        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText("Buscar por nombre…")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.textChanged.connect(lambda _t: self._filtro_cambiado())

        self.filtros = PanelFiltros(self)              # ventana emergente sobre el navegador
        self.filtros.setWindowFlags(Qt.WindowType.Popup)
        self.filtros.cambiado.connect(self._filtro_cambiado)

        # ----------------------------------------------------- vistas
        self.explorador = VistaDocumentos(["Nombre", "Estado", "Fecha", "Docs"])
        self.explorador.currentItemChanged.connect(self._cambio_explorador)
        self.explorador.itemExpanded.connect(self._expansion)
        self.explorador.itemCollapsed.connect(self._expansion)

        self.arbol = VistaDocumentos(["Carpetas", "Estado", "Fecha", "Docs"])
        self.arbol.setColumnHidden(COL_ESTADO, True)
        self.arbol.setColumnHidden(COL_FECHA, True)
        self.arbol.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        self.tabla = VistaDocumentos(["Nombre", "Estado", "Fecha", "ID"], destino_fijo=True)
        self.tabla.header().moveSection(COL_CARPETA, COL_FECHA)     # Nombre · Estado · ID · Fecha
        self.tabla.headerItem().setToolTip(COL_CARPETA, "ID del candidato")
        self.tabla.setRootIsDecorated(False)
        self.tabla.currentItemChanged.connect(self._cambio_tabla)

        # Sobre el mismo estilo que la app (sin indicarlo, Qt tomaría el nativo de Windows).
        self._estilo_arbol = EstiloArbol(QStyleFactory.create(QApplication.style().name()))
        for vista in (self.explorador, self.arbol):
            vista.setStyle(self._estilo_arbol)
        for vista in (self.explorador, self.arbol, self.tabla):
            vista.soltado.connect(self._soltado)
            vista.itemDoubleClicked.connect(lambda item, _col: self._abrir(item))
            vista.activar.connect(self._abrir)
            vista.subir.connect(self.subir)
            vista.itemClicked.connect(self._clic)
            vista.itemSelectionChanged.connect(self._seleccion_cambiada)
            vista.customContextMenuRequested.connect(lambda pos, v=vista: self._menu_contextual(v, pos))

        self.titulo_docs = QLabel()
        abajo = self._abajo = QWidget()
        capa_abajo = QVBoxLayout(abajo)
        capa_abajo.setContentsMargins(0, 4, 0, 0)
        capa_abajo.addWidget(self.titulo_docs)
        capa_abajo.addWidget(self.tabla, 1)
        self.divisor = QSplitter(Qt.Orientation.Vertical)
        self.divisor.addWidget(self.arbol)
        self.divisor.addWidget(abajo)
        self.divisor.setSizes([200, 300])

        self.pila = QStackedWidget()
        self.pila.addWidget(self.explorador)
        self.pila.addWidget(self.divisor)

        self.resumen = QLabel()

        self._crear_acciones()

        # Cabecera: a la izquierda, una columna con el ojo, el filtro y la lupa (mismo tamaño);
        # a su derecha, los modos (con los recuentos y las acciones), los filtros y el buscador.
        cabecera = QGridLayout()
        cabecera.setContentsMargins(0, 0, 0, 0)
        cabecera.setHorizontalSpacing(4)
        cabecera.setVerticalSpacing(4)
        self.ojo, self.embudo, self.lupa = (_icono_columna(icono_ojo(), "Qué se muestra"),
                                            _icono_columna(icono_filtro(), "Filtros"),
                                            _icono_columna(icono_buscar(), "Buscar por nombre"))
        for fila, (icono, contenido) in enumerate(((self.ojo, fila_modo), (self.embudo, barra),
                                                   (self.lupa, self.buscador))):
            cabecera.addWidget(icono, fila, 0)
            if isinstance(contenido, QWidget):
                cabecera.addWidget(contenido, fila, 1)
            else:
                cabecera.addLayout(contenido, fila, 1)
        cabecera.setColumnStretch(1, 1)
        self.resumen.hide()                            # el recuento va arriba, junto al ojo
        capa = QVBoxLayout(self)
        capa.setContentsMargins(4, 4, 4, 4)
        capa.addLayout(cabecera)
        capa.addWidget(self.pila, 1)

        self._mostrar_vista()
        self.refrescar()

    # ================================================== vista y botones
    def _mostrar_vista(self) -> None:
        """«Ver Todo»: las carpetas (como el Explorador). El resto: lista de ese tipo de documento."""
        lista = self.dividida
        self.pila.setCurrentIndex(1 if lista else 0)
        self.arbol.setVisible(False)
        self._abajo.setVisible(True)
        self.titulo_docs.setVisible(False)
        self.tabla.setColumnHidden(COL_CARPETA, self.modo == "plantillas")
        self._actualizar_controles()

    def _destino_anadir(self) -> Path:
        """Dónde va lo que se añade: Plantillas, el candidato en el que se está o Candidatos
        (cada CV, un candidato nuevo)."""
        lec = self.espacios.lectura
        if self.modo == "plantillas" or (self.modo == "todo" and lec.es_plantilla(self._carpeta)):
            return lec.plantillas
        if self.modo == "todo":
            candidato = lec.candidato_de(self._carpeta)
            if candidato is not None:
                return candidato
        return lec.candidatos_raiz

    def _accion_anadir(self) -> None:
        self.dialogo_anadir()

    def _accion_renombrar(self) -> None:
        self.renombrar()

    def _accion_eliminar(self) -> None:
        self.suprimir()

    def _crear_acciones(self) -> None:
        """Atajos que solo actúan con el foco en este panel (no en el editor de datos)."""
        def accion(texto: str, atajos: list[str], slot) -> QAction:
            a = QAction(texto, self)
            a.setShortcuts([QKeySequence(s) for s in atajos])
            a.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            a.triggered.connect(lambda _=False: slot())
            self.addAction(a)
            return a

        self.acc_copiar = accion("Copiar", ["Ctrl+C"], self.copiar)
        self.acc_pegar = accion("Pegar", ["Ctrl+V"], self.pegar)
        self.acc_renombrar = accion("Renombrar…", ["Ctrl+R", "F2"], self.renombrar)
        self.acc_quitar = accion("Quitar (a la papelera)", ["Del"], self.suprimir)
        self.acc_subir = accion("Subir a la carpeta superior", ["Alt+Up"], self.subir)
        self.acc_deshacer = self.historial.createUndoAction(self, "Deshacer")
        self.acc_rehacer = self.historial.createRedoAction(self, "Rehacer")
        for a, atajos in ((self.acc_deshacer, ["Ctrl+Z"]), (self.acc_rehacer, ["Ctrl+Shift+Z", "Ctrl+Y"])):
            a.setShortcuts([QKeySequence(s) for s in atajos])
            a.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.addAction(a)

    # ============================================================ estado
    @property
    def dividida(self) -> bool:
        """Lista de documentos (Ver Docs, Plantillas o Kapito); en «Ver Todo», las carpetas."""
        return self.modo != "todo"

    @property
    def vista_documentos(self) -> VistaDocumentos:
        return self.tabla if self.dividida else self.explorador

    @property
    def vista_carpetas(self) -> VistaDocumentos:
        return self.arbol if self.dividida else self.explorador

    @property
    def carpeta_actual(self) -> Path:
        """Carpeta en la que se está (la última de la ruta)."""
        return self._carpeta

    @property
    def documento_actual(self) -> Path | None:
        return self._documento

    @property
    def filtro(self) -> FiltroDocumentos:
        """Buscador y fechas. Las fechas se aplican mientras estén marcadas, aunque el panel de
        filtros esté plegado (el resumen, junto al botón de filtros, lo recuerda)."""
        desde, hasta = self.filtros.rango()
        return FiltroDocumentos(self.buscador.text(), frozenset(), desde, hasta)

    def seleccionados(self) -> list[Path]:
        return self.vista_documentos.documentos_seleccionados()

    def carpeta_seleccionada(self) -> Path | None:
        """Subcarpeta seleccionada, si la hay."""
        item = self.vista_carpetas.currentItem()
        if item is not None and item.isSelected() and item.data(0, TIPO) == CARPETA:
            return Path(item.data(0, RUTA))
        return None

    def carpeta_editable(self) -> Path | None:
        """Subcarpeta seleccionada que se puede renombrar o eliminar (no Documentos ni Plantillas)."""
        carpeta = self.carpeta_seleccionada()
        return carpeta if carpeta is not None and self.espacios.lectura.se_puede_eliminar(carpeta) else None

    def _vista_con_foco(self) -> VistaDocumentos | None:
        foco = QApplication.focusWidget()
        for vista in (self.tabla, self.arbol, self.explorador):
            if foco is not None and (foco is vista or vista.isAncestorOf(foco)):
                return vista
        return None

    def rutas_seleccionadas(self) -> list[Path]:
        """Documentos y carpetas seleccionados en la vista con el foco (o en las visibles)."""
        vista = self._vista_con_foco()
        vistas = [vista] if vista else ([self.tabla, self.arbol] if self.dividida else [self.explorador])
        return [r for v in vistas for r in v.rutas_seleccionadas()]

    def _objetivo(self) -> Path | None:
        """Lo que se renombra con Ctrl+R: el elemento activo de la vista con el foco."""
        vista = self._vista_con_foco()
        if vista is not None:
            item = vista.currentItem()
            return Path(item.data(0, RUTA)) if item is not None and item.isSelected() else None
        return self._documento or self.carpeta_seleccionada()

    def todos_los_documentos(self) -> list[Path]:
        """Todos los CVs (Documentos, sin los convertidos), sin filtros, por ruta."""
        lectura = self.espacios.lectura
        raiz = lectura.documentos_raiz
        return sorted((d for d in self._fechas if dentro_de(d, raiz) and not lectura.es_convertido(d)),
                      key=lambda d: d.relative_to(raiz).as_posix().lower())

    def documentos_mostrados(self) -> list[Path]:
        """Todos los documentos presentes en la vista actual (tras aplicar filtros)."""
        return list(self._items)

    def documentos_visibles(self) -> list[Path]:
        """Documentos que se ven ahora (en el explorador, los de carpetas desplegadas)."""
        if self.dividida:
            return list(self._items)
        visibles = []
        for ruta, item in self._items.items():
            padre = item.parent()
            while padre is not None and padre.isExpanded():
                padre = padre.parent()
            if padre is None:
                visibles.append(ruta)
        return visibles

    def documentos_de_carpeta(self) -> list[Path]:
        """Documentos listados de la carpeta actual y sus candidatos (para «Generar todos»)."""
        if self.dividida:
            return list(self._items)
        return [r for r in self._items if dentro_de(r.parent, self._carpeta)]

    def texto_documento(self, ruta: Path) -> str:
        """Nombre y estado tal como se muestran (para pruebas y accesibilidad)."""
        item = self._items.get(ruta)
        return f"{item.text(COL_NOMBRE)} | {item.toolTip(COL_ESTADO)}" if item else ""

    def conteo(self, carpeta: Path) -> str:
        """Número de documentos de la carpeta (y subcarpetas) que cumplen el filtro; '' si no se ve."""
        return str(self._totales.get(carpeta, 0)) if carpeta in self._visibles else ""

    def _se_ve_desde(self, carpeta: Path, documento: Path) -> bool:
        if self.dividida:
            return True                      # las listas tienen todos los documentos de su tipo
        return dentro_de(documento.parent, carpeta)

    # ========================================================= refresco
    def refrescar(self, seleccionar_carpeta: Path | None = None,
                  seleccionar_documento: Path | None = None, marcar: Path | None = None) -> None:
        """Relee el disco y vuelve a pintar.

        - seleccionar_carpeta: entra en esa carpeta.
        - seleccionar_documento: lo selecciona (entrando en su carpeta si desde la actual no se ve).
        - marcar: selecciona esa subcarpeta sin entrar en ella.
        Sin argumentos conserva la carpeta, la selección, lo desplegado y el scroll.
        """
        lec = self.espacios.lectura
        if seleccionar_carpeta is None and seleccionar_documento is None and marcar is None:
            marcar = self.carpeta_seleccionada()
        carpeta = seleccionar_carpeta or self._carpeta
        documento = seleccionar_documento
        if documento is None and seleccionar_carpeta is None:
            documento = self._documento
        if not dentro_de(carpeta, lec.raiz):
            carpeta = lec.raiz
        while carpeta != lec.raiz and not carpeta.is_dir():
            carpeta = carpeta.parent           # la carpeta ya no existe: a la primera que quede
        if documento is not None and not documento.is_file():
            documento = None

        self._indexar()
        if documento is not None and not self._se_ve_desde(carpeta, documento):
            carpeta = documento.parent
        self.filtros.poner_carpetas(lec.raiz, self._todas_las_carpetas())
        self._reconstruir(carpeta, documento, marcar)

    def navegar(self, carpeta: Path) -> None:
        """Entra en una carpeta (doble clic, Intro o un tramo de la ruta)."""
        self.refrescar(seleccionar_carpeta=carpeta)

    def subir(self) -> None:
        """Va a la carpeta superior y deja marcada aquella de la que se viene."""
        if self._carpeta != self.espacios.lectura.raiz:
            anterior = self._carpeta
            self.refrescar(seleccionar_carpeta=anterior.parent, marcar=anterior)

    def cambiar_espacios(self, espacios: Espacios) -> None:
        self.espacios = espacios
        self.historial.clear()
        self._carpeta, self._documento = espacios.lectura.raiz, None
        self.refrescar(espacios.lectura.raiz)

    def _indexar(self) -> None:
        lec = self.espacios.lectura
        self._indice, self._fechas = {}, {}
        pendientes = [lec.raiz]
        while pendientes:
            carpeta = pendientes.pop()
            try:
                subs, docs = lec.subcarpetas(carpeta), lec.documentos(carpeta)
            except OSError:
                subs, docs = [], []
            self._indice[carpeta] = (subs, docs)
            for d in docs:
                self._fechas[d] = fecha_documento(d)
            pendientes.extend(subs)

    def _todas_las_carpetas(self) -> list[Path]:
        raiz = self.espacios.lectura.raiz
        return sorted((c for c in self._indice if c != raiz),
                      key=lambda c: c.relative_to(raiz).as_posix().lower())

    def _calcular_totales(self, filtro: FiltroDocumentos) -> None:
        """Documentos que cumplen el filtro en cada carpeta (con subcarpetas) y carpetas que se ven."""
        raiz = self.espacios.lectura.raiz
        self._totales, self._visibles = {}, set()

        def recorrer(carpeta: Path) -> int:
            subs, docs = self._indice.get(carpeta, ([], []))
            total = sum(1 for d in docs if self._coincide(d, filtro)) + sum(recorrer(s) for s in subs)
            self._totales[carpeta] = total
            if carpeta == raiz or (filtro.carpeta_visible(carpeta)
                                   and not (filtro.busca and total == 0)):
                self._visibles.add(carpeta)
            return total

        recorrer(raiz)

    def _reconstruir(self, carpeta: Path, documento: Path | None, marcar: Path | None = None,
                     conservar: bool = False) -> None:
        """Vuelve a pintar la vista activa desde el índice (sin leer el disco).

        Con ``conservar`` (cambio de filtro) el documento elegido sigue elegido aunque no se vea:
        el Conversor no lo pierde."""
        anterior_carpeta, anterior_doc = self._carpeta, self._documento
        self._refrescando = True
        try:
            filtro = self.filtro
            self._calcular_totales(filtro)
            self.ruta.poner(self.espacios.lectura.raiz, carpeta)
            mismo_sitio = carpeta == anterior_carpeta
            if self.dividida:
                documento = self._pintar_dividida(carpeta, documento, marcar, filtro, mismo_sitio)
            else:
                documento = self._pintar_explorador(carpeta, documento, marcar, filtro, mismo_sitio)
        finally:
            self._refrescando = False
        if conservar and documento is None:
            documento = anterior_doc
        self._carpeta, self._documento = carpeta, documento
        self._actualizar_controles()
        self.lista_actualizada.emit()
        if carpeta != anterior_carpeta:
            self.carpeta_cambiada.emit(carpeta)
        if documento != anterior_doc:
            self.documento_seleccionado.emit(documento)

    # ---------------------------------------------------- construcción
    def _coincide(self, doc: Path, filtro: FiltroDocumentos) -> bool:
        lec = self.espacios.lectura
        de_la_vista = {"docs": lec.es_cv, "plantillas": lec.es_plantilla, "kapito": lec.es_convertido}.get(self.modo)
        if de_la_vista is not None and not de_la_vista(doc):
            return False
        return filtro.coincide(doc, self._fechas.get(doc))

    def poner_modo(self, modo: str) -> None:
        """Ver Docs, Ver Plantillas, Ver Kapito o Ver Todo."""
        modo = MODOS_ANTERIORES.get(modo, modo)
        if modo not in MODOS:
            return
        self.botones_modo[modo].setChecked(True)
        if modo == self.modo:
            return
        self.modo = modo
        self._mostrar_vista()
        elegido = self._documento
        self._reconstruir(self._carpeta, elegido, None, conservar=True)
        self.modo_cambiado.emit(modo)

    def _item_carpeta(self, carpeta: Path, filtro: FiltroDocumentos,
                      con_documentos: bool) -> QTreeWidgetItem | None:
        if carpeta not in self._visibles:
            return None
        subs, docs = self._indice.get(carpeta, ([], []))
        total = self._totales.get(carpeta, 0)
        item = Elemento([carpeta.name, "", "", str(total)])
        item.setData(0, RUTA, str(carpeta))
        item.setData(0, TIPO, CARPETA)
        item.setData(COL_NOMBRE, CLAVE, carpeta.name.lower())
        item.setData(COL_DOCS, CLAVE, total)
        item.setTextAlignment(COL_DOCS, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        es_candidato = self.espacios.lectura.es_candidato(carpeta)
        item.setIcon(0, icono_carpeta_candidato() if es_candidato
                     else self._iconos.icon(QFileIconProvider.IconType.Folder))
        item.setToolTip(0, f"{carpeta}\nDoble clic para entrar")

        item.setToolTip(COL_DOCS, "Documentos (PDF y Word) en la carpeta y sus subcarpetas"
                        + (" que cumplen el filtro" if filtro.activo else ""))
        for s in subs:
            hijo = self._item_carpeta(s, filtro, con_documentos)
            if hijo is not None:
                item.addChild(hijo)
        if con_documentos:
            for d in docs:
                if self._coincide(d, filtro):
                    item.addChild(self._item_documento(d, con_carpeta=False))
        return item

    def _item_padre(self, carpeta: Path) -> QTreeWidgetItem:
        """Fila «..»: doble clic (o Intro) vuelve a la carpeta de arriba; se le pueden soltar documentos."""
        arriba = carpeta.parent
        item = Elemento(["..", "", "", ""])
        item.setData(0, RUTA, str(arriba))
        item.setData(0, TIPO, PADRE)
        item.setIcon(0, self._iconos.icon(QFileIconProvider.IconType.Folder))
        item.setToolTip(0, f"Volver a «{self._nombre(arriba)}» (doble clic, Intro o Retroceso)")
        return item

    def _item_documento(self, doc: Path, con_carpeta: bool) -> QTreeWidgetItem:
        fecha = self._fechas.get(doc)
        relativa = ""
        lec = self.espacios.lectura
        if con_carpeta:                              # columna ID: el número del candidato
            candidato = lec.candidato_de(doc)
            relativa = (lec.id_de(candidato) or "") if candidato is not None else ""
        item = Elemento([doc.name, "", fecha.strftime(FORMATO_FECHA) if fecha else "", relativa])
        item.setData(0, RUTA, str(doc))
        item.setData(0, TIPO, DOCUMENTO)
        item.setData(COL_NOMBRE, CLAVE, doc.name.lower())
        item.setData(COL_FECHA, CLAVE, fecha.timestamp() if fecha else 0.0)
        item.setToolTip(COL_NOMBRE, str(doc))
        if fecha:
            item.setToolTip(COL_FECHA, f"Entró en el Espacio de Lectura el {fecha.strftime(FORMATO_FECHA_HORA)}")
        item.setIcon(0, icono_fichero(self._tipo_fichero(doc)))
        reglas = ruta_reglas(doc)
        if self.modo == "todo" and lec.es_plantilla(doc) and reglas.exists():
            fila = Elemento([reglas.name, "", "", ""])
            fila.setData(0, RUTA, str(doc))           # elegirla es elegir su plantilla
            fila.setData(0, TIPO, REGLAS)
            fila.setIcon(0, icono_fichero("reglas"))
            fila.setToolTip(0, f"{reglas}\nReglas de esta plantilla para el conversor "
                               "(se editan en el Editor de plantillas)")
            item.addChild(fila)
        expira = self.espacios.expira(doc)
        if expira is not None and (dias := dias_restantes(expira)) <= DIAS_AVISO:
            item.setData(0, CADUCA, True)
            aviso = (f"Caduca el {expira.strftime(FORMATO_FECHA)} (quedan {max(dias, 0)} días): "
                     "los CVs se eliminan a los 2 años de entrar en Kapito")
            item.setToolTip(COL_NOMBRE, f"{doc}\n{aviso}")
            item.setToolTip(COL_FECHA, aviso)
        self._items[doc] = item
        self._pintar_estado(item, doc)
        self._pintar_fondo(item, doc)
        return item

    def _pintar_fondo(self, item: QTreeWidgetItem, _ruta: Path) -> None:
        """Fila naranja si el documento caduca pronto."""
        color = QBrush(NARANJA_CADUCA) if item.data(0, CADUCA) else QBrush()
        for col in range(4):
            item.setBackground(col, color)

    def seleccion_eliminable(self) -> tuple[list[Path], list[Path]]:
        """(candidatos enteros, documentos) de lo seleccionado que se puede llevar a la papelera."""
        lec = self.espacios.lectura
        rutas = [r for r in self.rutas_seleccionadas() if r.exists()]
        candidatos = sorted({r for r in rutas if r.is_dir() and lec.es_candidato(r)})
        documentos = sorted({r for r in rutas if r.is_file() and not any(dentro_de(r, c) for c in candidatos)})
        return candidatos, documentos

    def eliminar_seleccion(self) -> None:
        """Eliminar: lo seleccionado (documentos y candidatos enteros) a la papelera, que lo borra
        definitivamente pasados los días configurados."""
        candidatos, documentos = self.seleccion_eliminable()
        if not candidatos and not documentos:
            self.mensaje.emit("Selecciona lo que quieras eliminar (Mayús: un intervalo; Ctrl: sueltos).")
            return
        partes = ([f"{len(candidatos)} candidato(s) con todo su contenido"] if candidatos else []) + \
                 ([f"{len(documentos)} documento(s)"] if documentos else [])
        texto = (f"¿Llevar a la papelera {' y '.join(partes)}?\n\n"
                 f"Se borrarán definitivamente pasados {self.dias_papelera} días "
                 "(hasta entonces se pueden restaurar).")
        if QMessageBox.question(self, "Papelera", texto) != QMessageBox.StandardButton.Yes:
            return
        for c in candidatos:
            self.eliminar_carpeta(c, preguntar=False)
        if documentos:
            self.enviar_a_papelera(documentos)

    def _tipo_fichero(self, doc: Path) -> str:
        lec = self.espacios.lectura
        if lec.es_convertido(doc):
            return "kapito"
        if lec.es_plantilla(doc):
            return "plantilla"
        return "pdf" if doc.suffix.lower() == ".pdf" else "word"

    def _convertidos_de(self, cv: Path) -> list[Path]:
        """Word convertidos de un CV: los vinculados y, si no, los «K_<su nombre>…» de su carpeta."""
        vinculados = [p for p in self.espacios.vinculos.convertidos_de(cv) if p.exists()]
        if vinculados:
            return vinculados
        base = nombre_convertido(cv)[:-len(".docx")].lower()
        return [p for p in self._indice.get(cv.parent, ([], []))[1]
                if self.espacios.lectura.es_convertido(p) and p.stem.lower().startswith(base)]

    def _pintar_estado(self, item: QTreeWidgetItem, doc: Path) -> None:
        estado = self.estado(doc)
        tipo = tipo_estado(estado)
        # Un CV: verde si ya tiene su Word convertido; azul si aún no (salvo error o procesándose).
        if self.espacios.lectura.es_cv(doc) and tipo not in ("error", "procesando"):
            convertidos = self._convertidos_de(doc)
            detalle = f"\n\n{estado}" if estado else ""
            if convertidos:
                tipo = "ok"
                estado = "Convertido: " + ", ".join(c.name for c in convertidos) + detalle
            else:
                tipo = "sin_convertir"
                estado = "Sin convertir todavía (aún no tiene su Word en el formato HI)" + detalle
        orden = {"sin_convertir": 4}.get(tipo, next((o for t, o in ESTADOS.values() if t == tipo), 9))
        item.setIcon(COL_ESTADO, icono_estado(tipo) if tipo else QIcon())
        item.setToolTip(COL_ESTADO, estado + ("\n\nHaz clic para ver el informe del error." if tipo == "error" else ""))
        item.setData(COL_ESTADO, CLAVE, orden)

    def actualizar_estado(self, ruta: Path) -> None:
        item = self._items.get(Path(ruta))
        if item is not None:
            self._pintar_estado(item, Path(ruta))

    def actualizar_estados(self) -> None:
        for ruta, item in self._items.items():
            self._pintar_estado(item, ruta)

    def _expandir(self, item: QTreeWidgetItem, expandidas: set[Path], todo: bool) -> None:
        if item.data(0, TIPO) != CARPETA:
            return
        item.setExpanded(todo or Path(item.data(0, RUTA)) in expandidas)
        for i in range(item.childCount()):
            self._expandir(item.child(i), expandidas, todo)

    def _expandidas(self, vista: QTreeWidget) -> set[Path]:
        expandidas, pila = set(), [vista.topLevelItem(i) for i in range(vista.topLevelItemCount())]
        while pila:
            item = pila.pop()
            if item.isExpanded():
                expandidas.add(Path(item.data(0, RUTA)))
            pila.extend(item.child(i) for i in range(item.childCount()))
        return expandidas

    def _buscar_carpeta(self, vista: QTreeWidget, carpeta: Path) -> QTreeWidgetItem | None:
        pila = [vista.topLevelItem(i) for i in range(vista.topLevelItemCount())]
        while pila:
            item = pila.pop()
            if item.data(0, TIPO) == CARPETA:
                if Path(item.data(0, RUTA)) == carpeta:
                    return item
                pila.extend(item.child(i) for i in range(item.childCount()))
        return None

    @staticmethod
    def _mostrar(vista: QTreeWidget, item: QTreeWidgetItem | None) -> None:
        if item is None:
            vista.setCurrentIndex(QModelIndex())
            return
        padre = item.parent()
        while padre is not None:
            padre.setExpanded(True)
            padre = padre.parent()
        vista.setCurrentItem(item)
        vista.scrollToItem(item)

    def _pintar_arbol(self, vista: QTreeWidget, carpeta: Path, filtro: FiltroDocumentos,
                      con_documentos: bool, mismo_sitio: bool) -> None:
        """Contenido de la carpeta actual: subcarpetas (desplegables) y, si se pide, documentos."""
        expandidas = self._expandidas(vista)
        scroll = vista.verticalScrollBar().value() if mismo_sitio else 0
        vista.setSortingEnabled(False)
        vista.clear()
        subs, docs = self._indice.get(carpeta, ([], []))
        for s in subs:
            item = self._item_carpeta(s, filtro, con_documentos)
            if item is not None:
                vista.addTopLevelItem(item)
        if con_documentos:
            for d in docs:
                if self._coincide(d, filtro):
                    vista.addTopLevelItem(self._item_documento(d, con_carpeta=False))
        if carpeta != self.espacios.lectura.raiz:
            vista.addTopLevelItem(self._item_padre(carpeta))
        vista.setSortingEnabled(True)
        for i in range(vista.topLevelItemCount()):
            self._expandir(vista.topLevelItem(i), expandidas, todo=filtro.busca)
        vista.verticalScrollBar().setValue(scroll)

    def _pintar_explorador(self, carpeta: Path, documento: Path | None, marcar: Path | None,
                           filtro: FiltroDocumentos, mismo_sitio: bool) -> Path | None:
        self._items = {}
        self._pintar_arbol(self.explorador, carpeta, filtro, True, mismo_sitio)
        item_doc = self._items.get(documento) if documento else None
        if item_doc is not None:
            self._mostrar(self.explorador, item_doc)
        else:
            documento = None
            self._mostrar(self.explorador, self._buscar_carpeta(self.explorador, marcar) if marcar else None)
        total = len(self._fechas)
        if filtro.activo:
            self.resumen.setText(f"{len(self._items)} de {total} documento(s) cumplen el filtro")
        else:
            self.resumen.setText(f"{total} documento(s) en Kapito")
        return documento

    def _pintar_dividida(self, carpeta: Path, documento: Path | None, marcar: Path | None,
                         filtro: FiltroDocumentos, mismo_sitio: bool) -> Path | None:
        self._pintar_arbol(self.arbol, carpeta, filtro, False, mismo_sitio)
        self._mostrar(self.arbol, self._buscar_carpeta(self.arbol, marcar) if marcar else None)
        return self._pintar_tabla(carpeta, documento, filtro)

    def _documentos_bajo(self, carpeta: Path, recursivo: bool) -> list[Path]:
        subs, docs = self._indice.get(carpeta, ([], []))
        resultado = list(docs)
        if recursivo:
            for s in subs:
                resultado.extend(self._documentos_bajo(s, True))
        return resultado

    def _pintar_tabla(self, carpeta: Path, documento: Path | None, filtro: FiltroDocumentos) -> Path | None:
        """Todos los documentos del tipo de la vista (Ver Docs, Plantillas o Kapito), con su candidato."""
        self._items = {}
        docs = sorted((d for d in self._fechas if self._coincide(d, filtro)), key=lambda d: d.name.lower())
        self.tabla.setSortingEnabled(False)
        self.tabla.clear()
        for d in docs:
            self.tabla.addTopLevelItem(self._item_documento(d, con_carpeta=True))
        self.tabla.setSortingEnabled(True)
        total = sum(1 for d in self._fechas if self._coincide(d, FiltroDocumentos("", frozenset(), None, None)))
        nombre = MODOS[self.modo][0]
        if filtro.activo:
            self.resumen.setText(f"{len(docs)} de {total} documento(s) ({nombre}) cumplen el filtro")
        else:
            self.resumen.setText(f"{total} documento(s) en «{nombre}»")
        item = self._items.get(documento) if documento else None
        self._mostrar(self.tabla, item)
        return documento if item is not None else None

    def _actualizar_controles(self) -> None:
        if not hasattr(self, "botones_modo"):
            return
        lec = self.espacios.lectura
        destino = self._destino_anadir()
        objetivo = self._objetivo()
        candidato = objetivo is not None and objetivo.is_dir() and lec.es_candidato(objetivo)
        documento = objetivo is not None and objetivo.is_file()
        # Con un documento elegido (o en Plantillas) los botones son de documento; si no, de candidato.
        de_documentos = documento or destino == lec.plantillas
        icono = icono_doc_accion if de_documentos else icono_candidato
        if destino == lec.plantillas:
            self.btn_nueva.setIcon(icono_doc_accion("+"))
            self.btn_nueva.setToolTip("Añadir plantillas Word (llevan el prefijo P_)")
        elif lec.es_candidato(destino):
            self.btn_nueva.setIcon(icono_doc_accion("+"))
            self.btn_nueva.setToolTip(f"Añadir documentos a «{destino.name}» (también arrastrándolos)")
        else:
            self.btn_nueva.setIcon(icono_candidato("+"))
            self.btn_nueva.setToolTip("Añadir candidatos: cada CV (PDF o Word) crea su carpeta con un ID "
                                      "(también arrastrándolos)")
        self.btn_renombrar.setIcon(icono("editar"))
        self.btn_eliminar_carpeta.setIcon(icono("-"))
        # Eliminar y renombrar, solo con algo seleccionado (renombrar: una sola cosa).
        candidatos, documentos = self.seleccion_eliminable()
        n = len(candidatos) + len(documentos)
        self.btn_eliminar_carpeta.setEnabled(n > 0)
        self.btn_renombrar.setEnabled(n == 1 and (candidato or documento))
        self.btn_renombrar.setToolTip("Renombrar el candidato (conserva su ID) (Ctrl+R)" if candidato
                                      else "Renombrar el documento seleccionado (Ctrl+R)")
        self.btn_eliminar_carpeta.setToolTip(
            f"Llevar a la papelera lo seleccionado ({n}); se borra definitivamente pasados "
            f"{self.dias_papelera} días" if n else
            "Selecciona lo que quieras eliminar (Mayús: un intervalo de una carpeta; Ctrl: sueltos)")
        # Filtros: resumen (calendario e intervalo) y quitar, solo con un filtro puesto.
        desde, hasta = self.filtros.rango()
        con_fechas = desde is not None
        self.texto_resumen.setVisible(con_fechas)
        if bool(self.btn_calendario.property("activo")) != con_fechas:
            self.btn_calendario.setProperty("activo", con_fechas)         # fondo azul si está puesto
            self.btn_calendario.style().unpolish(self.btn_calendario)
            self.btn_calendario.style().polish(self.btn_calendario)
        self._actualizar_recuentos()
        if con_fechas:
            self.texto_resumen.setText(f"{desde.strftime(FORMATO_FECHA)} – {hasta.strftime(FORMATO_FECHA)}")
        self.btn_quitar_filtros.setEnabled(con_fechas)
        self.btn_descargar.setEnabled(bool(self.seleccionados()))
        self.acc_subir.setEnabled(self._carpeta != lec.raiz and not self.dividida)


    def _actualizar_recuentos(self) -> None:
        """Candidatos y documentos de lo que se ve (Todo: todos; Candidatos: CVs; …).
        Con un filtro puesto, «los que lo cumplen / el total»."""
        lec = self.espacios.lectura
        candidatos = len(self._indice.get(lec.candidatos_raiz, ([], []))[0])
        sin_filtro = FiltroDocumentos("", frozenset(), None, None)
        total = sum(1 for d in self._fechas if self._coincide(d, sin_filtro))
        filtro = self.filtro
        texto = f"{sum(1 for d in self._fechas if self._coincide(d, filtro))}/{total}" if filtro.activo else str(total)
        self.num_candidatos.setText(str(candidatos))
        self.num_documentos.setText(texto)
        nombre = MODOS[self.modo][0].lower()
        self.num_candidatos.parentWidget().setToolTip(
            f"{candidatos} candidato(s)\n{texto} documento(s) en «{nombre}»"
            + (" (los que cumplen los filtros / el total)" if filtro.activo else ""))

    # ======================================================== señales
    def _cambio_explorador(self, item: QTreeWidgetItem | None, _anterior) -> None:
        if self._refrescando:
            return
        es_doc = item is not None and item.data(0, TIPO) in (DOCUMENTO, REGLAS)
        self._seleccion(Path(item.data(0, RUTA)) if es_doc else None)

    def _cambio_tabla(self, item: QTreeWidgetItem | None, _anterior) -> None:
        if self._refrescando:
            return
        self._seleccion(Path(item.data(0, RUTA)) if item else None)

    def _seleccion(self, documento: Path | None) -> None:
        cambio = documento != self._documento
        self._documento = documento
        self._actualizar_controles()
        if cambio:
            self.documento_seleccionado.emit(documento)

    def _seleccion_cambiada(self) -> None:
        if not self._refrescando:
            self._actualizar_controles()

    def _expansion(self, _item) -> None:
        if not self._refrescando:
            self.lista_actualizada.emit()

    def _abrir(self, item: QTreeWidgetItem) -> None:
        """Doble clic o Intro: entra en la carpeta o abre el documento con su programa."""
        ruta = Path(item.data(0, RUTA))
        if item.data(0, TIPO) == PADRE:
            self.subir()
        elif item.data(0, TIPO) == REGLAS:
            self._seleccion(ruta)                 # sus reglas se editan con su plantilla
        elif item.data(0, TIPO) == CARPETA:
            self.navegar(ruta)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))

    def _clic(self, item: QTreeWidgetItem, _col: int) -> None:
        if item.data(0, TIPO) == DOCUMENTO:
            ruta = Path(item.data(0, RUTA))
            if tipo_estado(self.estado(ruta)) == "error":
                self.informe_error.emit(ruta)

    def _menu_contextual(self, vista: VistaDocumentos, pos: QPoint) -> None:
        item = vista.itemAt(pos)
        menu = QMenu(self)
        if item is not None and item.data(0, TIPO) == PADRE:
            menu.addAction(f"Subir a «{self._nombre(Path(item.data(0, RUTA)))}»", self.subir)
            menu.addSeparator()
            item = None
        if item is not None:
            ruta = Path(item.data(0, RUTA))
            if item.data(0, TIPO) == CARPETA:
                menu.addAction("Abrir carpeta", lambda: self.navegar(ruta))
                menu.addAction("Abrir en el Explorador",
                               lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta))))
            else:
                es_word = ruta.suffix.lower() == ".docx"
                menu.addAction("Abrir en Word" if es_word else "Abrir documento", lambda: self._abrir(item))
                if tipo_estado(self.estado(ruta)) == "error":
                    menu.addAction("Ver informe del error…", lambda: self.informe_error.emit(ruta))
                descargar = menu.addMenu("Descargar")
                self._acciones_descarga(descargar, ruta)
            menu.addSeparator()
            menu.addAction(self.acc_copiar)
        menu.addAction(self.acc_pegar)
        if item is not None:
            menu.addAction(self.acc_renombrar)
            menu.addAction(self.acc_quitar)
        menu.addSeparator()
        menu.addAction(self.btn_nueva.toolTip().split(" (")[0].split(":")[0] + "…", self.dialogo_anadir)
        menu.addSeparator()
        menu.addAction(self.acc_deshacer)
        menu.addAction(self.acc_rehacer)
        menu.exec(vista.viewport().mapToGlobal(pos))

    def _soltado(self, carpeta: Path | None, mime) -> None:
        carpeta = carpeta or (self._destino_anadir() if self.dividida else self._carpeta)
        internas = rutas_internas(mime)
        if internas:
            self.mover_a(internas, carpeta)
        else:
            self.anadir_rutas(rutas_externas(mime), carpeta)

    def _filtro_cambiado(self) -> None:
        self._reconstruir(self._carpeta, self._documento, self.carpeta_seleccionada())

    def abrir_calendario(self) -> None:
        """El calendario emerge bajo su botón, encima del navegador (se cierra al pinchar fuera)."""
        self.filtros.adjustSize()
        donde = self.btn_calendario.mapToGlobal(QPoint(0, self.btn_calendario.height() + 2))
        pantalla = self.screen().availableGeometry()
        donde.setX(min(donde.x(), pantalla.right() - self.filtros.width()))
        self.filtros.move(donde)
        self.filtros.show()
        self.filtros.calendario.setFocus()

    def _mostrar_filtros(self, visible: bool) -> None:
        self.abrir_calendario() if visible else self.filtros.hide()

    def _texto_dividir(self) -> None:
        self.btn_dividir.setToolTip(
            "Volver a la vista de explorador (carpetas y documentos juntos)" if self.dividida
            else "Dividir: subcarpetas arriba y documentos de la carpeta abajo")

    def _alternar_vista(self, dividida: bool) -> None:
        self.vista_cambiada.emit(dividida)

    def poner_vista_dividida(self, dividida: bool) -> None:
        self.btn_dividir.setChecked(dividida)

    # ======================================================== acciones
    def dialogo_anadir(self) -> None:
        """Añadir candidatos (cada CV, su carpeta), documentos al candidato en el que se está, o plantillas."""
        destino = self._destino_anadir()
        lec = self.espacios.lectura
        if destino == lec.plantillas:
            titulo, filtro = "Añadir plantillas", "Plantillas Word (*.docx)"
        elif lec.es_candidato(destino):
            titulo, filtro = f"Añadir documentos a {destino.name}", FILTRO_DIALOGO
        else:
            titulo, filtro = "Añadir candidatos (un CV por candidato)", FILTRO_DIALOGO
        rutas, _ = QFileDialog.getOpenFileNames(self, titulo, str(Path.home()), filtro)
        if rutas:
            self.anadir_rutas([Path(r) for r in rutas], destino)

    def anadir_rutas(self, rutas: list[Path], destino: Path | None = None, texto: str = "Añadir"):
        """Copia documentos o carpetas al espacio (los originales no se tocan). Se puede deshacer."""
        destino = destino or self._destino_anadir()
        try:
            resultado = self.espacios.lectura.anadir(rutas, destino)
        except (ErrorEspacio, OSError) as e:
            self.mensaje.emit(f"No se ha podido copiar: {e}")
            return None
        # Deshacer quita los candidatos creados y los documentos añadidos a los que ya había.
        raices = list(resultado.candidatos) + [p for p in resultado.anadidos
                                               if not any(dentro_de(p, c) for c in resultado.candidatos)]
        if raices:
            self._registrar_copias(f"{texto} {len(resultado.anadidos)} documento(s)", raices)
        if resultado.anadidos:
            self.documentos_anadidos.emit(list(resultado.anadidos))
        primero = resultado.anadidos[0] if resultado.anadidos else None
        if primero is not None and self._carpeta == self.espacios.lectura.raiz:
            raiz_destino = self.espacios.lectura.raiz_de(primero)
            if raiz_destino is not None:                 # soltado en la raíz: se entra donde ha ido
                self._carpeta = raiz_destino
        if primero is not None and self._se_ve_desde(self._carpeta, primero):
            self.refrescar(seleccionar_documento=primero)
        else:
            self.refrescar()
        partes = []
        if resultado.anadidos:
            destinos = {p.parent for p in resultado.anadidos}
            donde = self._nombre(next(iter(destinos))) if len(destinos) == 1 else "varias carpetas"
            partes.append(f"{len(resultado.anadidos)} documento(s) copiados a «{donde}»")
            ocultos = [p for p in resultado.anadidos if p not in self._items]
            if ocultos and destino == self._carpeta:
                partes.append(f"{len(ocultos)} no se ven por los filtros activos")
        if resultado.candidatos:
            partes.append(f"{len(resultado.candidatos)} candidato(s) nuevo(s): "
                          + ", ".join(c.name for c in resultado.candidatos[:5])
                          + ("…" if len(resultado.candidatos) > 5 else ""))
        if resultado.renombrados:
            partes.append(f"{resultado.renombrados} con el prefijo añadido (CV_ en Candidatos, P_ en Plantillas)")
        if resultado.ignorados:
            partes.append("ignorados (CVs: PDF o Word; plantillas: solo Word): "
                          + ", ".join(p.name for p in resultado.ignorados))
        if partes:
            self.mensaje.emit("; ".join(partes))
        return resultado

    def mover_a(self, documentos: list[Path], carpeta: Path) -> dict[Path, Path]:
        movidos = {}
        for doc in documentos:
            try:
                nuevo = self.espacios.lectura.mover(doc, carpeta)
            except (ErrorEspacio, OSError) as e:
                self.mensaje.emit(f"No se ha podido mover {doc.name}: {e}")
                continue
            if nuevo != doc:
                movidos[doc] = nuevo
        if movidos:
            self.documentos_movidos.emit(movidos)
            self._registrar_traslado(f"Mover {len(movidos)} documento(s)", movidos)
            self.mensaje.emit(f"{len(movidos)} documento(s) movidos a «{self._nombre(carpeta)}»")
        actual = movidos.get(self._documento) if self._documento else None
        if actual is not None and self._se_ve_desde(self._carpeta, actual):
            self.refrescar(seleccionar_documento=actual)    # se sigue al documento si se ve
        else:
            self.refrescar()
        return movidos

    def enviar_a_papelera(self, documentos: list[Path]) -> int:
        documentos = [d for d in documentos if d.exists()]
        if not documentos:
            return 0
        try:
            entradas = self.espacios.papelera.enviar(documentos)
        except OSError as e:
            QMessageBox.warning(self, "Papelera", f"No se ha podido mover a la papelera:\n{e}\n\n"
                                                  "¿Está abierto el documento en otro programa?")
            self.refrescar()
            return 0
        self.documentos_eliminados.emit(documentos)
        self._registrar_papelera(f"Quitar {len(documentos)} documento(s)", entradas)
        self.mensaje.emit(f"{len(documentos)} documento(s) enviados a la papelera (Ctrl+Z para deshacer)")
        self.refrescar()
        return len(documentos)

    def suprimir(self) -> None:
        """Supr: los documentos seleccionados a la papelera; si es una carpeta, se elimina."""
        rutas = self.rutas_seleccionadas()
        documentos = [r for r in rutas if r.is_file()]
        if documentos:
            self.enviar_a_papelera(documentos)
        elif rutas and rutas[0].is_dir():
            self.eliminar_carpeta(rutas[0])

    def renombrar_carpeta(self) -> None:
        carpeta = self.carpeta_editable()
        if carpeta is not None:
            self.renombrar(carpeta)

    def renombrar(self, ruta: Path | None = None) -> None:
        """Ctrl+R: renombra el documento o la carpeta activos."""
        ruta = ruta or self._objetivo()
        if ruta is None or ruta == self.espacios.lectura.raiz or not ruta.exists():
            self.mensaje.emit("Selecciona un documento o una carpeta para renombrarlo.")
            return
        if ruta.is_dir() and not self.espacios.lectura.se_puede_eliminar(ruta):
            self.mensaje.emit(f"«{ruta.name}» es una carpeta fija: no se puede renombrar.")
            return
        es_carpeta = ruta.is_dir()
        ident = self.espacios.lectura.id_de(ruta) if es_carpeta else None
        actual = ruta.name[len(ident) + 1:] if ident else (ruta.name if es_carpeta else ruta.stem)
        nombre, ok = QInputDialog.getText(
            self, "Renombrar candidato" if es_carpeta else "Renombrar documento",
            f"Nombre del candidato (conserva su ID {ident}):" if ident else "Nuevo nombre:", text=actual)
        if not ok or nombre.strip() == actual:
            return
        try:
            nueva = self.espacios.lectura.renombrar(ruta, nombre)
        except (ErrorEspacio, OSError) as e:
            QMessageBox.warning(self, "Renombrar", str(e))
            return
        if nueva == ruta:
            return
        self._avisar_movidos({ruta: nueva})
        self._registrar_traslado(f"Renombrar «{ruta.name}»", {ruta: nueva})
        if es_carpeta:
            self.refrescar(marcar=nueva)
        else:
            self.refrescar(seleccionar_documento=nueva)

    def eliminar_carpeta(self, carpeta: Path | None = None, preguntar: bool = True) -> None:
        carpeta = carpeta or self.carpeta_editable()
        if carpeta is None or not self.espacios.lectura.se_puede_eliminar(carpeta):
            if carpeta is not None:
                self.mensaje.emit(f"«{carpeta.name}» es una carpeta fija: no se puede eliminar.")
            return
        docs = [p for p in carpeta.rglob("*") if p.is_file()]
        n = self.espacios.lectura.contar(carpeta)
        texto = (f"¿Eliminar el candidato «{carpeta.name}»?\n\n"
                 + (f"Sus {n} documento(s) se enviarán a la papelera." if n else "No tiene documentos."))
        if preguntar and QMessageBox.question(self, "Eliminar candidato", texto) != QMessageBox.StandardButton.Yes:
            return
        try:
            entradas = self.espacios.papelera.retirar_carpeta(carpeta)
        except OSError as e:
            QMessageBox.warning(self, "Eliminar candidato", f"No se ha podido eliminar:\n{e}")
            self.refrescar()
            return
        self.documentos_eliminados.emit(docs)
        self._registrar_papelera(f"Eliminar el candidato «{carpeta.name}»", entradas, carpeta)
        self.mensaje.emit(f"Candidato «{carpeta.name}» eliminado ({n} documento(s) a la papelera)")
        self.refrescar()

    def mostrar_opciones_descarga(self, donde: QPoint) -> None:
        """Clic en la zona de descarga: las opciones del documento seleccionado."""
        self._menu_descarga()
        if not self.menu_descargar.actions():
            self.mensaje.emit("Selecciona un documento para descargarlo, o arrástralo a «Descargar».")
            return
        self.menu_descargar.exec(donde)

    def descargar_rutas(self, rutas: list[Path]) -> tuple[Path, list[Path]] | None:
        """Documentos (o candidatos enteros) soltados en «Descargar»: copia donde se elija."""
        rutas = [r for r in rutas if r.exists()]
        if not rutas:
            return None
        inicio = Path.home() / "Downloads"
        carpeta = QFileDialog.getExistingDirectory(self, "Descargar: elige dónde guardar las copias",
                                                   str(inicio if inicio.is_dir() else Path.home()))
        if not carpeta:
            return None
        destino, copias = Path(carpeta), []
        for r in rutas:
            final = ruta_libre(destino / r.name)
            try:
                shutil.copytree(r, final) if r.is_dir() else shutil.copy2(r, final)
            except OSError as e:
                self.mensaje.emit(f"No se ha podido copiar «{r.name}»: {e}")
                continue
            copias.append(final)
        if copias:
            self.mensaje.emit(f"{len(copias)} copia(s) guardadas en «{destino}»")
        return destino, copias

    def _menu_descarga(self) -> None:
        """Opciones de «Descargar» para el documento seleccionado."""
        self.menu_descargar.clear()
        documentos = self.seleccionados()
        if not documentos:
            return
        ruta = documentos[0]
        self._acciones_descarga(self.menu_descargar, ruta)

    def _acciones_descarga(self, menu: QMenu, ruta: Path) -> None:
        if ruta.suffix.lower() == ".docx":
            menu.addAction("Como Word (.docx)…", lambda: self.guardar_copia(ruta))
            menu.addAction("Como PDF…", lambda: self.exportar_pdf.emit(ruta))
        else:
            menu.addAction("Como PDF…", lambda: self.guardar_copia(ruta))
        menu.addSeparator()
        menu.addAction("Mostrar en el Explorador", lambda: mostrar_en_explorador(ruta))

    def guardar_copia(self, ruta: Path) -> Path | None:
        """Guarda una copia del documento donde se elija (p. ej. para enviarlo o editarlo fuera)."""
        import shutil

        destino, _ = QFileDialog.getSaveFileName(self, "Guardar una copia", str(Path.home() / ruta.name),
                                                 f"{ruta.suffix[1:].upper()} (*{ruta.suffix})")
        if not destino:
            return None
        try:
            shutil.copy2(ruta, destino)
        except OSError as e:
            QMessageBox.warning(self, "Guardar una copia", f"No se ha podido guardar:\n{e}")
            return None
        self.mensaje.emit(f"Copia guardada en {destino}")
        return Path(destino)

    # -------------------------------------------------- copiar y pegar
    def copiar(self) -> None:
        """Ctrl+C: copia los documentos y carpetas seleccionados (también para el Explorador)."""
        rutas = [r for r in self.rutas_seleccionadas() if r.exists()]
        if not rutas:
            self.mensaje.emit("Selecciona documentos o carpetas para copiarlos.")
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(r)) for r in rutas])
        QApplication.clipboard().setMimeData(mime)
        self.mensaje.emit(f"{len(rutas)} elemento(s) copiados: pégalos con Ctrl+V en otra carpeta")

    def pegar(self) -> None:
        """Ctrl+V: pega en la carpeta actual lo copiado en Kapito o en el Explorador de Windows."""
        mime = QApplication.clipboard().mimeData()
        rutas = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()] \
            if mime is not None and mime.hasUrls() else []
        if not rutas:
            self.mensaje.emit("No hay documentos ni carpetas copiados para pegar.")
            return
        self.anadir_rutas(rutas, self._destino_anadir() if self.dividida else self._carpeta, texto="Pegar")

    # ---------------------------------------------- deshacer / rehacer
    def _avisar_movidos(self, pares: dict[Path, Path]) -> None:
        """Avisa a la ventana de los documentos que cambian de ruta (también dentro de carpetas)."""
        movidos = {}
        for antes, despues in pares.items():
            if despues.is_dir():
                movidos.update({antes / p.relative_to(despues): p for p in despues.rglob("*") if p.is_file()})
            else:
                movidos[antes] = despues
        if movidos:
            self.documentos_movidos.emit(movidos)

    def _trasladar(self, pares: dict[Path, Path]) -> dict[Path, Path]:
        hechos = {}
        for origen, destino in pares.items():
            try:
                hechos[origen] = self.espacios.lectura.trasladar(origen, destino)
            except (ErrorEspacio, OSError) as e:
                self.mensaje.emit(f"No se ha podido mover «{origen.name}»: {e}")
        self._avisar_movidos(hechos)
        return hechos

    def _registrar_traslado(self, texto: str, hechos: dict[Path, Path]) -> None:
        """Mover o renombrar: deshacer devuelve cada cosa a donde estaba."""
        pares = [[antes, despues] for antes, despues in hechos.items()]

        def deshacer() -> bool:
            hecho = self._trasladar({despues: antes for antes, despues in pares})
            for par in pares:
                par[0] = hecho.get(par[1], par[0])
            self.refrescar()
            return bool(hecho)

        def rehacer() -> bool:
            hecho = self._trasladar({antes: despues for antes, despues in pares})
            for par in pares:
                par[1] = hecho.get(par[0], par[1])
            self.refrescar()
            return bool(hecho)

        self.historial.push(OperacionHecha(texto, deshacer, rehacer))

    def _registrar_copias(self, texto: str, raices: list[Path]) -> None:
        """Añadir o pegar: deshacer aparta las copias (no se borran) para poder rehacerlo."""
        estado: dict[str, list] = {"raices": list(raices), "apartados": []}
        apartado = self.espacios.apartado

        def deshacer() -> bool:
            documentos = [p for r in estado["raices"] if r.exists()
                          for p in ([r] if r.is_file() else r.rglob("*")) if p.is_file()]
            apartados = []
            for r in estado["raices"]:
                try:
                    apartados.append((apartado.apartar(r), r))
                except OSError as e:
                    self.mensaje.emit(f"No se ha podido deshacer «{r.name}»: {e}")
            estado["apartados"] = apartados
            if documentos:
                self.documentos_eliminados.emit(documentos)
            self.refrescar()
            return bool(apartados)

        def rehacer() -> bool:
            raices_nuevas = []
            for guardado, original in estado["apartados"]:
                try:
                    raices_nuevas.append(apartado.recuperar(guardado, original))
                except OSError as e:
                    self.mensaje.emit(f"No se ha podido rehacer «{original.name}»: {e}")
            estado["raices"] = raices_nuevas
            self.refrescar()
            return bool(raices_nuevas)

        self.historial.push(OperacionHecha(texto, deshacer, rehacer))

    def _registrar_creacion(self, carpeta: Path) -> None:
        def deshacer() -> bool:
            try:
                carpeta.rmdir()
            except OSError:
                self.mensaje.emit(f"No se puede deshacer: «{carpeta.name}» ya no está vacía.")
                return False
            self.refrescar()
            return True

        def rehacer() -> bool:
            try:
                carpeta.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                self.mensaje.emit(f"No se ha podido volver a crear «{carpeta.name}»: {e}")
                return False
            self.refrescar(marcar=carpeta)
            return True

        self.historial.push(OperacionHecha(f"Crear la carpeta «{carpeta.name}»", deshacer, rehacer))

    def _registrar_papelera(self, texto: str, entradas: list[EntradaPapelera],
                            carpeta: Path | None = None) -> None:
        """Quitar documentos o eliminar una carpeta: deshacer los saca de la papelera."""
        papelera = self.espacios.papelera
        estado: dict[str, list] = {"entradas": list(entradas), "rutas": []}

        def deshacer() -> bool:
            if carpeta is not None:
                carpeta.mkdir(parents=True, exist_ok=True)
            rutas = []
            for e in estado["entradas"]:
                try:
                    rutas.append(papelera.restaurar(e.id))
                except (ErrorEspacio, OSError) as ex:
                    self.mensaje.emit(f"No se ha podido recuperar «{e.nombre}»: {ex}")
            estado["rutas"] = rutas
            self.papelera_cambiada.emit()
            self.refrescar()
            return bool(rutas) or carpeta is not None

        def rehacer() -> bool:
            rutas = [r for r in estado["rutas"] if r.exists()]
            try:
                if carpeta is not None:
                    estado["entradas"] = papelera.retirar_carpeta(carpeta) if carpeta.exists() else []
                else:
                    estado["entradas"] = papelera.enviar(rutas)
            except OSError as ex:
                self.mensaje.emit(f"No se ha podido rehacer: {ex}")
                return False
            if rutas:
                self.documentos_eliminados.emit(rutas)
            self.papelera_cambiada.emit()
            self.refrescar()
            return True

        self.historial.push(OperacionHecha(texto, deshacer, rehacer))

    def _nombre(self, carpeta: Path) -> str:
        return NOMBRE_RAIZ if carpeta == self.espacios.lectura.raiz else carpeta.name
