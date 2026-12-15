"""Línea de comandos.

Ejemplos:
    python -m cv_transform CV.pdf
    python -m cv_transform CV.pdf -o output/CV_HI.docx --json output/CV.json
    python -m cv_transform --desde-json output/CV.json -o output/CV_HI.docx
    python -m cv_transform CV.docx --reglas mis_reglas.yaml --plantilla "Plantilla HI.docx"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .extractores import ExtractorReglas
from .generador_hi import GeneradorHI
from .lectores import ErrorLectura
from .modelo import CV
from .reglas import cargar_reglas


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="cv_transform",
        description="Extrae la información de un CV (PDF o Word) y genera el CV en formato HI.",
    )
    ap.add_argument("entrada", nargs="?", help="CV de entrada (.pdf o .docx)")
    ap.add_argument("-o", "--salida", help="Word de salida (por defecto: output/<nombre>_HI.docx)")
    ap.add_argument("--json", help="Guardar también los datos extraídos en este JSON")
    ap.add_argument("--desde-json", help="Generar el Word desde un JSON (revisado a mano) en vez de extraer")
    ap.add_argument("--reglas", help="Fichero YAML de reglas propio (se fusiona con las de por defecto)")
    ap.add_argument("--plantilla", help="Plantilla HI (.docx). Por defecto, la indicada en las reglas")
    ap.add_argument("--solo-extraer", action="store_true", help="No generar el Word; solo extraer (usar con --json)")
    args = ap.parse_args(argv)
    if not args.entrada and not args.desde_json:
        ap.error("indica un CV de entrada o --desde-json")
    return args


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = _argumentos(argv)
    reglas = cargar_reglas(args.reglas)

    try:
        if args.desde_json:
            cv = CV.cargar_json(args.desde_json)
            base = Path(args.desde_json).stem
        else:
            cv = ExtractorReglas(reglas).extraer(args.entrada)
            base = Path(args.entrada).stem
    except ErrorLectura as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        cv.guardar_json(args.json)
        print(f"Datos extraídos: {args.json}")

    if not args.solo_extraer:
        plantilla = args.plantilla or reglas["salida"].get("plantilla")
        if plantilla and not Path(plantilla).exists():
            print(f"Error: no se encuentra la plantilla '{plantilla}'. Indícala con --plantilla.", file=sys.stderr)
            return 2
        salida = Path(args.salida or Path("output") / f"{base}_HI.docx")
        try:
            GeneradorHI(reglas).generar(cv, salida, plantilla)
        except PermissionError:
            print(f"Error: no se puede escribir '{salida}'. ¿Está abierto en Word?", file=sys.stderr)
            return 3
        print(f"CV generado: {salida}")

    if cv.avisos:
        print("\nRevisar:")
        for aviso in cv.avisos:
            print(f"  - {aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
