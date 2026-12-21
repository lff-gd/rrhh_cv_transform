"""Editor de los datos extraídos de un CV, antes de generar el Word.

Pestañas: General · Experiencia · Formación · Idiomas · Skills · Revisión.
``cargar(cv)`` rellena el formulario y ``leer()`` devuelve un ``CV`` nuevo
con lo que haya editado el usuario.
"""

from __future__ import annotations

import copy
from dataclasses import fields

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cv_transform.modelo import CV, Contacto, Curso, Experiencia, Formacion, Idioma

from .conversion import (
    lineas_a_texto,
    tareas_a_texto,
    texto_a_lineas,
    texto_a_parrafos,
    texto_a_tareas,
)


def _ayuda(texto: str) -> QLabel:
    etiqueta = QLabel(texto)
    etiqueta.setWordWrap(True)
    etiqueta.setObjectName("ayuda")
    return etiqueta


# =================================================================== tablas
class TablaEditable(QWidget):
    """Tabla de filas editables ligada a una dataclass (Formacion, Curso, Idioma)."""

    modificado = Signal()

    def __init__(self, tipo, titulos: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tipo = tipo
        self.campos = [f.name for f in fields(tipo)]
        self.tabla = QTableWidget(0, len(self.campos))
        self.tabla.setHorizontalHeaderLabels([titulos.get(c, c) for c in self.campos])
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.itemChanged.connect(lambda *_: self.modificado.emit())

        anadir = QPushButton("Añadir fila")
        eliminar = QPushButton("Eliminar fila")
        anadir.clicked.connect(self._anadir)
        eliminar.clicked.connect(self._eliminar)
        botones = QHBoxLayout()
        botones.addWidget(anadir)
        botones.addWidget(eliminar)
        botones.addStretch()

        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.tabla)
        capa.addLayout(botones)

    def cargar(self, objetos: list) -> None:
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(0)
        for obj in objetos:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            for col, campo in enumerate(self.campos):
                self.tabla.setItem(fila, col, QTableWidgetItem(str(getattr(obj, campo) or "")))
        self.tabla.resizeColumnsToContents()
        self.tabla.blockSignals(False)

    def leer(self) -> list:
        objetos = []
        for fila in range(self.tabla.rowCount()):
            valores = {}
            for col, campo in enumerate(self.campos):
                item = self.tabla.item(fila, col)
                valores[campo] = item.text().strip() if item else ""
            if any(valores.values()):
                objetos.append(self.tipo(**valores))
        return objetos

    def _anadir(self) -> None:
        self.tabla.blockSignals(True)
        fila = self.tabla.rowCount()
        self.tabla.insertRow(fila)
        for col in range(len(self.campos)):
            self.tabla.setItem(fila, col, QTableWidgetItem(""))
        self.tabla.blockSignals(False)
        self.tabla.setCurrentCell(fila, 0)
        self.tabla.editItem(self.tabla.item(fila, 0))
        self.modificado.emit()

    def _eliminar(self) -> None:
        filas = sorted({i.row() for i in self.tabla.selectedIndexes()}, reverse=True)
        for fila in filas:
            self.tabla.removeRow(fila)
        if filas:
            self.modificado.emit()


