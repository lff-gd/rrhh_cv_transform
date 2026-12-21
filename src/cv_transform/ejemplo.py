"""CV inventado para la vista previa del Editor de plantillas.

Sirve para ver cómo queda una plantilla (cabecera, pie, márgenes y cuerpo: secciones,
idiomas, formato…) sin usar los datos de ningún candidato real.
"""

from __future__ import annotations

from .modelo import CV, Contacto, Curso, Experiencia, Formacion, Idioma, Tarea


def cv_de_ejemplo() -> CV:
    return CV(
        nombre="Candidata de Ejemplo Ficticia",
        iniciales="C.E.F.",
        titular="Ingeniera de pruebas",
        ciudad="Madrid",
        pais="España",
        contacto=Contacto(email="candidata@ejemplo.invalid"),
        perfil=["Perfil de ejemplo: profesional inventada para ver cómo queda la plantilla.",
                "Este texto no pertenece a ninguna persona real."],
        experiencia=[
            Experiencia(empresa="Empresa Ficticia S.A.", puesto="Ingeniera de pruebas", inicio="03/2022",
                        fin="Actualidad", ciudad="Madrid", cliente="Cliente de ejemplo",
                        tareas=[Tarea("Diseño y ejecución de pruebas automáticas."),
                                Tarea("Mantenimiento de la integración continua."),
                                Tarea("Herramientas: Python, Jenkins, Jira.", nivel=1)]),
            Experiencia(empresa="Consultora Inventada S.L.", puesto="Analista", inicio="09/2019",
                        fin="02/2022", ciudad="Valencia",
                        tareas=[Tarea("Análisis de requisitos y documentación."),
                                Tarea("Coordinación con el equipo de desarrollo.")]),
            # (más experiencia, para que la vista previa tenga al menos dos páginas: así se ven
            # también la cabecera y el pie de «resto de páginas» si la primera es distinta)
            Experiencia(empresa="Servicios Imaginarios S.A.", puesto="Técnica de calidad", inicio="01/2017",
                        fin="08/2019", ciudad="Sevilla", cliente="Cliente inventado",
                        tareas=[Tarea("Revisión de casos de prueba y de su cobertura."),
                                Tarea("Seguimiento de incidencias con el equipo de soporte."),
                                Tarea("Elaboración de informes de calidad mensuales."),
                                Tarea("Formación a nuevas incorporaciones del equipo.")]),
            Experiencia(empresa="Laboratorio Ficticio S.L.", puesto="Becaria de desarrollo", inicio="06/2015",
                        fin="12/2016", ciudad="Bilbao",
                        tareas=[Tarea("Desarrollo de pequeñas utilidades internas."),
                                Tarea("Pruebas manuales de aplicaciones web."),
                                Tarea("Documentación de procesos del departamento."),
                                Tarea("Apoyo en la migración de datos de ejemplo.")]),
            Experiencia(empresa="Proyectos de Muestra S.A.", puesto="Auxiliar técnica", inicio="09/2014",
                        fin="05/2015", ciudad="Zaragoza",
                        tareas=[Tarea("Mantenimiento de inventario de equipos."),
                                Tarea("Atención a usuarios internos."),
                                Tarea("Preparación de entornos de prueba.")]),
        ],
        formacion=[Formacion(titulo="Grado en Ingeniería Informática", centro="Universidad de Ejemplo",
                             inicio="2015", fin="2019")],
        cursos=[Curso(nombre="Curso de ejemplo de automatización", entidad="Academia Ficticia", fecha="2023"),
                Curso(nombre="Taller inventado de pruebas de rendimiento", entidad="Escuela Ficticia", fecha="2021"),
                Curso(nombre="Seminario de ejemplo sobre metodologías ágiles", entidad="Centro Imaginario",
                      fecha="2020")],
        idiomas=[Idioma("Español", "Nativo", "Nativo", "Nativo"), Idioma("Inglés", "B2", "B2", "B1")],
        competencias=["Python", "Pruebas automáticas", "Jenkins", "SQL", "Scrum"],
    )
