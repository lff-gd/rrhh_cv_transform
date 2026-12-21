"""Papelera: zona para soltar documentos y diálogo para restaurarlos o borrarlos.

Los documentos de la papelera se borran definitivamente cuando llevan en ella
más tiempo del configurado (por defecto, 3 meses).
"""

from __future__ import annotations

import datetime as dt

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRect, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import Configuracion
from ..espacios import RETENCIONES, ErrorEspacio, Papelera
from .arrastre import rutas_internas
from .iconos import icono_papelera

FORMATO_FECHA = "%d/%m/%Y %H:%M"


TEXTO_CORTO = "Arrastra Ficheros"
LINEAS_MAXIMAS = 2


class TextoZona(QLabel):
    """Texto que explica una zona: como mucho 2 líneas; si el bloque es tan estrecho que
    necesitaría 3 o más, se resume en «Arrastra Ficheros» (y si ni eso cabe, no se muestra:
    el texto nunca obliga a ensanchar el bloque)."""

    def __init__(self, largo: str) -> None:
        super().__init__(largo)
        self.largo = largo
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.companeros: list[TextoZona] = [self]      # se resumen a la vez (papelera y descarga)

    def lineas(self, texto: str, ancho: int) -> int:
        metricas = QFontMetrics(self.font())
        caja = metricas.boundingRect(QRect(0, 0, max(1, ancho), 10000),
                                     int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter), texto)
        return max(1, round(caja.height() / metricas.lineSpacing()))

    def nivel(self) -> int:
        """0: cabe el texto entero; 1: solo el corto; 2: ninguno."""
        for n, texto in enumerate((self.largo, TEXTO_CORTO)):
            if (self.lineas(texto, self.width()) <= LINEAS_MAXIMAS
                    and QFontMetrics(self.font()).horizontalAdvance(max(texto.split(), key=len)) <= self.width()):
                return n
        return 2

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self.ajustar_grupo()

    def ajustar_grupo(self) -> None:
        """Si uno de los textos tiene que resumirse, se resumen todos (se ven iguales)."""
        nivel = max(t.nivel() for t in self.companeros)
        textos = {t: (t.largo, TEXTO_CORTO, "")[nivel] for t in self.companeros}
        # Las dos con las mismas líneas: si una necesita 2, la otra también se parte en 2.
        lineas = max((t.lineas(x, t.width()) for t, x in textos.items() if x), default=1)
        for t, texto in textos.items():
            if texto and lineas > 1 and t.lineas(texto, t.width()) < lineas:
                texto = _partir(texto)
            if texto != t.text():
                t.setText(texto)


def _partir(texto: str) -> str:
    """Parte un texto en dos líneas por el espacio más cercano a la mitad."""
    espacios = [i for i, c in enumerate(texto) if c == " "]
    if not espacios:
        return texto
    corte = min(espacios, key=lambda i: abs(i - len(texto) / 2))
    return texto[:corte] + "\n" + texto[corte + 1:]


def enlazar_textos(*textos: TextoZona) -> None:
    for t in textos:
        t.companeros = list(textos)
    textos[0].ajustar_grupo()


