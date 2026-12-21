from cv_transform.extractores import ExtractorReglas
from cv_transform.fechas import ACTUALIDAD
from cv_transform.lectores import leer_documento


# ------------------------------------------------------------------- Word
def test_docx_cabecera(cv_docx, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    assert cv.nombre == "Ana María García de la Fuente"
    assert cv.iniciales == "A.M.G.F"
    assert cv.titular == "Desarrolladora Backend"
    assert (cv.ciudad, cv.pais) == ("Valencia", "España")
    assert cv.contacto.email == "ana.garcia@example.com"
    assert cv.contacto.telefono.replace(" ", "") == "+34600123456"
    assert "linkedin.com/in/ana-ejemplo" in cv.contacto.linkedin
    assert cv.perfil and cv.perfil[0].startswith("Desarrolladora backend")


def test_docx_experiencia(cv_docx, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    assert [e.empresa for e in cv.experiencia] == ["Acme Software", "Consultora Demo", "Universidad de Ejemplo"]

    acme = cv.experiencia[0]
    assert acme.puesto == "Desarrolladora Backend Senior"
    assert (acme.inicio, acme.fin) == ("03/2021", ACTUALIDAD)
    assert acme.cliente == "Banco Ejemplo"
    assert acme.proyecto == "Plataforma de pagos"
    assert [t.texto for t in acme.tareas] == [
        "Diseño de microservicios en Python y Django.",
        "Mantenimiento de la base de datos PostgreSQL.",
    ]
    assert all(t.vineta for t in acme.tareas)

    # Puesto en una línea y "Empresa (Ciudad, País) | fechas" en la siguiente.
    demo = cv.experiencia[1]
    assert demo.puesto == "Analista Programadora"
    assert (demo.ciudad, demo.pais) == ("Madrid", "España")
    assert (demo.inicio, demo.fin) == ("09/2018", "02/2021")
    # La línea del puesto no debe quedarse como tarea de la experiencia anterior.
    assert all("Analista" not in t.texto for t in acme.tareas)

    beca = cv.experiencia[2]
    assert beca.puesto == "Becaria"
    assert (beca.inicio, beca.fin) == ("2017", "2018")


def test_docx_formacion_idiomas_skills(cv_docx, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    titulos = {f.titulo: f for f in cv.formacion}
    assert titulos["Grado en Matemáticas"].centro == "Universidad de Ejemplo"
    assert (titulos["Grado en Matemáticas"].inicio, titulos["Grado en Matemáticas"].fin) == ("2014", "2018")
    master = titulos["Máster en Ciencia de Datos"]
    assert master.centro == "Universidad Politécnica de Prueba"
    assert (master.inicio, master.fin) == ("2019", "2020")

    assert len(cv.cursos) == 1
    assert (cv.cursos[0].nombre, cv.cursos[0].entidad, cv.cursos[0].fecha) == ("Docker avanzado", "Udemy", "06/2022")

    niveles = {i.idioma: i.comprension for i in cv.idiomas}
    assert niveles == {"Español": "C2 (Lengua materna)", "Inglés": "C1 (Avanzado)", "Francés": "B1"}

    assert cv.competencias == ["Python, Django, FastAPI", "PostgreSQL y Redis"]
    assert "Aficiones" in cv.secciones_no_usadas


# -------------------------------------------------------------------- PDF
def test_pdf_lectura_une_lineas(cv_pdf):
    textos = [p.texto for p in leer_documento(cv_pdf)]
    assert ("Ingeniero de software con experiencia en aplicaciones móviles, pruebas automatizadas y "
            "despliegue continuo.") in textos
    # Dos elementos con etiqueta no se unen aunque estén pegados.
    assert any(t.startswith("Lenguajes:") for t in textos)
    assert "Herramientas: Jira, Jenkins." in textos


def test_pdf_resumida_y_detallada(cv_pdf, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_pdf)
    assert cv.nombre == "Pedro Ejemplo Ruiz"
    assert cv.iniciales == "P.E.R"
    # La entrada de la experiencia resumida se descarta y las dos etapas
    # detalladas de la misma empresa y puesto se unen.
    assert len(cv.experiencia) == 1
    e = cv.experiencia[0]
    assert (e.empresa, e.puesto, e.inicio, e.fin) == ("Empresa Uno", "Tester", "01/2023", "06/2024")
    textos = [t.texto for t in e.tareas]
    assert textos[0] == "Etapa 1 · Pruebas manuales"
    assert ("Ejecución de pruebas manuales de la aplicación móvil en distintos dispositivos y "
            "versiones del sistema operativo.") in textos
    sub = [t for t in e.tareas if t.nivel == 1]
    assert [t.texto for t in sub] == ["Pruebas de rendimiento."]

    assert {i.idioma: i.comprension for i in cv.idiomas} == {"Español": "C2 (Nativo)", "Inglés": "B2"}
    assert len(cv.competencias) == 2


def test_reglas_personalizadas(cv_docx, hoy):
    from cv_transform.reglas import cargar_reglas

    reglas = cargar_reglas()
    reglas["secciones"]["ignorar"]["titulos"].append("Habilidades técnicas")
    reglas["secciones"]["competencias"]["titulos"].remove("Habilidades técnicas")
    cv = ExtractorReglas(reglas, hoy=hoy).extraer(cv_docx)
    assert cv.competencias == []
    assert "Habilidades técnicas" in cv.secciones_no_usadas


def _pdf_ficticio(ruta, columnas):
    """PDF de prueba: cada columna, una lista de (texto, tamaño) que empieza en su x."""
    import pymupdf

    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    pagina.insert_text((40, 50), "Persona Ficticia de Ejemplo", fontsize=22)
    for x, lineas in columnas:
        y = 100
        for texto, tam in lineas:
            pagina.insert_text((x, y), texto, fontsize=tam)
            y += 20
    pdf.save(str(ruta))


def test_cv_a_dos_columnas_se_lee_columna_a_columna(tmp_path):
    """Con una barra lateral, cada columna se lee entera (no se mezclan sus líneas)."""
    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.lectores import leer_documento
    from cv_transform.reglas import cargar_reglas

    ruta = tmp_path / "CV_columnas.pdf"
    _pdf_ficticio(ruta, [
        (40, [("Idiomas", 13), ("Español: nativo", 9), ("Inglés: B2", 9), ("Skills", 13), ("Python", 9), ("SQL", 9)]),
        (230, [("Perfil", 13), ("Ingeniera inventada para la prueba de columnas.", 10), ("Experiencia", 13),
               ("Empresa Ficticia S.A. | Analista | 01/2020 - 12/2023", 10),
               ("• Tareas de ejemplo en la empresa ficticia.", 10)]),
    ])
    textos = [p.texto for p in leer_documento(ruta)]
    assert textos.index("Python") < textos.index("Perfil")              # la columna entera, sin mezclar
    assert "Ingeniera inventada para la prueba de columnas." in textos
    cv = ExtractorReglas(cargar_reglas()).extraer(ruta)
    assert cv.competencias == ["Python", "SQL"] and [i.idioma for i in cv.idiomas] == ["Español", "Inglés"]
    assert cv.experiencia and "Empresa Ficticia S.A." in (cv.experiencia[0].empresa, cv.experiencia[0].puesto)


def test_una_columna_con_fechas_a_la_derecha_no_se_parte(tmp_path):
    from cv_transform.lectores import leer_documento

    ruta = tmp_path / "CV_fechas.pdf"
    import pymupdf

    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    for i in range(8):
        pagina.insert_text((40, 100 + 20 * i), f"Puesto ficticio número {i}", fontsize=10)
        pagina.insert_text((470, 100 + 20 * i), f"20{10 + i}", fontsize=10)
    pdf.save(str(ruta))
    textos = [p.texto for p in leer_documento(ruta)]
    assert textos[0].startswith("Puesto ficticio número 0") and "2010" in textos[0]


def test_secciones_por_patrones_y_proyectos():
    """Títulos con palabra clave, bloques reconocidos por su contenido y la sección de proyectos."""
    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.lectores import Parrafo
    from cv_transform.reglas import cargar_reglas

    P = Parrafo
    parrafos = [
        P("Persona Ficticia", 20), P("Analista inventada", 11),
        P("Mi experiencia en QA", 11, negrita=True),                    # palabra clave «experiencia»
        P("Empresa Ficticia S.A. | Analista | 01/2020 – 12/2023", 11),
        P("Pruebas de ejemplo.", 11, vineta=True),
        P("Lo que hablo", 14),                                           # título desconocido…
        P("Español: nativo", 11), P("Inglés: B2", 11), P("Portugués: A2", 11),   # …con idiomas
        P("Dónde estudié", 14),
        P("Grado en Informática - Universidad de Ejemplo (2015 - 2019)", 11),
        P("Proyectos destacados", 14),
        P("Gestor ficticio | 2024 | Herramienta interna", 11),
        P("Automatiza tareas de ejemplo.", 11, vineta=True),
    ]
    cv = ExtractorReglas(cargar_reglas()).extraer_de_parrafos(parrafos)
    assert cv.experiencia and "Empresa Ficticia S.A." in (cv.experiencia[0].empresa, cv.experiencia[0].puesto)
    assert [i.idioma for i in cv.idiomas] == ["Español", "Inglés", "Portugués"]
    assert cv.formacion and "Grado" in cv.formacion[0].titulo
    [proyecto] = cv.proyectos
    assert proyecto.empresa == "Gestor ficticio" and proyecto.inicio == "2024"
    assert proyecto.puesto == "Herramienta interna" and proyecto.tareas[0].texto == "Automatiza tareas de ejemplo."


def test_proyectos_en_el_word(tmp_path):
    from docx import Document

    from cv_transform.generador_hi import GeneradorHI
    from cv_transform.modelo import CV, Experiencia, Tarea

    cv = CV(nombre="Persona Ficticia", iniciales="P.F.",
            proyectos=[Experiencia(empresa="Gestor ficticio", puesto="Herramienta interna", inicio="2024",
                                   tareas=[Tarea("Automatiza tareas de ejemplo.")])])
    salida = GeneradorHI().generar(cv, tmp_path / "cv.docx")
    textos = [p.text for p in Document(str(salida)).paragraphs]
    assert "PROYECTOS:" in textos and any("Gestor ficticio" in t for t in textos)
    assert CV.from_dict(cv.to_dict()).proyectos[0].tareas[0].texto == "Automatiza tareas de ejemplo."


def test_zonas_lado_a_lado_no_se_mezclan(tmp_path):
    """Formación e Idiomas en paralelo (a la misma altura) dentro de una página de una columna:
    con sus zonas, cada bloque se lee por separado (antes se juntaban sus líneas)."""
    import pymupdf

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.reglas import cargar_reglas

    ruta = tmp_path / "CV_lado_a_lado.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    pagina.insert_text((40, 50), "Persona Ficticia", fontsize=20)
    for i in range(8):                                             # cuerpo a todo lo ancho
        pagina.insert_text((40, 100 + 16 * i), f"Texto de ejemplo número {i} que ocupa todo el ancho de la "
                           "página para que no parezca un CV a columnas.", fontsize=9)
    izquierda = ["Máster Universitario en Datos Ficticios", "Universidad de Ejemplo", "Grado en Matemáticas",
                 "Universidad Inventada, 2015"]
    derecha = ["Español: nativo", "Inglés: profesional", "Francés: básico", "Certificado: Curso de ejemplo"]
    for i, (a, b) in enumerate(zip(izquierda, derecha)):
        pagina.insert_text((40, 300 + 16 * i), a, fontsize=10)
        pagina.insert_text((300, 300 + 16 * i), b, fontsize=10)
    pdf.save(str(ruta))

    rectangulos = {"formacion": [(0, 35, 285, 290, 360)], "idiomas": [(0, 295, 285, 560, 360)]}
    cv = ExtractorReglas(cargar_reglas()).extraer(ruta, rectangulos=rectangulos)
    titulos = " ".join(f.titulo + " " + f.centro for f in cv.formacion)
    assert "Español" not in titulos and "Máster" in titulos
    assert [i.idioma for i in cv.idiomas] == ["Español", "Inglés", "Francés"]


def test_cabecera_nombre_iniciales_telefono_y_ubicacion():
    """Nombre e iniciales; teléfono; ciudad sola (con su país) o «Ciudad (País)»; y el contacto de
    una sección «Contacto» (p. ej. en una barra lateral)."""
    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.lectores import Parrafo as P
    from cv_transform.reglas import cargar_reglas

    ex = ExtractorReglas(cargar_reglas())
    cv = ex.extraer_de_parrafos([P("Persona de Ejemplo Ficticia", 20), P("Analista inventada", 11),
                                 P("Ubicación: Sevilla", 10), P("Perfil", 14), P("Texto del perfil.", 10),
                                 P("Contacto", 14), P("persona@ejemplo.invalid", 10), P("+34 600 000 000", 10)])
    assert cv.nombre == "Persona de Ejemplo Ficticia" and cv.iniciales == "P.E.F"
    assert (cv.ciudad, cv.pais) == ("Sevilla", "España")
    assert cv.contacto.email == "persona@ejemplo.invalid" and cv.contacto.telefono == "+34 600 000 000"
    cv = ex.extraer_de_parrafos([P("Persona Ficticia", 20), P("Lisboa (Portugal) | 600 111 222", 10)])
    assert (cv.ciudad, cv.pais) == ("Lisboa", "Portugal") and cv.contacto.telefono == "600 111 222"


def test_el_perfil_lleva_su_titulo_en_el_word(tmp_path):
    from docx import Document

    from cv_transform.generador_hi import GeneradorHI
    from cv_transform.modelo import CV

    salida = GeneradorHI().generar(CV(nombre="Persona Ficticia", iniciales="P.F", perfil=["Texto del perfil."]),
                                   tmp_path / "cv.docx")
    textos = [p.text for p in Document(str(salida)).paragraphs]
    assert textos.index("PERFIL PROFESIONAL:") < textos.index("Texto del perfil.")


def test_tarjetas_en_fila_se_leen_como_una_linea(tmp_path):
    """Bloques en fila (cifra grande y debajo su explicación): cada tarjeta entera, en una línea."""
    import pymupdf

    from cv_transform.lectores import leer_documento

    ruta = tmp_path / "CV_tarjetas.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    pagina.insert_text((40, 60), "Texto del perfil de ejemplo que ocupa casi todo el ancho de la página.", fontsize=10)
    for x, grande, pequena in ((40, "15+ proyectos", "en producción"), (220, "~75 h/semana", "de trabajo eliminadas"),
                               (400, "~34.000 EUR/año", "ahorrados")):
        pagina.insert_text((x, 100), grande, fontsize=16)
        pagina.insert_text((x, 118), pequena, fontsize=10)
    pdf.save(str(ruta))
    textos = [p.texto for p in leer_documento(ruta)]
    assert "15+ proyectos en producción · ~75 h/semana de trabajo eliminadas · ~34.000 EUR/año ahorrados" in textos


def test_puesto_arriba_y_empresa_con_descripcion_debajo(tmp_path):
    """«Puesto  fechas» y debajo «Empresa | descripción» (en el PDF, la empresa y su descripción se
    distinguen por el color): el puesto, la empresa y su descripción en su sitio; y en el Word,
    «Empresa: Descripción | Ubicación | (fechas)» con el puesto debajo."""
    import pymupdf
    from docx import Document

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.generador_hi import GeneradorHI
    from cv_transform.reglas import cargar_reglas

    ruta = tmp_path / "CV_experiencia.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    pagina.insert_text((40, 50), "Persona Ficticia", fontsize=20)
    pagina.insert_text((40, 90), "Experiencia profesional", fontsize=14)
    pagina.insert_text((40, 115), "Chief Data Officer", fontsize=12)
    pagina.insert_text((420, 115), "10/2025 - 12/2026", fontsize=11, color=(0.9, 0.5, 0))
    pagina.insert_text((40, 132), "Grupo Ficticio", fontsize=11, color=(0.1, 0.3, 0.6))
    pagina.insert_text((140, 132), "Grupo de 12 empresas: servicios jurídicos, gestión de flotas", fontsize=11,
                       color=(0.4, 0.4, 0.4))
    pagina.insert_text((40, 150), "• Gobierno del dato: responsable de la estrategia de datos.", fontsize=11)
    pdf.save(str(ruta))

    cv = ExtractorReglas(cargar_reglas()).extraer(ruta)
    [e] = cv.experiencia
    assert (e.puesto, e.empresa) == ("Chief Data Officer", "Grupo Ficticio")
    assert e.descripcion == "Grupo de 12 empresas: servicios jurídicos, gestión de flotas"
    assert (e.inicio, e.fin) == ("10/2025", "12/2026") and e.tareas[0].texto.startswith("Gobierno del dato")

    textos = [p.text for p in Document(str(GeneradorHI().generar(cv, tmp_path / "cv.docx"))).paragraphs]
    i = textos.index("Grupo Ficticio: Grupo de 12 empresas. Servicios jurídicos. Gestión de flotas"
                     " | Ubicación no detallada | (10/2025 - 12/2026)")
    assert textos[i + 1].lower() == "chief data officer"


def test_empresa_coma_ciudad_conocida():
    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.lectores import Parrafo as P
    from cv_transform.reglas import cargar_reglas

    cv = ExtractorReglas(cargar_reglas()).extraer_de_parrafos([
        P("Persona Ficticia", 20), P("Experiencia", 14), P("Empresa Clásica S.A., Madrid (03/2018 – 02/2021)", 11),
        P("QA TESTER", 10), P("Pruebas de ejemplo.", 10, vineta=True)])
    e = cv.experiencia[0]
    assert (e.empresa, e.ciudad, e.pais, e.puesto) == ("Empresa Clásica S.A.", "Madrid", "España", "QA TESTER")


def test_niveles_de_idioma_directos_estimados_y_sin_equivalencia(tmp_path):
    """«B2» tal cual (negro); «Alto» → «B2 (Alto)» (azul); «Profesional» → «Profesional» (rojo);
    y «Ubicación no detallada» en rojo."""
    from docx import Document

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.generador_hi import AZUL_ESTIMADO, ROJO_REVISAR, GeneradorHI
    from cv_transform.lectores import Parrafo as P
    from cv_transform.modelo import Experiencia
    from cv_transform.reglas import cargar_reglas

    cv = ExtractorReglas(cargar_reglas()).extraer_de_parrafos([
        P("Persona Ficticia", 20), P("Idiomas", 14), P("Español: nativo", 10), P("Inglés: B2", 10),
        P("Francés: alto", 10), P("Portugués: profesional; lengua de trabajo", 10)])
    assert [(i.idioma, i.comprension) for i in cv.idiomas] == [
        ("Español", "C2 (Nativo)"), ("Inglés", "B2"), ("Francés", "B2 (Alto)"), ("Portugués", "Profesional")]

    cv.experiencia = [Experiencia(empresa="Empresa Ficticia", puesto="Analista", inicio="2020", fin="2021")]
    doc = Document(str(GeneradorHI().generar(cv, tmp_path / "cv.docx")))
    colores = {fila.cells[1].text: fila.cells[1].paragraphs[0].runs[0].font.color.rgb
               for fila in doc.tables[-1].rows[1:]}
    assert colores["C2 (Nativo)"] == AZUL_ESTIMADO and colores["Profesional"] == ROJO_REVISAR
    assert colores["B2"] is None
    [linea] = [p for p in doc.paragraphs if "Ubicación no detallada" in p.text]
    assert next(r for r in linea.runs if r.text == "Ubicación no detallada").font.color.rgb == ROJO_REVISAR
    fecha = next(r for r in linea.runs if r.text == "(2020 - 2021)")          # fechas: negrita y cursiva
    assert fecha.bold and fecha.italic


def test_experiencia_con_formato_de_linkedin(tmp_path):
    """«Empresa / Puesto / fechas (duración) / Ubicación» en líneas sueltas, con un salto de página
    («Page 1 of 2») entre las viñetas; e idiomas con el nivel entre paréntesis."""
    import pymupdf

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.reglas import cargar_reglas

    ruta = tmp_path / "CV_linkedin.pdf"
    pdf = pymupdf.open()
    p1 = pdf.new_page(width=595, height=842)
    lineas = [("Persona Ficticia", 20), ("Experiencia", 15), ("Empresa Uno SGFT", 11), ("Administradora de sistemas", 10),
              ("marzo de 2020 - Present (6 años 5 meses)", 9), ("Provincia de Madrid", 9), ("", 0),
              ("Empresa Dos", 11), ("Sysadmin Big Data", 10), ("agosto de 2019 - marzo de 2020 (8 meses)", 9),
              ("Madrid y alrededores, España", 9), ("• Instalación de entornos de ejemplo", 9),
              ("• Configuración de Hadoop", 9)]
    y = 60
    for texto, tam in lineas:
        if texto:
            p1.insert_text((40, y), texto, fontsize=tam)
        y += 22
    p1.insert_text((270, 820), "Page 1 of 2", fontsize=8)
    p2 = pdf.new_page(width=595, height=842)
    for i, texto in enumerate(["• Administración de vSphere", "• Configuración de Hive", "", "Languages",
                               "Español (Native or Bilingual)", "Ingles (Professional Working)"]):
        if texto:
            p2.insert_text((40, 60 + 22 * i), texto, fontsize=15 if texto == "Languages" else 9)
    pdf.save(str(ruta))

    cv = ExtractorReglas(cargar_reglas()).extraer(ruta)
    uno, dos = cv.experiencia                                     # (de la más reciente a la más antigua)
    assert (uno.empresa, uno.puesto, uno.ciudad, uno.pais) == ("Empresa Uno SGFT", "Administradora de sistemas",
                                                              "Madrid", "España")
    assert (dos.empresa, dos.puesto, dos.ciudad, dos.pais) == ("Empresa Dos", "Sysadmin Big Data", "Madrid", "España")
    assert [t.texto for t in dos.tareas][-2:] == ["Administración de vSphere", "Configuración de Hive"]
    assert not uno.tareas
    assert {i.idioma: i.comprension for i in cv.idiomas} == {"Español": "C2 (Native or bilingual)",
                                                            "Inglés": "B2 (Professional working)"}


def test_perfil_de_linkedin_se_detecta_y_se_lee_con_su_estructura(tmp_path):
    """PDF de LinkedIn (ficticio): barra lateral con «Contactar» y «Aptitudes principales»; una
    empresa con dos puestos (la duración total bajo la empresa); formación «Centro / Titulación ·
    (fechas)». Se detecta y se avisa."""
    import pymupdf

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.reglas import cargar_reglas

    ruta = tmp_path / "Profile.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)
    lateral = [("Contactar", 13), ("persona@ejemplo.invalid", 9), ("www.linkedin.com/in/persona-ficticia", 9),
               ("Aptitudes principales", 13), ("Python", 9), ("SQL", 9), ("Languages", 13), ("Español (Native or Bilingual)", 9)]
    principal = [("Persona Ficticia", 22), ("Ingeniera de datos inventada", 11), ("Madrid, Comunidad de Madrid, España", 9),
                 ("Extracto", 15), ("Perfil inventado para la prueba de LinkedIn.", 9), ("Experiencia", 15),
                 ("Empresa Grande", 11), ("6 años 5 meses", 9),
                 ("Jefa de datos", 10), ("enero de 2022 - Present (4 años)", 9), ("Madrid, España", 9),
                 ("• Gobierno del dato de ejemplo", 9),
                 ("Analista de datos", 10), ("junio de 2020 - diciembre de 2021 (1 año 7 meses)", 9), ("Madrid, España", 9),
                 ("Empresa Pequeña", 11), ("Becaria", 10), ("enero de 2019 - mayo de 2020 (1 año 5 meses)", 9),
                 ("Educación", 15), ("Universidad de Ejemplo", 11), ("Grado en Matemáticas · (2014 - 2018)", 9)]
    for x, lineas in ((30, lateral), (200, principal)):
        y = 50
        for texto, tam in lineas:
            pagina.insert_text((x, y), texto, fontsize=tam)
            y += tam + 9
    pdf.save(str(ruta))

    ex = ExtractorReglas(cargar_reglas())
    cv = ex.extraer(ruta)
    assert cv.avisos[0].startswith("Formato detectado: PDF de LinkedIn")
    assert cv.nombre == "Persona Ficticia" and cv.contacto.linkedin.endswith("persona-ficticia")
    assert cv.competencias == ["Python", "SQL"] and cv.perfil == ["Perfil inventado para la prueba de LinkedIn."]
    resumen = [(e.empresa, e.puesto) for e in cv.experiencia]
    assert resumen == [("Empresa Grande", "Jefa de datos"), ("Empresa Grande", "Analista de datos"),
                       ("Empresa Pequeña", "Becaria")]
    assert cv.experiencia[0].tareas[0].texto == "Gobierno del dato de ejemplo"
    assert [(f.titulo, f.centro) for f in cv.formacion] == [("Grado en Matemáticas", "Universidad de Ejemplo")]


def test_numero_y_titulo_con_parrafos_es_vineta_con_subvinetas(tmp_path):
    """«1. Título corto» seguido de párrafos (en Skills y en las tareas de una experiencia): en el
    Word, el título sin número es un punto y cada párrafo, un subpunto."""
    from docx import Document

    from cv_transform.extractores.reglas import ExtractorReglas
    from cv_transform.generador_hi import GeneradorHI
    from cv_transform.lectores import Parrafo as P
    from cv_transform.reglas import cargar_reglas

    cv = ExtractorReglas(cargar_reglas()).extraer_de_parrafos([
        P("Persona Ficticia", 20),
        P("Experiencia", 14), P("Empresa Ficticia S.A. | Ingeniera | 01/2020 - 12/2023", 10),
        P("1. Diseño mecánico.", 10, negrita=True), P("Modelado de piezas de ejemplo.", 10),
        P("Simulaciones inventadas.", 10), P("2. Colaboración.", 10, negrita=True), P("Trabajo con Calidad.", 10),
        P("Competencias clave", 14),
        P("1. Ingeniería y diseño.", 10, negrita=True), P("Diseño y validación: herramientas CAD.", 10),
        P("Software específico: programas de ejemplo.", 10),
        P("3. Capacidades y habilidades transversales.", 10, negrita=True),     # (no es un título de sección)
        P("Comunicación internacional: inglés C1.", 10)])
    assert cv.competencias == ["Ingeniería y diseño.", "    Diseño y validación: herramientas CAD.",
                               "    Software específico: programas de ejemplo.",
                               "Capacidades y habilidades transversales.", "    Comunicación internacional: inglés C1."]
    tareas = [(t.texto, t.nivel) for t in cv.experiencia[0].tareas]
    assert tareas == [("Diseño mecánico.", 0), ("Modelado de piezas de ejemplo.", 1), ("Simulaciones inventadas.", 1),
                      ("Colaboración.", 0), ("Trabajo con Calidad.", 1)]

    doc = Document(str(GeneradorHI().generar(cv, tmp_path / "cv.docx")))
    niveles = {p.text: p._p.pPr.numPr.ilvl.val for p in doc.paragraphs if p._p.pPr is not None
               and p._p.pPr.numPr is not None}
    assert niveles["Ingeniería y diseño."] == 0 and niveles["Diseño y validación: herramientas CAD."] == 1
    assert niveles["Diseño mecánico."] == 0 and niveles["Modelado de piezas de ejemplo."] == 1
    assert not any(t.startswith(("1.", "3.")) for t in niveles)
