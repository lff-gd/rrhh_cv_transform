"""Conversión Word -> PDF con Microsoft Word en segundo plano, para ver los .docx tal cual.

Se abre una instancia propia y oculta de Word (no toca los documentos que el
usuario tenga abiertos) en un hilo aparte, y se reutiliza mientras la app esté
abierta. Si no hay Word (o pywin32), ``disponible()`` es False y los .docx se
ven como texto.

Las peticiones se agrupan por clave («convertido», «plantilla»…): si llega una
nueva antes de empezar la anterior, la anterior se descarta.
"""

from __future__ import annotations

import atexit
import logging
import sys
from pathlib import Path

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication

FORMATO_PDF = 17          # wdExportFormatPDF
NO_GUARDAR = 0            # wdDoNotSaveChanges


def disponible() -> bool:
    if sys.platform != "win32" or QGuiApplication.platformName() == "offscreen":
        return False
    try:
        import pythoncom  # noqa: F401
        import win32com.client  # noqa: F401
    except ImportError:
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application"))
    except OSError:
        return False
    return True


# Procesos de Word que ha abierto Kapito. Si al salir siguen vivos (Kapito se cerró a mitad de
# una conversión, o falló algo), se cierran: nunca son documentos del usuario, sino el Word
# oculto propio (abierto con DispatchEx, con su propio proceso).
_WORD_PROPIOS: set[int] = set()


def _procesos_word() -> set[int]:
    try:
        import psutil
    except ImportError:
        return set()
    return {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "winword.exe"}


@atexit.register
def cerrar_words_propios() -> None:
    if not _WORD_PROPIOS:
        return
    try:
        import psutil
    except ImportError:
        return
    for pid in list(_WORD_PROPIOS):
        try:
            proceso = psutil.Process(pid)
            if (proceso.name() or "").lower() == "winword.exe":
                proceso.kill()
        except psutil.Error:
            pass
        _WORD_PROPIOS.discard(pid)


class _Trabajador(QObject):
    hecho = Signal(str, int, str, str)     # clave, número, pdf, error

    def __init__(self, vigentes: dict[str, int]) -> None:
        super().__init__()
        self._vigentes = vigentes
        self._word = None

    def _abrir_word(self):
        if self._word is None:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            antes = _procesos_word()
            self._word = win32com.client.DispatchEx("Word.Application")
            _WORD_PROPIOS.update(_procesos_word() - antes)   # el nuestro (para cerrarlo seguro al salir)
            self._word.Visible = False
            self._word.DisplayAlerts = 0
        return self._word

    @Slot(str, int, str, str)
    def convertir(self, clave: str, numero: int, docx: str, pdf: str) -> None:
        if self._vigentes.get(clave) != numero:
            return                                  # ya hay una petición más nueva
        error = None
        for _intento in range(2):
            try:
                self._exportar(docx, pdf)
                self.hecho.emit(clave, numero, pdf, "")
                return
            except Exception as e:  # noqa: BLE001 - Word puede fallar de muchas formas
                # Lo más común: el Word oculto se ha cerrado («servidor RPC no disponible»).
                # Se descarta esa instancia y se prueba una vez más con un Word nuevo.
                logging.warning("Word no ha podido convertir %s: %s", docx, e)
                error = e
                self._cerrar_word()
        self.hecho.emit(clave, numero, "", explicar_error(error))

    def _exportar(self, docx: str, pdf: str) -> None:
        word = self._abrir_word()
        documento = word.Documents.Open(docx, False, True, False)   # sin conversión, solo lectura, sin recientes
        try:
            documento.ExportAsFixedFormat(pdf, FORMATO_PDF)
        finally:
            documento.Close(NO_GUARDAR)

    def _cerrar_word(self) -> None:
        if self._word is not None:
            try:
                self._word.Quit(NO_GUARDAR)
            except Exception:  # noqa: BLE001 - puede que ya no exista
                pass
            cerrar_words_propios()                    # (por si Quit no ha podido)
            self._word = None
            import pythoncom
            pythoncom.CoUninitialize()

    @Slot()
    def cerrar(self) -> None:
        """Cierra el Word oculto (al salir de la app). Es un slot: se invoca desde otro hilo."""
        self._cerrar_word()


def explicar_error(error: Exception | None) -> str:
    """Mensaje comprensible a partir de un error de Word (COM)."""
    texto = str(error) if error else "error desconocido"
    if "RPC" in texto or "-2147023174" in texto or "-2147023170" in texto:
        return "Microsoft Word se ha cerrado o no responde. Vuelve a intentarlo en unos segundos."
    if "-2146823114" in texto:
        return "Word no encuentra el documento: puede que se haya movido o borrado."
    if "-2147352567" in texto:   # excepción dentro de Word: se muestra su descripción
        try:
            return f"Word: {error.args[2][2]}"
        except (AttributeError, IndexError, TypeError):
            pass
    return texto


class ConversorPdf(QObject):
    listo = Signal(str, object)       # clave, Path del PDF
    fallido = Signal(str, str)        # clave, mensaje
    _pedir = Signal(str, int, str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.activo = disponible()
        self._vigentes: dict[str, int] = {}
        self._hilo: QThread | None = None
        self._trabajador: _Trabajador | None = None

    def _arrancar(self) -> None:
        if self._hilo is not None:
            return
        self._hilo = QThread()
        self._hilo.setObjectName("word_a_pdf")
        self._trabajador = _Trabajador(self._vigentes)
        self._trabajador.moveToThread(self._hilo)
        self._pedir.connect(self._trabajador.convertir)
        self._trabajador.hecho.connect(self._hecho)
        self._hilo.start()

    def pedir(self, clave: str, docx: Path, pdf: Path) -> bool:
        """Pide convertir ``docx`` en ``pdf``. False si no hay Word."""
        if not self.activo:
            return False
        self._arrancar()
        numero = self._vigentes.get(clave, 0) + 1
        self._vigentes[clave] = numero
        # Word necesita rutas absolutas.
        self._pedir.emit(clave, numero, str(Path(docx).resolve()), str(Path(pdf).resolve()))
        return True

    def _hecho(self, clave: str, numero: int, pdf: str, error: str) -> None:
        if self._vigentes.get(clave) != numero:
            return
        if error:
            self.fallido.emit(clave, error)
        else:
            self.listo.emit(clave, Path(pdf))

    def cerrar(self) -> None:
        """Cierra Word y el hilo (al salir de la app)."""
        if self._hilo is None:
            return
        self._vigentes.clear()                       # (lo que esté en cola ya no se convierte)
        QMetaObject.invokeMethod(self._trabajador, "cerrar", Qt.ConnectionType.BlockingQueuedConnection)
        self._hilo.quit()
        self._hilo.wait(10000)
        self._hilo = None
        cerrar_words_propios()
