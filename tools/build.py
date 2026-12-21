"""Genera el ejecutable de Kapito con PyInstaller.

    python tools/build.py              # última versión PROD (etiqueta v0.Y.0) -> exe/Kapito_0.Y.0.exe
    python tools/build.py --staging    # árbol de trabajo actual -> exe/Kapito_0.Y.X-staging.exe

La build de distribución se hace SIEMPRE desde la última etiqueta prod, en una
copia aislada (git worktree), de modo que cambios en curso o versiones staging
nunca acaban en el ejecutable que se reparte.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETA_EXE = RAIZ / "exe"
# Ficheros (o carpetas) que no son código y deben ir dentro del ejecutable (rutas desde la raíz).
FICHEROS_DATOS = ["src/cv_transform/reglas_por_defecto.yaml", "src/kapito/recursos"]
ICONO = "resources/branding/kapito.ico"   # icono del .exe (se genera con tools/marca.py)
sys.path.insert(0, str(RAIZ / "src"))

from kapito.versionado import APP_NOMBRE, Version, ultima_prod  # noqa: E402

PLANTILLA_VERSION = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers=({v0}, {v1}, {v2}, 0), prodvers=({v0}, {v1}, {v2}, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040A04B0', [
      StringStruct('CompanyName', 'HI Iberia'),
      StringStruct('FileDescription', '{app} - Transformación de CVs al formato HI'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', '{app}'),
      StringStruct('OriginalFilename', '{nombre}.exe'),
      StringStruct('ProductName', '{app}'),
      StringStruct('ProductVersion', '{version} ({entorno})')])]),
    VarFileInfo([VarStruct('Translation', [0x040A, 1200])])
  ]
)
"""


def git(*args: str, cwd: Path = RAIZ) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} falló:\n{r.stderr.strip()}")
    return r.stdout.strip()


def version_en(fuente: Path) -> Version:
    texto = (fuente / "src" / "kapito" / "version.py").read_text(encoding="utf-8")
    return Version.parse(re.search(r'__version__\s*=\s*"([^"]+)"', texto).group(1))


def compilar(fuente: Path, version: Version, destino: Path = CARPETA_EXE) -> Path:
    nombre = version.nombre_ejecutable
    trabajo = RAIZ / "build" / nombre
    trabajo.mkdir(parents=True, exist_ok=True)
    fichero_version = trabajo / "version_info.txt"
    fichero_version.write_text(PLANTILLA_VERSION.format(
        v0=version.mayor, v1=version.y, v2=version.x, version=version, entorno=version.entorno,
        app=APP_NOMBRE, nombre=nombre), encoding="utf-8")

    # Una versión prod antigua puede no tener todos los datos actuales (p. ej. la marca).
    datos = [f for f in FICHEROS_DATOS if (fuente / f).exists()]
    comando = [
        sys.executable, "-m", "PyInstaller",
        str(fuente / "tools" / "kapito_main.py"),
        "--name", nombre,
        "--onefile", "--windowed", "--noconfirm", "--clean",
        "--paths", str(fuente / "src"),
        # Ficheros de datos del motor (p. ej. reglas_por_defecto.yaml). Se añaden de
        # forma explícita: --collect-data no los encuentra al estar el paquete en src/.
        *[a for f in datos
          for a in ("--add-data", f"{fuente / f}{os.pathsep}{_destino_datos(fuente, f)}")],
        *(["--icon", str(fuente / ICONO)] if (fuente / ICONO).exists() else []),
        "--exclude-module", "tkinter",
        "--version-file", str(fichero_version),
        "--distpath", str(destino),
        "--workpath", str(trabajo),
        "--specpath", str(trabajo),
    ]
    print("Ejecutando PyInstaller…")
    r = subprocess.run(comando, cwd=fuente)
    if r.returncode != 0:
        raise SystemExit("PyInstaller ha fallado.")
    exe = destino / f"{nombre}.exe"
    comprobar_contenido(exe, _esperados(fuente, datos))
    return exe


def _destino_datos(fuente: Path, f: str) -> str:
    """Carpeta dentro del ejecutable: la misma ruta relativa a src/ (una carpeta se copia entera)."""
    relativa = Path(f).relative_to("src")
    return (relativa if (fuente / f).is_dir() else relativa.parent).as_posix()


def _esperados(fuente: Path, datos: list[str]) -> list[str]:
    """Rutas (relativas a src/) que deben estar dentro del ejecutable."""
    esperados = []
    for f in datos:
        if (fuente / f).is_dir():
            esperados += [p.relative_to(fuente / "src").as_posix()
                          for p in sorted((fuente / f).rglob("*")) if p.is_file()]
        else:
            esperados.append(Path(f).relative_to("src").as_posix())
    return esperados


def comprobar_contenido(exe: Path, esperados: list[str]) -> None:
    """Falla si al ejecutable le falta algún fichero de datos imprescindible."""
    from PyInstaller.archive.readers import CArchiveReader

    contenido = {k.replace("\\", "/") for k in CArchiveReader(str(exe)).toc}
    faltan = [f for f in esperados if f not in contenido]
    if faltan:
        exe.unlink(missing_ok=True)
        raise SystemExit(f"El ejecutable no incluye: {', '.join(faltan)}. Build descartada.")
    print(f"Contenido verificado: {len(esperados)} fichero(s) de datos")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Genera el ejecutable de Kapito.")
    ap.add_argument("--staging", action="store_true",
                    help="Compilar el árbol de trabajo actual (versión de prueba) en vez de la última prod")
    ap.add_argument("--destino", type=Path, default=CARPETA_EXE,
                    help=f"Carpeta donde dejar el ejecutable (por defecto {CARPETA_EXE.name}/)")
    args = ap.parse_args()
    destino = args.destino.resolve()

    if args.staging:
        version = version_en(RAIZ)
        if git("status", "--porcelain"):
            print("Aviso: hay cambios sin commitear; se incluyen en esta build de prueba.")
        print(f"Build STAGING de {APP_NOMBRE} {version}")
        exe = compilar(RAIZ, version, destino)
    else:
        version = ultima_prod(git("tag", "--list", "v*").split())
        if version is None:
            raise SystemExit(
                "Todavía no hay ninguna versión prod (etiqueta v0.Y.0).\n"
                "Publica una con:  python tools/release.py prod\n"
                "o compila la versión de prueba con:  python tools/build.py --staging")
        print(f"Build PROD de {APP_NOMBRE} {version} (etiqueta {version.etiqueta})")
        copia = Path(tempfile.mkdtemp(prefix="kapito_build_"))
        try:
            git("worktree", "add", "--detach", str(copia), version.etiqueta)
            if version_en(copia) != version:
                raise SystemExit(f"La etiqueta {version.etiqueta} no contiene la versión {version} en version.py")
            exe = compilar(copia, version, destino)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(copia)], cwd=RAIZ,
                           capture_output=True)
            shutil.rmtree(copia, ignore_errors=True)

    tam = exe.stat().st_size / 1_048_576
    print(f"\nEjecutable: {exe}  ({tam:.0f} MB)")
    print("Sin plantilla de base: cada usuario añade las suyas en Plantillas y elige la que usar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
