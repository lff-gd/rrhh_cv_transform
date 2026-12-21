"""Espacios de trabajo de Kapito, guardados como carpetas reales en disco.

    <raíz>/                      (por defecto Documentos\\Kapito)
      Lectura/                   la raíz que se ve en Kapito
        Candidatos/
          0001-Juan_Perez/       un candidato: ID de 4 cifras y nombre
            CV_….pdf|docx        sus CVs
            K_….docx             sus Word convertidos por Kapito
        Plantillas/              plantillas Word del formato HI; empiezan por «P_»
          P_x.docx               … y sus reglas, si tiene: P_x.reglas.yaml
        .candidatos.json         último ID de candidato usado
      .vinculos.json             de qué CV y plantilla sale cada convertido y cuándo caduca
      Papelera/                  documentos eliminados (se borran pasado un tiempo)
        papelera.json            índice: origen, fecha de eliminación, caducidad…
      .deshacer/                 lo que se deshace (para poder rehacerlo); dura una sesión

Los CVs y sus convertidos caducan a los 2 años de entrar en Kapito (ver
caducidad.py). La fecha de entrada es la de creación del fichero en el espacio:
no cambia al moverlo ni al editarlo.

Este módulo no depende de Qt: toda la lógica de ficheros se puede probar sola.
"""

from __future__ import annotations

import datetime as dt
import errno
import json
import logging
import os
import re
import shutil
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

EXTENSIONES_DOCUMENTO = (".pdf", ".docx")

LECTURA = "Lectura"
TRABAJO = "Trabajo"            # antiguo espacio de plantillas: se migra a Lectura/Plantillas
KAPITO = "Kapito"
PAPELERA = "Papelera"
DOCUMENTOS = "Documentos"      # antigua carpeta de los CVs: se migra a Candidatos
CANDIDATOS = "Candidatos"
PLANTILLAS = "Plantillas"
PREFIJO_CV = "CV_"
PREFIJO_PLANTILLA = "P_"
PREFIJO_CONVERTIDO = "K_"      # Word convertido por Kapito (vive junto a su CV)
SUFIJO_REGLAS = ".reglas.yaml"
FICHERO_CONTADOR = ".candidatos.json"   # último ID de candidato usado
FICHERO_MIGRACION = ".migracion.json"   # qué se movió en la migración a Candidatos
PATRON_CANDIDATO = re.compile(r"^(\d{4})-(.+)$")

# Tiempo que un documento permanece en la papelera antes de borrarse.
RETENCIONES: dict[str, tuple[str, int]] = {
    "dia": ("Un día", 1),
    "semana": ("Una semana", 7),
    "mes": ("Un mes", 30),
    "3meses": ("3 meses", 90),
    "6meses": ("6 meses", 180),
    "anio": ("Un año", 365),
}
RETENCION_POR_DEFECTO = "mes"          # 30 días

_CARACTERES_PROHIBIDOS = set('<>:"/\\|?*')
_NOMBRES_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                       *(f"lpt{i}" for i in range(1, 10))}


class ErrorEspacio(Exception):
    """Operación no válida (nombre incorrecto, carpeta existente…), con mensaje para el usuario."""


def es_documento(ruta: Path) -> bool:
    return ruta.is_file() and ruta.suffix.lower() in EXTENSIONES_DOCUMENTO and not ruta.name.startswith("~$")


def fecha_entrada(ruta: Path) -> dt.datetime | None:
    """Cuándo entró el fichero en el espacio: su fecha de creación (no cambia al moverlo ni editarlo)."""
    try:
        info = ruta.stat()
    except OSError:
        return None
    marca = getattr(info, "st_birthtime", None) or info.st_mtime
    return dt.datetime.fromtimestamp(marca)


def con_prefijo(nombre: str, prefijo: str) -> str:
    """'Juan.pdf' -> 'CV_Juan.pdf'; 'cv_juan.pdf' -> 'CV_juan.pdf' (el prefijo, siempre en mayúsculas)."""
    if nombre.upper().startswith(prefijo.upper()):
        return prefijo + nombre[len(prefijo):]
    return prefijo + nombre


def ruta_reglas(plantilla: Path) -> Path:
    """Fichero de reglas propio de una plantilla: P_x.docx -> P_x.reglas.yaml."""
    return plantilla.with_name(plantilla.stem + SUFIJO_REGLAS)


def _renombrar(origen: Path, destino: Path) -> None:
    """Mueve renombrando: o se mueve entero o no se toca.

    shutil.move, si Windows no deja renombrar (el fichero está abierto en Word), copia y
    luego intenta borrar el original; como tampoco puede, deja una copia suelta y falla.
    Aquí, si no se puede renombrar, se avisa sin dejar nada a medias. Solo entre unidades
    distintas (no se renombra) se copia."""
    try:
        os.rename(origen, destino)
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", None) != 17:   # 17: otra unidad
            raise
        shutil.move(str(origen), str(destino))


def _mover(origen: Path, destino: Path) -> Path:
    """Mueve un fichero o carpeta; una plantilla se lleva consigo su fichero de reglas."""
    reglas = ruta_reglas(origen) if origen.suffix.lower() == ".docx" else None
    _renombrar(origen, destino)
    if reglas is not None and reglas.exists():
        try:
            _renombrar(reglas, ruta_reglas(destino))
        except OSError as e:
            logging.warning("No se han podido mover las reglas %s: %s", reglas, e)
    return destino


def ruta_libre(destino: Path) -> Path:
    """'CV.pdf' -> 'CV (2).pdf' si ya existe."""
    if not destino.exists():
        return destino
    n = 2
    while True:
        candidata = destino.with_name(f"{destino.stem} ({n}){destino.suffix}")
        if not candidata.exists():
            return candidata
        n += 1


def validar_nombre_carpeta(nombre: str) -> str:
    return validar_nombre(nombre, "carpeta")


