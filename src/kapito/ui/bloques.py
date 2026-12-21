"""Bloques de la ventana principal y su tira de pestañas, como la de Chrome.

- ``Bloque``: un contenido (Espacios de Trabajo, Documento original, Conversor…).
- ``Grupo``: una zona de la ventana (un QDockWidget) con uno o varios bloques en
  pestañas. Qt la coloca (columnas, filas, ventana aparte); las pestañas las lleva
  Kapito: las dibuja, las reordena y las arrastra de un grupo a otro (grupos.py).
- ``TiraPestanas``: la cabecera de un grupo. Pestañas separadas por líneas verticales;
  la activa, en azul hielo, por encima de las demás. La activa lleva maximizar y cerrar;
  las otras, nada, y al pasar el ratón solo cerrar. A la derecha, «+» (añadir un bloque
  cerrado) y «cerrar todo», o «devolver a la ventana» si el grupo está suelto.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QMenu,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .iconos import icono_bloque, icono_bloques_ocultos
from .marca import PRIMARIO, SECUNDARIO, TERCIARIO, TINTA

if TYPE_CHECKING:
    from .grupos import GestorBloques

ALTO_TIRA = 34
ALTO_PESTANA = 28
RADIO = 7
MARGEN_IZQ = 8
ANCHO_MIN, ANCHO_MAX, ANCHO_COMPRIMIDO = 96, 240, 56
RELLENO = 14                 # a la izquierda del título
SITIO_BOTONES = 48           # a la derecha del título: maximizar y cerrar
LADO_BOTON = 20

COLOR_SEPARADOR = QColor(255, 255, 255, 70)
COLOR_TEXTO_INACTIVA = QColor(SECUNDARIO)
COLOR_TEXTO_INACTIVA.setAlpha(205)

ESTILO_BOTON_ACTIVA = ("QToolButton { border: none; border-radius: 4px; padding: 2px; background: transparent; }"
                       "QToolButton:hover { background: rgba(18, 59, 79, 0.25); }")
ESTILO_BOTON_TIRA = ("QToolButton { border: none; border-radius: 4px; padding: 2px; background: transparent;"
                     " color: #FFFFFF; font-size: 16pt; }"
                     "QToolButton:hover { background: rgba(255, 255, 255, 0.18); }"
                     "QToolButton::menu-indicator { image: none; width: 0; }")


class Bloque(QWidget):
    """Un contenido de la ventana. Vive en la pila de un grupo, o en ninguno si está cerrado."""

    def __init__(self, titulo: str, nombre: str, contenido: QWidget, desplazable: bool = True) -> None:
        super().__init__()
        self.setObjectName(nombre)
        self.titulo = titulo
        self.contenido = contenido
        self.grupo: Grupo | None = None
        self.grupo_previo: Grupo | None = None       # para volver a abrirlo donde estaba
        interior = contenido
        if desplazable:
            # Si el bloque queda más pequeño que su contenido, aparece una barra de
            # desplazamiento en lugar de agrandar la ventana.
            interior = QScrollArea()
            interior.setFrameShape(QFrame.Shape.NoFrame)
            interior.setWidgetResizable(True)
            interior.setWidget(contenido)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(interior)
        self.accion_ver = QAction(titulo, self, checkable=True)   # menú Ver: abrir / cerrar

    @property
    def abierto(self) -> bool:
        return self.grupo is not None

    @property
    def activo(self) -> bool:
        """Abierto y en primer plano en su grupo (su pestaña es la activa)."""
        return self.grupo is not None and self.grupo.activo is self and self.grupo.isVisible()


class Grupo(QDockWidget):
    """Zona de la ventana con bloques en pestañas. Qt no lo arrastra: lo hace la tira."""

    def __init__(self, nombre: str, gestor: GestorBloques, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName(nombre)
        self.gestor = gestor
        self.bloques: list[Bloque] = []
        self.activo: Bloque | None = None
        self.maximizado_en_ventana = False
        self._geometria_flotante: QRect | None = None
        self.pila = QStackedWidget()
        borde = QFrame()
        borde.setObjectName("borde_bloque")          # mismo azul que la pestaña activa
        borde.setStyleSheet(f"#borde_bloque {{ border: 1px solid {PRIMARIO}; border-top: none; }}")
        capa = QVBoxLayout(borde)
        capa.setContentsMargins(1, 0, 1, 1)
        capa.addWidget(self.pila)
        self.setWidget(borde)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable
                         | QDockWidget.DockWidgetFeature.DockWidgetFloatable
                         | QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.tira = TiraPestanas(self)
        self.setTitleBarWidget(self.tira)
        self.topLevelChanged.connect(self._cambio_flotante)

    # ------------------------------------------------------------ bloques
    def indice(self, bloque: Bloque) -> int:
        return self.bloques.index(bloque)

    def insertar(self, bloque: Bloque, indice: int | None = None, activar: bool = True) -> None:
        if bloque.grupo is not None:
            bloque.grupo.quitar(bloque)
        indice = len(self.bloques) if indice is None else max(0, min(indice, len(self.bloques)))
        self.bloques.insert(indice, bloque)
        bloque.grupo = self
        self.pila.addWidget(bloque)
        bloque.accion_ver.setChecked(True)
        if activar or self.activo is None:
            self.activar(bloque)
        self.tira.cambiada()

    def quitar(self, bloque: Bloque) -> None:
        if bloque not in self.bloques:
            return
        indice = self.indice(bloque)
        self.bloques.remove(bloque)
        self.pila.removeWidget(bloque)
        bloque.setParent(None)
        bloque.grupo = None
        bloque.grupo_previo = self
        bloque.accion_ver.setChecked(False)
        if self.activo is bloque:
            self.activo = None
            if self.bloques:
                self.activar(self.bloques[min(indice, len(self.bloques) - 1)])
        self.tira.cambiada()

    def activar(self, bloque: Bloque) -> None:
        if bloque not in self.bloques:
            return
        self.activo = bloque
        self.pila.setCurrentWidget(bloque)
        self.setWindowTitle(bloque.titulo)            # título de la ventana suelta
        self.tira.cambiada()

    def mover(self, desde: int, hasta: int) -> None:
        self.bloques.insert(hasta, self.bloques.pop(desde))
        self.tira.cambiada(animar=True)

    # ----------------------------------------------------------- ventana
    @property
    def maximizado(self) -> bool:
        if self.isFloating():
            return self._geometria_flotante is not None
        return self.maximizado_en_ventana

    def alternar_maximizado_flotante(self) -> None:
        """Ventana suelta: ocupa su pantalla entera o vuelve a su tamaño."""
        if self._geometria_flotante is not None:
            self.setGeometry(self._geometria_flotante)
            self._geometria_flotante = None
        else:
            self._geometria_flotante = self.geometry()
            pantalla = self.screen() or self.window().screen()
            self.setGeometry(pantalla.availableGeometry())
        self.tira.cambiada()

    def _cambio_flotante(self, flotante: bool) -> None:
        if not flotante:
            self._geometria_flotante = None
        self.tira.cambiada()

    def closeEvent(self, evento) -> None:
        # Alt+F4 en una ventana suelta: se cierran sus bloques (se recuperan con «+» o Ver).
        evento.ignore()
        self.gestor.cerrar_grupo(self)


class TiraPestanas(QWidget):
    """Cabecera de un grupo, dibujada a mano para controlar cada detalle (ver arriba)."""

    def __init__(self, grupo: Grupo) -> None:
        super().__init__(grupo)
        self.grupo = grupo
        self.setFixedHeight(ALTO_TIRA)
        self.setMouseTracking(True)
        self.setMinimumWidth(120)
        self.fuente = QFont(self.font())
        self.fuente_activa = QFont(self.font())
        self.fuente_activa.setBold(True)
        self._x: dict[Bloque, float] = {}             # posición dibujada (se anima hacia la de su sitio)
        self._hover: Bloque | None = None
        self._arrastrada: Bloque | None = None
        self._x_arrastre = 0.0
        self._animacion = QTimer(self, interval=15)
        self._animacion.timeout.connect(self._animar)

        # Botones de la pestaña activa (maximizar, cerrar) y cerrar de la que tiene el ratón encima
        self.btn_maximizar = self._boton_pestana(ESTILO_BOTON_ACTIVA)
        self.btn_maximizar.clicked.connect(lambda: self.grupo.gestor.alternar_maximizado(self.grupo))
        self.btn_cerrar = self._boton_pestana(ESTILO_BOTON_ACTIVA, "cerrar", TINTA,
                                              "Cerrar (se recupera con «+» o en el menú Ver)")
        self.btn_cerrar.clicked.connect(lambda: self.grupo.activo and self.grupo.gestor.cerrar(self.grupo.activo))
        self.btn_cerrar_hover = self._boton_pestana(ESTILO_BOTON_TIRA.replace("font-size: 16pt; ", ""),
                                                    "cerrar", SECUNDARIO, "Cerrar")
        self.btn_cerrar_hover.clicked.connect(lambda: self._hover and self.grupo.gestor.cerrar(self._hover))

        # Botones de la tira, a la derecha, separados por líneas verticales
        self.btn_anadir = QToolButton(self)
        self.btn_anadir.setIcon(icono_bloque("anadir", "#FFFFFF"))
        self.btn_anadir.setToolTip("Añadir a este grupo un bloque cerrado")
        self.btn_anadir.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.btn_anadir)
        menu.aboutToShow.connect(lambda: (menu.clear(), self.grupo.gestor.rellenar_menu_anadir(self.grupo, menu)))
        self.btn_anadir.setMenu(menu)
        self.btn_cerrar_todo = QToolButton(self)
        self.btn_cerrar_todo.setIcon(icono_bloque("cerrar", "#FFFFFF"))
        self.btn_cerrar_todo.setToolTip("Cerrar todos los bloques de este grupo")
        self.btn_cerrar_todo.clicked.connect(lambda: self.grupo.gestor.cerrar_grupo(self.grupo))
        self.btn_acoplar = QToolButton(self)
        self.btn_acoplar.setIcon(icono_bloque("acoplar", "#FFFFFF"))
        self.btn_acoplar.setToolTip("Devolver a la ventana principal")
        self.btn_acoplar.clicked.connect(lambda: self.grupo.gestor.acoplar(self.grupo))
        # Maximizado: cuántos bloques quedan ocultos (con su menú) y salir de maximizado.
        self.btn_ocultos = QToolButton(self)
        self.btn_ocultos.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_ocultos = QMenu(self.btn_ocultos)
        menu_ocultos.aboutToShow.connect(lambda: (menu_ocultos.clear(),
                                                  self.grupo.gestor.rellenar_menu_ocultos(menu_ocultos)))
        self.btn_ocultos.setMenu(menu_ocultos)
        self.btn_restaurar = QToolButton(self)
        self.btn_restaurar.setIcon(icono_bloque("restaurar", "#FFFFFF"))
        self.btn_restaurar.setToolTip("Salir de maximizado: volver a ver todos los bloques (Esc)")
        self.btn_restaurar.clicked.connect(lambda: self.grupo.gestor.restaurar())
        for b in (self.btn_ocultos, self.btn_restaurar, self.btn_anadir, self.btn_cerrar_todo, self.btn_acoplar):
            b.setStyleSheet(ESTILO_BOTON_TIRA)
            b.setFixedSize(QSize(34, 30))
            b.setIconSize(QSize(16, 16))
            b.setCursor(Qt.CursorShape.ArrowCursor)
        self.btn_ocultos.setIconSize(QSize(26, 26))
        self._separadores_derecha: list[int] = []

    def _boton_pestana(self, estilo: str, tipo: str | None = None, color: str | None = None,
                       ayuda: str = "") -> QToolButton:
        b = QToolButton(self)
        b.setStyleSheet(estilo)
        b.setFixedSize(QSize(LADO_BOTON, LADO_BOTON))
        b.setIconSize(QSize(12, 12))
        if tipo:
            b.setIcon(icono_bloque(tipo, color))
        b.setToolTip(ayuda)
        b.hide()
        return b

    # ------------------------------------------------------------ medidas
    def sizeHint(self) -> QSize:
        # El grupo reserva para la tira lo que diga aquí (sin esto, la tira taparía el contenido).
        return QSize(MARGEN_IZQ + sum(self.anchos() or [ANCHO_MIN]) + self._ancho_derecha(), ALTO_TIRA)

    def minimumSizeHint(self) -> QSize:
        return QSize(120, ALTO_TIRA)

    def _derecha(self) -> list[QToolButton]:
        # «+» siempre el primero (si hay bloques cerrados que añadir)
        return [b for b in (self.btn_anadir, self.btn_ocultos, self.btn_restaurar, self.btn_cerrar_todo,
                            self.btn_acoplar) if not b.isHidden()]

    def _ancho_derecha(self) -> int:
        botones = self._derecha()
        return sum(b.width() for b in botones) + 9 * max(0, len(botones) - 1) + 10

    def anchos(self) -> list[int]:
        metricas = QFontMetrics(self.fuente_activa)
        anchos = [max(ANCHO_MIN, min(ANCHO_MAX, metricas.horizontalAdvance(b.titulo) + RELLENO + SITIO_BOTONES + 6))
                  for b in self.grupo.bloques]
        disponible = self.width() - MARGEN_IZQ - self._ancho_derecha() - 8
        if anchos and sum(anchos) > disponible:
            reparto = max(ANCHO_COMPRIMIDO, disponible // len(anchos))
            anchos = [min(a, reparto) for a in anchos]
        return anchos

    def sitios(self) -> dict[Bloque, tuple[int, int]]:
        """Posición (x) y ancho del sitio de cada pestaña, sin contar el arrastre."""
        x, sitios = MARGEN_IZQ, {}
        for bloque, ancho in zip(self.grupo.bloques, self.anchos()):
            sitios[bloque] = (x, ancho)
            x += ancho
        return sitios

    def rect_pestana(self, bloque: Bloque) -> QRect:
        x, ancho = self.sitios()[bloque]
        x = self._x.get(bloque, x) if bloque is not self._arrastrada else self._x_arrastre
        return QRect(round(x), ALTO_TIRA - ALTO_PESTANA, ancho, ALTO_PESTANA)

    def pestana_en(self, punto: QPoint) -> Bloque | None:
        if not 0 <= punto.y() <= ALTO_TIRA:
            return None
        for bloque in self.grupo.bloques:
            x, ancho = self.sitios()[bloque]
            if x <= punto.x() < x + ancho:
                return bloque
        return None

    def indice_en(self, x_global: int) -> int:
        """Hueco en el que entraría una pestaña soltada en esta x (global)."""
        x = self.mapFromGlobal(QPoint(x_global, 0)).x()
        return sum(1 for (inicio, ancho) in self.sitios().values() if inicio + ancho / 2 < x)

    def rect_global(self) -> QRect:
        return QRect(self.mapToGlobal(QPoint(0, 0)), self.size())

    # ------------------------------------------------------------ cambios
    def cambiada(self, animar: bool = False) -> None:
        """El grupo ha cambiado (pestañas, activa, flotante): botones y dibujo al día."""
        varias = len(self.grupo.bloques) > 1
        flotante = self.grupo.isFloating()
        self.btn_cerrar_todo.setVisible(True)          # cierra el bloque entero, aunque tenga una pestaña
        self.btn_cerrar_todo.setToolTip("Cerrar todos los bloques de este grupo" if varias
                                        else "Cerrar este bloque (se recupera con «+» o en el menú Ver)")
        self.btn_acoplar.setVisible(flotante)
        self.btn_anadir.setVisible(bool(self.grupo.gestor.cerrados()))   # con todos abiertos, no hace falta
        maximizado_aqui = self.grupo.maximizado_en_ventana and not flotante
        ocultos = self.grupo.gestor.ocultos() if maximizado_aqui else []
        self.btn_ocultos.setVisible(bool(ocultos))
        self.btn_restaurar.setVisible(maximizado_aqui)
        if ocultos:
            self.btn_ocultos.setIcon(icono_bloques_ocultos(len(ocultos), TERCIARIO))
            self.btn_ocultos.setToolTip("Bloques ocultos mientras este está maximizado:\n"
                                        + "\n".join(f"• {b.titulo}" for b in ocultos)
                                        + "\n\nPulsa para elegir uno.")

        maximizado = self.grupo.maximizado
        self.btn_maximizar.setIcon(icono_bloque("restaurar" if maximizado else "maximizar", TINTA))
        self.btn_maximizar.setToolTip("Restaurar" if maximizado else "Maximizar")
        self._colocar_derecha()
        sitios = self.sitios()
        for bloque in list(self._x):
            if bloque not in sitios:
                del self._x[bloque]
        for bloque, (x, _ancho) in sitios.items():
            if not animar or bloque not in self._x:
                self._x[bloque] = float(x)
        if animar:
            self._animacion.start()
        if self._hover not in sitios:
            self._hover = None
        self._colocar_botones()
        self.update()

    def _colocar_derecha(self) -> None:
        x = self.width() - 6
        self._separadores_derecha = []
        for i, boton in enumerate(reversed(self._derecha())):
            if i:
                x -= 9
                self._separadores_derecha.append(x + 4)
            x -= boton.width()
            boton.move(x, (ALTO_TIRA - boton.height()) // 2 + 1)

    def _colocar_botones(self) -> None:
        activo = self.grupo.activo
        for b in (self.btn_maximizar, self.btn_cerrar):
            b.setVisible(activo is not None)
        if activo is not None and activo in self.grupo.bloques:
            r = self.rect_pestana(activo)
            y = r.top() + (r.height() - LADO_BOTON) // 2
            self.btn_cerrar.move(r.right() - LADO_BOTON - 6, y)
            self.btn_maximizar.move(r.right() - 2 * LADO_BOTON - 8, y)
        hover = self._hover if self._arrastrada is None else None
        if hover is not None and hover is not activo and hover in self.grupo.bloques:
            r = self.rect_pestana(hover)
            self.btn_cerrar_hover.move(r.right() - LADO_BOTON - 6, r.top() + (r.height() - LADO_BOTON) // 2)
            self.btn_cerrar_hover.show()
            self.btn_cerrar_hover.raise_()
        else:
            self.btn_cerrar_hover.hide()
        self.btn_maximizar.raise_()
        self.btn_cerrar.raise_()

    def _animar(self) -> None:
        quieto = True
        for bloque, (x, _ancho) in self.sitios().items():
            if bloque is self._arrastrada:
                continue
            actual = self._x.get(bloque, float(x))
            nuevo = actual + (x - actual) * 0.35
            if abs(x - nuevo) < 0.6:
                nuevo = float(x)
            else:
                quieto = False
            self._x[bloque] = nuevo
        if quieto:
            self._animacion.stop()
        self._colocar_botones()
        self.update()

    # --------------------------------------------------- arrastre en la tira
    def empezar_arrastre(self, bloque: Bloque, desfase: float) -> None:
        """La pestaña sigue al ratón por la tira (``desfase``: dónde se cogió, desde su borde)."""
        self._arrastrada = bloque
        self._desfase = desfase
        self._x_arrastre = self._x.get(bloque, float(self.sitios()[bloque][0]))
        self._animacion.start()

    def mover_arrastre(self, x_global: int) -> None:
        """Como en Chrome: la pestaña va con el ratón y cambia de sitio cuando su borde pasa
        el centro de la vecina (el derecho hacia la derecha, el izquierdo hacia la izquierda:
        así llega a cualquier hueco aunque las pestañas tengan distinto ancho, y no rebota);
        las demás se apartan con una pequeña animación."""
        bloque = self._arrastrada
        if bloque is None or bloque not in self.grupo.bloques:
            return
        sitios = self.sitios()
        _x, ancho = sitios[bloque]
        fin = max(x + a for x, a in sitios.values())
        x = self.mapFromGlobal(QPoint(x_global, 0)).x() - self._desfase
        self._x_arrastre = float(max(MARGEN_IZQ, min(x, fin - ancho)))
        izquierda, derecha = self._x_arrastre, self._x_arrastre + ancho
        i = self.grupo.indice(bloque)
        while i + 1 < len(self.grupo.bloques):
            sx, sa = self.sitios()[self.grupo.bloques[i + 1]]
            if derecha <= sx + sa / 2:
                break
            self.grupo.mover(i, i + 1)
            i += 1
        while i > 0:
            sx, sa = self.sitios()[self.grupo.bloques[i - 1]]
            if izquierda >= sx + sa / 2:
                break
            self.grupo.mover(i, i - 1)
            i -= 1
        self._colocar_botones()
        self.update()

    def terminar_arrastre(self) -> None:
        bloque, self._arrastrada = self._arrastrada, None
        if bloque is not None and bloque in self.grupo.bloques:
            self._x[bloque] = self._x_arrastre        # vuelve a su sitio con animación
        self._animacion.start()
        self.update()

    @property
    def arrastrando(self) -> bool:
        return self._arrastrada is not None

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, evento) -> None:
        evento.accept()
        bloque = self.pestana_en(evento.position().toPoint())
        if evento.button() == Qt.MouseButton.MiddleButton and bloque is not None:
            self.grupo.gestor.cerrar(bloque)
            return
        if evento.button() != Qt.MouseButton.LeftButton:
            return
        desfase = 0.0
        if bloque is not None:
            self.grupo.activar(bloque)
            desfase = evento.position().x() - self.rect_pestana(bloque).left()
        self.grupo.gestor.iniciar_arrastre(self.grupo, bloque, evento.globalPosition().toPoint(),
                                           desfase, evento.position().toPoint())

    def mouseDoubleClickEvent(self, evento) -> None:
        evento.accept()
        if evento.button() == Qt.MouseButton.LeftButton and (
                self.pestana_en(evento.position().toPoint()) is not None or self.grupo.isFloating()):
            self.grupo.gestor.alternar_maximizado(self.grupo)

    def mouseMoveEvent(self, evento) -> None:
        evento.accept()
        if self._arrastrada is None:
            self._poner_hover(self.pestana_en(evento.position().toPoint()))

    def mouseReleaseEvent(self, evento) -> None:
        evento.accept()

    def leaveEvent(self, evento) -> None:
        if not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self._poner_hover(None)
        super().leaveEvent(evento)

    def _poner_hover(self, bloque: Bloque | None) -> None:
        if bloque is not self._hover:
            self._hover = bloque
            self._colocar_botones()
            self.update()

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self.cambiada()

    # ------------------------------------------------------------- dibujo
    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(TERCIARIO))
        p.fillRect(QRect(0, self.height() - 2, self.width(), 2), QColor(PRIMARIO))
        bloques = self.grupo.bloques
        activo = self.grupo.activo
        rects = {b: self.rect_pestana(b) for b in bloques}
        # Inactivas (la que tiene el ratón, con un fondo suave)
        for b in bloques:
            if b is activo or b is self._arrastrada:
                continue
            r = rects[b]
            if b is self._hover and self._arrastrada is None:
                fondo = QRectF(r.adjusted(2, 3, -2, -4))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawRoundedRect(fondo, 6, 6)
            self._texto(p, b, r, COLOR_TEXTO_INACTIVA, self.fuente)
        # Separadores verticales entre pestañas (no junto a la activa ni a la del ratón)
        orden = sorted(bloques, key=lambda b: rects[b].left())
        p.setPen(QPen(COLOR_SEPARADOR, 1))
        for a, b in zip(orden, orden[1:]):
            if {a, b} & {activo, self._arrastrada, self._hover}:
                continue
            x = rects[a].right() + 0.5
            p.drawLine(QPointF(x, ALTO_TIRA - ALTO_PESTANA + 7), QPointF(x, ALTO_TIRA - 9))
        # Separadores entre los botones de la derecha
        for x in self._separadores_derecha:
            p.drawLine(QPointF(x + 0.5, 10), QPointF(x + 0.5, ALTO_TIRA - 8))
        # La activa (o la que se arrastra), encima de todas
        for b in [x for x in (activo, self._arrastrada) if x is not None and x in rects]:
            if b is activo or b is self._arrastrada:
                self._pestana_activa(p, rects[b])
                self._texto(p, b, rects[b], QColor(TINTA), self.fuente_activa)
                break
        p.end()

    def _pestana_activa(self, p: QPainter, r: QRect) -> None:
        """Rectángulo de esquinas redondeadas arriba que se funde con la línea de abajo."""
        x0, x1, y0, y1 = r.left(), r.right() + 1, r.top(), self.height()
        camino = QPainterPath()
        camino.moveTo(x0 - RADIO, y1)
        camino.quadTo(x0, y1, x0, y1 - RADIO)
        camino.lineTo(x0, y0 + RADIO)
        camino.quadTo(x0, y0, x0 + RADIO, y0)
        camino.lineTo(x1 - RADIO, y0)
        camino.quadTo(x1, y0, x1, y0 + RADIO)
        camino.lineTo(x1, y1 - RADIO)
        camino.quadTo(x1, y1, x1 + RADIO, y1)
        camino.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(PRIMARIO))
        p.drawPath(camino)

    def _texto(self, p: QPainter, bloque: Bloque, r: QRect, color: QColor, fuente: QFont) -> None:
        p.setFont(fuente)
        p.setPen(color)
        caja = QRect(r.left() + RELLENO, r.top(), max(0, r.width() - RELLENO - SITIO_BOTONES), r.height())
        texto = QFontMetrics(fuente).elidedText(bloque.titulo, Qt.TextElideMode.ElideRight, caja.width())
        p.drawText(caja, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, texto)


class VistaPrevia(QWidget):
    """Zona donde quedará el bloque al soltarlo (azul hielo translúcido)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def mostrar(self, rect: QRect | None) -> None:
        if rect is None:
            self.hide()
            return
        if self.geometry() != rect or self.isHidden():
            self.setGeometry(rect)
            self.show()
            self.raise_()

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        relleno = QColor(PRIMARIO)
        relleno.setAlpha(70)
        p.setPen(QPen(QColor(PRIMARIO), 2))
        p.setBrush(relleno)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 8, 8)
        p.end()
