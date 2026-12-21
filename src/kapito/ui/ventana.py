"""Ventana principal de Kapito (base funcional; el diseño visual es provisional).

La ventana se compone de bloques acoplables que el usuario puede recolocar,
sacar a otra pantalla, agrupar en pestañas, ocultar o maximizar:
- Espacios: Lectura (Documentos y Plantillas) · Kapito, y la zona de papelera.
- Editor de plantillas: reglas propias de cada plantilla (ver editor_plantillas.py).
- Documento original: el PDF o Word seleccionado, para compararlo.
- Conversor: formulario (original, plantilla, generar) y vista Original ⊕ Plantilla
  → Convertido, con los datos extraídos editables (ver conversor.py).
La disposición se guarda al cerrar y se recupera al abrir.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from shiboken6 import isValid

from .. import caducidad
from ..config import Configuracion
from ..espacios import (
    PREFIJO_CONVERTIDO,
    RETENCIONES,
    ErrorEspacio,
    Espacios,
    con_prefijo,
    nombre_convertido,
    ruta_libre,
    validar_nombre,
)
from ..referencias import escribir_referencias, leer_referencias
from ..servicios import Documento, Estado, TareaExtraccion, generar
from ..versionado import APP_NOMBRE, STAGING, titulo_app, version_actual
from .arrastre import rutas_externas
from .barra_titulo import BarraTitulo, MarcoWindows
from .bloques import Bloque
from .disposicion import SelectorDisposicion
from .grupos import DISPOSICIONES, GestorBloques
from .iconos import icono_bloque
from .conversor import PanelConversor
from .caducidad_aviso import DialogoCaducidad
from .editor_plantillas import EditorPlantillas
from .espacio_lectura import PanelLectura, mostrar_en_explorador
from .informe import DialogoInforme
from .notificacion import Notificacion, recolocar
from .marca import CUATERNARIO, ESTILO_PESTANAS, HIELO_400, HIELO_NEGRO, TINTA, pixmap_foca
from .papelera import DialogoPapelera, ZonaDescarga, ZonaPapelera, enlazar_textos
from .visor import VisorDocumentos

PURGA_CADA_MS = 60 * 60 * 1000  # revisar la papelera cada hora
VERSION_DISPOSICION = 5         # súbelo si cambian los bloques: se descarta la disposición guardada
DISPOSICION_POR_DEFECTO = "estandar"
# Separadores entre zonas en «hielo negro»; barra de estado en el azul de la barra de menú.
ESTILO_VENTANA = f"""
QMainWindow {{ background: {HIELO_NEGRO}; }}
QMainWindow::separator {{ background: {HIELO_NEGRO}; width: 5px; height: 5px; }}
QStatusBar {{ background: {CUATERNARIO}; color: #DCE9F0; }}
"""


def _proximamente(titulo: str, texto: str) -> QWidget:
    w = QWidget()
    capa = QVBoxLayout(w)
    etiqueta = QLabel(f"<h3>{titulo}</h3><p>{texto}</p><p><i>Próximamente.</i></p>")
    etiqueta.setWordWrap(True)
    etiqueta.setAlignment(Qt.AlignmentFlag.AlignTop)
    capa.addWidget(etiqueta)
    return w


class VentanaPrincipal(QMainWindow):
    def __init__(self, config: Configuracion | None = None) -> None:
        super().__init__()
        self.config = config or Configuracion()
        self.espacios = Espacios(self.config.raiz_espacios)
        self._sembrar_plantilla()
        self.documentos: dict[Path, Documento] = {}
        self._cargando_editor = False
        self._actual: Documento | None = None
        self._tareas: set[TareaExtraccion] = set()
        self._textos_zonas: dict[str, dict[str, list[str]]] = {}   # zonas de sección (en memoria)
        self.pool = QThreadPool.globalInstance()

        self.setWindowTitle(titulo_app())
        self.resize(1400, 860)
        self.setAcceptDrops(True)
        # Menú en la barra de título (con el logo), en lugar del título de Windows
        self._barra_menu = QMenuBar()
        self.barra_titulo = BarraTitulo(self, self._barra_menu)
        self.setMenuWidget(self.barra_titulo)
        self._marco = MarcoWindows(self, self.barra_titulo)
        self._crear_acciones()
        self._crear_interfaz()
        self._procesar_visibles()

        self.purgar_papelera()
        self._temporizador = QTimer(self)
        self._temporizador.timeout.connect(self.purgar_papelera)
        self._temporizador.start(PURGA_CADA_MS)
        QTimer.singleShot(1500, self._avisar_migracion)

    # ============================================================ interfaz
    def _crear_acciones(self) -> None:
        def accion(texto, slot, atajo=None):
            a = QAction(texto, self)
            a.triggered.connect(slot)
            if atajo:
                a.setShortcut(QKeySequence(atajo))
            return a

        self.acc_anadir = accion("Añadir candidatos…", lambda: self.panel.dialogo_anadir(),
                                 QKeySequence.StandardKey.Open)
        self.acc_generar = accion("Generar junto al CV", lambda: self.generar_actual(), "Ctrl+G")
        self.acc_generar_todos = accion("Generar todos", self.generar_todos, "Ctrl+Shift+G")
        self.acc_reprocesar = accion("Volver a extraer", self.reprocesar_actual, "F5")
        self.acc_guardar_json = accion("Guardar datos (JSON)…", self.guardar_json, QKeySequence.StandardKey.Save)
        self.acc_papelera = accion("Papelera…", self.abrir_papelera)
        self.acc_plantilla = accion("Plantilla HI…", self.elegir_plantilla)
        self.acc_reglas = accion("Fichero de reglas…", self.elegir_reglas)
        self.acc_reglas_defecto = accion("Usar reglas por defecto", self.reglas_por_defecto)
        self.acc_raiz = accion("Carpeta de los espacios…", self.elegir_raiz_espacios)
        self.acc_abrir_raiz = accion("Abrir carpeta de los espacios", self.abrir_raiz_espacios)
        self.acc_salida = accion("Carpeta para los datos JSON…", self.elegir_carpeta_salida)
        self.acc_abrir_salida = accion("Ver convertidos (Kapito)", self.abrir_carpeta_salida)
        self.acc_acerca = accion(f"Acerca de {APP_NOMBRE}", self.acerca_de)
        self.acc_salir = accion("Salir", self.close, QKeySequence.StandardKey.Quit)

        menu = self.menuBar()
        archivo = menu.addMenu("&Archivo")
        for a in (self.acc_anadir, None, self.acc_reprocesar, self.acc_generar,
                  self.acc_generar_todos, self.acc_guardar_json, None, self.acc_abrir_salida, self.acc_papelera,
                  None, self.acc_salir):
            archivo.addSeparator() if a is None else archivo.addAction(a)
        config = self._menu_config = menu.addMenu("&Configuración")
        for a in (self.acc_raiz, self.acc_abrir_raiz, None, self.acc_plantilla, self.acc_reglas,
                  self.acc_reglas_defecto, None, self.acc_salida, self.acc_abrir_salida):
            config.addSeparator() if a is None else config.addAction(a)
        retencion = config.addMenu("Vaciar papelera automáticamente")
        self._acciones_retencion = {}
        for clave, (texto, _dias) in RETENCIONES.items():
            a = QAction(f"Pasado {texto.lower()}", self, checkable=True)
            a.triggered.connect(lambda _=False, c=clave: self.cambiar_retencion(c))
            retencion.addAction(a)
            self._acciones_retencion[clave] = a
        self._marcar_retencion()
        self._menu_ayuda = menu.addMenu("Ay&uda")
        self._menu_ayuda.addAction(self.acc_acerca)


    def _crear_interfaz(self) -> None:
        self.panel = PanelLectura(self.espacios, self._texto_estado, modo=self.config.lectura_modo)
        self.panel.modo_cambiado.connect(lambda m: setattr(self.config, "lectura_modo", m))
        self.panel.exportar_pdf.connect(self.exportar_pdf)
        self._avisos: list[Notificacion] = []
        self.panel.documento_seleccionado.connect(self._seleccionar)
        self.panel.lista_actualizada.connect(self._procesar_visibles)
        self.panel.documentos_anadidos.connect(self._procesar_anadidos)
        self.panel.documentos_movidos.connect(self._documentos_movidos)
        self.panel.documentos_eliminados.connect(self._documentos_eliminados)
        self.panel.mensaje.connect(lambda m: self.statusBar().showMessage(m, 10000))
        self.panel.dias_papelera = self.config.dias_papelera
        self.panel.vista_cambiada.connect(self._vista_lectura_cambiada)
        self.panel.informe_error.connect(self.mostrar_informe)
        self.panel.papelera_cambiada.connect(self._actualizar_papelera)
        self._crear_menu_edicion()
        self.setStyleSheet(ESTILO_PESTANAS + ESTILO_VENTANA)


        self.zona_papelera = ZonaPapelera()
        self.zona_papelera.enviar.connect(self.panel.enviar_a_papelera)
        self.zona_papelera.abrir.connect(self.abrir_papelera)

        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.panel, 1)
        # Abajo, la papelera y, a su derecha, «Descargar» (las dos admiten documentos arrastrados).
        self.zona_descarga = ZonaDescarga()
        self.zona_descarga.descargar.connect(self._descargar)
        self.zona_descarga.abrir.connect(self.panel.mostrar_opciones_descarga)
        fila_papelera = QHBoxLayout()                  # algo de aire: no toca los bordes del bloque
        fila_papelera.setContentsMargins(6, 0, 6, 6)
        fila_papelera.setSpacing(6)
        fila_papelera.addWidget(self.zona_papelera, 1)
        fila_papelera.addWidget(self.zona_descarga, 1)
        enlazar_textos(self.zona_papelera.texto, self.zona_descarga.texto)
        capa.addLayout(fila_papelera)

        # Documentos: cualquier documento (CV_, K_, P_) en pestañas internas.
        self.visor = VisorDocumentos(carpeta_inicial=lambda: self.espacios.lectura.raiz)
        self.conversor = PanelConversor(self.config, lambda: self.espacios, self._datos_conversion)
        self.conversor.original_elegido.connect(lambda r: self.panel.refrescar(seleccionar_documento=r))
        self.conversor.plantilla_cambiada.connect(self._plantilla_cambiada)
        self.conversor.generar_pedido.connect(self.generar_actual)
        self.conversor.zonas_aplicadas.connect(self._zonas_aplicadas)
        self.conversor.poner_acciones(self.acc_reprocesar, self.acc_generar_todos)
        self.conversor.plantilla_anadida.connect(self._plantilla_anadida)
        self.conversor.original_externo.connect(self._original_externo)
        self.conversor.exportar_pdf.connect(self.exportar_pdf)
        self.conversor.descargar.connect(self.panel.guardar_copia)
        self.conversor.pdf.listo.connect(self._pdf_exportado)
        self.conversor.pdf.fallido.connect(self._pdf_no_exportado)
        self.editor_plantillas = EditorPlantillas(self.config, lambda: self.espacios, self.conversor.pdf,
                                                  lambda: self.conversor.original)
        self.editor_plantillas.reglas_guardadas.connect(self._reglas_guardadas)
        self.editor_plantillas.plantilla_anadida.connect(self._plantilla_anadida)
        self.editor_plantillas.usar_en_conversor.connect(lambda p: self.conversor.cambiar_plantilla(Path(p)))
        self.editor = self.conversor.editor
        self.editor.modificado.connect(self._editor_modificado)
        self.panel.lista_actualizada.connect(self._documentos_para_conversor)
        self._documentos_para_conversor()

        # Bloques acoplables: el usuario los coloca, saca a otra pantalla o maximiza.
        # Zona central: solo se ve si no queda ningún bloque a la vista; ofrece abrir uno.
        central = self.sin_bloques = QWidget()
        self.btn_abrir_bloque = QToolButton()
        self.btn_abrir_bloque.setText("  Abrir un bloque")
        self.btn_abrir_bloque.setIcon(icono_bloque("anadir", "#FFFFFF"))
        self.btn_abrir_bloque.setIconSize(QSize(22, 22))
        self.btn_abrir_bloque.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_abrir_bloque.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_abrir_bloque.setStyleSheet(
            "QToolButton { background: #2A7BA3; color: white; font-size: 13pt; font-weight: bold;"
            " border: 2px dashed #4FAED6; border-radius: 8px; padding: 14px 26px; }"
            "QToolButton:hover { background: #3B93BE; } QToolButton::menu-indicator { image: none; width: 0; }")
        menu_abrir = QMenu(self.btn_abrir_bloque)
        menu_abrir.aboutToShow.connect(lambda: self._rellenar_menu_abrir(menu_abrir))
        self.btn_abrir_bloque.setMenu(menu_abrir)
        aviso = QLabel("No hay ningún bloque abierto.")
        aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
        aviso.setStyleSheet("color: #9FB3C1;")
        capa_central = QVBoxLayout(central)
        capa_central.addStretch(1)
        capa_central.addWidget(aviso)
        capa_central.addWidget(self.btn_abrir_bloque, 0, Qt.AlignmentFlag.AlignHCenter)
        capa_central.addStretch(1)
        central.setMaximumSize(0, 0)
        self.setCentralWidget(central)
        central.hide()
        self.setDockNestingEnabled(True)
        # Kapito lleva las pestañas (grupos.py): Qt solo coloca los grupos, sin juntarlos él.
        self.setDockOptions(QMainWindow.DockOption.AllowNestedDocks)
        self.bloque_espacios = Bloque("Espacios de Trabajo", "bloque_espacios", izquierda)
        self.bloque_original = Bloque("Documentos", "bloque_documentos", self.visor, desplazable=False)
        self.bloque_documentos = self.bloque_original
        self.bloque_conversor = Bloque("Conversor", "bloque_conversor", self.conversor)
        self.bloque_plantillas = Bloque("Editor de plantillas", "bloque_plantillas", self.editor_plantillas)
        self.bloques = [self.bloque_espacios, self.bloque_original, self.bloque_conversor, self.bloque_plantillas]
        self.gestor = GestorBloques(self, self.bloques, VERSION_DISPOSICION)
        self._tamanos_pendientes: str | None = None
        self._crear_menu_ver()
        if not self._restaurar_disposicion():
            self.aplicar_disposicion(DISPOSICION_POR_DEFECTO)

        v = version_actual()
        self.etiqueta_version = QLabel(f"{APP_NOMBRE} {v} · {v.entorno.upper()}")
        self.etiqueta_version.setObjectName("version_" + v.entorno)
        fondo, texto = ("#E8A33D", "black") if v.entorno == STAGING else (HIELO_400, TINTA)
        self.etiqueta_version.setStyleSheet(
            f"QLabel {{ background:{fondo}; color:{texto}; padding:1px 8px; border-radius:3px; }}")
        self.statusBar().addPermanentWidget(self.etiqueta_version)
        self._actualizar_papelera()
        if not self.config.plantilla:
            self.statusBar().showMessage(
                "No hay Plantilla HI configurada: el Word se generará sin cabecera ni logos "
                "(Configuración → Plantilla HI…).")
        else:
            self.statusBar().showMessage("Listo. Añade o arrastra documentos al Espacio de Lectura.")

    def _crear_menu_edicion(self) -> None:
        """Atajos del Espacio de Lectura (actúan con el foco en él; aquí se ven y se pueden pulsar)."""
        p = self.panel
        edicion = QMenu("&Edición", self)
        self.menuBar().insertMenu(self._menu_config.menuAction(), edicion)
        for a in (p.acc_deshacer, p.acc_rehacer, None, p.acc_copiar, p.acc_pegar, None,
                  p.acc_renombrar, p.acc_quitar, None, p.acc_subir):
            edicion.addSeparator() if a is None else edicion.addAction(a)

    # ========================================================== bloques
    def _crear_menu_ver(self) -> None:
        ver = QMenu("&Ver", self)
        self.menuBar().insertMenu(self._menu_ayuda.menuAction(), ver)
        for bloque in self.bloques:
            ver.addAction(bloque.accion_ver)
        ver.addSeparator()
        disposicion = ver.addMenu("Disposición")
        self._acciones_disposicion = {}
        for n, (clave, texto) in enumerate(DISPOSICIONES.items(), start=1):
            a = QAction(texto, self)                  # el atajo funciona aunque el menú esté cerrado
            a.setShortcut(QKeySequence(f"Ctrl+Alt+{n}"))
            a.triggered.connect(lambda _=False, c=clave: self.aplicar_disposicion(c))
            self.addAction(a)
            self._acciones_disposicion[clave] = a
        # En el menú, miniaturas de una pantalla con las zonas numeradas y su leyenda.
        self.selector_disposicion = SelectorDisposicion(
            {c: f"Ctrl+Alt+{n}" for n, c in enumerate(DISPOSICIONES, start=1)})
        self.selector_disposicion.elegida.connect(lambda c: (disposicion.hide(), ver.hide(),
                                                             self.aplicar_disposicion(c)))
        accion_selector = QWidgetAction(disposicion)
        accion_selector.setDefaultWidget(self.selector_disposicion)
        disposicion.addAction(accion_selector)
        self.acc_restaurar_bloques = QAction("Restaurar bloques (salir de maximizado)", self)
        # Esc (y Ctrl+Alt+0): solo hace algo con un bloque maximizado (la acción está desactivada si no).
        self.acc_restaurar_bloques.setShortcuts([QKeySequence("Esc"), QKeySequence("Ctrl+Alt+0")])
        self.acc_restaurar_bloques.triggered.connect(self.restaurar_bloques)
        self.acc_restaurar_bloques.setEnabled(False)
        ver.addAction(self.acc_restaurar_bloques)
        self.gestor.cambiado.connect(self._bloques_cambiados)

    def aplicar_disposicion(self, clave: str) -> None:
        """Coloca los bloques según una disposición predefinida (ver DISPOSICIONES)."""
        clave = self.gestor.aplicar_disposicion(clave)
        self.acc_restaurar_bloques.setEnabled(False)
        self._tamanos_pendientes = clave
        if self.isVisible():
            self._aplicar_tamanos()

    def _aplicar_tamanos(self) -> None:
        clave, self._tamanos_pendientes = self._tamanos_pendientes, None
        if clave:
            self.gestor.aplicar_tamanos(clave)

    def mostrar_bloque(self, bloque: Bloque) -> None:
        """Abre el bloque (si estaba cerrado) y pone su pestaña al frente."""
        self.gestor.abrir(bloque)

    def alternar_maximizado(self, bloque: Bloque) -> None:
        """El grupo del bloque ocupa toda la ventana; los demás se ocultan hasta restaurar."""
        if bloque.grupo is not None:
            self.gestor.alternar_maximizado(bloque.grupo)

    def restaurar_bloques(self) -> None:
        self.gestor.restaurar()

    def _bloques_cambiados(self) -> None:
        self.acc_restaurar_bloques.setEnabled(self.gestor.maximizado)
        # Sin ningún bloque a la vista: en el centro, «Abrir un bloque» (nunca una ventana vacía).
        vacia = not self.gestor.visibles()
        self.sin_bloques.setMaximumSize(QSize(16777215, 16777215) if vacia else QSize(0, 0))
        self.sin_bloques.setVisible(vacia)

    def _rellenar_menu_abrir(self, menu: QMenu) -> None:
        menu.clear()
        for b in self.gestor.cerrados():
            menu.addAction(f"Abrir «{b.titulo}»", lambda b=b: self.gestor.abrir(b))
        menu.addSeparator()
        menu.addAction("Abrir todos con la disposición por defecto",
                       lambda: self.aplicar_disposicion(DISPOSICION_POR_DEFECTO))

    def _restaurar_disposicion(self) -> bool:
        geometria, estado = self.config.geometria_ventana, self.config.estado_ventana
        if geometria is not None:
            self.restoreGeometry(geometria)
        try:
            grupos = json.loads(self.config.grupos_bloques or "{}")
        except ValueError:
            return False
        return isinstance(grupos, dict) and self.gestor.recuperar(grupos, estado)

    def _guardar_disposicion(self) -> None:
        estado = self.gestor.estado_previo or self.saveState(VERSION_DISPOSICION)
        self.config.estado_ventana = estado
        self.config.grupos_bloques = json.dumps(self.gestor.guardar())
        self.config.geometria_ventana = self.saveGeometry()

    def _vista_lectura_cambiada(self, dividida: bool) -> None:
        self.config.lectura_dividida = dividida

    def menuBar(self) -> QMenuBar:
        return self._barra_menu

    def nativeEvent(self, tipo, mensaje):
        if bytes(tipo) == b"windows_generic_MSG" and getattr(self, "_marco", None) is not None:
            resultado = self._marco.evento(mensaje)
            if resultado is not None:
                return True, resultado
        return super().nativeEvent(tipo, mensaje)

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        if not getattr(self, "_marco_aplicado", False):
            self._marco_aplicado = True
            self._marco.aplicar()
        if self._tamanos_pendientes:
            QTimer.singleShot(0, self._aplicar_tamanos)

    # ======================================================= documentos
    def _clave(self, ruta: Path) -> Path:
        return Path(ruta).resolve()

    def _texto_estado(self, ruta: Path) -> str:
        """Estado que muestra el panel (su comienzo decide el icono: Error, Aviso, Revisar, Listo…)."""
        if self.espacios.lectura.es_convertido(ruta):
            return self._texto_convertido(ruta)
        doc = self.documentos.get(self._clave(ruta))
        if doc is None:
            return ""
        if doc.estado == Estado.ERROR:
            return "Error" + (f": {doc.error.splitlines()[0][:80]}" if doc.error.strip() else "")
        if doc.estado == Estado.GENERADO and doc.salida and not doc.salida.exists():
            return (f"Aviso: se ha roto el vínculo con su Word generado («{doc.salida.name}» ya no está "
                    f"en {doc.salida.parent})")
        if doc.estado in (Estado.LISTO, Estado.GENERADO):
            plantilla = self.config.plantilla
            if not plantilla:
                return ("Aviso: falta configurar la Plantilla HI (Configuración → Plantilla HI…); "
                        "el Word saldría sin cabecera ni logos")
            if not Path(plantilla).is_file():
                return f"Aviso: no se encuentra la Plantilla HI configurada ({plantilla})"
        if doc.estado == Estado.REVISAR:
            avisos = doc.cv.avisos if doc.cv else []
            return ("Revisar: hay datos que comprobar antes de generar su versión Kapito"
                    + "".join(f"\n• {a}" for a in avisos[:6]))
        if doc.estado == Estado.LISTO:
            return "Listo: datos extraídos sin avisos"
        if doc.estado == Estado.GENERADO:
            return f"Generado: {doc.salida}" if doc.salida else "Generado"
        return doc.estado.value

    def _datos_conversion(self):
        """Lo que convierte el Conversor: lo editado del documento actual, o por qué aún no hay datos."""
        doc = self._actual
        if doc is None:
            return None, "Elige el documento original (paso 1)."
        if doc.estado == Estado.ERROR:
            primera = doc.error.strip().splitlines()[0] if doc.error.strip() else "error desconocido"
            return None, (f"No se han podido extraer los datos de «{doc.nombre}»:\n{primera}\n\n"
                          "Haz clic en el documento del Espacio de Lectura para ver el informe.")
        if doc.cv is None:
            return None, f"Extrayendo los datos de «{doc.nombre}»…"
        return self.editor.leer(), ""

    def _documentos_para_conversor(self) -> None:
        """Lectura ha cambiado: CVs y plantillas que se pueden elegir en el Conversor y en el editor."""
        self.conversor.poner_documentos(self.panel.todos_los_documentos(), self.espacios.lectura.raiz)
        self.conversor.poner_plantillas()
        if hasattr(self, "editor_plantillas"):
            self.editor_plantillas.poner_plantillas()

    def _plantilla_cambiada(self) -> None:
        """Otra plantilla en el Conversor: sus reglas pueden leer los CVs de otra forma."""
        self.editor_plantillas._botones()
        self.reglas_cambiadas()

    def _reglas_guardadas(self, plantilla: Path) -> None:
        if str(plantilla) == self.config.plantilla:
            self.reglas_cambiadas()

    def _original_externo(self, ruta: Path) -> None:
        """Un CV soltado desde el Explorador en el Conversor: se copia como candidato nuevo y se elige."""
        lectura = self.espacios.lectura
        resultado = self.panel.anadir_rutas([ruta], lectura.documentos_raiz)
        if resultado and resultado.anadidos:
            self.panel.refrescar(seleccionar_documento=resultado.anadidos[0])

    def _plantilla_anadida(self, _ruta: Path) -> None:
        self.panel.refrescar()
        self.editor_plantillas.poner_plantillas()

    def reglas_cambiadas(self) -> None:
        """Vuelve a extraer con las reglas nuevas los documentos que no se han editado a mano."""
        self._guardar_editor()
        visibles = {self._clave(r) for r in self.panel.documentos_visibles()}
        editados = 0
        for clave, doc in list(self.documentos.items()):
            if doc.editado:
                editados += 1
            elif doc is self._actual or clave in visibles:
                self._extraer(doc)
            else:
                del self.documentos[clave]           # se volverá a extraer al verse
        self.panel.actualizar_estados()
        self.conversor.programar_previa(inmediata=True)
        if editados:
            self.statusBar().showMessage(
                f"Reglas cambiadas. {editados} documento(s) con cambios a mano no se han vuelto a leer "
                "(«Volver a extraer», F5, para aplicarles las reglas nuevas).", 12000)

    def _sembrar_plantilla(self) -> None:
        """Si Lectura › Plantillas está vacía, se copia allí la Plantilla HI configurada (una vez)."""
        lectura = self.espacios.lectura
        actual = self.config.plantilla
        if lectura.plantillas_disponibles() or not actual or not Path(actual).is_file():
            return
        copia = lectura.anadir([Path(actual)], lectura.plantillas).anadidos
        if copia:
            self.config.plantilla = str(copia[0])

    def _avisar_migracion(self) -> None:
        m = self.espacios.migracion
        if not (m.documentos or m.plantillas) or not self.isVisible():
            return
        partes = []
        if m.documentos:
            candidatos = {self.espacios.lectura.candidato_de(p) for p in m.documentos.values()} - {None}
            partes.append(f"• {len(m.documentos)} documento(s) reorganizados en {len(candidatos)} "
                          "candidato(s) (una carpeta por candidato, con un ID: «0001-Nombre»).")
        if m.plantillas:
            partes.append(f"• {len(m.plantillas)} plantilla(s) del antiguo Espacio de Trabajo pasan a "
                          "«Plantillas» (con el prefijo P_).")
        QMessageBox.information(self, APP_NOMBRE, "Kapito ahora tiene dos carpetas: Candidatos (una por "
                                "candidato, con sus CVs y sus Word generados) y Plantillas.\n\n"
                                + "\n".join(partes))
        m.documentos, m.plantillas = {}, []

    def _texto_convertido(self, ruta: Path) -> str:
        """Estado de un Word convertido: de qué CV y con qué plantilla sale (vínculo o el propio Word)."""
        vinculo = self.espacios.vinculos.de_convertido(ruta)
        if vinculo is not None:
            cv, plantilla = vinculo.cv, vinculo.plantilla
        else:
            referencias = leer_referencias(ruta)
            if referencias is None:
                return "Convertido por Kapito (sin referencias de su CV)"
            cv, plantilla = self.espacios.raiz / referencias.cv, referencias.plantilla
        if cv is None:
            return "Convertido por Kapito (sin referencias de su CV)"
        con = f" con «{plantilla}»" if plantilla else ""
        if not cv.exists():
            return f"Aviso: convertido de «{cv.name}»{con}, pero ese CV ya no está en su sitio"
        return f"Convertido: de «{cv.name}»{con}"

    def mostrar_informe(self, ruta: Path) -> DialogoInforme | None:
        """Ventana con el informe del error de un documento."""
        doc = self.documentos.get(self._clave(ruta))
        if doc is None or doc.estado != Estado.ERROR:
            return None
        dialogo = DialogoInforme(doc.ruta, doc.error, self)
        dialogo.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialogo.reintentar.connect(lambda r: self._extraer(self._documento(r)))
        dialogo.open()
        return dialogo

    def _documento(self, ruta: Path) -> Documento:
        clave = self._clave(ruta)
        doc = self.documentos.get(clave)
        if doc is None:
            doc = Documento(Path(ruta))
            self.documentos[clave] = doc
            self._extraer(doc)
        return doc

    def anadir_documentos(self, rutas: list[str | Path]) -> None:
        """Copia documentos al Espacio de Lectura (carpeta actual); se procesan al mostrarse."""
        self.panel.anadir_rutas([Path(r) for r in rutas])

    def _procesar_anadidos(self, rutas: list[Path]) -> None:
        """Los CVs recién añadidos se extraen ya, aunque su candidato esté plegado."""
        for ruta in rutas:
            if self.espacios.lectura.es_cv(ruta):
                self._documento(ruta)
        self._actualizar_acciones()

    def _procesar_visibles(self) -> None:
        """Extrae los documentos de la carpeta mostrada que aún no se han procesado."""
        if not hasattr(self, "acc_generar"):
            return
        for ruta in self.panel.documentos_visibles():
            if self.espacios.lectura.es_cv(ruta):
                self._documento(ruta)
        self._actualizar_acciones()

    def _extraer(self, doc: Documento) -> None:
        doc.estado, doc.error = Estado.PROCESANDO, ""
        self.panel.actualizar_estado(doc.ruta)
        try:
            reglas = self.config.cargar_reglas()
        except FileNotFoundError as e:
            self._extraccion_fallida(doc, f"Falta el fichero de reglas: {Path(e.filename).name if e.filename else e}")
            return
        except Exception as e:  # noqa: BLE001
            origen = self.config.reglas or "reglas por defecto"
            self._extraccion_fallida(doc, f"No se pueden cargar las reglas ({origen}): {e}")
            return
        # Zonas de sección ajustadas a mano: las de esta sesión o, en un PDF, las guardadas.
        # Zonas de sección ajustadas a mano. En un PDF, sus recuadros guardados (el texto se
        # reparte por posición); en un Word, el texto de sus zonas de esta sesión.
        rectangulos = None
        zonas = None
        if doc.ruta.suffix.lower() == ".pdf":
            from cv_transform.zonas import de_json

            rectangulos = de_json(self.config.zonas(doc.ruta)) or None
        else:
            zonas = self._textos_zonas.get(self._clave(doc.ruta))
        tarea = TareaExtraccion(doc, reglas, zonas, rectangulos)
        tarea.senales.terminado.connect(self._extraccion_terminada)
        tarea.senales.fallido.connect(self._extraccion_fallida)
        self._tareas.add(tarea)
        self.pool.start(tarea)

    def _vigente(self, doc: Documento) -> bool:
        return self.documentos.get(self._clave(doc.ruta)) is doc

    def _extraccion_terminada(self, doc: Documento, cv) -> None:
        self._olvidar_tarea(doc)
        if not self._vigente(doc):
            return
        doc.cv = cv
        doc.estado = Estado.REVISAR if cv.avisos else Estado.LISTO
        self.panel.actualizar_estado(doc.ruta)
        if doc is self._actual:
            self._cargar_editor(cv)
            self.conversor.programar_previa(inmediata=True)
        self._actualizar_acciones()

    def _extraccion_fallida(self, doc: Documento, mensaje: str) -> None:
        self._olvidar_tarea(doc)
        if not self._vigente(doc):
            return
        doc.estado, doc.error = Estado.ERROR, mensaje
        logging.warning("Error al procesar %s: %s", doc.nombre, mensaje)
        self.panel.actualizar_estado(doc.ruta)
        if doc is self._actual:
            self._cargar_editor(None)
            self.conversor.programar_previa(inmediata=True)
            self.statusBar().showMessage(f"Error al leer {doc.nombre}: {mensaje.splitlines()[0]}")
            if self.isVisible():
                self.mostrar_informe(doc.ruta)
        self._actualizar_acciones()

    def _olvidar_tarea(self, doc: Documento) -> None:
        self._tareas = {t for t in self._tareas if t.doc is not doc}

    def _seleccionar(self, ruta: Path | None) -> None:
        if ruta is not None and self.espacios.lectura.es_convertido(ruta):
            self.visor.cargar(ruta)                       # un convertido se ve; no se vuelve a leer
            return
        if ruta is not None and self.espacios.lectura.es_plantilla(ruta):
            if self.editor_plantillas.cargar(ruta):        # las plantillas se ven y editan en su editor
                self.mostrar_bloque(self.bloque_plantillas)
            return
        self._guardar_editor()
        self._actual = self._documento(ruta) if ruta else None
        doc = self._actual
        self.visor.cargar(doc.ruta if doc else None)
        self._cargar_editor(doc.cv if doc else None)
        self.conversor.poner_original(doc.ruta if doc else None)
        if doc and doc.estado == Estado.ERROR:
            self.statusBar().showMessage(f"Error al leer {doc.nombre}: {doc.error.splitlines()[0]}")
        self._actualizar_acciones()

    def _guardar_editor(self) -> None:
        """Pasa lo editado en el formulario al documento seleccionado."""
        if self._actual is not None and self._actual.cv is not None and self._vigente(self._actual):
            self._actual.cv = self.editor.leer()

    def _cargar_editor(self, cv) -> None:
        self._cargando_editor = True
        try:
            self.editor.cargar(cv)
        finally:
            self._cargando_editor = False

    def _editor_modificado(self) -> None:
        if self._cargando_editor or self._actual is None:
            return
        self._actual.editado = True
        if self._actual and self._actual.estado == Estado.GENERADO:
            self._actual.estado = Estado.LISTO
            self.panel.actualizar_estado(self._actual.ruta)

    def _documentos_movidos(self, movidos: dict[Path, Path]) -> None:
        self._guardar_editor()
        lectura = self.espacios.lectura
        siguen: dict[Path, Path] = {}
        for antes, despues in movidos.items():          # los convertidos van con su CV a su nueva carpeta
            if antes.parent != despues.parent and lectura.es_cv(despues):
                for convertido in self.espacios.vinculos.convertidos_de(antes):
                    if convertido.exists() and convertido.parent == antes.parent:
                        try:
                            siguen[convertido] = lectura.trasladar(convertido, despues.parent / convertido.name)
                        except (ErrorEspacio, OSError) as e:
                            logging.warning("No se ha podido mover %s con su CV: %s", convertido, e)
        self.espacios.vinculos.mover({**movidos, **siguen})
        if siguen:
            QTimer.singleShot(0, self.panel.refrescar)
        for antes, despues in movidos.items():
            doc = self.documentos.pop(self._clave(antes), None)
            if doc is not None:
                doc.ruta = Path(despues)
                self.documentos[self._clave(despues)] = doc
            self.visor.renombrar(Path(antes), Path(despues))   # su pestaña lo sigue

    def _documentos_eliminados(self, rutas: list[Path]) -> None:
        for ruta in rutas:
            doc = self.documentos.pop(self._clave(ruta), None)
            if doc is self._actual:
                self._actual = None
                self.editor.cargar(None)
            self.visor.cerrar_ruta(Path(ruta))
        self._actualizar_papelera()
        self._actualizar_acciones()

    def _zonas_aplicadas(self, ruta, textos) -> None:
        """Zonas de sección ajustadas en el Conversor: se vuelve a extraer ese CV con ellas."""
        if textos:
            self._textos_zonas[self._clave(ruta)] = textos
        else:
            self._textos_zonas.pop(self._clave(ruta), None)
        doc = self.documentos.get(self._clave(ruta))
        if doc is not None:
            self._extraer(doc)

    def reprocesar_actual(self) -> None:
        if self._actual:
            self._extraer(self._actual)

    def _actualizar_acciones(self) -> None:
        listo = bool(self._actual and self._actual.cv)
        self.acc_generar.setEnabled(listo)
        self.acc_guardar_json.setEnabled(listo)
        self.acc_reprocesar.setEnabled(self._actual is not None)
        listados = [self.documentos.get(self._clave(r)) for r in self.panel.documentos_de_carpeta()]
        self.acc_generar_todos.setEnabled(any(d and d.cv for d in listados))

    # ========================================================= papelera
    def _actualizar_papelera(self) -> None:
        pap = self.espacios.papelera
        self.zona_papelera.actualizar(len(pap), len(pap.por_expirar()))

    def purgar_papelera(self) -> int:
        """Caducidad (2 años) y retención de la papelera: al arrancar y cada hora."""
        revision = caducidad.revisar(self.espacios, self.config.dias_papelera)
        if revision.retirados:
            self._documentos_eliminados([c.ruta for c in revision.retirados])
            self.panel.refrescar()
        if revision.borrados:
            self.statusBar().showMessage(f"Papelera: {revision.borrados} documento(s) caducados borrados", 10000)
        self._actualizar_papelera()
        self._ultima_revision = revision
        if revision.retirados or revision.avisos:
            QTimer.singleShot(1200, self._avisar_caducidad)
        return revision.borrados

    def _avisar_caducidad(self) -> None:
        """Aviso de lo que caduca: cada vez que algo pasa a «Por expirar», y una vez al día del resto."""
        revision = getattr(self, "_ultima_revision", None)
        if revision is None or not self.isVisible():
            return
        hoy = dt.date.today().isoformat()
        avisar = bool(revision.retirados) or (revision.avisos and self.config.ultimo_aviso_caducidad != hoy)
        if not avisar:
            return
        self.config.ultimo_aviso_caducidad = hoy
        dialogo = DialogoCaducidad(revision, self.espacios.raiz, self)
        dialogo.abrir_papelera.connect(self.abrir_papelera)
        dialogo.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialogo.open()

    def abrir_papelera(self) -> None:
        dialogo = DialogoPapelera(self.espacios.papelera, self.config, self)
        dialogo.cambiada.connect(self._papelera_cambiada)
        dialogo.exec()
        self._marcar_retencion()
        self._papelera_cambiada()

    def _descargar(self, rutas: list[Path]) -> None:
        resultado = self.panel.descargar_rutas(rutas)
        if resultado and resultado[1]:
            carpeta, copias = resultado
            self.avisar("Descargado", f"{len(copias)} copia(s) guardadas en «{carpeta}».",
                        acciones=[("Abrir la carpeta", lambda: mostrar_en_explorador(copias[0]))])

    def _papelera_cambiada(self) -> None:
        self.panel.refrescar()
        self._actualizar_papelera()

    def cambiar_retencion(self, clave: str) -> None:
        self.config.retencion_papelera = clave
        self._marcar_retencion()
        self.purgar_papelera()

    def _marcar_retencion(self) -> None:
        for clave, accion in self._acciones_retencion.items():
            accion.setChecked(clave == self.config.retencion_papelera)
        if hasattr(self, "panel"):                    # el panel lo dice al llevar cosas a la papelera
            self.panel.dias_papelera = self.config.dias_papelera

    # ========================================================= generar
    def _generar(self, doc: Documento, salida: Path) -> str:
        """Genera el Word convertido con sus referencias (CV y plantilla). Devuelve el error o ''."""
        plantilla = self.config.plantilla
        try:
            generar(doc.cv, salida, plantilla, self.config.cargar_reglas())
            expira = self.espacios.expira(doc.ruta) if self.espacios.lectura.es_cv(doc.ruta) else None
            nombre_plantilla = Path(plantilla).name if plantilla else ""
            escribir_referencias(salida, self.espacios.vinculos._relativa(doc.ruta), nombre_plantilla, expira)
        except PermissionError:
            return f"No se puede escribir «{salida.name}»: ¿está abierto en Word?"
        except Exception as e:  # noqa: BLE001 - se muestra al usuario
            return f"{e.__class__.__name__}: {e}"
        doc.salida, doc.estado = salida, Estado.GENERADO
        self.espacios.vinculos.registrar(salida, doc.ruta, expira, nombre_plantilla)   # caduca con su CV
        self.panel.actualizar_estado(doc.ruta)
        return ""

    def _carpeta_convertidos(self, doc: Documento) -> Path:
        """Los convertidos se guardan junto a su CV."""
        lectura = self.espacios.lectura
        return doc.ruta.parent if lectura.es_cv(doc.ruta) else lectura.documentos_raiz

    def avisar(self, titulo: str, texto: str, exito: bool = True,
               acciones: list[tuple[str, object]] | None = None) -> Notificacion:
        aviso = Notificacion(self, titulo, texto, exito, acciones)
        aviso.show()
        self._avisos = [a for a in self._avisos if isValid(a)] + [aviso]
        self._recolocar_avisos()
        return aviso

    def _recolocar_avisos(self) -> None:
        self._avisos = recolocar(self, [a for a in self._avisos if isValid(a)])

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        if getattr(self, "_avisos", None):
            self._recolocar_avisos()

    def _acciones_convertido(self, salida: Path) -> list[tuple[str, object]]:
        return [("Abrir en Word", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(salida)))),
                ("Descargar…", lambda: self.panel.guardar_copia(salida)),
                ("PDF…", lambda: self.exportar_pdf(salida)),
                ("Ver en Kapito", lambda: (self.panel.poner_modo("kapito"),
                                           self.panel.refrescar(seleccionar_documento=salida)))]

    def generar_actual(self, nombre: str | None = None) -> Path | None:
        """Genera el Word convertido del documento actual en el Espacio Kapito."""
        self._guardar_editor()
        doc = self._actual
        if not doc or not doc.cv:
            self.statusBar().showMessage("Elige un documento con los datos ya extraídos para generarlo.", 8000)
            return None
        nombre = (nombre or self.conversor.nombre_salida.text()
                  or nombre_convertido(doc.ruta, self.config.plantilla)).strip()
        if not nombre.lower().endswith(".docx"):
            nombre += ".docx"
        try:
            validar_nombre(nombre, "documento")
        except ErrorEspacio as e:
            QMessageBox.warning(self, APP_NOMBRE, str(e))
            return None
        nombre = con_prefijo(nombre, PREFIJO_CONVERTIDO)
        salida = self._carpeta_convertidos(doc) / nombre
        if salida.exists():
            caja = QMessageBox(QMessageBox.Icon.Question, APP_NOMBRE,
                               f"Ya hay un «{nombre}» junto a este CV.", parent=self)
            sustituir = caja.addButton("Sustituirlo", QMessageBox.ButtonRole.AcceptRole)
            copia = caja.addButton("Guardar como copia", QMessageBox.ButtonRole.ActionRole)
            caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            caja.exec()
            if caja.clickedButton() is copia:
                salida = ruta_libre(salida)
            elif caja.clickedButton() is not sustituir:
                return None
        error = self._generar(doc, salida)
        if error:
            self.avisar("La conversión ha fallado", f"«{doc.nombre}» no se ha podido convertir.<br>{error}",
                        exito=False, acciones=[("Volver a intentarlo", lambda: self.generar_actual(nombre))])
            return None
        self.conversor.marcar_generado(salida)
        self.panel.refrescar()
        plantilla = Path(self.config.plantilla).name if self.config.plantilla else "sin plantilla"
        self.avisar("Conversión completada",
                    f"<b>{salida.name}</b><br>De «{doc.nombre}» con «{plantilla}».<br>"
                    f"Guardado junto al CV, en «{salida.parent.name}».", acciones=self._acciones_convertido(salida))
        self.statusBar().showMessage(f"Convertido: {salida}", 10000)
        return salida

    def generar_todos(self) -> None:
        """Genera el Word de los documentos ya procesados que se listan de la carpeta actual."""
        self._guardar_editor()
        usados: set[str] = set()
        hechos, pendientes, errores = [], 0, []
        for ruta in self.panel.documentos_de_carpeta():
            d = self.documentos.get(self._clave(ruta))
            if not d or not d.cv:
                pendientes += 1
                continue
            salida = self._carpeta_convertidos(d) / nombre_convertido(d.ruta, self.config.plantilla)
            if str(salida).lower() in usados:      # mismo nombre base (p. ej. CV.pdf y CV.docx)
                salida = salida.with_name(f"{salida.stem} {d.ruta.suffix.lstrip('.')}.docx")
            usados.add(str(salida).lower())
            error = self._generar(d, salida)
            if error:
                errores.append(f"{d.nombre}: {error}")
            else:
                hechos.append(d)
        self.panel.refrescar()
        texto = f"{len(hechos)} CV(s) convertidos, cada uno junto a su CV."
        if pendientes:
            texto += f"<br>{pendientes} sin procesar o con error de lectura."
        if errores:
            self.avisar("Algunas conversiones han fallado", texto + "<br>" + "<br>".join(errores[:5]), exito=False)
        elif hechos:
            self.avisar("Conversiones completadas", texto,
                        acciones=[("Ver en Kapito", lambda: self.panel.poner_modo("kapito"))])
        self.statusBar().showMessage(texto.replace("<br>", " "), 10000)

    def exportar_pdf(self, docx: Path) -> None:
        """Guarda un PDF del Word donde se elija (con Microsoft Word, como la vista previa)."""
        destino, _ = QFileDialog.getSaveFileName(self, "Exportar a PDF", str(Path.home() / f"{Path(docx).stem}.pdf"),
                                                 "PDF (*.pdf)")
        if not destino:
            return
        if not self.conversor.pdf.pedir("exportar", Path(docx), Path(destino)):
            self.avisar("No se puede exportar a PDF", "Exportar a PDF necesita Microsoft Word instalado.<br>"
                        "Puedes abrir el documento en Word y guardarlo como PDF.", exito=False)
            return
        self._exportando = Path(destino)
        self.statusBar().showMessage(f"Exportando a PDF con Microsoft Word: {Path(destino).name}…", 10000)

    def _pdf_exportado(self, clave: str, pdf: Path) -> None:
        if clave == "exportar":
            self.avisar("PDF exportado", f"<b>{pdf.name}</b><br>en {pdf.parent}",
                        acciones=[("Abrir el PDF", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf)))),
                                  ("Abrir la carpeta", lambda: QDesktopServices.openUrl(
                                      QUrl.fromLocalFile(str(pdf.parent))))])

    def _pdf_no_exportado(self, clave: str, mensaje: str) -> None:
        if clave == "exportar":
            self.avisar("No se ha podido exportar a PDF", mensaje, exito=False)

    # ============================================================= JSON
    def guardar_json(self) -> None:
        self._guardar_editor()
        doc = self._actual
        if not doc or not doc.cv:
            return
        propuesta = Path(self.config.carpeta_salida) / f"{doc.ruta.stem}.json"
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar datos", str(propuesta), "JSON (*.json)")
        if ruta:
            doc.cv.guardar_json(ruta)
            self.statusBar().showMessage(f"Datos guardados en {ruta}", 8000)

    # ==================================================== configuración
    def elegir_raiz_espacios(self) -> None:
        ruta = QFileDialog.getExistingDirectory(self, "Carpeta de los espacios de Kapito",
                                                self.config.raiz_espacios)
        if not ruta or Path(ruta) == Path(self.config.raiz_espacios):
            return
        self._guardar_editor()
        self.config.raiz_espacios = ruta
        self.espacios = Espacios(ruta)
        self.documentos.clear()
        self._actual = None
        self.editor.cargar(None)
        self._sembrar_plantilla()
        self.panel.cambiar_espacios(self.espacios)
        self.conversor.poner_plantillas()
        self.editor_plantillas.poner_plantillas()
        self.purgar_papelera()
        self.statusBar().showMessage(f"Espacios en {ruta}", 8000)

    def abrir_raiz_espacios(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.espacios.raiz)))

    def elegir_plantilla(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Plantilla HI", self.config.plantilla or "", "Word (*.docx)")
        if not ruta:
            return
        plantilla, lectura = Path(ruta), self.espacios.lectura
        if not lectura.es_plantilla(plantilla):        # las plantillas viven en Lectura › Plantillas
            copia = lectura.anadir([plantilla], lectura.plantillas).anadidos
            if not copia:
                return
            plantilla = copia[0]
            self._plantilla_anadida(plantilla)
        self.conversor.cambiar_plantilla(plantilla)
        self.statusBar().showMessage(f"Plantilla: {plantilla.name}", 8000)

    def elegir_reglas(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Fichero de reglas", self.config.reglas or "",
                                              "YAML (*.yaml *.yml)")
        if ruta:
            self.config.reglas = ruta
            self.statusBar().showMessage(f"Reglas: {ruta}. Usa «Volver a extraer» para aplicarlas.", 8000)

    def reglas_por_defecto(self) -> None:
        self.config.reglas = ""
        self.statusBar().showMessage("Se usarán las reglas por defecto.", 8000)

    def elegir_carpeta_salida(self) -> None:
        ruta = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.config.carpeta_salida)
        if ruta:
            self.config.carpeta_salida = ruta

    def abrir_carpeta_salida(self) -> None:
        """Muestra los Word convertidos (filtro «Kapito» de los Espacios de Trabajo)."""
        self.panel.poner_modo("kapito")
        self.mostrar_bloque(self.bloque_espacios)

    def acerca_de(self) -> None:
        v = version_actual()
        caja = QMessageBox(self)
        caja.setWindowTitle(f"Acerca de {APP_NOMBRE}")
        caja.setIconPixmap(pixmap_foca(150))
        caja.setText(
            f"<b style='font-size:15pt'>{APP_NOMBRE} {v}</b> ({v.entorno})<br><br>"
            "Transformación de CVs al formato HI Iberia.<br>"
            "Extracción local por reglas, sin enviar datos a ningún servicio externo.<br><br>"
            f"Espacios: {self.espacios.raiz}<br>"
            f"Plantilla: {self.config.plantilla or '(ninguna)'}<br>"
            f"Reglas: {self.config.reglas or 'por defecto'}<br>"
            f"Salida: {self.config.carpeta_salida}<br>"
            f"Papelera: se vacía pasado {RETENCIONES[self.config.retencion_papelera][0].lower()}")
        caja.exec()

    # ================================================ arrastrar y soltar
    def dragEnterEvent(self, evento: QDragEnterEvent) -> None:
        if rutas_externas(evento.mimeData()):
            evento.acceptProposedAction()

    def dropEvent(self, evento: QDropEvent) -> None:
        rutas = rutas_externas(evento.mimeData())
        if rutas:
            self.anadir_documentos(rutas)

    def changeEvent(self, evento) -> None:
        if evento.type() == QEvent.Type.WindowStateChange and hasattr(self, "barra_titulo"):
            self.barra_titulo.actualizar()
        # Al volver a la ventana, refleja cambios hechos fuera (p. ej. en el Explorador).
        if (evento.type() == QEvent.Type.ActivationChange and self.isActiveWindow()
                and hasattr(self, "panel")):
            self.panel.refrescar()
            self._actualizar_papelera()
        super().changeEvent(evento)

    def closeEvent(self, evento) -> None:
        if not self.editor_plantillas._preguntar_si_hay_cambios():
            evento.ignore()
            return
        # Primero Word (que suelte los documentos de las vistas previas) y luego lo demás; un
        # fallo en un paso no impide los siguientes (si no, Word se quedaría abierto).
        for paso in (self._guardar_disposicion, self.conversor.cerrar, self.editor_plantillas.cerrar):
            try:
                paso()
            except Exception:  # noqa: BLE001
                logging.exception("Al cerrar Kapito")
        self.pool.waitForDone(3000)
        super().closeEvent(evento)