def validar_nombre(nombre: str, que: str = "carpeta") -> str:
    """Nombre válido de fichero o carpeta en Windows ('que' solo cambia los mensajes)."""
    nombre = nombre.strip().rstrip(".")
    if not nombre:
        raise ErrorEspacio(f"El nombre {'de la carpeta' if que == 'carpeta' else 'del documento'} "
                           "no puede estar vacío.")
    if any(c in _CARACTERES_PROHIBIDOS for c in nombre):
        raise ErrorEspacio('El nombre no puede contener estos caracteres: < > : " / \\ | ? *')
    if nombre.lower().split(".")[0] in _NOMBRES_RESERVADOS:
        raise ErrorEspacio(f"«{nombre}» es un nombre reservado de Windows.")
    if len(nombre) > 100:
        raise ErrorEspacio("El nombre es demasiado largo (máximo 100 caracteres).")
    return nombre


def _dentro_de(ruta: Path, raiz: Path) -> bool:
    try:
        ruta.resolve().relative_to(raiz.resolve())
        return True
    except ValueError:
        return False


# ================================================================ Lectura
@dataclass
class ResultadoAnadir:
    anadidos: list[Path]
    ignorados: list[Path]
    renombrados: int = 0          # copias a las que se ha puesto el prefijo CV_ / P_
    candidatos: list[Path] = field(default_factory=list)   # carpetas de candidato creadas


def base_candidato(nombre: str) -> str:
    """Nombre de carpeta de un candidato a partir de un texto o de un fichero:
    «CV_Juan Pérez.pdf» -> «Juan_Pérez»."""
    texto = nombre
    if Path(texto).suffix.lower() in EXTENSIONES_DOCUMENTO:
        texto = Path(texto).stem
    texto = PATRON_CANDIDATO.sub(r"\2", texto)                      # sin el ID, si lo trae
    texto = re.sub(r"^(cv|k)[\s_\-]+", "", texto, flags=re.IGNORECASE)
    texto = "".join("_" if c in _CARACTERES_PROHIBIDOS else c for c in texto)
    texto = re.sub(r"\s+", "_", texto.strip())
    texto = re.sub(r"_+", "_", texto).strip("._- ")
    return texto[:80] or "Candidato"


