"""Modelo de datos de un CV extraído.

Es la frontera entre los extractores (reglas locales hoy, IA más adelante) y el
generador del documento HI: cualquier extractor produce un ``CV`` y el
generador solo consume un ``CV``. Se serializa a JSON para poder revisarlo o
editarlo a mano antes de generar el Word.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class Tarea:
    texto: str
    nivel: int = 0          # 0 = viñeta principal, 1 = sub-viñeta
    vineta: bool = True     # False = párrafo de texto normal dentro de la experiencia


@dataclass
class Experiencia:
    empresa: str = ""
    puesto: str = ""
    descripcion: str = ""   # aclaración de la empresa («Grupo de 12 empresas: servicios jurídicos…»)
    inicio: str = ""        # "MM/AAAA" o "AAAA"
    fin: str = ""           # "MM/AAAA", "AAAA", "Actualidad" o vacío
    ciudad: str = ""
    pais: str = ""
    cliente: str = ""
    proyecto: str = ""
    tareas: list[Tarea] = field(default_factory=list)


@dataclass
class Formacion:
    titulo: str = ""
    centro: str = ""
    inicio: str = ""
    fin: str = ""


@dataclass
class Curso:
    nombre: str = ""
    entidad: str = ""
    fecha: str = ""


@dataclass
class Idioma:
    idioma: str = ""
    comprension: str = ""
    expresion_oral: str = ""
    expresion_escrita: str = ""


@dataclass
class Contacto:
    email: str = ""
    telefono: str = ""
    linkedin: str = ""
    web: str = ""


@dataclass
class CV:
    nombre: str = ""
    iniciales: str = ""
    titular: str = ""
    ciudad: str = ""
    pais: str = ""
    contacto: Contacto = field(default_factory=Contacto)
    perfil: list[str] = field(default_factory=list)
    experiencia: list[Experiencia] = field(default_factory=list)
    # Proyectos: misma forma que una experiencia (empresa = nombre del proyecto, puesto = rol)
    proyectos: list[Experiencia] = field(default_factory=list)
    formacion: list[Formacion] = field(default_factory=list)
    cursos: list[Curso] = field(default_factory=list)
    idiomas: list[Idioma] = field(default_factory=list)
    competencias: list[str] = field(default_factory=list)
    # Secciones del CV original que no se vuelcan al formato HI (p. ej. "Proyectos").
    secciones_no_usadas: dict[str, list[str]] = field(default_factory=dict)
    # Avisos del extractor para que una persona revise el resultado.
    avisos: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ JSON
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CV":
        def build(tipo, valor):
            nombres = {f.name for f in fields(tipo)}
            return tipo(**{k: v for k, v in valor.items() if k in nombres})

        cv = build(cls, data)
        cv.contacto = build(Contacto, data.get("contacto") or {})
        def experiencias(lista):
            resultado = []
            for e in lista:
                exp = build(Experiencia, e)
                exp.tareas = [
                    Tarea(texto=t) if isinstance(t, str) else build(Tarea, t)
                    for t in e.get("tareas", [])
                ]
                resultado.append(exp)
            return resultado

        cv.experiencia = experiencias(data.get("experiencia", []))
        cv.proyectos = experiencias(data.get("proyectos", []))
        cv.formacion = [build(Formacion, f) for f in data.get("formacion", [])]
        cv.cursos = [build(Curso, c) for c in data.get("cursos", [])]
        cv.idiomas = [build(Idioma, i) for i in data.get("idiomas", [])]
        cv.perfil = list(data.get("perfil", []))
        cv.competencias = list(data.get("competencias", []))
        cv.secciones_no_usadas = dict(data.get("secciones_no_usadas", {}))
        cv.avisos = list(data.get("avisos", []))
        return cv

    def guardar_json(self, ruta: str | Path) -> None:
        Path(ruta).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def cargar_json(cls, ruta: str | Path) -> "CV":
        return cls.from_dict(json.loads(Path(ruta).read_text(encoding="utf-8")))
