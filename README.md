# Kapito

Aplicación de escritorio de RR. HH. que extrae la información de un CV (PDF o Word)
y genera el CV en el formato corporativo de HI Iberia (Word, a partir de la *Plantilla HI*).

- **Modo local por reglas** (implementado): no necesita IA ni conexión. Las reglas
  se configuran en un fichero YAML.
- **Modo IA** (pendiente): para transformaciones más complejas (redactar el perfil,
  resumir tareas, deducir skills). Usará la misma interfaz `Extractor`.

## Instalación (desarrollo)

```powershell
python -m pip install -r requirements.txt
```

## Ejecutar la app

```powershell
$env:PYTHONPATH = "src"; python -m kapito
```

Flujo: arrastra uno o varios CVs a la ventana (o *Añadir CV*), revisa y corrige los
datos en las pestañas, y pulsa **Generar Word** (o **Generar todos**). Los avisos de
la extracción aparecen en la pestaña *Revisión*.

Configuración (menú *Configuración*, se recuerda entre sesiones):

- **Plantilla HI**: por defecto busca `Plantilla HI.docx` junto al ejecutable o en
  `resources/docs/`. Sin plantilla, el Word se genera sin cabecera ni logos.
- **Fichero de reglas**: YAML propio (ver *Reglas*).
- **Carpeta de salida**: por defecto `Documentos\Kapito`.

## Versiones: `Kapito_0.Y.X`

| Versión | Entorno | Cuándo |
|---|---|---|
| `0.Y.0` | **prod** | Y sube con cada versión de producción |
| `0.Y.X` (X ≥ 1) | **staging** | X sube con cada actualización del entorno de prueba |

Ejemplo: `0.0.1`, `0.0.2` (staging) → `0.1.0` (prod) → `0.1.1`, `0.1.2` (staging) → `0.2.0` (prod).

La versión vive en [`src/kapito/version.py`](src/kapito/version.py) y la app la muestra en
el título y en la barra de estado (en staging, con una etiqueta naranja).

Publicar una versión (requiere tenerlo todo commiteado; crea commit + etiqueta `v0.Y.X`):

```powershell
python tools/release.py staging     # 0.Y.X -> 0.Y.(X+1)
python tools/release.py prod        # 0.Y.X -> 0.(Y+1).0
git push --follow-tags
```

## Ejecutable

```powershell
python tools/build.py              # última versión PROD -> exe\Kapito_0.Y.0.exe
python tools/build.py --staging    # árbol actual        -> exe\Kapito_0.Y.X-staging.exe
```

La build de distribución se compila **siempre desde la última etiqueta prod**, en una
copia aislada del repositorio (`git worktree`): lo que esté en curso o en staging no
entra nunca en el ejecutable que se reparte. Es un único `.exe` (no necesita Python);
copia `Plantilla HI.docx` a su lado o elígela desde el menú.

## Línea de comandos (motor)

```powershell
$env:PYTHONPATH = "src"
python -m cv_transform "ruta\al\CV.pdf" --json output\CV.json
python -m cv_transform --desde-json output\CV.json -o output\CV_HI.docx
```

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
src/
  kapito/                  aplicación de escritorio
    app.py                 arranque (QApplication, errores, log)
    config.py              preferencias (QSettings)
    servicios.py           extraer/generar, tareas en segundo plano
    versionado.py          esquema 0.Y.X (prod/staging)
    version.py             versión actual
    ui/
      ventana.py           ventana principal
      editor_cv.py         editor de los datos extraídos
      conversion.py        modelo <-> texto editable
  cv_transform/            motor (sin interfaz)
    lectores.py            PDF (PyMuPDF) y Word (python-docx) -> párrafos con formato
    extractores/           base.py (interfaz) · reglas.py (extractor local)
    modelo.py              datos del CV (JSON)
    generador_hi.py        Word con formato HI a partir de la plantilla
    reglas_por_defecto.yaml
    cli.py
tools/
  release.py               publicar versión staging/prod
  build.py                 generar el ejecutable
tests/                     pruebas con CVs ficticios generados al vuelo
```

## Datos personales

Los CVs y la plantilla van en `resources/docs/`; los resultados en `output/`, y los
ejecutables en `exe/` (con temporales de compilación en `build/`). Todo ello está en `.gitignore`: **nunca se sube al
repositorio**. Las pruebas usan CVs ficticios generados en tiempo de ejecución.
La extracción por reglas no envía datos a ningún servicio externo.

## Pruebas

```powershell
python -m pytest
```
