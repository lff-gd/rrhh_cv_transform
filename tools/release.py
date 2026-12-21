"""Publica una nueva versión de Kapito.

    python tools/release.py staging     # 0.Y.X -> 0.Y.(X+1)
    python tools/release.py prod        # 0.Y.X -> 0.(Y+1).0
    python tools/release.py staging --simular

Requiere el árbol de trabajo limpio (todo commiteado). Actualiza
src/kapito/version.py, crea el commit "Kapito 0.Y.X (entorno)" y la etiqueta
anotada v0.Y.X. No hace push: después ejecuta

    git push --follow-tags
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from kapito.versionado import PROD, STAGING, Version  # noqa: E402

FICHERO_VERSION = RAIZ / "src" / "kapito" / "version.py"


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} falló:\n{r.stderr.strip()}")
    return r.stdout.strip()


def leer_version() -> Version:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', FICHERO_VERSION.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"No se encuentra __version__ en {FICHERO_VERSION}")
    return Version.parse(m.group(1))


def escribir_version(v: Version) -> None:
    texto = FICHERO_VERSION.read_text(encoding="utf-8")
    texto = re.sub(r'__version__\s*=\s*"[^"]+"', f'__version__ = "{v}"', texto)
    FICHERO_VERSION.write_text(texto, encoding="utf-8")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Publica una nueva versión de Kapito.")
    ap.add_argument("entorno", choices=[STAGING, PROD])
    ap.add_argument("--simular", action="store_true", help="Muestra lo que haría sin cambiar nada")
    args = ap.parse_args()

    actual = leer_version()
    nueva = actual.siguiente(args.entorno)
    print(f"Versión actual: {actual} ({actual.entorno})")
    print(f"Nueva versión:  {nueva} ({nueva.entorno})  etiqueta {nueva.etiqueta}")
    if args.simular:
        return 0

    if git("status", "--porcelain"):
        raise SystemExit("El árbol de trabajo tiene cambios sin commitear. Haz commit antes de publicar.")
    if nueva.etiqueta in git("tag", "--list", nueva.etiqueta).split():
        raise SystemExit(f"La etiqueta {nueva.etiqueta} ya existe.")

    escribir_version(nueva)
    git("add", str(FICHERO_VERSION.relative_to(RAIZ)))
    git("commit", "-m", f"Kapito {nueva} ({nueva.entorno})")
    git("tag", "-a", nueva.etiqueta, "-m", f"Kapito {nueva} ({nueva.entorno})")
    print(f"\nPublicada {nueva.etiqueta}. Súbela con:  git push --follow-tags")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
