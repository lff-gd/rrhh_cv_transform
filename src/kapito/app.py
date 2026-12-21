"""Punto de entrada de la aplicación de escritorio."""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from .versionado import APP_NOMBRE, version_actual


def _configurar_log() -> Path:
    carpeta = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
                   or Path.home() / f".{APP_NOMBRE.lower()}")
    carpeta.mkdir(parents=True, exist_ok=True)
    fichero = carpeta / "kapito.log"
    logging.basicConfig(filename=fichero, level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    return fichero


def _instalar_gestor_errores(fichero_log: Path) -> None:
    """Un error inesperado se registra y se muestra, en vez de cerrar la app sin aviso."""

    def gestor(tipo, valor, tb):
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        logging.error("Error no controlado:\n%s", texto)
        if QApplication.instance():
            QMessageBox.critical(None, APP_NOMBRE,
                                 f"Se ha producido un error inesperado:\n\n{valor}\n\n"
                                 f"Detalles en:\n{fichero_log}")

    sys.excepthook = gestor


def _traducir_qt(app) -> None:
    """Botones y diálogos estándar de Qt (Cerrar, Cancelar, Sí…) en español."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    carpeta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for nombre in ("qtbase", "qt"):
        traductor = QTranslator(app)
        if traductor.load(QLocale("es_ES"), nombre, "_", carpeta):
            app.installTranslator(traductor)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setOrganizationName("HI Iberia")
    app.setApplicationName(APP_NOMBRE)
    app.setApplicationVersion(str(version_actual()))
    app.setStyle("Fusion")
    _traducir_qt(app)
    _instalar_gestor_errores(_configurar_log())

    from .ui.marca import aplicar_marca
    from .ui.ventana import VentanaPrincipal

    coloreador = aplicar_marca(app)  # noqa: F841 (icono y barras de título azul hielo)

    ventana = VentanaPrincipal()
    ventana.show()
    # Ficheros pasados por línea de comandos o con «Abrir con…».
    if len(argv) > 1:
        ventana.anadir_documentos(argv[1:])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
