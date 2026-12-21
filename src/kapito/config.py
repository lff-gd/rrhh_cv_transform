"""Preferencias del usuario (se guardan con QSettings, en el registro de Windows)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QSettings, QStandardPaths

from cv_transform.reglas import cargar_reglas

from .espacios import KAPITO, RETENCION_POR_DEFECTO, RETENCIONES, ruta_reglas

NOMBRE_PLANTILLA = "Plantilla HI.docx"


def carpeta_app() -> Path:
    """Carpeta del ejecutable (congelado) o raíz del repositorio (desarrollo)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def buscar_plantilla() -> str:
    for candidata in (
        carpeta_app() / NOMBRE_PLANTILLA,
        carpeta_app() / "resources" / "docs" / NOMBRE_PLANTILLA,
        Path.cwd() / "resources" / "docs" / NOMBRE_PLANTILLA,
    ):
        if candidata.exists():
            return str(candidata)
    return ""


def carpeta_documentos() -> Path:
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(docs or Path.home()) / "Kapito"


class Configuracion:
    def __init__(self, settings: QSettings | None = None) -> None:
        self.s = settings or QSettings("HI Iberia", "Kapito")

    def _leer(self, clave: str, defecto: str = "") -> str:
        valor = self.s.value(clave, defecto)
        return str(valor) if valor is not None else defecto

    # Plantilla HI (.docx)
    @property
    def plantilla(self) -> str:
        valor = self._leer("plantilla")
        return valor if valor and Path(valor).exists() else buscar_plantilla()

    @plantilla.setter
    def plantilla(self, ruta: str) -> None:
        self.s.setValue("plantilla", ruta)

    # Fichero YAML de reglas propio ("" = reglas por defecto)
    @property
    def reglas(self) -> str:
        valor = self._leer("reglas")
        return valor if valor and Path(valor).exists() else ""

    @reglas.setter
    def reglas(self, ruta: str) -> None:
        self.s.setValue("reglas", ruta)

    # Raíz de los espacios de trabajo (Lectura, Trabajo, Kapito, Papelera)
    @property
    def raiz_espacios(self) -> str:
        return self._leer("espacios/raiz") or str(carpeta_documentos())

    @raiz_espacios.setter
    def raiz_espacios(self, ruta: str) -> None:
        self.s.setValue("espacios/raiz", ruta)

    # Tiempo que los documentos permanecen en la papelera (clave de RETENCIONES)
    @property
    def retencion_papelera(self) -> str:
        valor = self._leer("papelera/retencion", RETENCION_POR_DEFECTO)
        return valor if valor in RETENCIONES else RETENCION_POR_DEFECTO

    @retencion_papelera.setter
    def retencion_papelera(self, clave: str) -> None:
        if clave not in RETENCIONES:
            raise ValueError(f"Retención desconocida: {clave}")
        self.s.setValue("papelera/retencion", clave)

    @property
    def dias_papelera(self) -> int:
        return RETENCIONES[self.retencion_papelera][1]

    # Carpeta donde se guardan los Word generados (por defecto, el Espacio Kapito)
    @property
    def carpeta_salida(self) -> str:
        return self._leer("carpeta_salida") or str(Path(self.raiz_espacios) / KAPITO)

    @carpeta_salida.setter
    def carpeta_salida(self, ruta: str) -> None:
        self.s.setValue("carpeta_salida", ruta)

    # Última carpeta desde la que se abrieron CVs
    @property
    def ultima_carpeta(self) -> str:
        return self._leer("ultima_carpeta") or str(Path.home())

    @ultima_carpeta.setter
    def ultima_carpeta(self, ruta: str) -> None:
        self.s.setValue("ultima_carpeta", ruta)

    # Vista del Espacio de Lectura: explorador (por defecto) o dividida
    @property
    def lectura_dividida(self) -> bool:
        return self._leer("lectura/vista") == "dividida"

    @lectura_dividida.setter
    def lectura_dividida(self, dividida: bool) -> None:
        self.s.setValue("lectura/vista", "dividida" if dividida else "explorador")

    # Qué muestra el espacio (el ojo): "docs", "plantillas", "kapito" o "todo"
    @property
    def lectura_modo(self) -> str:
        return self._leer("lectura/modo") or "todo"

    @lectura_modo.setter
    def lectura_modo(self, modo: str) -> None:
        self.s.setValue("lectura/modo", modo)

    # Espacio de Trabajo: se ven "carpetas" o "ficheros"
    @property
    def lectura_tipo(self) -> str:
        return self._leer("lectura/tipo") or "carpetas"

    @lectura_tipo.setter
    def lectura_tipo(self, tipo: str) -> None:
        self.s.setValue("lectura/tipo", tipo)

    # Último día en que se avisó de los CVs a punto de caducar (una vez al día)
    @property
    def ultimo_aviso_caducidad(self) -> str:
        return self._leer("caducidad/ultimo_aviso")

    @ultimo_aviso_caducidad.setter
    def ultimo_aviso_caducidad(self, dia: str) -> None:
        self.s.setValue("caducidad/ultimo_aviso", dia)

    # Conversor: qué documentos se ven junto al convertido ("original", "plantilla")
    # Zonas de sección ajustadas a mano, por documento (solo coordenadas: ningún texto del CV)
    @staticmethod
    def _clave_zonas(ruta) -> str:
        import hashlib

        return "zonas/" + hashlib.sha1(str(Path(ruta).resolve()).lower().encode("utf-8")).hexdigest()

    def zonas(self, ruta) -> dict:
        import json

        try:
            return json.loads(self._leer(self._clave_zonas(ruta)) or "{}")
        except ValueError:
            return {}

    def poner_zonas(self, ruta, zonas: dict | None) -> None:
        import json

        if zonas:
            self.s.setValue(self._clave_zonas(ruta), json.dumps(zonas))
        else:
            self.s.remove(self._clave_zonas(ruta))

    def conversor_ver(self, que: str, defecto: bool = False) -> bool:
        valor = self._leer(f"conversor/ver_{que}")
        return defecto if valor in (None, "") else valor == "si"

    def poner_conversor_ver(self, que: str, ver: bool) -> None:
        self.s.setValue(f"conversor/ver_{que}", "si" if ver else "no")

    # Disposición de los bloques de la ventana (QMainWindow.saveState / saveGeometry)
    def _leer_bytes(self, clave: str) -> QByteArray | None:
        valor = self.s.value(clave)
        return valor if isinstance(valor, QByteArray) and not valor.isEmpty() else None

    @property
    def estado_ventana(self) -> QByteArray | None:
        return self._leer_bytes("ventana/estado")

    @estado_ventana.setter
    def estado_ventana(self, valor: QByteArray) -> None:
        self.s.setValue("ventana/estado", valor)

    @property
    def geometria_ventana(self) -> QByteArray | None:
        return self._leer_bytes("ventana/geometria")

    @geometria_ventana.setter
    def geometria_ventana(self, valor: QByteArray) -> None:
        self.s.setValue("ventana/geometria", valor)

    @property
    def grupos_bloques(self) -> str:
        """Qué bloques van en cada grupo (pestañas) de la ventana, en JSON."""
        return str(self.s.value("ventana/grupos", "") or "")

    @grupos_bloques.setter
    def grupos_bloques(self, valor: str) -> None:
        self.s.setValue("ventana/grupos", valor)

    def cargar_reglas(self, plantilla: str | Path | None = None) -> dict[str, Any]:
        """Reglas por defecto + fichero de reglas propio (si hay) + reglas de la plantilla.

        Sin ``plantilla`` se usa la elegida (Configuración / Conversor)."""
        plantilla = plantilla if plantilla is not None else self.plantilla
        propias = ruta_reglas(Path(plantilla)) if plantilla else None
        return cargar_reglas(self.reglas or None, propias if propias and propias.exists() else None)