class ZonaPapelera(QFrame):
    """Zona donde soltar documentos para eliminarlos. Un clic abre la papelera."""

    enviar = Signal(object)   # list[Path]
    abrir = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zona_papelera")
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Arrastra aquí documentos para eliminarlos. Haz clic para abrir la papelera.")
        # Icono con «Papelera» debajo (centrados); a su derecha, el número de documentos;
        # y el texto que explica la zona.
        self.icono = QLabel()
        self.icono.setPixmap(icono_papelera().pixmap(28, 28))
        self.icono.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.titulo = QLabel("Papelera")
        self.titulo.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.titulo.setStyleSheet("font-weight: bold;")
        columna = QVBoxLayout()
        columna.setSpacing(2)
        columna.addWidget(self.icono, 0, Qt.AlignmentFlag.AlignHCenter)
        columna.addWidget(self.titulo, 0, Qt.AlignmentFlag.AlignHCenter)
        self.numero = QLabel()
        self.numero.setStyleSheet("font-size: 16pt; font-weight: bold;")
        self.numero.setToolTip("Documentos en la papelera")
        self.texto = TextoZona("Arrastra aquí los ficheros que quieras mover a la papelera")
        capa = QHBoxLayout(self)
        capa.setContentsMargins(10, 4, 10, 4)
        capa.setSpacing(10)
        capa.addLayout(columna)
        capa.addWidget(self.numero, 0, Qt.AlignmentFlag.AlignVCenter)
        capa.addWidget(self.texto, 1)
        self._estilo(False)
        self.actualizar(0)

    def actualizar(self, cantidad: int, por_expirar: int = 0) -> None:
        self.cantidad = cantidad
        self.por_expirar = por_expirar
        extra = f" <span style='color:#E8892C; font-size:10pt'>({por_expirar} por expirar)</span>" if por_expirar else ""
        self.numero.setText(f"{cantidad}{extra}")

    def _estilo(self, activa: bool) -> None:
        # Borde discontinuo y relleno rojos; el texto, blanco en reposo y rojo con documentos encima.
        fondo = "rgba(224, 68, 62, 95)" if activa else "rgba(224, 68, 62, 38)"
        if hasattr(self, "icono"):                # con documentos encima: tapa abierta, en rojo
            self.icono.setPixmap(icono_papelera(abierta=activa).pixmap(28, 28))
        self.setStyleSheet(f"#zona_papelera {{ border: 2px dashed #E0443E; border-radius: 6px; "
                           f"background: {fondo}; }} "
                           "#zona_papelera QLabel { background: transparent; color: "
                           + ("#FF7A73; }" if activa else "#F2F8FB; }"))

    def dragEnterEvent(self, evento: QDragEnterEvent) -> None:
        if rutas_internas(evento.mimeData()):
            self._estilo(True)
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragLeaveEvent(self, evento) -> None:
        self._estilo(False)
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento: QDropEvent) -> None:
        self._estilo(False)
        rutas = rutas_internas(evento.mimeData())
        if rutas:
            evento.acceptProposedAction()
            self.enviar.emit(rutas)
        else:
            evento.ignore()

    def mouseReleaseEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.LeftButton:
            self.abrir.emit()
        super().mouseReleaseEvent(evento)


