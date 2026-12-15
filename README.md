# rrhh_cv_transform

Herramienta para RR. HH. que extrae la información de un CV (PDF o Word) y genera
el CV en el formato corporativo de HI Iberia (Word, a partir de la *Plantilla HI*).

- **Modo local por reglas** (implementado): no necesita IA ni conexión. Las reglas
  se configuran en un fichero YAML.
- **Modo IA** (pendiente): para transformaciones más complejas (redactar el perfil,
  resumir tareas, deducir skills). Usará la misma interfaz `Extractor`.
- **Aplicación de escritorio** (pendiente): de momento se usa por línea de comandos.

## Instalación

```powershell
python -m pip install -r requirements.txt
```

## Uso

```powershell
$env:PYTHONPATH = "src"
python -m cv_transform "ruta\al\CV.pdf" --json output\CV.json
```

Genera `output\CV_HI.docx` y, con `--json`, los datos extraídos para revisarlos.
El flujo recomendado es:

1. Extraer: `python -m cv_transform CV.pdf --json output\CV.json --solo-extraer`
2. Revisar o corregir a mano `output\CV.json`.
3. Generar: `python -m cv_transform --desde-json output\CV.json -o output\CV_HI.docx`

Opciones:

| Opción | Descripción |
|---|---|
| `-o, --salida` | Word de salida (por defecto `output/<nombre>_HI.docx`) |
| `--json` | Guarda los datos extraídos en JSON |
| `--desde-json` | Genera el Word desde un JSON en lugar de extraer |
| `--reglas` | YAML de reglas propio (se fusiona con las reglas por defecto) |
| `--plantilla` | Plantilla HI `.docx` (por defecto `resources/docs/Plantilla HI.docx`) |
| `--solo-extraer` | No genera el Word |

## Reglas

Las reglas por defecto están en
[`src/cv_transform/reglas_por_defecto.yaml`](src/cv_transform/reglas_por_defecto.yaml):
títulos de sección reconocidos, separadores, países, palabras clave de formación,
equivalencias de nivel de idioma (nativo → C2…), títulos y colores del documento final,
y si el nombre se muestra en iniciales (anonimizado) o completo.

Para cambiar algo, crea un YAML solo con las claves a modificar:

```yaml
nombre:
  mostrar: completo
secciones:
  ignorar:
    titulos: [Proyectos, Aficiones, Referencias, Voluntariado]
```

## Estructura

```
src/cv_transform/
  lectores.py          PDF (PyMuPDF) y Word (python-docx) -> párrafos con formato
  extractores/
    base.py            interfaz común de extractores
    reglas.py          extractor local por reglas
  modelo.py            datos del CV (JSON)
  generador_hi.py      Word con formato HI a partir de la plantilla
  reglas_por_defecto.yaml
  cli.py
tests/                 pruebas con CVs ficticios generados al vuelo
```

## Datos personales

Los CVs y la plantilla van en `resources/docs/`, y los resultados en `output/`.
Las dos carpetas están en `.gitignore`: **nunca se suben al repositorio**. Las pruebas
usan CVs ficticios que se generan en tiempo de ejecución.

## Pruebas

```powershell
python -m pytest
```
