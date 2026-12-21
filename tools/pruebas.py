"""Lanzador de tests de Kapito: elegir qué tests pasar, ver el resultado y, si todo va bien,
generar el ejecutable.

    python tools/pruebas.py

- La lista sale de pytest (``--collect-only``). Se marcan solos los de
  ``tools/pruebas_sugeridas.txt`` (un nodo por línea; los deja Claude tras cada cambio).
- «Lanzar» pasa los marcados y deja ``output.txt`` en la raíz del proyecto: solo el resumen y los
  fallos (traza corta), para pasárselo a Claude si algo falla.
- «Generar exe» se activa cuando la última ejecución ha ido bien e incluía todos los sugeridos.
  Si Kapito está abierto, pregunta si cerrarlo (con normalidad y, si no se cierra, forzándolo);
  si no se cierra, deja el exe en ``exe/nuevo/``.
"""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

RAIZ = Path(__file__).resolve().parent.parent
SUGERIDAS = RAIZ / "tools" / "pruebas_sugeridas.txt"
SALIDA = RAIZ / "output.txt"
EXE = RAIZ / "exe"
PYTEST = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]


def recoger() -> tuple[list[str], str]:
    """Nodos de test (``tests/x.py::nombre``) y, si falla la recogida, su salida."""
    r = subprocess.run(PYTEST + ["--collect-only", "-q"], cwd=RAIZ, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    nodos = [l.strip() for l in r.stdout.splitlines() if "::" in l and not l.startswith(" ")]
    return nodos, "" if r.returncode == 0 else r.stdout + r.stderr


def sugeridas() -> list[str]:
    if not SUGERIDAS.exists():
        return []
    return [l.strip() for l in SUGERIDAS.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")]


def kapito_abierto() -> bool:
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Kapito*", "/NH"], capture_output=True, text=True,
                       errors="replace")
    return "kapito" in r.stdout.lower()


class Lanzador(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Kapito · tests")
        self.resize(1000, 680)
        self._ultima_ok = False
        self._ultimos: set[str] = set()
        self._proceso: QProcess | None = None
        self._salida = ""

        self.arbol = QTreeWidget()
        self.arbol.setHeaderHidden(True)
        self.arbol.itemChanged.connect(self._marcado)
        self.texto = QPlainTextEdit()
        self.texto.setReadOnly(True)
        self.texto.setFont(QFont("Consolas", 9))
        self.estado = QLabel()
        self.estado.setWordWrap(True)

        botones = QHBoxLayout()
        for nombre, funcion in (("Sugeridos", self.marcar_sugeridos), ("Todos", lambda: self._marcar_todo(True)),
                                ("Ninguno", lambda: self._marcar_todo(False)), ("Recargar", self.cargar)):
            b = QPushButton(nombre)
            b.clicked.connect(lambda _=False, f=funcion: f())
            botones.addWidget(b)
        botones.addStretch(1)
        self.btn_lanzar = QPushButton("▶  Lanzar")
        self.btn_lanzar.clicked.connect(self.lanzar)
        self.btn_exe = QPushButton("Generar exe")
        self.btn_exe.setEnabled(False)
        self.btn_exe.setToolTip("Se activa cuando los tests (al menos todos los sugeridos) han salido bien")
        self.btn_exe.clicked.connect(self.generar_exe)
        botones.addWidget(self.btn_lanzar)
        botones.addWidget(self.btn_exe)

        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.addWidget(self.arbol)
        divisor.addWidget(self.texto)
        divisor.setSizes([380, 620])
        capa = QVBoxLayout(self)
        capa.addLayout(botones)
        capa.addWidget(divisor, 1)
        capa.addWidget(self.estado)
        self.cargar()

    # ------------------------------------------------------------ lista
    def cargar(self) -> None:
        self.estado.setText("Buscando tests…")
        QApplication.processEvents()
        nodos, error = recoger()
        self.arbol.blockSignals(True)
        self.arbol.clear()
        ficheros: dict[str, QTreeWidgetItem] = {}
        for nodo in nodos:
            fichero, nombre = nodo.split("::", 1)
            padre = ficheros.get(fichero)
            if padre is None:
                padre = ficheros[fichero] = QTreeWidgetItem(self.arbol, [fichero])
                padre.setFlags(padre.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                padre.setCheckState(0, Qt.CheckState.Unchecked)
            hijo = QTreeWidgetItem(padre, [nombre])
            hijo.setData(0, Qt.ItemDataRole.UserRole, nodo)
            hijo.setFlags(hijo.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            hijo.setCheckState(0, Qt.CheckState.Unchecked)
        self.arbol.blockSignals(False)
        if error:
            self.texto.setPlainText(error)
            self.estado.setText("No se han podido recoger los tests: mira el detalle.")
            return
        self.marcar_sugeridos()
        faltan = [s for s in sugeridas() if s not in nodos and s.split("::")[0] not in ficheros]
        aviso = f" · No existen: {', '.join(faltan)}" if faltan else ""
        self.estado.setText(f"{len(nodos)} tests · {len(sugeridas())} sugeridos{aviso}")

    def _hojas(self) -> list[QTreeWidgetItem]:
        return [self.arbol.topLevelItem(i).child(j) for i in range(self.arbol.topLevelItemCount())
                for j in range(self.arbol.topLevelItem(i).childCount())]

    def marcar_sugeridos(self) -> None:
        elegidos = set(sugeridas())
        for hoja in self._hojas():
            nodo = hoja.data(0, Qt.ItemDataRole.UserRole)
            dentro = nodo in elegidos or nodo.split("::")[0] in elegidos       # (un fichero entero)
            hoja.setCheckState(0, Qt.CheckState.Checked if dentro else Qt.CheckState.Unchecked)
        for i in range(self.arbol.topLevelItemCount()):
            item = self.arbol.topLevelItem(i)
            item.setExpanded(any(item.child(j).checkState(0) == Qt.CheckState.Checked
                                 for j in range(item.childCount())))

    def _marcar_todo(self, marcar: bool) -> None:
        for hoja in self._hojas():
            hoja.setCheckState(0, Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked)

    def _marcado(self, _item, _col) -> None:
        self.btn_exe.setEnabled(False)            # (cambia la selección: hay que volver a pasarlos)

    def marcados(self) -> list[str]:
        return [h.data(0, Qt.ItemDataRole.UserRole) for h in self._hojas()
                if h.checkState(0) == Qt.CheckState.Checked]

    # ------------------------------------------------------------ lanzar
    def _ejecutar(self, argumentos: list[str], al_terminar) -> None:
        self._salida = ""
        self.texto.clear()
        self.btn_lanzar.setEnabled(False)
        self.btn_exe.setEnabled(False)
        p = self._proceso = QProcess(self)
        p.setWorkingDirectory(str(RAIZ))
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.readyReadStandardOutput.connect(self._leer)
        p.finished.connect(lambda codigo, _estado: al_terminar(codigo))
        p.start(sys.executable, argumentos)

    def _leer(self) -> None:
        trozo = bytes(self._proceso.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._salida += trozo
        self.texto.moveCursor(self.texto.textCursor().MoveOperation.End)
        self.texto.insertPlainText(trozo)
        self.texto.ensureCursorVisible()

    def lanzar(self) -> None:
        nodos = self.marcados()
        if not nodos:
            self.estado.setText("Marca algún test.")
            return
        self._ultimos = set(nodos)
        self.estado.setText(f"Pasando {len(nodos)} tests…")
        self._ejecutar(PYTEST[1:] + ["-q", "--tb=short", "-rfE", "--color=no", *nodos], self._tests_terminados)

    def _tests_terminados(self, codigo: int) -> None:
        self.btn_lanzar.setEnabled(True)
        lineas = self._salida.splitlines()
        resumen = next((l for l in reversed(lineas) if " in " in l and ("passed" in l or "failed" in l
                                                                        or "error" in l)), "")
        # El resultado sale del resumen de pytest (el código de salida puede no ser 0 aunque todo
        # pase, p. ej. si Qt se cierra mal al terminar el proceso).
        todo_bien = "passed" in resumen and "failed" not in resumen and "error" not in resumen
        nota = ""
        if todo_bien and codigo != 0:
            nota = f" (pytest terminó con código {codigo}, pero todos los tests han pasado)"
        codigo = 0 if todo_bien else (codigo or 1)
        # output.txt: lo justo para Claude (sin las líneas de progreso «....»)
        utiles = [l for l in lineas if l.strip() and not set(l.split("[")[0].strip()) <= set(".sxFE")]
        cabecera = [f"# Kapito · tests · {dt.datetime.now():%d/%m/%Y %H:%M}",
                    f"# Resultado: {'OK' if codigo == 0 else 'FALLOS'} ({resumen.strip('= ')})",
                    f"# Tests ({len(self._ultimos)}): " + ", ".join(sorted(self._ultimos)), ""]
        SALIDA.write_text("\n".join(cabecera + (utiles if codigo else [resumen])) + "\n", encoding="utf-8")
        cubre = all(s in self._ultimos or any(n.startswith(s + "::") for n in self._ultimos) for s in sugeridas())
        self._ultima_ok = codigo == 0
        self.btn_exe.setEnabled(self._ultima_ok and cubre)
        if codigo == 0:
            extra = "" if cubre else " Faltan sugeridos por pasar: el exe no se habilita."
            self.estado.setText(f"✔ Todo bien ({resumen.strip('= ')}).{extra}{nota}")
        else:
            self.estado.setText(f"✘ Hay fallos ({resumen.strip('= ')}). Pásale a Claude: {SALIDA}")

    # ------------------------------------------------------------ exe
    def _cerrar_kapito(self) -> bool:
        """Cierra Kapito para poder sobrescribir su exe: primero con normalidad (guarda su estado,
        cierra su Word y puede preguntar por cambios sin guardar); si no se cierra, se pregunta antes
        de forzarlo. Devuelve si ya no está abierto."""
        if QMessageBox.question(self, "Generar exe", "Kapito está abierto. ¿Cerrarlo para generar el exe?\n\n"
                                "Si tiene cambios sin guardar, te preguntará antes de cerrarse.") \
                != QMessageBox.StandardButton.Yes:
            return False
        self.estado.setText("Cerrando Kapito…")
        subprocess.run(["taskkill", "/IM", "Kapito*"], capture_output=True)
        if self._esperar_cierre(20):
            return True
        if QMessageBox.question(self, "Generar exe", "Kapito no se ha cerrado (¿está esperando una respuesta?).\n\n"
                                "¿Forzar el cierre? Se perderá lo que no esté guardado.") \
                != QMessageBox.StandardButton.Yes:
            return False
        subprocess.run(["taskkill", "/F", "/IM", "Kapito*"], capture_output=True)
        return self._esperar_cierre(10)

    def _esperar_cierre(self, segundos: float) -> bool:
        import time

        fin = time.time() + segundos
        while time.time() < fin:
            if not kapito_abierto():
                return True
            QApplication.processEvents()
            time.sleep(0.4)
        return not kapito_abierto()

    def generar_exe(self) -> None:
        if kapito_abierto() and not self._cerrar_kapito():
            self.estado.setText("Kapito sigue abierto: el exe se deja en exe\\nuevo.")
        destino = EXE / "nuevo" if kapito_abierto() else EXE
        self._destino = destino
        aviso = " (Kapito está abierto: se deja en exe\\nuevo)" if destino != EXE else ""
        self.estado.setText(f"Generando el exe{aviso}… (tarda un par de minutos)")
        self._ejecutar([str(RAIZ / "tools" / "build.py"), "--staging", "--destino", str(destino)], self._exe_terminado)

    def _exe_terminado(self, codigo: int) -> None:
        self.btn_lanzar.setEnabled(True)
        self.btn_exe.setEnabled(self._ultima_ok)
        if codigo == 0:
            self.estado.setText(f"✔ Exe generado en {self._destino}")
        else:
            SALIDA.write_text("# Kapito · generar exe: FALLO\n" + "\n".join(self._salida.splitlines()[-60:]) + "\n",
                              encoding="utf-8")
            self.estado.setText(f"✘ No se ha podido generar el exe. Detalle en {SALIDA}")


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    ventana = Lanzador()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