# =============================================================== experiencia
class EditorExperiencia(QWidget):
    modificado = Signal()

    CAMPOS = [
        ("empresa", "Empresa"),
        ("descripcion", "Descripción de la empresa"),
        ("puesto", "Puesto"),
        ("inicio", "Inicio (MM/AAAA)"),
        ("fin", "Fin (MM/AAAA o Actualidad)"),
        ("ciudad", "Ciudad"),
        ("pais", "País"),
        ("cliente", "Cliente"),
        ("proyecto", "Proyecto"),
    ]

    CAMPOS_PROYECTO = [
        ("empresa", "Proyecto"),
        ("puesto", "Rol o descripción"),
        ("inicio", "Inicio"),
        ("fin", "Fin"),
        ("cliente", "Contexto (cliente, tecnologías…)"),
    ]

    def __init__(self, parent: QWidget | None = None, campos: list[tuple[str, str]] | None = None) -> None:
        super().__init__(parent)
        if campos is not None:
            self.CAMPOS = campos
        self._exps: list[Experiencia] = []
        self._actual = -1
        self._cargando = False

        # Lista de experiencias
        self.lista = QListWidget()
        self.lista.currentRowChanged.connect(self._cambiar_seleccion)
        botones = QHBoxLayout()
        for texto, accion in (("Añadir", self._anadir), ("Eliminar", self._eliminar),
                              ("▲", lambda: self._mover(-1)), ("▼", lambda: self._mover(1))):
            b = QPushButton(texto)
            b.clicked.connect(accion)
            botones.addWidget(b)
        izquierda = QWidget()
        capa_izq = QVBoxLayout(izquierda)
        capa_izq.setContentsMargins(0, 0, 0, 0)
        capa_izq.addWidget(self.lista)
        capa_izq.addLayout(botones)

        # Formulario de la experiencia seleccionada
        self.entradas: dict[str, QLineEdit] = {}
        formulario = QFormLayout()
        for campo, titulo in self.CAMPOS:
            e = QLineEdit()
            e.textEdited.connect(self._editado)
            self.entradas[campo] = e
            formulario.addRow(titulo, e)
        self.tareas = QPlainTextEdit()
        self.tareas.textChanged.connect(self._editado)
        self.derecha = QWidget()
        capa_der = QVBoxLayout(self.derecha)
        capa_der.setContentsMargins(0, 0, 0, 0)
        capa_der.addLayout(formulario)
        capa_der.addWidget(QLabel("Tareas"))
        capa_der.addWidget(_ayuda("Una por línea. «- texto» = viñeta, «    - texto» = sub-viñeta, sin guion = párrafo."))
        capa_der.addWidget(self.tareas, 1)

        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.addWidget(izquierda)
        divisor.addWidget(self.derecha)
        divisor.setStretchFactor(1, 2)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(divisor)
        self.derecha.setEnabled(False)

    # ------------------------------------------------------------ datos
    def cargar(self, experiencias: list[Experiencia]) -> None:
        self._exps = copy.deepcopy(experiencias)
        self._actual = -1
        self._refrescar_lista(0 if self._exps else -1)

    def leer(self) -> list[Experiencia]:
        self._volcar()
        return copy.deepcopy(self._exps)

    # ------------------------------------------------------- internos
    @staticmethod
    def _etiqueta(e: Experiencia) -> str:
        fechas = " – ".join(x for x in (e.inicio, e.fin) if x)
        texto = e.empresa or "(sin empresa)"
        if e.puesto:
            texto += f" · {e.puesto}"
        return f"{texto}  ({fechas})" if fechas else texto

    def _refrescar_lista(self, seleccion: int) -> None:
        self._cargando = True
        self.lista.clear()
        for e in self._exps:
            self.lista.addItem(QListWidgetItem(self._etiqueta(e)))
        self._cargando = False
        self._actual = -1
        if 0 <= seleccion < len(self._exps):
            self.lista.setCurrentRow(seleccion)
        else:
            self._mostrar(-1)

    def _volcar(self) -> None:
        if not 0 <= self._actual < len(self._exps):
            return
        e = self._exps[self._actual]
        for campo, entrada in self.entradas.items():
            setattr(e, campo, entrada.text().strip())
        e.tareas = texto_a_tareas(self.tareas.toPlainText())

    def _mostrar(self, indice: int) -> None:
        self._cargando = True
        valido = 0 <= indice < len(self._exps)
        self.derecha.setEnabled(valido)
        e = self._exps[indice] if valido else Experiencia()
        for campo, entrada in self.entradas.items():
            entrada.setText(getattr(e, campo))
        self.tareas.setPlainText(tareas_a_texto(e.tareas))
        self._actual = indice if valido else -1
        self._cargando = False

    def _cambiar_seleccion(self, nuevo: int) -> None:
        if self._cargando:
            return
        self._volcar()
        self._mostrar(nuevo)

    def _editado(self, *_) -> None:
        if self._cargando or self._actual < 0:
            return
        self._volcar()
        item = self.lista.item(self._actual)
        if item:
            item.setText(self._etiqueta(self._exps[self._actual]))
        self.modificado.emit()

    def _anadir(self) -> None:
        self._volcar()
        self._exps.insert(0, Experiencia(empresa="Nueva empresa"))
        self._refrescar_lista(0)
        self.modificado.emit()

    def _eliminar(self) -> None:
        if self._actual < 0:
            return
        indice = self._actual
        del self._exps[indice]
        self._actual = -1
        self._refrescar_lista(min(indice, len(self._exps) - 1))
        self.modificado.emit()

    def _mover(self, paso: int) -> None:
        i = self._actual
        j = i + paso
        if i < 0 or not 0 <= j < len(self._exps):
            return
        self._volcar()
        self._exps[i], self._exps[j] = self._exps[j], self._exps[i]
        self._refrescar_lista(j)
        self.modificado.emit()


