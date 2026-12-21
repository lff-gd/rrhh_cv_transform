# Kapito (rrhh_cv_transform)

Aplicación de escritorio (Python + PySide6) para gestionar CVs (PDF/Word), extraer sus datos y
convertirlos al formato Word de HI Iberia. Todo en español: código, textos de la interfaz y
mensajes.

## Estructura

- `src/cv_transform/`: motor sin interfaz.
  - `lectores.py`: leer PDF y Word.
  - `extractores/reglas.py`: extraer por reglas.
  - `zonas.py`: zonas de sección ajustadas a mano.
  - `generador_hi.py`: generar el Word HI.
  - `documento.py`: cabecera, pie y márgenes de la plantilla.
  - `ejemplo.py`: el CV ficticio de las vistas previas.
- `src/kapito/`: la aplicación.
  - `ui/ventana.py`: la ventana.
  - `ui/conversor.py`: el Conversor.
  - `ui/editor_plantillas.py`: el Editor de plantillas.
  - `ui/espacio_lectura.py`: el Espacio de lectura.
  - `ui/grupos.py` y `ui/bloques.py`: los bloques acoplables.
  - `ui/visor.py`: el visor de documentos.
  - `ui/iconos.py`: iconos dibujados con QPainter.
  - `ui/pdf_word.py`: Word a PDF mediante un Word oculto propio.
- `tests/`: pytest. `test_app.py` es la interfaz (Qt offscreen) y el resto es el motor.
- `tools/build.py`: genera el ejecutable. `tools/pruebas.py`: el lanzador de tests.

## Datos personales (obligatorio)

- Los CVs contienen datos personales. `resources/docs/`, `output/` y `exe/` están en
  `.gitignore`: nunca subir ni copiar fuera documentos de candidatos.
- Tests, capturas y ejemplos usan solo datos ficticios (p. ej. `cv_de_ejemplo()`).
- Si hace falta una captura, solo de widgets de Kapito (`widget.grab()`), nunca de la pantalla.
  Los scripts antiguos `captura_*.py` usan `grabWindow` y no se deben usar.
- Las zonas de sección guardan solo coordenadas, nunca texto del CV.

## Forma de trabajar

- Las librerías se instalan de forma global (sin venv).
- No hacer commit ni push salvo que el usuario lo pida.
- No cerrar procesos del usuario (Kapito, Word). Solo los que haya abierto Claude, por PID.
- **Tests**: Claude no lanza la suite entera por defecto.
  - Tras cada cambio, añade o ajusta los tests de lo tocado.
  - Deja su selección en `tools/pruebas_sugeridas.txt`: un nodo de pytest por línea, como
    `tests/test_app.py::test_ajustar_secciones_del_cv`.
  - Le dice al usuario qué tests marcar. El usuario los lanza con `python tools/pruebas.py`.
  - Si algo falla, el usuario pasa el `output.txt` (solo resumen y fallos) y Claude lo corrige.
- **Ejecutable**: lo genera el usuario desde `tools/pruebas.py` cuando todos los tests salen
  bien. Claude no compila tras cada cambio.
  - Nombre: `Kapito_0.Y.X`, en `exe\`.
  - Prueba: `python tools/build.py --staging --destino <carpeta>`.
  - Si Kapito está abierto, el exe no se puede sobrescribir: se deja en otra carpeta.
- **Capturas**: el usuario manda las suyas para señalar cosas. Claude no hace capturas por
  defecto. En un cambio visual delicado, avisa antes de hacerla.
- **Alternativas de diseño**: preguntar al usuario, con una imagen de las variantes si ayuda.

## Detalles técnicos útiles

- PySide6:
  - `opt.icon` es una referencia: copiar con `QIcon(opt.icon)`.
  - `clicked` pasa un bool: conectar con `lambda _=False: f()`.
  - `deleteLater` tarda: ocultar (`hide()`) los widgets que se sustituyen.
  - El visor carga el PDF solo si está a la vista: en los tests, `ventana.show()`.
- Las plantillas Word nunca se modifican. Los cambios del Editor de plantillas son reglas
  (`P_x.reglas.yaml`, clave `documento`) que se aplican al generar.
- Word: un `DispatchEx` oculto en un QThread. Al cerrar Kapito se cierra primero Word, y su PID
  propio se mata si queda vivo.