class IconoDescarga(QWidget):
    """Flecha de descarga sobre una bandeja. Con documentos encima, la flecha salta: al subir
    se comprime un poco y al caer, al chocar con la bandeja, se aplasta más."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(QSize(30, 30))
        self.activa = False
        self._t = 0.0
        self.animacion = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=820, loopCount=-1)
        self.animacion.setEasingCurve(QEasingCurve.Type.Linear)
        self.animacion.valueChanged.connect(self._fotograma)

    def poner_activa(self, activa: bool) -> None:
        self.activa = activa
        if activa:
            self.animacion.start()
        else:
            self.animacion.stop()
            self._t = 0.0
        self.update()

    def _fotograma(self, t: float) -> None:
        self._t = float(t)
        self.update()

    @staticmethod
    def postura(t: float) -> tuple[float, float, float]:
        """(desplazamiento vertical, escala x, escala y) de la flecha en el instante t (0..1)."""
        if t < 0.32:                                   # sube y se comprime un poco
            k = math.sin(t / 0.32 * math.pi / 2)
            return -12.0 * k, 1 + 0.05 * k, 1 - 0.10 * k
        if t < 0.55:                                   # cae acelerando y se estira
            k = (t - 0.32) / 0.23
            return -12.0 + 13.0 * k * k, 1.05 - 0.05 * k, 0.90 + 0.12 * k
        if t < 0.70:                                   # choca con la bandeja: se aplasta más
            k = math.sin((t - 0.55) / 0.15 * math.pi)
            return 1.0, 1 + 0.16 * k, 1 - 0.24 * k
        return 0.0, 1.0, 1.0                           # reposo

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 64, self.height() / 64)
        color = QColor("#8FD3EE") if self.activa else QColor("#F2F8FB")
        pluma = QPen(color, 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pluma)
        # La bandeja (el «suelo» con el que choca la flecha)
        p.drawPolyline(QPolygonF([QPointF(9, 42), QPointF(9, 56), QPointF(55, 56), QPointF(55, 42)]))
        dy, sx, sy = self.postura(self._t) if self.activa else (0.0, 1.0, 1.0)
        p.translate(32, 46 + dy)                       # la punta de la flecha es el punto de apoyo
        p.scale(sx, sy)
        p.drawLine(QPointF(0, -38), QPointF(0, -4))
        p.drawPolyline(QPolygonF([QPointF(-13, -17), QPointF(0, -4), QPointF(13, -17)]))
        p.end()


class ZonaDescarga(QFrame):
    """Zona donde soltar documentos para guardar una copia donde se quiera (en azul). Un clic
    muestra las opciones de descarga del documento seleccionado."""

    descargar = Signal(object)   # list[Path]
    abrir = Signal(object)       # QPoint global (donde mostrar las opciones)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zona_descarga")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Arrastra aquí documentos para guardar una copia donde quieras. "
                        "Haz clic para descargar el documento seleccionado.")
        self.icono = IconoDescarga()
        self.titulo = QLabel("Descargar")
        self.titulo.setStyleSheet("font-weight: bold;")
        columna = QVBoxLayout()
        columna.setSpacing(2)
        columna.addWidget(self.icono, 0, Qt.AlignmentFlag.AlignHCenter)
        columna.addWidget(self.titulo, 0, Qt.AlignmentFlag.AlignHCenter)
        self.texto = TextoZona("Arrastra aquí los ficheros que quieras descargar")
        capa = QHBoxLayout(self)
        capa.setContentsMargins(10, 4, 10, 4)
        capa.setSpacing(10)
        capa.addLayout(columna)
        capa.addWidget(self.texto, 1)
        self._estilo(False)

    def _estilo(self, activa: bool) -> None:
        # Borde discontinuo y relleno azulados; el texto, blanco en reposo y azul con documentos encima.
        fondo = "rgba(79, 174, 214, 90)" if activa else "rgba(79, 174, 214, 32)"
        self.setStyleSheet(f"#zona_descarga {{ border: 2px dashed #4FAED6; border-radius: 6px; "
                           f"background: {fondo}; }} "
                           "#zona_descarga QLabel { background: transparent; color: "
                           + ("#8FD3EE; }" if activa else "#F2F8FB; }"))
        self.icono.poner_activa(activa)

    def dragEnterEvent(self, evento: QDragEnterEvent) -> None:
        if rutas_internas(evento.mimeData()):
            self._estilo(True)
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragLeaveEvent(self, evento) -> None:
        self._estilo(False)
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento: QDropEvent) -> None:
        self._estilo(False)
        rutas = rutas_internas(evento.mimeData())
        if rutas:
            evento.acceptProposedAction()
            self.descargar.emit(rutas)
        else:
            evento.ignore()

    def mouseReleaseEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.LeftButton:
            self.abrir.emit(evento.globalPosition().toPoint())
        super().mouseReleaseEvent(evento)


class DialogoPapelera(QDialog):
    """Lista de la papelera: restaurar, borrar definitivamente y configurar la retención."""

    cambiada = Signal()

    def __init__(self, papelera: Papelera, config: Configuracion, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.papelera = papelera
        self.config = config
        self.setWindowTitle("Papelera")
        self.resize(820, 440)

        self.retencion = QComboBox()
        for clave, (texto, _dias) in RETENCIONES.items():
            self.retencion.addItem(texto, clave)
        self.retencion.setCurrentIndex(list(RETENCIONES).index(config.retencion_papelera))
        self.retencion.currentIndexChanged.connect(self._cambiar_retencion)
        fila_ret = QHBoxLayout()
        fila_ret.addWidget(QLabel("Borrar definitivamente los documentos que lleven en la papelera más de:"))
        fila_ret.addWidget(self.retencion)
        fila_ret.addStretch()

        self.tabla = self._crear_tabla(["Documento", "Carpeta de origen", "Eliminado", "Se borrará el"])
        self.tabla_expirar = self._crear_tabla(["Documento", "Carpeta de origen", "Caduca y se borra el",
                                                "Quedan"])
        aviso = QLabel("Documentos que han llegado a su límite de 2 años en Kapito (CVs y sus convertidos). "
                       "No se pueden recuperar: solo eliminarlos. Se borran solos el día que caducan.")
        aviso.setWordWrap(True)
        aviso.setStyleSheet("color: #E8892C;")
        pagina_expirar = QWidget()
        capa_expirar = QVBoxLayout(pagina_expirar)
        capa_expirar.setContentsMargins(0, 4, 0, 0)
        capa_expirar.addWidget(aviso)
        capa_expirar.addWidget(self.tabla_expirar)
        self.secciones = QTabWidget()
        self.secciones.addTab(self.tabla, "Eliminados")
        self.secciones.addTab(pagina_expirar, "Por expirar")
        self.secciones.currentChanged.connect(lambda _i: self._botones())

        self.btn_restaurar = QPushButton("Restaurar")
        self.btn_eliminar = QPushButton("Eliminar definitivamente")
        self.btn_vaciar = QPushButton("Vaciar papelera")
        cerrar = QPushButton("Cerrar")
        self.btn_restaurar.clicked.connect(self.restaurar)
        self.btn_eliminar.clicked.connect(self.eliminar)
        self.btn_vaciar.clicked.connect(self.vaciar)
        cerrar.clicked.connect(self.accept)
        botones = QHBoxLayout()
        for b in (self.btn_restaurar, self.btn_eliminar, self.btn_vaciar):
            botones.addWidget(b)
        botones.addStretch()
        botones.addWidget(cerrar)

        capa = QVBoxLayout(self)
        capa.addLayout(fila_ret)
        capa.addWidget(self.secciones)
        capa.addLayout(botones)
        self.refrescar()

    @staticmethod
    def _crear_tabla(columnas: list[str]) -> QTableWidget:
        tabla = QTableWidget(0, len(columnas))
        tabla.setHorizontalHeaderLabels(columnas)
        tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(columnas)):
            tabla.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        tabla.verticalHeader().setVisible(False)
        tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        return tabla

    @staticmethod
    def _rellenar(tabla: QTableWidget, filas: list[tuple[str, list[str]]]) -> None:
        tabla.setRowCount(0)
        for ident, valores in filas:
            fila = tabla.rowCount()
            tabla.insertRow(fila)
            for col, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                item.setData(Qt.ItemDataRole.UserRole, ident)
                tabla.setItem(fila, col, item)

    def refrescar(self) -> None:
        dias = self.config.dias_papelera
        ahora = dt.datetime.now()
        entradas = self.papelera.entradas()
        normales = [e for e in entradas if not e.por_expirar]
        expiran = sorted((e for e in entradas if e.por_expirar), key=lambda e: e.caduca(dias))
        self._rellenar(self.tabla, [(e.id, [e.nombre, e.origen, e.fecha_eliminado.strftime(FORMATO_FECHA),
                                            e.caduca(dias).strftime(FORMATO_FECHA)]) for e in normales])
        self._rellenar(self.tabla_expirar, [
            (e.id, [e.nombre, e.origen, e.caduca(dias).strftime(FORMATO_FECHA),
                    f"{max(0, (e.caduca(dias) - ahora).days)} día(s)"]) for e in expiran])
        self.secciones.setTabText(0, f"Eliminados ({len(normales)})")
        self.secciones.setTabText(1, f"Por expirar ({len(expiran)})")
        self._botones()

    @property
    def _en_por_expirar(self) -> bool:
        return self.secciones.currentIndex() == 1

    def _tabla_actual(self) -> QTableWidget:
        return self.tabla_expirar if self._en_por_expirar else self.tabla

    def _botones(self) -> None:
        hay = self._tabla_actual().rowCount() > 0
        self.btn_restaurar.setEnabled(hay and not self._en_por_expirar)
        self.btn_restaurar.setToolTip("Los documentos «Por expirar» no se pueden recuperar"
                                      if self._en_por_expirar else "")
        self.btn_eliminar.setEnabled(hay)
        self.btn_vaciar.setEnabled(len(self.papelera) > 0)

    def _seleccionados(self) -> list[str]:
        tabla = self._tabla_actual()
        filas = sorted({i.row() for i in tabla.selectedIndexes()})
        return [tabla.item(f, 0).data(Qt.ItemDataRole.UserRole) for f in filas]

    def restaurar(self) -> None:
        ids = self._seleccionados()
        restaurados = []
        for ident in ids:
            try:
                restaurados.append(self.papelera.restaurar(ident))
            except (ErrorEspacio, OSError) as e:
                QMessageBox.warning(self, "Restaurar", str(e))
        if restaurados:
            self.cambiada.emit()
        self.refrescar()

    def eliminar(self) -> None:
        ids = self._seleccionados()
        if not ids:
            return
        if QMessageBox.question(self, "Eliminar definitivamente",
                                f"¿Borrar definitivamente {len(ids)} documento(s)?\n"
                                "Esta acción no se puede deshacer.") != QMessageBox.StandardButton.Yes:
            return
        for ident in ids:
            self.papelera.eliminar(ident)
        self.cambiada.emit()
        self.refrescar()

    def vaciar(self) -> None:
        n = len(self.papelera)
        if not n:
            return
        if QMessageBox.question(self, "Vaciar papelera",
                                f"¿Borrar definitivamente los {n} documento(s) de la papelera?\n"
                                "Esta acción no se puede deshacer.") != QMessageBox.StandardButton.Yes:
            return
        self.papelera.vaciar()
        self.cambiada.emit()
        self.refrescar()

    def _cambiar_retencion(self, indice: int) -> None:
        clave = self.retencion.itemData(indice)
        dias = RETENCIONES[clave][1]
        ahora = dt.datetime.now()
        caducados = [e for e in self.papelera.entradas() if e.caduca(dias) <= ahora]
        if caducados:
            texto = (f"Con «{RETENCIONES[clave][0]}», {len(caducados)} documento(s) de la papelera "
                     "se borrarán definitivamente ahora mismo.\n\n¿Continuar?")
            if QMessageBox.question(self, "Papelera", texto) != QMessageBox.StandardButton.Yes:
                self.retencion.blockSignals(True)
                self.retencion.setCurrentIndex(list(RETENCIONES).index(self.config.retencion_papelera))
                self.retencion.blockSignals(False)
                return
        self.config.retencion_papelera = clave
        if self.papelera.purgar(dias, ahora):
            self.cambiada.emit()
        self.refrescar()