class EspacioLectura:
    """Raíz de Kapito con dos carpetas fijas:

    - Candidatos: una carpeta por candidato, «0001-Juan_Perez» (ID de 4 cifras, que sube
      y tras 9999 vuelve a 0000), con sus CVs («CV_…») y sus Word convertidos («K_…»).
      No hay más carpetas: se añaden y eliminan candidatos.
    - Plantillas: las plantillas Word («P_…») y sus reglas («P_x.reglas.yaml»)."""

    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz
        self.raiz.mkdir(parents=True, exist_ok=True)
        self.candidatos_raiz = raiz / CANDIDATOS
        self.plantillas = raiz / PLANTILLAS
        for r in self.raices:
            r.mkdir(exist_ok=True)
        self.migrados: dict[Path, Path] = self._migrar()

    @property
    def documentos_raiz(self) -> Path:
        """(Nombre anterior) la carpeta de los CVs: Candidatos."""
        return self.candidatos_raiz

    @property
    def raices(self) -> tuple[Path, Path]:
        return self.candidatos_raiz, self.plantillas

    def _comprobar(self, ruta: Path) -> Path:
        if not _dentro_de(ruta, self.raiz):
            raise ErrorEspacio(f"{ruta} no pertenece al espacio de Kapito.")
        return ruta

    def raiz_de(self, ruta: Path) -> Path | None:
        return next((r for r in self.raices if _dentro_de(ruta, r)), None)

    def es_plantilla(self, ruta: Path) -> bool:
        return self.raiz_de(ruta) == self.plantillas

    def es_convertido(self, ruta: Path) -> bool:
        """Word convertido por Kapito: en la carpeta de su candidato, con el prefijo «K_»."""
        return (self.raiz_de(ruta) == self.candidatos_raiz and ruta.suffix.lower() == ".docx"
                and ruta.name.upper().startswith(PREFIJO_CONVERTIDO))

    def es_cv(self, ruta: Path) -> bool:
        return self.raiz_de(ruta) == self.candidatos_raiz and not self.es_convertido(ruta)

    def prefijo_de(self, ruta: Path) -> str:
        if self.es_convertido(ruta):
            return PREFIJO_CONVERTIDO
        return PREFIJO_PLANTILLA if self.es_plantilla(ruta) else PREFIJO_CV

    # -------------------------------------------------------- candidatos
    def es_candidato(self, carpeta: Path) -> bool:
        """¿Es la carpeta de un candidato (dentro de Candidatos)?"""
        try:
            return carpeta.parent.resolve() == self.candidatos_raiz.resolve() and carpeta.is_dir()
        except OSError:
            return False

    def candidato_de(self, ruta: Path) -> Path | None:
        """Carpeta del candidato al que pertenece una ruta (documento o la propia carpeta)."""
        if not _dentro_de(ruta, self.candidatos_raiz):
            return None
        relativa = ruta.resolve().relative_to(self.candidatos_raiz.resolve())
        if not relativa.parts or (len(relativa.parts) == 1 and (
                ruta.is_file() or ruta.suffix.lower() in EXTENSIONES_DOCUMENTO)):
            return None                      # Candidatos, o un documento suelto en ella
        return self.candidatos_raiz / relativa.parts[0]

    def candidatos(self) -> list[Path]:
        return self.subcarpetas(self.candidatos_raiz)

    @staticmethod
    def id_de(carpeta: Path) -> str | None:
        m = PATRON_CANDIDATO.match(carpeta.name)
        return m.group(1) if m else None

    def _ruta_contador(self) -> Path:
        return self.raiz / FICHERO_CONTADOR

    def _siguiente_id(self) -> str:
        """Siguiente ID libre (4 cifras): sube de uno en uno y tras 9999 vuelve a 0000."""
        en_uso = {i for c in self.candidatos() if (i := self.id_de(c))}
        try:
            ultimo = int(json.loads(self._ruta_contador().read_text(encoding="utf-8"))["ultimo"])
        except (FileNotFoundError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            ultimo = max((int(i) for i in en_uso), default=0)
        for paso in range(1, 10001):
            n = (ultimo + paso) % 10000
            if f"{n:04d}" not in en_uso:
                self._ruta_contador().write_text(json.dumps({"ultimo": n}), encoding="utf-8")
                return f"{n:04d}"
        raise ErrorEspacio("No quedan IDs de candidato libres (hay 10.000 candidatos).")

    def nuevo_candidato(self, nombre: str) -> Path:
        """Crea la carpeta de un candidato nuevo: «<ID>-<Nombre>»."""
        carpeta = self.candidatos_raiz / f"{self._siguiente_id()}-{base_candidato(nombre)}"
        carpeta.mkdir(parents=True)
        return carpeta

    # ---------------------------------------------------------- migración
    def _migrar(self) -> dict[Path, Path]:
        """Deja el espacio con la forma actual (se puede llamar cada vez que se abre):

        - la antigua «Documentos» y lo suelto en la raíz pasan a Candidatos: cada carpeta,
          un candidato con todo lo suyo; cada CV suelto, su propio candidato (con sus K_);
        - en Candidatos solo hay carpetas de candidato «ID-Nombre», sin subcarpetas;
        - Plantillas no tiene subcarpetas; todo lleva su prefijo.

        Devuelve {ruta anterior: ruta nueva} de los documentos que cambian de sitio o nombre."""
        cambios: dict[Path, Path] = {}
        self.pendientes: list[Path] = []          # no se han podido mover (abiertos en otro programa)
        registro = self._leer_registro()

        def mover(origen: Path, carpeta: Path, prefijo: str | None = None) -> Path:
            nombre = origen.name
            if prefijo and es_documento(origen):
                nombre = con_prefijo(nombre, PREFIJO_CONVERTIDO if self._es_k(nombre) else prefijo)
            destino = carpeta / nombre
            if destino == origen:
                return origen
            try:
                final = _mover(origen, ruta_libre(destino))
            except OSError as e:                  # abierto en Word, etc.: se reintenta la próxima vez
                logging.warning("No se ha podido migrar %s: %s", origen, e)
                self.pendientes.append(origen)
                return origen
            previo = next((a for a, b in cambios.items() if b == origen), origen)
            cambios[previo] = final
            return final

        def vaciar_en(carpeta_origen: Path, candidato: Path) -> None:
            for f in sorted(p for p in carpeta_origen.rglob("*") if p.is_file() and not p.name.endswith(SUFIJO_REGLAS)):
                if es_documento(f):
                    mover(f, candidato, PREFIJO_CV)
            if not any(p.is_file() for p in carpeta_origen.rglob("*")):
                shutil.rmtree(carpeta_origen, ignore_errors=True)

        def repartir(elementos: list[Path]) -> None:
            carpetas = sorted((p for p in elementos if p.is_dir()), key=lambda p: p.name.lower())
            ficheros = [p for p in elementos if es_documento(p)]
            for c in carpetas:
                if any(es_documento(p) for p in c.rglob("*")):
                    # Si ya se empezó a migrar (y algo quedó a medias), al mismo candidato.
                    clave = self._clave_registro(c)
                    candidato = self.candidatos_raiz / registro["carpetas"].get(clave, "")
                    if clave not in registro["carpetas"] or not candidato.is_dir():
                        candidato = self.nuevo_candidato(c.name)
                        registro["carpetas"][clave] = candidato.name
                        self._guardar_registro(registro)
                    vaciar_en(c, candidato)
                elif not any(c.rglob("*")):
                    shutil.rmtree(c, ignore_errors=True)
            cvs = sorted((f for f in ficheros if not self._es_k(f.name)), key=lambda p: p.name.lower())
            destino_de: dict[str, Path] = {}
            for f in cvs:
                candidato = self.nuevo_candidato(f.name)
                if mover(f, candidato, PREFIJO_CV) == f:
                    candidato.rmdir()                 # no se ha podido mover: sin candidato vacío
                    continue
                destino_de[base_candidato(f.name).lower()] = candidato
            for k in sorted(f for f in ficheros if self._es_k(f.name)):
                # K_Ana (Plantilla HI).docx va con el CV de Ana; si no lo hay, candidato propio.
                base = base_candidato(re.sub(r"\s*\([^)]*\)$", "", Path(k.name).stem)).lower()
                candidato = destino_de.get(base) or self.nuevo_candidato(base)
                if mover(k, candidato) == k and not any(candidato.iterdir()):
                    candidato.rmdir()
                    continue
                destino_de.setdefault(base, candidato)

        antigua = self.raiz / DOCUMENTOS
        sueltos = [p for p in sorted(self.raiz.iterdir())
                   if p.name not in (CANDIDATOS, PLANTILLAS, DOCUMENTOS) and not p.name.startswith(".")]
        repartir(([*antigua.iterdir()] if antigua.is_dir() else []) + sueltos)
        if antigua.is_dir() and not any(p.is_file() for p in antigua.rglob("*")):
            shutil.rmtree(antigua, ignore_errors=True)
        # Candidatos: solo carpetas «ID-Nombre» y sin subcarpetas.
        repartir([p for p in self.candidatos_raiz.iterdir() if p.is_file()])
        for c in self.candidatos():
            if self.id_de(c) is None:
                nueva = self.nuevo_candidato(c.name)
                for f in [p for p in c.iterdir() if p.is_file()]:
                    mover(f, nueva)
                if c.exists():
                    vaciar_en(c, nueva)
                c = nueva
            for sub in [p for p in c.iterdir() if p.is_dir() and not p.name.startswith(".")]:
                vaciar_en(sub, c)
            for f in [p for p in c.iterdir() if es_documento(p)]:
                mover(f, c, PREFIJO_CV)
        # Plantillas: solo Word, sin subcarpetas, con P_.
        for doc in sorted(p for p in self.plantillas.rglob("*.docx") if es_documento(p)):
            mover(doc, self.plantillas, PREFIJO_PLANTILLA)
        for sub in [p for p in self.plantillas.iterdir() if p.is_dir() and not p.name.startswith(".")]:
            if not any(es_documento(p) for p in sub.rglob("*")):
                shutil.rmtree(sub, ignore_errors=True)
        hechos = {a: b for a, b in cambios.items() if a != b}
        if hechos:
            # Se recuerda qué pasó a dónde: los vínculos lo usan aunque la migración se haga en varias veces.
            registro["documentos"].update({self._clave_registro(a): self._clave_registro(b) for a, b in hechos.items()})
            self._guardar_registro(registro)
        return hechos

    # Registro de la migración (Lectura/.migracion.json): carpeta antigua -> candidato y
    # documento antiguo -> nuevo, por si la migración se hace en varias veces.
    def _clave_registro(self, ruta: Path) -> str:
        try:
            return ruta.resolve().relative_to(self.raiz.resolve()).as_posix()
        except ValueError:
            return ruta.as_posix()

    def _leer_registro(self) -> dict:
        try:
            datos = json.loads((self.raiz / FICHERO_MIGRACION).read_text(encoding="utf-8"))
            if isinstance(datos, dict):
                return {"carpetas": dict(datos.get("carpetas", {})), "documentos": dict(datos.get("documentos", {}))}
        except (FileNotFoundError, ValueError, TypeError):
            pass
        return {"carpetas": {}, "documentos": {}}

    def _guardar_registro(self, registro: dict) -> None:
        (self.raiz / FICHERO_MIGRACION).write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")

    def migrados_registrados(self) -> dict[Path, Path]:
        """Todo lo que se ha movido en migraciones (también en aperturas anteriores)."""
        return {self.raiz / a: self.raiz / b for a, b in self._leer_registro()["documentos"].items()}

    @staticmethod
    def _es_k(nombre: str) -> bool:
        return nombre.lower().endswith(".docx") and nombre.upper().startswith(PREFIJO_CONVERTIDO)

    def reubicar(self, ruta: Path) -> Path:
        """Carpeta válida para devolver algo que estaba en ``ruta`` (p. ej. al restaurarlo de la
        papelera desde una versión anterior): su candidato, otro con ese nombre, o uno nuevo."""
        if _dentro_de(ruta, self.plantillas):
            return self.plantillas
        candidato = self.candidato_de(ruta)
        if candidato is not None and candidato != self.candidatos_raiz:
            return candidato
        nombre = ruta.name
        antigua = self.raiz / DOCUMENTOS
        if _dentro_de(ruta, antigua):                      # Documentos/<carpeta>/…: esa carpeta es el candidato
            partes = ruta.resolve().relative_to(antigua.resolve()).parts
            nombre = partes[0] if len(partes) > 1 else nombre
        clave = base_candidato(nombre).lower()
        existente = next((c for c in self.candidatos() if base_candidato(c.name).lower() == clave), None)
        return existente or self.nuevo_candidato(nombre)

    # --------------------------------------------------------- carpetas
    def subcarpetas(self, carpeta: Path) -> list[Path]:
        return sorted((p for p in carpeta.iterdir() if p.is_dir() and not p.name.startswith(".")),
                      key=lambda p: p.name.lower())

    def documentos(self, carpeta: Path) -> list[Path]:
        """Documentos directamente dentro de la carpeta (sin subcarpetas)."""
        if not carpeta.is_dir():
            return []
        return sorted((p for p in carpeta.iterdir() if es_documento(p)), key=lambda p: p.name.lower())

    def documentos_cv(self) -> list[Path]:
        return sorted(p for p in self.candidatos_raiz.rglob("*") if es_documento(p) and not self.es_convertido(p))

    def convertidos(self) -> list[Path]:
        return sorted(p for p in self.candidatos_raiz.rglob("*") if es_documento(p) and self.es_convertido(p))

    def plantillas_disponibles(self) -> list[Path]:
        return sorted((p for p in self.plantillas.rglob("*.docx") if es_documento(p)),
                      key=lambda p: p.name.lower())

    def contar(self, carpeta: Path) -> int:
        """Documentos de la carpeta, incluidas sus subcarpetas."""
        if not carpeta.is_dir():
            return 0
        return sum(1 for p in carpeta.rglob("*") if es_documento(p))

    def crear_carpeta(self, padre: Path, nombre: str) -> Path:
        raise ErrorEspacio("En Kapito no se crean carpetas: añade un candidato (con su CV) y "
                           "Kapito le crea la suya.")

    def _es_fija(self, carpeta: Path) -> bool:
        return carpeta.resolve() in {self.raiz.resolve(), *(r.resolve() for r in self.raices)}

    def renombrar_carpeta(self, carpeta: Path, nombre: str) -> Path:
        """Renombra un candidato: cambia su nombre y conserva su ID."""
        self._comprobar(carpeta)
        if not self.es_candidato(carpeta):
            raise ErrorEspacio(f"«{carpeta.name}» es una carpeta fija: no se renombra.")
        validar_nombre_carpeta(nombre)
        ident = self.id_de(carpeta)
        nueva = carpeta.with_name(f"{ident}-{base_candidato(nombre)}" if ident else base_candidato(nombre))
        if nueva == carpeta:
            return carpeta
        if nueva.exists() and nueva.name.lower() != carpeta.name.lower():
            raise ErrorEspacio(f"Ya existe un candidato llamado «{nueva.name}».")
        carpeta.rename(nueva)
        return nueva

    def se_puede_eliminar(self, carpeta: Path) -> bool:
        return _dentro_de(carpeta, self.raiz) and self.es_candidato(carpeta)

    # ------------------------------------------------------- documentos
    def _copiar(self, origen: Path, final: Path) -> Path:
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(origen, final)
        reglas = ruta_reglas(origen)
        if self.es_plantilla(final) and reglas.exists():
            shutil.copy(reglas, ruta_reglas(final))
        return final

    def anadir(self, origenes: list[Path], destino: Path) -> ResultadoAnadir:
        """Copia documentos (o carpetas) al espacio. El original no se toca.

        - En Plantillas: solo Word, con el prefijo P_.
        - En la carpeta de un candidato: sus documentos (CV_, o K_ si ya lo traen).
        - En Candidatos o en la raíz: cada CV (o cada carpeta) es un candidato nuevo; en la
          raíz, un Word que empieza por «P_» va a Plantillas.
        La copia es un fichero nuevo: su fecha de entrada es el momento en que se añade."""
        self._comprobar(destino)
        resultado = ResultadoAnadir([], [])
        en_plantillas = self.es_plantilla(destino)
        candidato = self.candidato_de(destino)

        def copiar(doc: Path, carpeta: Path) -> None:
            prefijo = (PREFIJO_PLANTILLA if carpeta == self.plantillas
                       else PREFIJO_CONVERTIDO if self._es_k(doc.name) else PREFIJO_CV)
            nombre = con_prefijo(doc.name, prefijo)
            resultado.renombrados += nombre != doc.name
            resultado.anadidos.append(self._copiar(doc, ruta_libre(carpeta / nombre)))

        def nuevo(nombre: str) -> Path:
            carpeta = self.nuevo_candidato(nombre)
            resultado.candidatos.append(carpeta)
            return carpeta

        for origen in map(Path, origenes):
            docs = ([p for p in sorted(origen.rglob("*")) if es_documento(p)] if origen.is_dir()
                    else [origen] if es_documento(origen) else [])
            if origen.is_dir() and _dentro_de(destino, origen):
                docs = []                                   # una carpeta dentro de sí misma
            if en_plantillas or (candidato is None and destino == self.raiz and docs
                                 and all(self._es_plantilla_por_nombre(d) for d in docs)):
                words = [d for d in docs if d.suffix.lower() == ".docx"]
                for d in words:
                    copiar(d, self.plantillas)
                if not words:
                    resultado.ignorados.append(origen)      # las plantillas son siempre Word
                continue
            if not docs:
                resultado.ignorados.append(origen)
                continue
            if candidato is not None:
                for d in docs:
                    copiar(d, candidato)
            elif origen.is_dir():
                carpeta = nuevo(origen.name)
                for d in docs:
                    copiar(d, carpeta)
            else:
                copiar(origen, nuevo(origen.name))
        return resultado

    @staticmethod
    def _es_plantilla_por_nombre(doc: Path) -> bool:
        return doc.suffix.lower() == ".docx" and doc.name.upper().startswith(PREFIJO_PLANTILLA)

    def mover(self, documento: Path, carpeta: Path) -> Path:
        """Mueve un documento a otro candidato (los CVs y K_) o dentro de Plantillas."""
        self._comprobar(documento)
        self._comprobar(carpeta)
        if documento.is_dir():
            raise ErrorEspacio("Los candidatos no se mueven: mueve sus documentos a otro candidato.")
        if self.raiz_de(carpeta) != self.raiz_de(documento):
            raise ErrorEspacio("Un documento no puede pasar de «Candidatos» a «Plantillas» ni al revés.")
        destino = self.plantillas if self.es_plantilla(carpeta) else self.candidato_de(carpeta)
        if destino is None or destino == self.candidatos_raiz:
            raise ErrorEspacio("Suelta el documento en la carpeta de un candidato.")
        if documento.parent.resolve() == destino.resolve():
            return documento
        return _mover(documento, ruta_libre(destino / documento.name))

    def renombrar(self, ruta: Path, nombre: str) -> Path:
        """Renombra un documento (conserva su extensión y su prefijo) o un candidato (conserva su ID)."""
        if ruta.is_dir():
            return self.renombrar_carpeta(ruta, nombre)
        self._comprobar(ruta)
        nombre = validar_nombre(nombre, "documento")
        if Path(nombre).suffix.lower() != ruta.suffix.lower():
            nombre += ruta.suffix
        if self.raiz_de(ruta) is not None:
            nombre = con_prefijo(nombre, self.prefijo_de(ruta))
        nueva = ruta.with_name(nombre)
        if nueva == ruta:
            return ruta
        if nueva.exists() and nueva.name.lower() != ruta.name.lower():
            raise ErrorEspacio(f"Ya existe un documento llamado «{nueva.name}».")
        return _mover(ruta, nueva)

    def trasladar(self, origen: Path, destino: Path) -> Path:
        """Mueve un documento o carpeta a una ruta concreta (o a una libre parecida).

        Sirve para deshacer y rehacer: devolver algo exactamente a donde estaba."""
        self._comprobar(origen)
        self._comprobar(destino)
        if not origen.exists():
            raise ErrorEspacio(f"«{origen.name}» ya no existe.")
        if origen.is_dir() and _dentro_de(destino, origen):
            raise ErrorEspacio("No se puede mover una carpeta dentro de sí misma.")
        final = ruta_libre(destino)
        final.parent.mkdir(parents=True, exist_ok=True)
        return _mover(origen, final)


# =============================================================== Papelera
@dataclass
class EntradaPapelera:
    id: str
    nombre: str              # nombre original del fichero
    origen: str              # carpeta de origen, relativa a la raíz de los espacios
    eliminado: str           # fecha ISO en que se envió a la papelera
    fichero: str             # nombre del fichero dentro de Papelera/
    expira: str = ""         # fecha ISO en que caduca (CVs y sus convertidos: 2 años desde su entrada)
    por_expirar: bool = False   # retirado por caducar: no se puede restaurar, solo eliminar
    reglas: str = ""         # fichero de reglas de una plantilla, guardado junto a ella

    @property
    def fecha_eliminado(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.eliminado)

    @property
    def fecha_expira(self) -> dt.datetime | None:
        return dt.datetime.fromisoformat(self.expira) if self.expira else None

    def caduca(self, dias: int) -> dt.datetime:
        """Cuándo se borra definitivamente con una retención de ``dias`` días (o al caducar, si es antes)."""
        limite = self.fecha_expira
        if self.por_expirar and limite is not None:
            return limite
        retencion = self.fecha_eliminado + dt.timedelta(days=dias)
        return min(retencion, limite) if limite is not None else retencion


class Papelera:
    INDICE = "papelera.json"

    def __init__(self, carpeta: Path, raiz_espacios: Path,
                 caducidad: Callable[[Path], dt.datetime | None] | None = None,
                 reubicar: Callable[[Path], Path] | None = None) -> None:
        self.carpeta = carpeta
        self.raiz_espacios = raiz_espacios
        self.caducidad = caducidad          # fecha de caducidad de un documento (o None)
        self.reubicar = reubicar            # carpeta válida para devolver algo de una versión anterior
        self.carpeta.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ índice
    @property
    def _ruta_indice(self) -> Path:
        return self.carpeta / self.INDICE

    def _leer(self) -> list[EntradaPapelera]:
        try:
            datos = json.loads(self._ruta_indice.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            datos = []
        entradas = []
        for d in datos:
            try:
                e = EntradaPapelera(**d)
            except TypeError:
                continue
            if (self.carpeta / e.fichero).exists():  # descarta entradas sin fichero
                entradas.append(e)
        return entradas

    def _guardar(self, entradas: list[EntradaPapelera]) -> None:
        temporal = self._ruta_indice.with_suffix(".tmp")
        temporal.write_text(json.dumps([asdict(e) for e in entradas], ensure_ascii=False, indent=1),
                            encoding="utf-8")
        os.replace(temporal, self._ruta_indice)

    def entradas(self) -> list[EntradaPapelera]:
        return sorted(self._leer(), key=lambda e: e.eliminado, reverse=True)

    def por_expirar(self) -> list[EntradaPapelera]:
        return [e for e in self.entradas() if e.por_expirar]

    def __len__(self) -> int:
        return len(self._leer())

    def _borrar_ficheros(self, e: EntradaPapelera) -> None:
        (self.carpeta / e.fichero).unlink(missing_ok=True)
        if e.reglas:
            (self.carpeta / e.reglas).unlink(missing_ok=True)

    # ----------------------------------------------------------- acciones
    def enviar(self, documentos: list[Path], ahora: dt.datetime | None = None, *, por_expirar: bool = False,
               expiran: dict[Path, dt.datetime] | None = None, tolerante: bool = False) -> list[EntradaPapelera]:
        """Mueve documentos a la papelera. Lo que se mueve queda siempre registrado; si uno falla
        (p. ej. abierto en otro programa), con ``tolerante`` se salta y si no, se lanza el error al final."""
        ahora = ahora or dt.datetime.now()
        entradas = self._leer()
        nuevas = []
        fallo: OSError | None = None
        for doc in documentos:
            doc = Path(doc)
            if not doc.is_file():
                continue
            try:
                origen = doc.parent.resolve().relative_to(self.raiz_espacios.resolve()).as_posix()
            except ValueError:
                origen = str(doc.parent)
            expira = (expiran or {}).get(doc) or (self.caducidad(doc) if self.caducidad else None)
            ident = uuid.uuid4().hex[:12]
            fichero = f"{ident}__{doc.name}"
            reglas = ruta_reglas(doc)
            nombre_reglas = ""
            try:
                _renombrar(doc, self.carpeta / fichero)
            except OSError as e:
                fallo = fallo or e
                (self.carpeta / fichero).unlink(missing_ok=True)   # copia a medias entre unidades
                continue
            if doc.suffix.lower() == ".docx" and reglas.exists():
                nombre_reglas = f"{ident}__{reglas.name}"
                _renombrar(reglas, self.carpeta / nombre_reglas)
            e = EntradaPapelera(ident, doc.name, origen, ahora.isoformat(timespec="seconds"), fichero,
                                expira.isoformat(timespec="seconds") if expira else "", por_expirar,
                                nombre_reglas)
            entradas.append(e)
            nuevas.append(e)
        self._guardar(entradas)
        if fallo is not None and not tolerante:
            raise fallo
        return nuevas

    def enviar_carpeta(self, carpeta: Path, ahora: dt.datetime | None = None) -> int:
        """Envía todos los documentos de la carpeta (y subcarpetas) y la elimina."""
        return len(self.retirar_carpeta(carpeta, ahora))

    def retirar_carpeta(self, carpeta: Path, ahora: dt.datetime | None = None) -> list[EntradaPapelera]:
        """Como enviar_carpeta, pero devuelve las entradas (para poder deshacerlo)."""
        docs = [p for p in carpeta.rglob("*") if es_documento(p)]
        entradas = self.enviar(docs, ahora)
        shutil.rmtree(carpeta, ignore_errors=True)
        return entradas

    def restaurar(self, ident: str, ahora: dt.datetime | None = None) -> Path:
        entradas = self._leer()
        e = next((x for x in entradas if x.id == ident), None)
        if e is None:
            raise ErrorEspacio("Ese documento ya no está en la papelera.")
        if e.por_expirar:
            raise ErrorEspacio(f"«{e.nombre}» está «Por expirar»: ha llegado a su límite de 2 años y no se "
                               "puede recuperar, solo eliminar.")
        if e.fecha_expira is not None and e.fecha_expira <= (ahora or dt.datetime.now()):
            raise ErrorEspacio(f"«{e.nombre}» ha caducado (2 años) y no se puede recuperar.")
        origen = Path(e.origen)
        carpeta = origen if origen.is_absolute() else self.raiz_espacios / origen
        if self.reubicar is not None:
            carpeta = self.reubicar(carpeta / e.nombre)
        carpeta.mkdir(parents=True, exist_ok=True)
        final = ruta_libre(carpeta / e.nombre)
        _renombrar(self.carpeta / e.fichero, final)
        if e.reglas and (self.carpeta / e.reglas).exists():
            _renombrar(self.carpeta / e.reglas, ruta_reglas(final))
        self._guardar([x for x in entradas if x.id != ident])
        return final

    def eliminar(self, ident: str) -> None:
        """Borra definitivamente un documento de la papelera."""
        entradas = self._leer()
        for e in entradas:
            if e.id == ident:
                self._borrar_ficheros(e)
        self._guardar([x for x in entradas if x.id != ident])

    def vaciar(self) -> int:
        entradas = self._leer()
        for e in entradas:
            self._borrar_ficheros(e)
        self._guardar([])
        return len(entradas)

    def purgar(self, dias: int, ahora: dt.datetime | None = None) -> int:
        """Borra definitivamente lo que lleve en la papelera más de ``dias`` días y lo ya caducado."""
        ahora = ahora or dt.datetime.now()
        entradas = self._leer()
        quedan, borrados = [], 0
        for e in entradas:
            if e.caduca(dias) <= ahora:
                self._borrar_ficheros(e)
                borrados += 1
            else:
                quedan.append(e)
        if borrados:
            self._guardar(quedan)
        return borrados


# ================================================================ vínculos
@dataclass
class Vinculo:
    convertido: Path               # Word convertido (junto a su CV)
    cv: Path | None                # CV del que sale
    expira: dt.datetime | None     # caduca con su CV
    plantilla: str = ""            # plantilla con la que se convirtió (nombre)


class Vinculos:
    """Qué CV y plantilla originan cada Word convertido, y cuándo caduca (<raíz>/.vinculos.json)."""

    FICHERO = ".vinculos.json"

    def __init__(self, raiz_espacios: Path) -> None:
        self.raiz = raiz_espacios

    @property
    def _ruta(self) -> Path:
        return self.raiz / self.FICHERO

    def _leer(self) -> dict[str, dict[str, str]]:
        try:
            datos = json.loads(self._ruta.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        return datos if isinstance(datos, dict) else {}

    def _guardar(self, datos: dict[str, dict[str, str]]) -> None:
        self.raiz.mkdir(parents=True, exist_ok=True)
        temporal = self._ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporal, self._ruta)

    def _relativa(self, ruta: Path) -> str:
        try:
            return Path(ruta).resolve().relative_to(self.raiz.resolve()).as_posix()
        except ValueError:
            return str(ruta)

    def registrar(self, convertido: Path, cv: Path | None, expira: dt.datetime | None,
                  plantilla: str = "") -> None:
        datos = self._leer()
        datos[self._relativa(convertido)] = {
            "cv": self._relativa(cv) if cv else "", "plantilla": plantilla,
            "expira": expira.isoformat(timespec="seconds") if expira else ""}
        self._guardar(datos)

    def quitar(self, convertido: Path) -> None:
        datos = self._leer()
        if datos.pop(self._relativa(convertido), None) is not None:
            self._guardar(datos)

    def todos(self) -> list[Vinculo]:
        vinculos = []
        for clave, v in self._leer().items():
            cv, expira = v.get("cv"), v.get("expira")
            vinculos.append(Vinculo(self.raiz / clave, (self.raiz / cv) if cv else None,
                                    dt.datetime.fromisoformat(expira) if expira else None,
                                    v.get("plantilla", "")))
        return vinculos

    def de_convertido(self, convertido: Path) -> Vinculo | None:
        return next((v for v in self.todos() if v.convertido.resolve() == Path(convertido).resolve()), None)

    def convertidos_de(self, cv: Path) -> list[Path]:
        objetivo = Path(cv).resolve()
        return [v.convertido for v in self.todos() if v.cv is not None and v.cv.resolve() == objetivo]

    def mover(self, movidos: dict[Path, Path]) -> None:
        """Actualiza los vínculos cuando un CV o un convertido se mueve o se renombra."""
        if not movidos:
            return
        datos = self._leer()
        nuevos = {self._relativa(a): self._relativa(b) for a, b in movidos.items()}
        cambiado = False
        for clave in list(datos):
            if clave in nuevos:
                datos[nuevos[clave]] = datos.pop(clave)
                cambiado = True
        for v in datos.values():
            if v.get("cv") in nuevos:
                v["cv"] = nuevos[v["cv"]]
                cambiado = True
        if cambiado:
            self._guardar(datos)

    mover_cv = mover

    def limpiar(self, ahora: dt.datetime | None = None) -> None:
        """Olvida los vínculos de convertidos que ya no existen y ya han caducado
        (uno en la papelera conserva el suyo por si se restaura)."""
        ahora = ahora or dt.datetime.now()
        datos = self._leer()
        vivos = {k: v for k, v in datos.items()
                 if (self.raiz / k).exists() or (v.get("expira") and dt.datetime.fromisoformat(v["expira"]) > ahora)}
        if len(vivos) != len(datos):
            self._guardar(vivos)


def nombre_convertido(cv: Path, plantilla: Path | str | None = None) -> str:
    """CV_Ana.pdf -> «K_Ana.docx» (sin el nombre de la plantilla; ``plantilla`` se ignora)."""
    base = cv.stem[len(PREFIJO_CV):] if cv.stem.upper().startswith(PREFIJO_CV) else cv.stem
    return PREFIJO_CONVERTIDO + base + ".docx"


# ================================================================ conjunto
class Apartado:
    """Carpeta oculta donde se guardan las copias que se deshacen, por si se rehacen.

    Lo de sesiones anteriores (más de un día) se borra al arrancar: el historial
    de deshacer solo dura lo que la sesión."""

    def __init__(self, carpeta: Path) -> None:
        self.carpeta = carpeta / f"{os.getpid()}_{uuid.uuid4().hex[:6]}"
        limite = dt.datetime.now().timestamp() - 24 * 3600
        if carpeta.is_dir():
            for vieja in carpeta.iterdir():
                try:
                    if vieja.stat().st_mtime < limite:
                        shutil.rmtree(vieja, ignore_errors=True)
                except OSError:
                    pass

    def apartar(self, ruta: Path) -> Path:
        destino = self.carpeta / uuid.uuid4().hex[:10] / ruta.name
        destino.parent.mkdir(parents=True, exist_ok=True)
        return _mover(ruta, destino)

    def recuperar(self, apartado: Path, destino: Path) -> Path:
        final = ruta_libre(destino)
        final.parent.mkdir(parents=True, exist_ok=True)
        _mover(apartado, final)
        shutil.rmtree(apartado.parent, ignore_errors=True)
        return final


@dataclass
class Migracion:
    """Lo que se ha reorganizado al abrir unos espacios de una versión anterior."""
    documentos: dict[Path, Path] = field(default_factory=dict)
    plantillas: list[Path] = field(default_factory=list)
    convertidos: list[Path] = field(default_factory=list)


class Espacios:
    def __init__(self, raiz: str | Path) -> None:
        self.raiz = Path(raiz)
        self.lectura = EspacioLectura(self.raiz / LECTURA)
        self.vinculos = Vinculos(self.raiz)
        self.vinculos.mover(self.lectura.migrados_registrados())
        self._reparar_vinculos()
        self.papelera = Papelera(self.raiz / PAPELERA, self.raiz, self.expira, self.lectura.reubicar)
        self.apartado = Apartado(self.raiz / ".deshacer")
        self.migracion = Migracion(dict(self.lectura.migrados), self._migrar_trabajo())
        self.migracion.convertidos = self._migrar_kapito()

    def _reparar_vinculos(self) -> None:
        """Un convertido cuyo CV ya no está donde dice su vínculo (p. ej. «Documentos/Ana/CV_x.pdf»
        de antes de Candidatos) se vuelve a unir a su CV: el del mismo nombre en un candidato
        que se llame como aquella carpeta (o, si no, en su mismo candidato)."""
        datos = self.vinculos._leer()
        cambiado = False
        for v in datos.values():
            antiguo = Path(v.get("cv") or "")
            if not v.get("cv") or (self.raiz / antiguo).exists():
                continue
            carpeta = base_candidato(antiguo.parent.name).lower()
            opciones = [c / antiguo.name for c in self.lectura.candidatos()
                        if base_candidato(c.name).lower() == carpeta and (c / antiguo.name).is_file()]
            if len(opciones) == 1:
                v["cv"] = self.vinculos._relativa(opciones[0])
                cambiado = True
        if cambiado:
            self.vinculos._guardar(datos)

    def _migrar_kapito(self) -> list[Path]:
        """Los Word del antiguo Espacio Kapito pasan junto a su CV (o a Documentos), con el prefijo K_."""
        kapito = self.raiz / KAPITO
        if not kapito.is_dir():
            return []
        try:
            antiguos = json.loads((kapito / ".vinculos.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            antiguos = {}
        movidos = []
        for p in sorted(kapito.rglob("*.docx")):
            if not es_documento(p):
                continue
            v = antiguos.get(p.relative_to(kapito).as_posix(), {}) if isinstance(antiguos, dict) else {}
            cv = self.raiz / v["cv"] if v.get("cv") else None
            if cv is not None and not cv.exists():
                cv = self.lectura.migrados.get(cv)          # el CV también se ha migrado
            carpeta = (cv.parent if cv is not None and cv.exists()
                       else self.lectura.nuevo_candidato(p.name))
            base = p.name[len(PREFIJO_CV):] if p.name.upper().startswith(PREFIJO_CV) else p.name
            nuevo = _mover(p, ruta_libre(carpeta / con_prefijo(base, PREFIJO_CONVERTIDO)))
            expira = dt.datetime.fromisoformat(v["expira"]) if v.get("expira") else None
            self.vinculos.registrar(nuevo, cv, expira)
            movidos.append(nuevo)
        (kapito / ".vinculos.json").unlink(missing_ok=True)
        if not any(kapito.rglob("*")):
            shutil.rmtree(kapito, ignore_errors=True)
        return movidos

    def _migrar_trabajo(self) -> list[Path]:
        """Las plantillas del antiguo Espacio de Trabajo pasan a Lectura › Plantillas."""
        trabajo = self.raiz / TRABAJO
        if not trabajo.is_dir():
            return []
        movidas = []
        for p in sorted(trabajo.rglob("*.docx")):
            if es_documento(p):
                movidas.append(_mover(p, ruta_libre(self.lectura.plantillas
                                                    / con_prefijo(p.name, PREFIJO_PLANTILLA))))
        if not any(trabajo.rglob("*")):
            shutil.rmtree(trabajo, ignore_errors=True)
        return movidas

    def expira(self, ruta: Path) -> dt.datetime | None:
        """Cuándo caduca un documento: CVs a los 2 años de entrar; convertidos, con su CV."""
        from .caducidad import fecha_caducidad   # (evita la importación circular)

        if self.lectura.es_convertido(ruta):
            vinculo = self.vinculos.de_convertido(ruta)
            if vinculo is not None:
                return vinculo.expira
            from .referencias import leer_referencias   # sin vínculo: lo que dice el propio Word
            referencias = leer_referencias(ruta)
            return referencias.expira if referencias else None
        if self.lectura.es_cv(ruta):
            entrada = fecha_entrada(ruta)
            return fecha_caducidad(entrada) if entrada else None
        return None
