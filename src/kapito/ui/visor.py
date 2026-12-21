"""Visor del documento original (PDF renderizado; Word como texto).

El PDF se lee en memoria, así el fichero no queda bloqueado y se puede mover
o enviar a la papelera mientras se ve.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Callable
from pathlib import Path

import pymupdf
from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QImage, QKeySequence, QPalette, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QRubberBand,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cv_transform.lectores import ErrorLectura, leer_documento

from .iconos import icono_zoom

ESCALA_PANTALLA = 96 / 72     # 100 % = tamaño real del papel en pantalla
ZOOM_MIN, ZOOM_MAX, PASO_ZOOM = 0.20, 4.0, 1.25
# Lupas (y Ctrl + «+»/«−»): de 16 en 16 hasta el 100 %, de 25 hasta el 200 % y de 50 hasta el 400 %.
ESCALONES_LUPA = (20, 36, 52, 68, 84, 100, 125, 150, 175, 200, 250, 300, 350, 400)


def paso_rueda(porcentaje: float, sube: bool) -> int:
    """Rueda (sobre el % o con Ctrl): de 5 en 5 hasta el 100 % y de 15 en 15 por encima."""
    p = round(porcentaje)
    nuevo = p + (5 if p < 100 else 15) if sube else p - (5 if p <= 100 else 15)
    return max(20, min(400, nuevo))


def paso_lupa(porcentaje: float, sube: bool) -> int:
    """Lupas: al escalón siguiente (o anterior) de ESCALONES_LUPA."""
    if sube:
        return next((e for e in ESCALONES_LUPA if e > porcentaje + 0.5), ESCALONES_LUPA[-1])
    return next((e for e in reversed(ESCALONES_LUPA) if e < porcentaje - 0.5), ESCALONES_LUPA[0])
MAX_PAGINAS = 30
MARGEN = 12


def _boton(icono, tooltip: str, checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setIcon(icono)
    b.setIconSize(QSize(18, 18))
    b.setToolTip(tooltip)
    b.setAutoRaise(True)
    b.setCheckable(checkable)
    return b


def docx_a_html(ruta: Path) -> str:
    """Texto del Word tal como lo ve el extractor (párrafos, negritas y viñetas)."""
    partes = []
    for p in leer_documento(ruta):
        texto = html.escape(p.texto)
        if p.negrita:
            texto = f"<b>{texto}</b>"
        estilo = []
        if p.tamano and p.tamano >= 13:
            estilo.append(f"font-size:{min(p.tamano, 24):.0f}pt")
        if p.vineta:
            estilo.append(f"margin-left:{18 + 18 * p.nivel}px")
            texto = ("◦ " if p.nivel else "• ") + texto
        partes.append(f"<p style='{';'.join(estilo)}'>{texto}</p>")
    return "\n".join(partes)


TEXTO_VACIO = "Selecciona un documento del Espacio de Lectura para verlo aquí."


class VisorDocumento(QWidget):
    cargado = Signal()                 # se ha pintado un PDF (para poner los resaltados)

    def __init__(self, parent: QWidget | None = None, texto_vacio: str = TEXTO_VACIO) -> None:
        super().__init__(parent)
        self._resaltados: list[tuple[int, tuple[float, float, float, float], str]] = []
        self._etiquetas: list[QLabel] = []
        self.ruta: Path | None = None
        self.ruta_abrir: Path | None = None    # lo que abre «Abrir» (p. ej. el .docx de un PDF de vista previa)
        self.texto_vacio = texto_vacio
        self._titulo = ""
        self.zoom = 1.0
        self._pdf: pymupdf.Document | None = None
        self._pendiente = False

        self.nombre = QLabel()
        self.nombre.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.nombre.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.btn_menos = _boton(icono_zoom("menos"), "Alejar (Ctrl + −)")
        self.etiqueta_zoom = QLabel("100 %")
        self.etiqueta_zoom.setMinimumWidth(44)
        self.etiqueta_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.etiqueta_zoom.setToolTip("Zoom (20–400 %): rueda del ratón aquí, o Ctrl + rueda sobre el documento")
        self.etiqueta_zoom.installEventFilter(self)
        self.btn_mas = _boton(icono_zoom("mas"), "Acercar (Ctrl + +)")
        self.btn_ajustar = _boton(icono_zoom("ajustar"), "Ajustar a la página: verla entera en el espacio "
                                  "del visor", checkable=True)
        self.btn_ajustar.setChecked(True)
        self.btn_abrir = QToolButton()
        self.btn_abrir.setText("Abrir")
        self.btn_abrir.setToolTip("Abrir con el programa predeterminado (Acrobat, Word…)")
        self.btn_menos.clicked.connect(lambda: self.zoom_lupa(False))
        self.btn_mas.clicked.connect(lambda: self.zoom_lupa(True))
        for atajos, sube in ((("Ctrl++", "Ctrl+=", QKeySequence.StandardKey.ZoomIn), True),
                             (("Ctrl+-", QKeySequence.StandardKey.ZoomOut), False)):
            accion = QAction(self)
            accion.setShortcuts([QKeySequence(a) for a in atajos])
            accion.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            accion.triggered.connect(lambda _=False, s=sube: self.zoom_lupa(s))
            self.addAction(accion)
        self.btn_ajustar.toggled.connect(self._ajustar_cambiado)
        self.btn_abrir.clicked.connect(self.abrir_externo)

        barra = QHBoxLayout()
        barra.setContentsMargins(6, 2, 6, 2)
        self._barra = barra
        barra.addWidget(self.nombre, 1)
        for w in (self.btn_menos, self.etiqueta_zoom, self.btn_mas, self.btn_ajustar, self.btn_abrir):
            barra.addWidget(w)
        self._capa_barra = barra

        self.aviso = QLabel()
        self.aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.aviso.setWordWrap(True)

        self.paginas = QWidget()
        self.capa_paginas = QVBoxLayout(self.paginas)
        self.capa_paginas.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.capa_paginas.setContentsMargins(MARGEN, MARGEN, MARGEN, MARGEN)
        self.capa_paginas.setSpacing(MARGEN)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.paginas)
        self.scroll.setWidgetResizable(True)
        self.scroll.setBackgroundRole(QPalette.ColorRole.Dark)
        self.scroll.viewport().installEventFilter(self)

        self.texto = QTextBrowser()
        self.texto.setOpenLinks(False)
        self.texto.viewport().installEventFilter(self)

        self.pila = QStackedWidget()
        for w in (self.aviso, self.scroll, self.texto):
            self.pila.addWidget(w)

        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(0)
        capa.addLayout(barra)
        capa.addWidget(self.pila, 1)

        self._redimension = QTimer(self, singleShot=True, interval=120)
        self._redimension.timeout.connect(self._renderizar)
        self._mostrar_aviso(self.texto_vacio)

    # =========================================================== carga
    def cargar(self, ruta: Path | None, titulo: str = "", abrir: Path | None = None) -> None:
        """Muestra un PDF o Word. ``titulo`` sustituye al nombre del fichero en la barra."""
        self._titulo = titulo
        self.ruta_abrir = Path(abrir) if abrir else (Path(ruta) if ruta else None)
        if ruta == self.ruta and not self._pendiente and ruta is not None and self._contenido_vigente():
            self.nombre.setText(titulo or self.ruta.name)
            return
        self.ruta = Path(ruta) if ruta else None
        if not self.isVisible():
            self._pendiente = True     # se carga al mostrarse el bloque
            return
        self._mostrar()

    def mostrar_aviso(self, texto: str, titulo: str = "") -> None:
        """Mensaje en lugar de un documento (p. ej. «Generando la vista previa…»)."""
        self.ruta, self.ruta_abrir, self._pendiente, self._pdf = None, None, False, None
        self.nombre.setText(titulo)
        self.nombre.setToolTip("")
        self._mostrar_aviso(texto)

    def _contenido_vigente(self) -> bool:
        return self.pila.currentWidget() is not self.aviso

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        if self._pendiente:
            self._mostrar()

    def _mostrar(self) -> None:
        self._pendiente = False
        self._pdf = None
        ruta = self.ruta
        self.nombre.setText(self._titulo or (ruta.name if ruta else ""))
        self.nombre.setToolTip(str(self.ruta_abrir or ruta) if ruta else "")
        if ruta is None:
            self._mostrar_aviso(self.texto_vacio)
            return
        if not ruta.exists():
            self._mostrar_aviso(f"No se encuentra el fichero:\n{ruta}")
            return
        ext = ruta.suffix.lower()
        try:
            if ext == ".pdf":
                pdf = pymupdf.open(stream=ruta.read_bytes(), filetype="pdf")
                if pdf.needs_pass:
                    self._mostrar_aviso("El PDF está protegido con contraseña.")
                    return
                self._pdf = pdf
                self.pila.setCurrentWidget(self.scroll)
                self._renderizar()
                self.cargado.emit()
            elif ext == ".docx":
                self.texto.setHtml(docx_a_html(ruta))
                self.texto.setToolTip("Vista de texto del Word (sin maquetación). "
                                      "Usa «Abrir» para verlo en Word.")
                self.pila.setCurrentWidget(self.texto)
                self._controles(True)
            else:
                self._mostrar_aviso(f"No se puede mostrar este tipo de fichero ({ext}).")
        except (ErrorLectura, RuntimeError, ValueError, OSError) as e:
            logging.warning("No se puede mostrar %s: %s", ruta, e)
            self._mostrar_aviso(f"No se puede mostrar {ruta.name}:\n{e}")

    def _mostrar_aviso(self, texto: str) -> None:
        self.aviso.setText(texto)
        self.pila.setCurrentWidget(self.aviso)
        self._controles(False)

    def _controles(self, activos: bool) -> None:
        for w in (self.btn_menos, self.btn_mas, self.btn_ajustar, self.etiqueta_zoom):
            w.setEnabled(activos)
        destino = self.ruta_abrir or self.ruta
        self.btn_abrir.setEnabled(destino is not None and destino.exists())

    # ======================================================== render PDF
    def paginas_mostradas(self) -> int:
        return sum(1 for i in range(self.capa_paginas.count())
                   if isinstance(self.capa_paginas.itemAt(i).widget(), QLabel))

    def _limpiar_paginas(self) -> None:
        self._etiquetas = []
        while self.capa_paginas.count():
            w = self.capa_paginas.takeAt(0).widget()
            if w is not None:
                w.deleteLater()

    def _zoom_ajustado(self) -> float:
        """La página entera (ancho y alto) en el espacio del visor."""
        pagina = self._pdf[0].rect
        ancho, alto = pagina.width * ESCALA_PANTALLA, pagina.height * ESCALA_PANTALLA
        if not ancho or not alto:
            return 1.0
        disponible_x = self.scroll.viewport().width() - 2 * MARGEN
        disponible_y = self.scroll.viewport().height() - 2 * MARGEN
        return max(ZOOM_MIN, min(ZOOM_MAX, disponible_x / ancho, disponible_y / alto))

    def _renderizar(self) -> None:
        if self._pdf is None or self.pila.currentWidget() is not self.scroll:
            return
        if self.btn_ajustar.isChecked():
            self.zoom = self._zoom_ajustado()
        self._limpiar_paginas()
        dpr = self.devicePixelRatioF()
        escala = self.zoom * ESCALA_PANTALLA * dpr
        for n, pagina in enumerate(self._pdf):
            if n >= MAX_PAGINAS:
                resto = QLabel(f"(… {len(self._pdf) - MAX_PAGINAS} página(s) más: usa «Abrir»)")
                self.capa_paginas.addWidget(resto, 0, Qt.AlignmentFlag.AlignHCenter)
                break
            pix = pagina.get_pixmap(matrix=pymupdf.Matrix(escala, escala), alpha=False)
            imagen = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            pm = QPixmap.fromImage(imagen)
            pm.setDevicePixelRatio(dpr)
            etiqueta = QLabel()
            etiqueta.setPixmap(pm)
            etiqueta.setToolTip(f"Página {n + 1} de {len(self._pdf)}")
            etiqueta.setFixedSize(round(pix.width / dpr), round(pix.height / dpr))
            self.capa_paginas.addWidget(etiqueta, 0, Qt.AlignmentFlag.AlignHCenter)
            self._etiquetas.append(etiqueta)
        self.etiqueta_zoom.setText(f"{round(self.zoom * 100)} %")
        self._controles(True)
        self._pintar_resaltados()

    def poner_junto_a_ajustar(self, widget: QWidget) -> None:
        """Un botón más en la barra del visor, justo a la derecha de «ajustar a la página»."""
        self._capa_barra.insertWidget(self._capa_barra.indexOf(self.btn_ajustar) + 1, widget)

    def poner_en_barra(self, widget: QWidget) -> None:
        """Pone ``widget`` (p. ej. pestañas) en la barra, en lugar del nombre del documento."""
        if self._barra.indexOf(widget) >= 0:
            return
        self.nombre.hide()
        self._barra.insertWidget(0, widget, 1)

    # ======================================================== resaltados
    def poner_resaltados(self, zonas: list[tuple[int, tuple[float, float, float, float], str]]) -> None:
        """Recuadros translúcidos sobre el documento: (página, (x0, y0, x1, y1) en puntos del PDF,
        qué es[, «zona»]). Las zonas generales, en naranja (y debajo); los elementos, en amarillo.
        Al pasar el ratón por uno, un aviso dice qué es."""
        # Primero las zonas generales: los elementos quedan encima (y su aviso es el que sale).
        self._resaltados = sorted(zonas, key=lambda z: not (len(z) > 3 and z[3] == "zona"))
        self._pintar_resaltados()

    def _pintar_resaltados(self) -> None:
        for etiqueta in self._etiquetas:
            for viejo in etiqueta.findChildren(QFrame, "resaltado"):
                viejo.hide()                     # (deleteLater tarda: que no se vea mientras)
                viejo.setObjectName("")
                viejo.deleteLater()
        escala = self.zoom * ESCALA_PANTALLA
        for resaltado in self._resaltados:
            pagina, (x0, y0, x1, y1), texto = resaltado[:3]
            zona = len(resaltado) > 3 and resaltado[3] == "zona"   # zona general: naranja; elemento: amarillo
            if not 0 <= pagina < len(self._etiquetas):
                continue
            marco = QFrame(self._etiquetas[pagina])
            marco.setObjectName("resaltado")
            color = "255, 140, 0" if zona else "255, 214, 0"
            borde = "235, 110, 0" if zona else "230, 170, 0"
            marco.setStyleSheet(f"#resaltado {{ background: rgba({color}, {45 if zona else 70}); "
                                f"border: {2 if zona else 1}px solid rgba({borde}, 230); }}"
                                f"#resaltado:hover {{ background: rgba({color}, 120); }}")
            marco.setGeometry(round(x0 * escala), round(y0 * escala),
                              max(3, round((x1 - x0) * escala)), max(3, round((y1 - y0) * escala)))
            marco.setToolTip(texto)
            marco.show()
        self._pintar_zonas()

    # ------------------------------------------------ zonas editables
    def editar_zonas(self, zonas: dict, colores: dict[str, str], nombres: dict[str, str],
                     al_cambiar: Callable[[dict], None]) -> None:
        """Recuadros de colores (uno o varios por sección) que se pueden mover, cambiar de tamaño
        (desde sus bordes) y quitar (clic derecho). ``zonas``: {sección: [(página, x0, y0, x1, y1)]}
        en puntos del PDF; tras cada cambio, ``al_cambiar(zonas)``."""
        self._zonas = {k: list(v) for k, v in zonas.items()}
        self._colores_zona, self._nombres_zona, self._al_cambiar_zonas = colores, nombres, al_cambiar
        self._pintar_zonas()

    def terminar_zonas(self) -> None:
        self._zonas = None
        self._elegida = None
        self.dibujar_zona(None)
        self._pintar_zonas()

    def elegir_zona(self, clave: str | None, indice: int = -1) -> None:
        """Marca una zona (borde más grueso y discontinuo); Supr o «quitar» la borran."""
        self._elegida = (clave, indice) if clave is not None else None
        self._pintar_zonas()
        if getattr(self, "_al_elegir_zona", None) and clave is not None:
            self._al_elegir_zona(clave)

    def zona_elegida(self) -> tuple[str, int] | None:
        return getattr(self, "_elegida", None)

    def quitar_zona_elegida(self) -> bool:
        elegida = self.zona_elegida()
        if not elegida or not self._zonas or elegida[0] not in self._zonas:
            return False
        self._elegida = None
        self._marco_quitado(*elegida)
        return True

    def dibujar_zona(self, clave: str | None) -> None:
        """Con una sección, arrastrar sobre una página dibuja una zona nueva para ella."""
        self._clave_dibujo = clave
        for etiqueta in self._etiquetas:
            etiqueta.setCursor(Qt.CursorShape.CrossCursor if clave else Qt.CursorShape.ArrowCursor)
            if clave:
                etiqueta.installEventFilter(self)

    def _zonas_cambiadas(self) -> None:
        if getattr(self, "_al_cambiar_zonas", None):
            self._al_cambiar_zonas({k: list(v) for k, v in self._zonas.items()})

    def _pintar_zonas(self) -> None:
        for etiqueta in self._etiquetas:
            for viejo in etiqueta.findChildren(_MarcoZona):
                viejo.hide()
                viejo.deleteLater()
        zonas = getattr(self, "_zonas", None)
        if not zonas:
            return
        escala = self.zoom * ESCALA_PANTALLA
        for clave, lista in zonas.items():
            for i, (pagina, x0, y0, x1, y1) in enumerate(lista):
                if not 0 <= pagina < len(self._etiquetas):
                    continue
                marco = _MarcoZona(self._etiquetas[pagina], self, clave, i,
                                   self._colores_zona.get(clave, "#4FAED6"), self._nombres_zona.get(clave, clave),
                                   elegida=getattr(self, "_elegida", None) == (clave, i))
                marco.setGeometry(round(x0 * escala), round(y0 * escala),
                                  max(8, round((x1 - x0) * escala)), max(8, round((y1 - y0) * escala)))
                marco.show()

    def _marco_movido(self, clave: str, indice: int, rect: QRect) -> None:
        escala = self.zoom * ESCALA_PANTALLA
        pagina = self._zonas[clave][indice][0]
        self._zonas[clave][indice] = (pagina, rect.left() / escala, rect.top() / escala,
                                      (rect.right() + 1) / escala, (rect.bottom() + 1) / escala)
        self._zonas_cambiadas()

    def _marco_quitado(self, clave: str, indice: int) -> None:
        del self._zonas[clave][indice]
        if not self._zonas[clave]:
            del self._zonas[clave]
        self._pintar_zonas()
        self._zonas_cambiadas()

    def _filtro_dibujo(self, objeto, evento) -> bool:
        """Dibujar una zona nueva: arrastrar sobre la página con una sección elegida."""
        if getattr(self, "_clave_dibujo", None) and objeto in self._etiquetas:
            tipo = evento.type()
            if tipo == QEvent.Type.MouseButtonPress and evento.button() == Qt.MouseButton.LeftButton:
                self._origen_dibujo = evento.position().toPoint()
                self._goma = QRubberBand(QRubberBand.Shape.Rectangle, objeto)
                self._goma.setGeometry(QRect(self._origen_dibujo, QSize()))
                self._goma.show()
                return True
            if tipo == QEvent.Type.MouseMove and getattr(self, "_goma", None) is not None:
                self._goma.setGeometry(QRect(self._origen_dibujo, evento.position().toPoint()).normalized())
                return True
            if tipo == QEvent.Type.MouseButtonRelease and getattr(self, "_goma", None) is not None:
                rect = self._goma.geometry()
                self._goma.hide()
                self._goma.deleteLater()
                self._goma = None
                if rect.width() > 6 and rect.height() > 6:
                    escala = self.zoom * ESCALA_PANTALLA
                    pagina = self._etiquetas.index(objeto)
                    clave = self._clave_dibujo
                    self._zonas.setdefault(clave, []).append(
                        (pagina, rect.left() / escala, rect.top() / escala,
                         (rect.right() + 1) / escala, (rect.bottom() + 1) / escala))
                    self.dibujar_zona(None)                  # (una zona cada vez: «+» para otra)
                    self._elegida = (clave, len(self._zonas[clave]) - 1)
                    self._pintar_zonas()
                    self._zonas_cambiadas()
                return True
        return False

    def documento_pdf(self):
        """El PDF que se ve (pymupdf), o None (vista de texto, aviso…)."""
        return self._pdf if self.pila.currentWidget() is self.scroll else None

    @property
    def porcentaje(self) -> int:
        return round(self.zoom * 100)

    def poner_zoom(self, porcentaje: float) -> None:
        """Zoom exacto (20–400 %); deja de ajustar al ancho."""
        self.cambiar_zoom(max(ZOOM_MIN, min(ZOOM_MAX, porcentaje / 100)) / self.zoom if self.zoom else 1.0)

    def zoom_rueda(self, sube: bool) -> None:
        self.poner_zoom(paso_rueda(self.porcentaje, sube))

    def zoom_lupa(self, sube: bool) -> None:
        self.poner_zoom(paso_lupa(self.porcentaje, sube))

    def cambiar_zoom(self, factor: float) -> None:
        if self.pila.currentWidget() is self.texto:
            self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * factor))
            self.texto.zoomIn(1) if factor > 1 else self.texto.zoomOut(1)
            self.etiqueta_zoom.setText(f"{self.porcentaje} %")
            return
        if self._pdf is None:
            return
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * factor))
        self.btn_ajustar.blockSignals(True)
        self.btn_ajustar.setChecked(False)
        self.btn_ajustar.blockSignals(False)
        self._renderizar()

    def _ajustar_cambiado(self, activo: bool) -> None:
        if activo:
            self._renderizar()

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        if self._pdf is not None and self.btn_ajustar.isChecked():
            self._redimension.start()

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:
        if self._filtro_dibujo(objeto, evento):
            return True
        # Rueda sobre el % (sin más), o con Ctrl sobre el documento: pasos de 5 % / 15 %.
        if evento.type() == QEvent.Type.Wheel and evento.angleDelta().y() and (
                objeto is self.etiqueta_zoom
                or (objeto in (self.scroll.viewport(), self.texto.viewport())
                    and evento.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            if self.etiqueta_zoom.isEnabled():
                self.zoom_rueda(evento.angleDelta().y() > 0)
            return True
        return super().eventFilter(objeto, evento)

    def abrir_externo(self) -> None:
        destino = self.ruta_abrir or self.ruta
        if destino and destino.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(destino)))


# =================================================== varios documentos
class _MarcoZona(QFrame):
    """Una zona de sección sobre la página: se mueve arrastrando por dentro, cambia de tamaño
    desde sus bordes y se quita con el clic derecho."""

    BORDE = 7

    def __init__(self, padre: QWidget, visor: VisorDocumento, clave: str, indice: int, color: str,
                 nombre: str, elegida: bool = False) -> None:
        super().__init__(padre)
        self.visor, self.clave, self.indice = visor, clave, indice
        c = QColor(color)
        self.setObjectName("zona_seccion")
        borde = f"3px dashed {color}" if elegida else f"2px solid {color}"
        self.setStyleSheet(f"#zona_seccion {{ background: rgba({c.red()}, {c.green()}, {c.blue()}, "
                           f"{80 if elegida else 45}); border: {borde}; }}")
        self.setMouseTracking(True)
        self.setToolTip(f"{nombre}: arrastra para moverla, desde el borde para cambiar su tamaño; "
                        "clic derecho para quitarla")
        etiqueta = QLabel(nombre, self)
        etiqueta.setStyleSheet(f"background: {color}; color: #0E151B; font-weight: bold; font-size: 8pt;"
                               " padding: 0 4px;")
        etiqueta.adjustSize()
        etiqueta.move(0, 0)
        etiqueta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._arrastre: tuple | None = None

    def _bordes(self, punto) -> tuple[bool, bool, bool, bool]:
        b = self.BORDE
        return (punto.x() <= b, punto.y() <= b, punto.x() >= self.width() - b, punto.y() >= self.height() - b)

    def mousePressEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.RightButton:
            self.visor._marco_quitado(self.clave, self.indice)
            return
        if evento.button() == Qt.MouseButton.LeftButton:
            self._arrastre = (evento.globalPosition().toPoint(), QRect(self.geometry()),
                              self._bordes(evento.position().toPoint()))
            if self.visor.zona_elegida() != (self.clave, self.indice):
                self.visor._elegida = (self.clave, self.indice)
                self.setStyleSheet(self.styleSheet().replace("2px solid", "3px dashed"))
                for otro in self.parentWidget().parentWidget().findChildren(_MarcoZona):
                    if otro is not self:
                        otro.setStyleSheet(otro.styleSheet().replace("3px dashed", "2px solid"))
                if getattr(self.visor, "_al_elegir_zona", None):
                    self.visor._al_elegir_zona(self.clave)

    def mouseMoveEvent(self, evento) -> None:
        if self._arrastre is None:
            izq, arr, der, aba = self._bordes(evento.position().toPoint())
            forma = (Qt.CursorShape.SizeFDiagCursor if (izq and arr) or (der and aba) else
                     Qt.CursorShape.SizeBDiagCursor if (der and arr) or (izq and aba) else
                     Qt.CursorShape.SizeHorCursor if izq or der else
                     Qt.CursorShape.SizeVerCursor if arr or aba else Qt.CursorShape.SizeAllCursor)
            self.setCursor(forma)
            return
        inicio, geometria, (izq, arr, der, aba) = self._arrastre
        d = evento.globalPosition().toPoint() - inicio
        r = QRect(geometria)
        if not any((izq, arr, der, aba)):
            r.translate(d)
        else:
            if izq:
                r.setLeft(min(r.right() - 10, r.left() + d.x()))
            if der:
                r.setRight(max(r.left() + 10, r.right() + d.x()))
            if arr:
                r.setTop(min(r.bottom() - 10, r.top() + d.y()))
            if aba:
                r.setBottom(max(r.top() + 10, r.bottom() + d.y()))
        limite = self.parentWidget().rect()
        r.moveLeft(max(0, min(r.left(), limite.width() - r.width())))
        r.moveTop(max(0, min(r.top(), limite.height() - r.height())))
        self.setGeometry(r)

    def mouseReleaseEvent(self, evento) -> None:
        if self._arrastre is not None and evento.button() == Qt.MouseButton.LeftButton:
            self._arrastre = None
            self.visor._marco_movido(self.clave, self.indice, self.geometry())


class VisorDocumentos(QWidget):
    """Bloque «Documentos»: cualquier documento de Kapito (CV_, K_, P_) en pestañas internas.

    - Al elegir uno en el Espacio de Trabajo se ve en la pestaña de vista rápida (nombre en
      gris), que se sustituye al elegir otro; si ya estaba abierto, solo se activa su pestaña.
    - Para dejarlo abierto: arrastrarlo aquí, doble clic en su pestaña o «+» (abrir uno).
    """

    COLOR_RAPIDA = "#9FB3C1"

    def __init__(self, carpeta_inicial=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from .iconos import icono_fichero

        self._icono_fichero = icono_fichero
        self._carpeta_inicial = carpeta_inicial          # función: dónde abre el diálogo de «+»
        self.setAcceptDrops(True)
        self.pestanas = QTabWidget()
        self.pestanas.setDocumentMode(True)
        self.pestanas.setTabsClosable(True)
        self.pestanas.setMovable(True)
        self.pestanas.tabCloseRequested.connect(self.cerrar_pestana)
        self.pestanas.tabBarDoubleClicked.connect(self.fijar)
        self.btn_abrir = QToolButton()
        self.btn_abrir.setText("+")
        self.btn_abrir.setToolTip("Abrir otro documento en una pestaña (también arrastrándolo aquí)")
        self.btn_abrir.setAutoRaise(True)
        self.btn_abrir.setStyleSheet("QToolButton { font-size: 14pt; font-weight: bold; padding: 0 8px; }")
        self.btn_abrir.clicked.connect(self.dialogo_abrir)
        self.pestanas.setCornerWidget(self.btn_abrir, Qt.Corner.TopRightCorner)
        self.vacio = VisorDocumento(texto_vacio="Elige un documento en el Espacio de Trabajo, o arrástralo "
                                                "aquí, para verlo. Puedes tener varios abiertos en pestañas.")
        self.pila = QStackedWidget()
        self.pila.addWidget(self.vacio)
        self.pila.addWidget(self.pestanas)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.pila)
        self._rapida: VisorDocumento | None = None        # la pestaña de vista rápida

    # ---------------------------------------------------------- consultas
    def visores(self) -> list[VisorDocumento]:
        return [self.pestanas.widget(i) for i in range(self.pestanas.count())]

    def rutas(self) -> list[Path]:
        return [v.ruta for v in self.visores() if v.ruta is not None]

    @property
    def ruta(self) -> Path | None:
        """Documento de la pestaña activa."""
        actual = self.pestanas.currentWidget()
        return actual.ruta if actual is not None else None

    def _visor_de(self, ruta: Path) -> VisorDocumento | None:
        return next((v for v in self.visores() if v.ruta is not None and Path(v.ruta) == Path(ruta)), None)

    def es_rapida(self, ruta: Path) -> bool:
        return self._rapida is not None and self._visor_de(ruta) is self._rapida

    # ------------------------------------------------------------ abrir
    def cargar(self, ruta: Path | None, titulo: str = "", abrir: Path | None = None) -> None:
        """Elegido en el Espacio: a la pestaña de vista rápida (o activa la suya si ya está)."""
        if ruta is None:
            return
        ya = self._visor_de(ruta)
        if ya is not None:
            self.pestanas.setCurrentWidget(ya)
            return
        if self._rapida is None or self.pestanas.indexOf(self._rapida) < 0:
            self._rapida = self._nueva()
        self._rapida.cargar(Path(ruta), titulo, abrir)
        self._rotular(self._rapida)
        self.pestanas.setCurrentWidget(self._rapida)

    def anadir(self, ruta: Path) -> None:
        """Abre un documento en su propia pestaña (fija), o fija la suya si ya estaba."""
        ya = self._visor_de(ruta)
        if ya is not None:
            if ya is self._rapida:
                self._rapida = None
                self._rotular(ya)
            self.pestanas.setCurrentWidget(ya)
            return
        visor = self._nueva()
        visor.cargar(Path(ruta))
        self._rotular(visor)
        self.pestanas.setCurrentWidget(visor)

    def _nueva(self) -> VisorDocumento:
        visor = VisorDocumento()
        self.pestanas.addTab(visor, "")
        self.pila.setCurrentWidget(self.pestanas)
        return visor

    def _tipo(self, ruta: Path) -> str:
        nombre = ruta.name.upper()
        if nombre.startswith("K_"):
            return "kapito"
        if nombre.startswith("P_"):
            return "plantilla"
        return "pdf" if ruta.suffix.lower() == ".pdf" else "word"

    def _rotular(self, visor: VisorDocumento) -> None:
        i = self.pestanas.indexOf(visor)
        if i < 0 or visor.ruta is None:
            return
        rapida = visor is self._rapida
        self.pestanas.setTabText(i, visor.ruta.name)
        self.pestanas.setTabIcon(i, self._icono_fichero(self._tipo(visor.ruta)))
        self.pestanas.tabBar().setTabTextColor(i, QColor(self.COLOR_RAPIDA) if rapida else QColor())
        self.pestanas.setTabToolTip(i, f"{visor.ruta}\n" + (
            "Vista rápida: se sustituye al elegir otro documento. Doble clic para dejarla abierta."
            if rapida else "Abierto en su pestaña."))

    def fijar(self, indice: int) -> None:
        """Doble clic en una pestaña: deja de ser la vista rápida."""
        visor = self.pestanas.widget(indice)
        if visor is not None and visor is self._rapida:
            self._rapida = None
            self._rotular(visor)

    def cerrar_pestana(self, indice: int) -> None:
        visor = self.pestanas.widget(indice)
        if visor is self._rapida:
            self._rapida = None
        self.pestanas.removeTab(indice)
        if visor is not None:
            visor.deleteLater()
        if self.pestanas.count() == 0:
            self.pila.setCurrentWidget(self.vacio)

    def cerrar_ruta(self, ruta: Path) -> None:
        """El documento ha dejado el espacio (papelera): se cierra su pestaña."""
        visor = self._visor_de(ruta)
        if visor is not None:
            self.cerrar_pestana(self.pestanas.indexOf(visor))

    def renombrar(self, antes: Path, despues: Path) -> None:
        """El documento se ha movido o renombrado: su pestaña lo sigue."""
        visor = self._visor_de(antes)
        if visor is not None:
            visor.cargar(Path(despues))
            self._rotular(visor)

    def dialogo_abrir(self) -> None:
        inicio = self._carpeta_inicial() if callable(self._carpeta_inicial) else Path.home()
        rutas, _ = QFileDialog.getOpenFileNames(self, "Abrir documentos", str(inicio), "Documentos (*.pdf *.docx)")
        for r in rutas:
            self.anadir(Path(r))

    # --------------------------------------------------------- arrastrar
    def _rutas_soltadas(self, mime) -> list[Path]:
        from .arrastre import rutas_externas, rutas_internas

        rutas = rutas_internas(mime) or rutas_externas(mime)
        return [r for r in rutas if r.is_file() and r.suffix.lower() in (".pdf", ".docx")]

    def dragEnterEvent(self, evento) -> None:
        if self._rutas_soltadas(evento.mimeData()):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento) -> None:
        evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        rutas = self._rutas_soltadas(evento.mimeData())
        for r in rutas:
            self.anadir(r)
        if rutas:
            evento.acceptProposedAction()