# ===================================================================== CV
class EditorCV(QTabWidget):
    modificado = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cv = CV()
        self._cargando = False

        # --- General
        self.nombre, self.iniciales, self.titular = QLineEdit(), QLineEdit(), QLineEdit()
        self.ciudad, self.pais = QLineEdit(), QLineEdit()
        self.email, self.telefono, self.linkedin, self.web = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.perfil = QPlainTextEdit()
        general = QWidget()
        f1 = QFormLayout()
        f1.addRow("Nombre", self.nombre)
        f1.addRow("Iniciales", self.iniciales)
        f1.addRow("Titular", self.titular)
        f1.addRow("Ciudad", self.ciudad)
        f1.addRow("País", self.pais)
        contacto = QGroupBox("Contacto (no se incluye en el Word)")
        f2 = QFormLayout(contacto)
        f2.addRow("Email", self.email)
        f2.addRow("Teléfono", self.telefono)
        f2.addRow("LinkedIn", self.linkedin)
        f2.addRow("Web", self.web)
        capa = QVBoxLayout(general)
        capa.addLayout(f1)
        capa.addWidget(contacto)
        capa.addWidget(QLabel("Perfil"))
        capa.addWidget(_ayuda("Separa los párrafos con una línea en blanco."))
        capa.addWidget(self.perfil, 1)
        self.addTab(general, "General")

        # --- Experiencia
        self.experiencia = EditorExperiencia()
        self.addTab(self.experiencia, "Experiencia")

        # --- Proyectos (misma forma que una experiencia)
        self.proyectos = EditorExperiencia(campos=EditorExperiencia.CAMPOS_PROYECTO)
        self.addTab(self.proyectos, "Proyectos")

        # --- Formación
        self.formacion = TablaEditable(Formacion, {"titulo": "Título", "centro": "Centro",
                                                   "inicio": "Inicio", "fin": "Fin"})
        self.cursos = TablaEditable(Curso, {"nombre": "Curso", "entidad": "Entidad", "fecha": "Fecha"})
        formacion = QWidget()
        capa = QVBoxLayout(formacion)
        capa.addWidget(QLabel("Titulaciones"))
        capa.addWidget(self.formacion, 1)
        capa.addWidget(QLabel("Cursos y certificaciones"))
        capa.addWidget(self.cursos, 1)
        self.addTab(formacion, "Formación")

        # --- Idiomas
        self.idiomas = TablaEditable(Idioma, {"idioma": "Idioma", "comprension": "Comprensión",
                                              "expresion_oral": "Expresión oral",
                                              "expresion_escrita": "Expresión escrita"})
        idiomas = QWidget()
        capa = QVBoxLayout(idiomas)
        capa.addWidget(_ayuda("Niveles del Marco Común Europeo: A1, A2, B1, B2, C1, C2."))
        capa.addWidget(self.idiomas)
        self.addTab(idiomas, "Idiomas")

        # --- Skills
        self.skills = QPlainTextEdit()
        skills = QWidget()
        capa = QVBoxLayout(skills)
        capa.addWidget(_ayuda("Una skill por línea; con sangría (espacios delante), un subpunto de la anterior."))
        capa.addWidget(self.skills)
        self.addTab(skills, "Skills")

        # --- Revisión
        self.revision = QPlainTextEdit()
        self.revision.setReadOnly(True)
        self.addTab(self.revision, "Revisión")

        for w in (self.nombre, self.iniciales, self.titular, self.ciudad, self.pais,
                  self.email, self.telefono, self.linkedin, self.web):
            w.textEdited.connect(self._editado)
        for w in (self.perfil, self.skills):
            w.textChanged.connect(self._editado)
        for w in (self.experiencia, self.formacion, self.cursos, self.idiomas):
            w.modificado.connect(self._editado)

        self.setEnabled(False)

    def _editado(self, *_) -> None:
        if not self._cargando:
            self.modificado.emit()

    # ------------------------------------------------------------ datos
    def cargar(self, cv: CV | None) -> None:
        self._cargando = True
        self.setEnabled(cv is not None)
        self._cv = copy.deepcopy(cv) if cv else CV()
        c = self._cv
        self.nombre.setText(c.nombre)
        self.iniciales.setText(c.iniciales)
        self.titular.setText(c.titular)
        self.ciudad.setText(c.ciudad)
        self.pais.setText(c.pais)
        self.email.setText(c.contacto.email)
        self.telefono.setText(c.contacto.telefono)
        self.linkedin.setText(c.contacto.linkedin)
        self.web.setText(c.contacto.web)
        self.perfil.setPlainText(lineas_a_texto(c.perfil, "\n\n"))
        self.experiencia.cargar(c.experiencia)
        self.proyectos.cargar(c.proyectos)
        self.formacion.cargar(c.formacion)
        self.cursos.cargar(c.cursos)
        self.idiomas.cargar(c.idiomas)
        self.skills.setPlainText(lineas_a_texto(c.competencias))
        self.revision.setPlainText(self._texto_revision(c))
        self._cargando = False

    def leer(self) -> CV:
        c = copy.deepcopy(self._cv)
        c.nombre = self.nombre.text().strip()
        c.iniciales = self.iniciales.text().strip()
        c.titular = self.titular.text().strip()
        c.ciudad = self.ciudad.text().strip()
        c.pais = self.pais.text().strip()
        c.contacto = Contacto(self.email.text().strip(), self.telefono.text().strip(),
                              self.linkedin.text().strip(), self.web.text().strip())
        c.perfil = texto_a_parrafos(self.perfil.toPlainText())
        c.experiencia = self.experiencia.leer()
        c.proyectos = self.proyectos.leer()
        c.formacion = self.formacion.leer()
        c.cursos = self.cursos.leer()
        c.idiomas = self.idiomas.leer()
        c.competencias = texto_a_lineas(self.skills.toPlainText(), con_sangria=True)   # (subpuntos)
        return c

    @staticmethod
    def _texto_revision(c: CV) -> str:
        partes = []
        if c.avisos:
            partes.append("AVISOS DE LA EXTRACCIÓN")
            partes += [f"  • {a}" for a in c.avisos]
        else:
            partes.append("Sin avisos.")
        for titulo, lineas in c.secciones_no_usadas.items():
            partes.append(f"\nSECCIÓN NO INCLUIDA: {titulo}")
            partes += [f"  {linea}" for linea in lineas]
        return "\n".join(partes)
