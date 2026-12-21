"""Grupos de bloques de la ventana principal: abrir, cerrar, disposiciones y arrastre.

Hay tantos grupos (zonas) como bloques; los vacíos están ocultos. Qt coloca los grupos
(columnas, filas, ventanas aparte) y el gestor mueve los bloques entre ellos.

Arrastre de una pestaña, como en Chrome (el ratón se sigue con un temporizador, así no
importa qué ventana tenga el ratón capturado mientras se cambian de grupo los bloques):
- por su tira: cambia de sitio y las demás se apartan;
- fuera de la tira: se suelta en una ventana propia que sigue al ratón;
- sobre la tira de otro grupo (aunque sea suelto): entra como pestaña en el hueco del ratón,
  y se puede seguir moviendo o sacar otra vez sin soltar;
- al soltar sobre un bloque: en el centro, como pestaña suya (las pestañas tienen
  prioridad); en una franja de un borde, partiendo ese bloque en dos. La zona se marca
  en azul antes de soltar. Fuera de la ventana, queda como ventana aparte.
Arrastrar el fondo de la tira mueve el grupo entero (con todas sus pestañas).
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass, field

from PySide6.QtCore import QByteArray, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu

from .bloques import ALTO_PESTANA, ALTO_TIRA, MARGEN_IZQ, Bloque, Grupo, VistaPrevia

MARGEN_TIRA = 14          # px por encima y por debajo de una tira que aún cuentan como «en la tira»
SALIDA_TIRA = 26          # px fuera de su tira para que la pestaña se suelte
BANDA_BORDE = 0.24        # parte de un bloque, en cada borde, que lo parte en dos al soltar
BANDA_ARRIBA = 0.14       # arriba, menos: cerca de la tira manda «como pestaña»
OPACIDAD_ARRASTRE = 0.82

DISPOSICIONES = {
    "estandar": "Espacio y Conversor | Documentos | Editor de plantillas",
    "columnas": "Tres columnas: Espacios | Original | Conversor",
    "filas": "Conversor arriba; Espacios y Original debajo",
    "pestanas": "Espacios | Original, Conversor y Editor en pestañas",
}


def _boton_izquierdo_pulsado() -> bool:
    """Estado real del botón (no el que Qt recuerda): fiable aunque cambie qué ventana tiene el ratón."""
    if sys.platform == "win32":
        try:
            u32 = ctypes.windll.user32
            tecla = 0x02 if u32.GetSystemMetrics(23) else 0x01      # SM_SWAPBUTTON
            return bool(u32.GetAsyncKeyState(tecla) & 0x8000)
        except (AttributeError, OSError):
            pass
    return bool(QGuiApplication.mouseButtons() & Qt.MouseButton.LeftButton)


@dataclass
class Zona:
    tipo: str                 # "pestana", "izquierda", "derecha", "arriba", "abajo"
    grupo: Grupo
    rect: QRect               # en coordenadas de la ventana (para la vista previa)


@dataclass
class Arrastre:
    grupo: Grupo
    bloque: Bloque | None     # None: se arrastra el fondo de la tira (el grupo entero)
    inicio: QPoint
    desfase: float            # x del ratón dentro de la pestaña
    punto_tira: QPoint        # dónde se pulsó, dentro de la tira
    modo: str = "pendiente"   # pendiente → en_tira ↔ flotando
    flotante: Grupo | None = None
    agarre: QPoint = field(default_factory=QPoint)   # ratón respecto a la esquina de la ventana suelta
    bloqueo: QRect | None = None   # sitio de la tira de origen: hasta salir de él, no se junta con nada
    companeros: list[Bloque] = field(default_factory=list)   # pestañas que viajan con la arrastrada


class GestorBloques(QObject):
    cambiado = Signal()

    def __init__(self, ventana: QMainWindow, bloques: list[Bloque], version: int) -> None:
        super().__init__(ventana)
        self.ventana = ventana
        self.bloques = bloques
        self.version = version
        self.grupos = [Grupo(f"grupo_{i}", self, ventana) for i in range(len(bloques))]
        for g in self.grupos:
            ventana.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, g)
            g.hide()
        for b in bloques:
            b.accion_ver.triggered.connect(lambda marcado, b=b: self.abrir(b) if marcado else self.cerrar(b))
        self.vista_previa = VistaPrevia(ventana)
        self._arrastre: Arrastre | None = None
        self._vigia = QTimer(self, interval=12)
        self._vigia.timeout.connect(self._paso)
        self.estado_previo: QByteArray | None = None   # disposición antes de maximizar un grupo

    # ================================================================ consultas
    def grupo_libre(self) -> Grupo:
        return next(g for g in self.grupos if not g.bloques)

    def visibles(self) -> list[Grupo]:
        return [g for g in self.grupos if g.bloques and not g.isHidden()]

    def acoplados(self) -> list[Grupo]:
        return [g for g in self.visibles() if not g.isFloating()]

    @property
    def maximizado(self) -> bool:
        return self.estado_previo is not None

    # ======================================================= abrir y cerrar
    def abrir(self, bloque: Bloque, grupo: Grupo | None = None, indice: int | None = None) -> None:
        """Abre un bloque cerrado (o lo trae al frente): en ``grupo``, en el que tenía o en el primero."""
        if bloque.grupo is not None and grupo is None:
            bloque.grupo.activar(bloque)
            bloque.grupo.show()
            bloque.grupo.raise_()
            return
        destino = grupo
        if destino is None and bloque.grupo_previo is not None and bloque.grupo_previo.bloques:
            destino = bloque.grupo_previo
        if destino is None:
            acoplados = self.acoplados()
            destino = acoplados[0] if acoplados else None
        if destino is None:
            destino = self.grupo_libre()
            self.ventana.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, destino)
            destino.setFloating(False)
        destino.insertar(bloque, indice)
        destino.show()
        destino.raise_()
        self._sincronizar()

    def cerrados(self) -> list[Bloque]:
        return [b for b in self.bloques if not b.abierto]

    def _salir_si_se_vacia(self, grupo: Grupo, quedan: int) -> None:
        """Si se cierra el grupo maximizado entero, antes se sale de maximizado: los demás vuelven
        a verse y ocupan su sitio (si no, la ventana se quedaría vacía)."""
        if self.maximizado and grupo.maximizado_en_ventana and quedan == 0:
            self.restaurar()

    def cerrar(self, bloque: Bloque) -> None:
        grupo = bloque.grupo
        if grupo is None:
            return
        self._salir_si_se_vacia(grupo, len(grupo.bloques) - 1)
        grupo.quitar(bloque)
        self._sincronizar()

    def cerrar_grupo(self, grupo: Grupo) -> None:
        self._salir_si_se_vacia(grupo, 0)
        for b in list(grupo.bloques):
            grupo.quitar(b)
        self._sincronizar()

    def acoplar(self, grupo: Grupo) -> None:
        """Devuelve un grupo suelto a la ventana principal (junto al primero acoplado)."""
        otros = [g for g in self.acoplados() if g is not grupo]
        self.ventana.removeDockWidget(grupo)
        if otros:
            self.ventana.addDockWidget(self.ventana.dockWidgetArea(otros[-1]), grupo)
            grupo.setFloating(False)
            self.ventana.splitDockWidget(otros[-1], grupo, Qt.Orientation.Horizontal)
        else:
            self.ventana.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, grupo)
            grupo.setFloating(False)
        grupo.show()
        self._sincronizar()

    def rellenar_menu_anadir(self, grupo: Grupo, menu: QMenu) -> None:
        """«+»: los bloques cerrados, para añadirlos como pestaña a este grupo."""
        cerrados = [b for b in self.bloques if not b.abierto]
        for b in cerrados:
            menu.addAction(f"Añadir «{b.titulo}»", lambda b=b: self.abrir(b, grupo))
        if not cerrados:
            nada = menu.addAction("Todos los bloques están abiertos")
            nada.setEnabled(False)

    def _sincronizar(self) -> None:
        """Visibles los grupos con bloques; ocultos los vacíos."""
        for g in self.grupos:
            if not g.bloques and not g.isHidden():
                g.hide()
            elif g.bloques and g.isHidden() and not (self.maximizado and not g.isFloating()
                                                     and not g.maximizado_en_ventana):
                g.show()
            g.tira.cambiada()
        self.cambiado.emit()

    # ========================================================= disposiciones
    def aplicar_disposicion(self, clave: str) -> str:
        v = self.ventana
        e, o, d, p = self.bloques
        repartos = {"estandar": [[e], [d], [o], [p]], "columnas": [[e], [o], [d, p]],
                    "filas": [[d, p], [e], [o]], "pestanas": [[e], [o, d, p]]}
        clave = clave if clave in repartos else "estandar"
        self.estado_previo = None
        for g in self.grupos:
            g.maximizado_en_ventana = False
            for b in list(g.bloques):
                g.quitar(b)
            v.removeDockWidget(g)
        usados = self.grupos[:len(repartos[clave])]
        for g, lista in zip(usados, repartos[clave]):
            for b in lista:
                g.insertar(b, activar=False)
            g.activar(d if d in lista else lista[0])
        izquierda, h, vert = Qt.DockWidgetArea.LeftDockWidgetArea, Qt.Orientation.Horizontal, Qt.Orientation.Vertical
        for g in self.grupos:
            v.addDockWidget(izquierda, g)
            g.setFloating(False)
        g0, g1 = usados[0], usados[1]
        if clave == "estandar":       # 1 Espacio arriba y 2 Conversor debajo | 3 Documentos | 4 Editor
            g2, g3 = usados[2], usados[3]
            v.splitDockWidget(g0, g2, h)
            v.splitDockWidget(g2, g3, h)
            v.splitDockWidget(g0, g1, vert)
        elif clave == "columnas":
            v.splitDockWidget(g0, g1, h)
            v.splitDockWidget(g1, usados[2], h)
        elif clave == "filas":
            v.splitDockWidget(g0, g1, vert)
            v.splitDockWidget(g1, usados[2], h)
        else:
            v.splitDockWidget(g0, g1, h)
        for g in self.grupos:
            g.setVisible(bool(g.bloques))
        self._sincronizar()
        return clave

    def aplicar_tamanos(self, clave: str) -> None:
        v = self.ventana
        ancho, alto = max(v.width(), 900), max(v.height(), 600)
        g = self.grupos
        h, vert = Qt.Orientation.Horizontal, Qt.Orientation.Vertical
        if clave == "estandar":
            v.resizeDocks([g[0], g[2], g[3]], [ancho * 30 // 100, ancho * 36 // 100, ancho * 34 // 100], h)
            v.resizeDocks([g[0], g[1]], [alto // 2, alto // 2], vert)
        elif clave == "columnas":
            resto = ancho - 380
            v.resizeDocks(g[:3], [380, resto * 32 // 100, resto * 68 // 100], h)
        elif clave == "filas":
            v.resizeDocks(g[:2], [alto // 2, alto // 2], vert)
            v.resizeDocks(g[1:3], [ancho * 40 // 100, ancho * 60 // 100], h)
        elif clave == "pestanas":
            v.resizeDocks(g[:2], [380, ancho - 380], h)

    # ============================================================ maximizar
    def alternar_maximizado(self, grupo: Grupo) -> None:
        """Acoplado: ocupa toda la ventana (los demás se ocultan hasta restaurar).
        Suelto: ocupa su pantalla."""
        if grupo.isFloating():
            grupo.alternar_maximizado_flotante()
            return
        if self.maximizado:
            self.restaurar()
            return
        self.estado_previo = self.ventana.saveState(self.version)
        for g in self.acoplados():
            if g is not grupo:
                g.hide()
        grupo.maximizado_en_ventana = True
        self._sincronizar()

    def ocultos(self) -> list[Bloque]:
        """Bloques que no se ven porque otro grupo está maximizado."""
        if not self.maximizado:
            return []
        return [b for g in self.grupos if g.bloques and g.isHidden() and not g.isFloating()
                and not g.maximizado_en_ventana for b in g.bloques]

    def rellenar_menu_ocultos(self, menu: QMenu) -> None:
        """Menú del indicador de bloques ocultos: ver uno (sale de maximizado) o todos."""
        for b in self.ocultos():
            menu.addAction(f"Mostrar «{b.titulo}»", lambda b=b: (self.restaurar(), self.abrir(b)))
        menu.addSeparator()
        menu.addAction("Restaurar todos (Esc)", self.restaurar)

    def restaurar(self) -> None:
        estado, self.estado_previo = self.estado_previo, None
        for g in self.grupos:
            g.maximizado_en_ventana = False
        if estado is not None:
            self.ventana.restoreState(estado, self.version)
        self._sincronizar()

    # ============================================================ guardar
    def guardar(self) -> dict:
        return {g.objectName(): {"bloques": [b.objectName() for b in g.bloques],
                                 "activo": g.activo.objectName() if g.activo else ""}
                for g in self.grupos if g.bloques}

    def recuperar(self, datos: dict, estado: QByteArray | None) -> bool:
        """Pone cada bloque en su grupo y deja que Qt recoloque los grupos. False si no vale."""
        por_nombre = {b.objectName(): b for b in self.bloques}
        grupos = {g.objectName(): g for g in self.grupos}
        vistos: set[str] = set()
        try:
            for nombre, info in datos.items():
                nombres = list(info["bloques"])
                if nombre not in grupos or not nombres or any(n not in por_nombre or n in vistos for n in nombres):
                    return False
                vistos.update(nombres)
        except (TypeError, KeyError, AttributeError):
            return False
        if not vistos or estado is None:
            return False
        for g in self.grupos:
            for b in list(g.bloques):
                g.quitar(b)
        for nombre, info in datos.items():
            g = grupos[nombre]
            for n in info["bloques"]:
                g.insertar(por_nombre[n], activar=False)
            g.activar(por_nombre.get(info.get("activo")) or g.bloques[0])
        if not self.ventana.restoreState(estado, self.version):
            return False
        self._sincronizar()
        self.recolocar_sueltos()
        return bool(self.visibles())

    def recolocar_sueltos(self) -> None:
        """Trae a la pantalla principal los grupos sueltos que quedaron en una pantalla ya no conectada."""
        pantallas = [s.availableGeometry() for s in QGuiApplication.screens()]
        for g in self.visibles():
            if g.isFloating() and not any(p.intersects(g.geometry()) for p in pantallas):
                principal = QGuiApplication.primaryScreen().availableGeometry()
                g.move(principal.center() - g.rect().center())

    # ============================================================ arrastre
    def iniciar_arrastre(self, grupo: Grupo, bloque: Bloque | None, punto: QPoint, desfase: float,
                         punto_tira: QPoint) -> None:
        self._arrastre = Arrastre(grupo, bloque, punto, desfase, punto_tira)
        self._vigia.start()

    @property
    def arrastrando(self) -> bool:
        return self._arrastre is not None and self._arrastre.modo != "pendiente"

    def _paso(self) -> None:
        a = self._arrastre
        if a is None:
            self._vigia.stop()
            return
        pos = QCursor.pos()
        if not _boton_izquierdo_pulsado():
            self._soltar(pos)
            return
        if a.modo == "pendiente":
            if (pos - a.inicio).manhattanLength() < QApplication.startDragDistance():
                return
            if a.bloque is None:
                if self.maximizado and not a.grupo.isFloating():
                    return                                   # maximizado: el grupo no se mueve
                self._flotar_grupo(a.grupo, pos, a.punto_tira)
            else:
                a.modo = "en_tira"
                a.grupo.tira.empezar_arrastre(a.bloque, a.desfase)
        if a.modo == "en_tira":
            tira = a.grupo.tira
            zona = tira.rect_global().adjusted(-SALIDA_TIRA, -SALIDA_TIRA, SALIDA_TIRA, SALIDA_TIRA)
            if zona.contains(pos) or (self.maximizado and not a.grupo.isFloating()):
                tira.mover_arrastre(pos.x())
                return
            tira.terminar_arrastre()
            if self.maximizado and not a.grupo.isFloating():
                return
            self._despegar(a, pos)
        if a.modo == "flotando":
            flotante = a.flotante
            flotante.move(pos - a.agarre)
            if a.bloqueo is not None:
                # Al soltarse un grupo acoplado, la ventana se recoloca y otra zona puede
                # quedar bajo el ratón: no se junta con nada hasta salir de donde estaba.
                if a.bloqueo.contains(pos):
                    return
                a.bloqueo = None
            destino = self._tira_bajo(pos, flotante)
            if destino is not None:
                self._fusionar(a, destino, pos, seguir=True)
                return
            zona = self._zona_bajo(pos, flotante)
            self.vista_previa.mostrar(zona.rect if zona else None)

    def _despegar(self, a: Arrastre, pos: QPoint) -> None:
        """La pestaña sale de su tira (con las que venían con ella): a una ventana propia que sigue al ratón."""
        origen = a.grupo
        tamano = origen.size()
        a.bloqueo = self._zona_tira(origen)
        viajan = [b for b in origen.bloques if b is a.bloque or b in a.companeros]
        if len(viajan) < len(origen.bloques):
            flotante = self.grupo_libre()
            flotante.setFloating(True)
            for b in viajan:
                flotante.insertar(b, activar=False)
            flotante.activar(a.bloque)
        else:
            flotante = origen
        agarre = QPoint(MARGEN_IZQ + round(a.desfase), ALTO_TIRA - ALTO_PESTANA // 2)
        self._hacer_flotante(flotante, tamano, pos - agarre)
        a.flotante, a.agarre, a.modo = flotante, agarre, "flotando"

    def _flotar_grupo(self, grupo: Grupo, pos: QPoint, punto_tira: QPoint) -> None:
        """Se arrastra el fondo de la tira: el grupo entero se mueve (y se suelta si estaba acoplado)."""
        a = self._arrastre
        a.bloqueo = self._zona_tira(grupo)
        if not grupo.isFloating():
            self._hacer_flotante(grupo, grupo.size(), pos - punto_tira)
        a.flotante, a.agarre, a.modo = grupo, punto_tira, "flotando"
        grupo.setWindowOpacity(OPACIDAD_ARRASTRE)

    @staticmethod
    def _zona_tira(grupo: Grupo) -> QRect:
        return grupo.tira.rect_global().adjusted(-SALIDA_TIRA, -SALIDA_TIRA, SALIDA_TIRA, SALIDA_TIRA)

    def _hacer_flotante(self, grupo: Grupo, tamano: QSize, esquina: QPoint) -> None:
        tamano = QSize(max(tamano.width(), 360), max(tamano.height(), 260))
        if not grupo.isFloating():
            grupo.setFloating(True)
        grupo.resize(tamano)
        grupo.move(esquina)
        grupo.show()
        grupo.raise_()
        grupo.setWindowOpacity(OPACIDAD_ARRASTRE)
        self._sincronizar()

    def _tira_bajo(self, pos: QPoint, excluir: Grupo) -> Grupo | None:
        """Grupo (visible, otro) con la tira bajo el ratón. Primero los sueltos: están encima."""
        candidatos = sorted((g for g in self.visibles() if g is not excluir), key=lambda g: not g.isFloating())
        for g in candidatos:
            if g.tira.rect_global().adjusted(0, -MARGEN_TIRA, 0, MARGEN_TIRA).contains(pos):
                return g
        return None

    def _zona_bajo(self, pos: QPoint, excluir: Grupo) -> Zona | None:
        """Dónde quedaría al soltar sobre un bloque acoplado: como pestaña (centro) o partiéndolo."""
        for g in self.acoplados():
            if g is excluir:
                continue
            arriba = g.mapToGlobal(QPoint(0, 0))
            caja = QRect(arriba, g.size())
            if not caja.contains(pos):
                continue
            local = g.mapTo(self.ventana, QPoint(0, 0))
            r = QRect(local, g.size())
            contenido = r.adjusted(0, ALTO_TIRA, 0, 0)
            rx = (pos.x() - caja.left()) / max(1, caja.width())
            ry = (pos.y() - caja.top() - ALTO_TIRA) / max(1, caja.height() - ALTO_TIRA)
            if rx < BANDA_BORDE:
                return Zona("izquierda", g, contenido.adjusted(0, 0, -contenido.width() // 2, 0))
            if rx > 1 - BANDA_BORDE:
                return Zona("derecha", g, contenido.adjusted(contenido.width() // 2, 0, 0, 0))
            if ry > 1 - BANDA_BORDE:
                return Zona("abajo", g, contenido.adjusted(0, contenido.height() // 2, 0, 0))
            if 0 <= ry < BANDA_ARRIBA and contenido.height() > 260:
                return Zona("arriba", g, contenido.adjusted(0, 0, 0, -contenido.height() // 2))
            return Zona("pestana", g, r)
        return None

    def _fusionar(self, a: Arrastre, destino: Grupo, pos: QPoint, seguir: bool) -> None:
        """Las pestañas de la ventana suelta pasan a ``destino``, en el hueco del ratón."""
        flotante = a.flotante
        principal = a.bloque if a.bloque in flotante.bloques else flotante.activo
        indice = destino.tira.indice_en(pos.x())
        companeros = list(flotante.bloques)
        for i, b in enumerate(list(flotante.bloques)):
            destino.insertar(b, indice + i, activar=False)
        destino.activar(principal)
        flotante.setWindowOpacity(1.0)
        self.vista_previa.hide()
        self._sincronizar()
        destino.raise_()
        if seguir:
            # Sigue el arrastre por la nueva tira, con la pestaña bajo el ratón.
            a.companeros = [b for b in destino.bloques if b is not principal and b in companeros]
            a.grupo, a.bloque, a.flotante, a.modo = destino, principal, None, "en_tira"
            a.desfase = min(a.desfase, destino.tira.rect_pestana(principal).width() - 10.0)
            destino.tira.empezar_arrastre(principal, a.desfase)
            destino.tira.mover_arrastre(pos.x())

    def _acoplar_en(self, flotante: Grupo, zona: Zona) -> None:
        """Parte el bloque de ``zona`` en dos y pone la ventana suelta en el lado elegido."""
        v, destino = self.ventana, zona.grupo
        horizontal = zona.tipo in ("izquierda", "derecha")
        orientacion = Qt.Orientation.Horizontal if horizontal else Qt.Orientation.Vertical
        mitad = (destino.width() if horizontal else destino.height()) // 2
        v.removeDockWidget(flotante)
        v.addDockWidget(v.dockWidgetArea(destino), flotante)
        flotante.setFloating(False)
        v.splitDockWidget(destino, flotante, orientacion)
        if zona.tipo in ("izquierda", "arriba"):
            v.splitDockWidget(flotante, destino, orientacion)
        flotante.show()
        v.resizeDocks([destino, flotante], [mitad, mitad], orientacion)

    def _soltar(self, pos: QPoint) -> None:
        a, self._arrastre = self._arrastre, None
        self._vigia.stop()
        self.vista_previa.hide()
        if a is None:
            return
        if a.modo == "en_tira":
            a.grupo.tira.terminar_arrastre()
        elif a.modo == "flotando" and a.flotante is not None:
            flotante = a.flotante
            flotante.setWindowOpacity(1.0)
            zona = self._zona_bajo(pos, flotante)
            if zona is not None and zona.tipo == "pestana":
                self._fusionar(a, zona.grupo, QPoint(zona.grupo.tira.rect_global().right(), pos.y()), seguir=False)
            elif zona is not None:
                self._acoplar_en(flotante, zona)
        self._sincronizar()
