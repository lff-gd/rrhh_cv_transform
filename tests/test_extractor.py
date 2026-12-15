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
    assert niveles == {"Español": "C2", "Inglés": "C1", "Francés": "B1"}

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

    assert {i.idioma: i.comprension for i in cv.idiomas} == {"Español": "C2", "Inglés": "B2"}
    assert len(cv.competencias) == 2


def test_reglas_personalizadas(cv_docx, hoy):
    from cv_transform.reglas import cargar_reglas

    reglas = cargar_reglas()
    reglas["secciones"]["ignorar"]["titulos"].append("Habilidades técnicas")
    reglas["secciones"]["competencias"]["titulos"].remove("Habilidades técnicas")
    cv = ExtractorReglas(reglas, hoy=hoy).extraer(cv_docx)
    assert cv.competencias == []
    assert "Habilidades técnicas" in cv.secciones_no_usadas
