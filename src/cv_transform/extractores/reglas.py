"""Extractor local basado en reglas configurables (sin IA).

Flujo:
1. ``lectores`` convierte el PDF/Word en párrafos con formato.
2. Se divide el documento en secciones reconociendo sus títulos.
3. Cada sección se interpreta con reglas específicas (experiencia, formación…).
4. Se consolidan las experiencias (duplicados, etapas, orden).
"""

from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..fechas import a_meses, buscar_fecha, buscar_rango, es_duracion
from ..lectores import Parrafo, leer_documento, tamano_cuerpo
from ..modelo import CV, Curso, Experiencia, Formacion, Idioma, Tarea
from ..reglas import cargar_reglas
from ..texto import coincide_alguno, dividir_campos, limpiar, normalizar

RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
RE_LINKEDIN = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/[^\s|,;]+", re.I)
RE_WEB = re.compile(
    r"(?:https?://|www\.)[^\s|,;]+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|es|io|net|org|dev|me|eu|info|app)(?:/[^\s|,;]*)?",
    re.I,
)
RE_TELEFONO = re.compile(r"(?<![\w/])(?:\+\d{1,3}[\s.-]?)?(?:\d[\s.-]?){8,11}\d(?![\w/])")
RE_CEFR = re.compile(r"\b([abc][12])\b", re.I)
RE_INSTITUCION = re.compile(
    r"\b(universidad|university|universitat|instituto|institute|escuela|school|colegio|"
    r"college|academia|academy|centro|ies|uned|politecnica|polytechnic)\b"
)
_LIMPIAR_BORDES = " \t|,;–—-·•:"

SECCIONES_CONOCIDAS = ("perfil", "experiencia", "formacion", "cursos", "idiomas", "competencias", "ignorar")


def _min_sin_tildes(texto: str) -> str:
    """Minúsculas y sin tildes conservando la longitud (para mapear posiciones)."""
    salida = []
    for c in texto:
        base = unicodedata.normalize("NFKD", c)
        base = "".join(x for x in base if not unicodedata.combining(x)) or c
        salida.append(base[0].lower() if len(base[0].lower()) == 1 else c)
    return "".join(salida)


def _contiene_palabra(texto_norm: str, palabras: list[str]) -> bool:
    for p in palabras:
        pn = normalizar(p)
        if pn and re.search(r"\b" + re.escape(pn) + r"\b", texto_norm):
            return True
    return False


def _limpiar_campo(texto: str) -> str:
    """Quita separadores de los bordes y paréntesis sueltos, conservando '(UAM)'."""
    texto = limpiar(re.sub(r"[(\[]\s*[)\]]", "", texto))
    while True:
        antes = texto
        texto = texto.strip(_LIMPIAR_BORDES)
        if texto[:1] in "([" and texto.count(texto[0]) > texto.count(")" if texto[0] == "(" else "]"):
            texto = texto[1:]
        if texto[-1:] in ")]" and texto.count(texto[-1]) > texto.count("(" if texto[-1] == ")" else "["):
            texto = texto[:-1]
        if texto == antes:
            return texto


@dataclass
class _Seccion:
    clave: str                  # perfil, experiencia, … , cabecera, desconocida
    titulo: str
    prioridad: int = 1
    parrafos: list[Parrafo] = field(default_factory=list)


class ExtractorReglas:
    nombre = "reglas"

    def __init__(
        self,
        reglas: dict[str, Any] | None = None,
        ruta_reglas: str | Path | None = None,
        hoy: _dt.date | None = None,
    ) -> None:
        self.r = reglas if reglas is not None else cargar_reglas(ruta_reglas)
        self.hoy = hoy

    # ================================================================ API
    def extraer(self, ruta: str | Path) -> CV:
        seps = [s.strip() for s in self.r["experiencia"]["separadores_campo"] if s.strip()]
        return self.extraer_de_parrafos(leer_documento(ruta, seps))

    def extraer_de_parrafos(self, parrafos: list[Parrafo]) -> CV:
        cv = CV()
        secciones = self._segmentar(parrafos)
        sobrantes_cabecera = self._cabecera(cv, secciones, parrafos)

        experiencias: list[tuple[Experiencia, int]] = []
        for s in secciones:
            textos = [p.texto for p in s.parrafos]
            if s.clave == "perfil":
                cv.perfil.extend(textos)
            elif s.clave == "experiencia":
                experiencias.extend((e, s.prioridad) for e in self._experiencia(s.parrafos))
            elif s.clave == "formacion":
                self._formacion(cv, s.parrafos, por_defecto="titulo")
            elif s.clave == "cursos":
                self._formacion(cv, s.parrafos, por_defecto="curso")
            elif s.clave == "idiomas":
                self._idiomas(cv, s.parrafos)
            elif s.clave == "competencias":
                cv.competencias.extend(textos)
            elif s.clave in ("ignorar", "desconocida") and textos:
                cv.secciones_no_usadas.setdefault(s.titulo, []).extend(textos)

        if not cv.perfil and sobrantes_cabecera:
            cv.perfil = sobrantes_cabecera
        cv.experiencia = self._consolidar(experiencias, cv)
        maximo = int(self.r.get("competencias", {}).get("maximo", 0) or 0)
        if maximo:
            cv.competencias = cv.competencias[:maximo]
        self._avisos(cv)
        return cv

    # ======================================================= segmentación
    def _clasificar_titulo(self, p: Parrafo, cuerpo: float, en_cabecera: bool) -> tuple[str, int] | None:
        if p.vineta:
            return None
        n = normalizar(p.texto)
        if not n or len(n.split()) > 8:
            return None
        secciones = self.r["secciones"]
        for clave, conf in secciones.items():
            if coincide_alguno(n, conf.get("titulos_baja_prioridad") or []):
                return clave, 0
        for clave, conf in secciones.items():
            if coincide_alguno(n, conf.get("titulos") or []):
                return clave, 1
        if en_cabecera:
            # Antes del primer título conocido está el nombre en letra grande:
            # no debe confundirse con un título de sección.
            return None
        td = self.r.get("titulo_desconocido", {})
        grande = cuerpo and p.tamano >= cuerpo + float(td.get("diferencia_tamano_minima", 1.0))
        estilo = (p.estilo or "").lower()
        estilo_titulo = estilo.startswith(("heading", "título", "titulo", "encabezado"))
        if (grande or estilo_titulo) and len(n.split()) <= int(td.get("max_palabras", 6)) \
                and not buscar_rango(p.texto) and "@" not in p.texto:
            return "desconocida", 1
        return None

    def _segmentar(self, parrafos: list[Parrafo]) -> list[_Seccion]:
        cuerpo = tamano_cuerpo(parrafos)
        secciones = [_Seccion("cabecera", "Cabecera")]
        for p in parrafos:
            clase = self._clasificar_titulo(p, cuerpo, en_cabecera=len(secciones) == 1)
            if clase:
                secciones.append(_Seccion(clase[0], limpiar(p.texto).rstrip(":"), clase[1]))
            else:
                secciones[-1].parrafos.append(p)
        return secciones

    # ========================================================== cabecera
    def _cabecera(self, cv: CV, secciones: list[_Seccion], todos: list[Parrafo]) -> list[str]:
        cab = secciones[0].parrafos or todos[:8]
        texto = "\n".join(p.texto for p in cab)

        c = cv.contacto
        if m := RE_EMAIL.search(texto):
            c.email = m.group(0)
        if m := RE_LINKEDIN.search(texto):
            c.linkedin = m.group(0)
        resto = RE_LINKEDIN.sub(" ", RE_EMAIL.sub(" ", texto))
        if m := RE_WEB.search(resto):
            c.web = m.group(0)
        if m := RE_TELEFONO.search(RE_WEB.sub(" ", resto)):
            c.telefono = limpiar(m.group(0))

        self._ubicacion(cv, texto)

        # Nombre: el párrafo "con forma de nombre" de mayor tamaño.
        candidatos = [p for p in cab if self._parece_nombre(p.texto)]
        usados: set[int] = set()
        if candidatos:
            nombre = max(candidatos, key=lambda p: p.tamano)
            cv.nombre = limpiar(nombre.texto)
            usados.add(id(nombre))
            idx = cab.index(nombre)
            if idx + 1 < len(cab):
                sig = cab[idx + 1]
                if not self._es_contacto(sig.texto) and len(sig.texto.split()) <= 15:
                    cv.titular = sig.texto
                    usados.add(id(sig))
        cv.iniciales = self._iniciales(cv.nombre)

        # Párrafos largos sin título debajo del nombre: suelen ser el perfil.
        sobrantes = [
            p.texto for p in secciones[0].parrafos
            if id(p) not in usados and not self._es_contacto(p.texto) and len(p.texto.split()) >= 20
        ]
        return sobrantes

    def _parece_nombre(self, texto: str) -> bool:
        t = limpiar(texto)
        palabras = t.split()
        if not 2 <= len(palabras) <= 6:
            return False
        if re.search(r"[\d@|:/]", t) or self._es_contacto(t):
            return False
        n = normalizar(t)
        if any(coincide_alguno(n, conf.get("titulos") or []) for conf in self.r["secciones"].values()):
            return False
        particulas = {normalizar(x) for x in self.r["nombre"]["particulas"]}
        return all(w[0].isupper() or normalizar(w) in particulas for w in palabras if w[0].isalpha())

    def _es_contacto(self, texto: str) -> bool:
        t = RE_EMAIL.sub("", texto)
        t = RE_LINKEDIN.sub("", t)
        t = RE_WEB.sub("", t)
        t = RE_TELEFONO.sub("", t)
        t = self._quitar_ubicacion(t)
        return len(re.sub(r"[\W_]+", "", t)) < 3 and t != texto

    def _paises_regex(self) -> str:
        paises = sorted(self.r["cabecera"]["paises"], key=len, reverse=True)
        return "|".join(re.escape(_min_sin_tildes(p)) for p in paises)

    def _quitar_ubicacion(self, texto: str) -> str:
        n = _min_sin_tildes(texto)
        m = re.search(r"([^\n|,•·;]{2,40}),\s*(" + self._paises_regex() + r")\b", n)
        if m:
            return texto[: m.start()] + texto[m.end():]
        return texto

    def _ubicacion(self, cv: CV, texto: str) -> None:
        n = _min_sin_tildes(texto)
        m = re.search(r"([^\n|,•·;]{2,40}),\s*(" + self._paises_regex() + r")\b", n)
        if m:
            cv.ciudad = limpiar(texto[m.start(1): m.end(1)])
            cv.pais = limpiar(texto[m.start(2): m.end(2)])

    def _iniciales(self, nombre: str) -> str:
        if not nombre:
            return ""
        particulas = {normalizar(x) for x in self.r["nombre"]["particulas"]}
        letras = [w[0].upper() for w in nombre.split() if w[0].isalpha() and normalizar(w) not in particulas]
        return ".".join(letras)

    # ========================================================= experiencia
    @staticmethod
    def _es_linea_corta(p: Parrafo) -> bool:
        t = p.texto.strip()
        return (
            not p.vineta
            and 0 < len(t.split()) <= 8
            and t[-1] not in ".:;,"
            and buscar_rango(t) is None
        )

    def _aplicar_empresa(self, e: Experiencia, texto: str) -> None:
        texto = _limpiar_campo(texto).rstrip(".")
        for patron in self.r["experiencia"].get("patrones_empresa") or []:
            m = re.match(patron, texto, re.I)
            if m:
                for campo, valor in m.groupdict().items():
                    if valor and hasattr(e, campo):
                        setattr(e, campo, _limpiar_campo(valor))
                if e.empresa:
                    return
        e.empresa = texto

    def _experiencia(self, parrafos: list[Parrafo]) -> list[Experiencia]:
        seps = self.r["experiencia"]["separadores_campo"]
        entradas: list[Experiencia] = []
        actual: Experiencia | None = None
        puesto_pendiente = ""
        # (experiencia donde se guardó o None, tarea) de la última línea corta.
        linea_corta: tuple[Experiencia | None, Tarea] | None = None

        for p in parrafos:
            t = p.texto
            rango = None if p.vineta else buscar_rango(t)

            if rango:
                antes = [x for x in map(_limpiar_campo, dividir_campos(t[: rango.pos[0]], seps)) if x]
                despues = [x for x in map(_limpiar_campo, dividir_campos(t[rango.pos[1]:], seps)) if x]
                antes = [x for x in antes if not es_duracion(x)]
                despues = [x for x in despues if not es_duracion(x)]

                puesto = empresa = ""
                if antes and despues:
                    puesto, empresa = antes[0], despues[0]
                elif len(antes) >= 2:
                    puesto, empresa = antes[0], antes[1]
                elif despues:
                    puesto, empresa = puesto_pendiente, despues[0]
                elif len(antes) == 1:
                    empresa = antes[0]
                    if linea_corta:
                        origen, tarea = linea_corta
                        puesto = tarea.texto
                        if origen is not None and tarea in origen.tareas:
                            origen.tareas.remove(tarea)
                else:
                    puesto = puesto_pendiente

                actual = Experiencia(puesto=puesto, inicio=rango.inicio, fin=rango.fin)
                if empresa:
                    self._aplicar_empresa(actual, empresa)
                entradas.append(actual)
                puesto_pendiente = puesto or puesto_pendiente
                linea_corta = None
                continue

            # Línea de puesto sin fechas: "QA Engineer | 2 años, 7 meses".
            # Justo debajo de la cabecera de una experiencia, una línea así es
            # un subtítulo ("Etapa 1 · Pruebas manuales"), salvo que lleve duración.
            partes = dividir_campos(t, [s.strip() for s in seps if s.strip()])
            if not p.vineta and len(partes) >= 2 and not t.rstrip().endswith(".") and len(t) < 120:
                utiles = [x for x in partes if not es_duracion(x)]
                con_duracion = len(utiles) < len(partes)
                tras_cabecera = actual is not None and not actual.tareas
                if utiles and (con_duracion or not tras_cabecera):
                    puesto_pendiente = _limpiar_campo(utiles[0])
                    linea_corta = None
                    continue

            if actual is None:
                linea_corta = (None, Tarea(t, vineta=False)) if self._es_linea_corta(p) else None
                continue

            n = normalizar(t)
            if not p.vineta and n.startswith("proyecto") and ":" in t and not actual.proyecto:
                actual.proyecto = _limpiar_campo(t.split(":", 1)[1]).rstrip(".")
                linea_corta = None
                continue
            if not p.vineta and n.startswith("cliente") and ":" in t and not actual.cliente:
                actual.cliente = _limpiar_campo(t.split(":", 1)[1]).rstrip(".")
                linea_corta = None
                continue
            if not actual.puesto and self._es_linea_corta(p):
                actual.puesto = _limpiar_campo(t)
                puesto_pendiente = actual.puesto
                linea_corta = None
                continue

            tarea = Tarea(t, nivel=p.nivel if p.vineta else 0, vineta=p.vineta)
            actual.tareas.append(tarea)
            linea_corta = (actual, tarea) if self._es_linea_corta(p) else None

        return entradas

    def _misma_empresa(self, a: Experiencia, b: Experiencia) -> bool:
        na, nb = normalizar(a.empresa), normalizar(b.empresa)
        if not na or not nb:
            return False
        return na == nb or (min(len(na), len(nb)) >= 3 and (na in nb or nb in na))

    def _intervalo(self, e: Experiencia) -> tuple[int, int] | None:
        ini = a_meses(e.inicio, hoy=self.hoy)
        fin = a_meses(e.fin, es_fin=True, hoy=self.hoy) if e.fin else a_meses(e.inicio, es_fin=True, hoy=self.hoy)
        if ini is None or fin is None:
            return None
        return ini, fin

    def _consolidar(self, experiencias: list[tuple[Experiencia, int]], cv: CV) -> list[Experiencia]:
        conf = self.r["experiencia"]

        # 1. Descartar entradas de secciones "resumidas" ya cubiertas por la detallada.
        altas = [e for e, prio in experiencias if prio > 0]
        resultado: list[Experiencia] = []
        for e, prio in experiencias:
            if prio == 0 and altas:
                ie = self._intervalo(e)
                cubierta = any(
                    self._misma_empresa(e, a)
                    and ie and (ia := self._intervalo(a))
                    and ie[0] <= ia[1] and ia[0] <= ie[1]
                    for a in altas
                )
                if cubierta:
                    continue
            resultado.append(e)

        # 2. Unir etapas consecutivas de la misma empresa y puesto.
        if conf.get("unir_misma_empresa_y_puesto", True):
            unidas: list[Experiencia] = []
            for e in sorted(resultado, key=lambda x: (self._intervalo(x) or (0, 0))[0]):
                previa = next(
                    (u for u in unidas
                     if self._misma_empresa(u, e) and normalizar(u.puesto) == normalizar(e.puesto)
                     and normalizar(u.cliente) == normalizar(e.cliente)),
                    None,
                )
                iu = self._intervalo(previa) if previa else None
                ie = self._intervalo(e)
                if previa and iu and ie and ie[0] - iu[1] <= 2:
                    if ie[1] >= iu[1]:
                        previa.fin = e.fin
                    previa.tareas.extend(t for t in e.tareas if t not in previa.tareas)
                    previa.proyecto = previa.proyecto or e.proyecto
                    previa.ciudad = previa.ciudad or e.ciudad
                    previa.pais = previa.pais or e.pais
                else:
                    unidas.append(e)
            orden_original = {id(e): i for i, e in enumerate(resultado)}
            resultado = sorted(unidas, key=lambda x: orden_original[id(x)])

        # 3. Ubicación por defecto.
        if conf.get("ubicacion_del_candidato"):
            for e in resultado:
                if not e.ciudad and not e.pais:
                    e.ciudad, e.pais = cv.ciudad, cv.pais

        # 4. De la más reciente a la más antigua.
        if conf.get("ordenar_por_fecha", True):
            def clave(e: Experiencia):
                iv = self._intervalo(e)
                return (iv[1], iv[0]) if iv else (-1, -1)
            resultado.sort(key=clave, reverse=True)
        return resultado

    # =========================================================== formación
    def _formacion(self, cv: CV, parrafos: list[Parrafo], por_defecto: str) -> None:
        conf = self.r["formacion"]
        seps = conf["separadores_campo"]
        ultimo: Formacion | Curso | None = None

        for p in parrafos:
            t = p.texto
            n = normalizar(t)
            inicio = fin = ""
            sin_fechas = t
            if rango := buscar_rango(t):
                inicio, fin = rango.inicio, rango.fin
                sin_fechas = t[: rango.pos[0]] + t[rango.pos[1]:]
            elif fecha := buscar_fecha(t):
                fin = fecha[0]
                sin_fechas = t[: fecha[1][0]] + t[fecha[1][1]:]
            partes = [x for x in map(_limpiar_campo, dividir_campos(sin_fechas, seps)) if x]

            # Línea que solo tiene fechas o solo el centro: completa la anterior.
            if ultimo is not None and not partes and (inicio or fin):
                if isinstance(ultimo, Formacion) and not (ultimo.inicio or ultimo.fin):
                    ultimo.inicio, ultimo.fin = inicio, fin
                elif isinstance(ultimo, Curso) and not ultimo.fecha:
                    ultimo.fecha = fin or inicio
                continue
            if not partes:
                continue
            es_curso = _contiene_palabra(n, conf["palabras_curso"])
            es_titulo = _contiene_palabra(n, conf["palabras_titulo_oficial"])
            if (ultimo is not None and not es_curso and not es_titulo and not p.vineta
                    and RE_INSTITUCION.search(n)):
                if isinstance(ultimo, Formacion) and not ultimo.centro:
                    ultimo.centro = partes[0]
                    ultimo.inicio = ultimo.inicio or inicio
                    ultimo.fin = ultimo.fin or fin
                    continue
                if isinstance(ultimo, Curso) and not ultimo.entidad:
                    ultimo.entidad = partes[0]
                    ultimo.fecha = ultimo.fecha or fin or inicio
                    continue

            tipo = "curso" if es_curso else "titulo" if es_titulo else por_defecto
            if tipo == "curso":
                nombre = self._quitar_prefijo_curso(partes[0])
                ultimo = Curso(nombre=nombre, entidad=partes[1] if len(partes) > 1 else "", fecha=fin or inicio)
                cv.cursos.append(ultimo)
            else:
                ultimo = Formacion(titulo=partes[0], centro=partes[1] if len(partes) > 1 else "",
                                   inicio=inicio, fin=fin)
                cv.formacion.append(ultimo)

    def _quitar_prefijo_curso(self, texto: str) -> str:
        n = _min_sin_tildes(texto)
        for pref in self.r["formacion"].get("prefijos_curso") or []:
            patron = pref[3:].strip() if pref.startswith("re:") else re.escape(_min_sin_tildes(pref))
            m = re.match(r"\s*" + patron + r"\s*", n)
            if m:
                return _limpiar_campo(texto[m.end():])
        return texto

    # ============================================================= idiomas
    def _idiomas(self, cv: CV, parrafos: list[Parrafo]) -> None:
        conf = self.r["idiomas"]
        texto = " | ".join(p.texto for p in parrafos)
        n = _min_sin_tildes(texto)
        nombres = sorted(conf["nombres"], key=len, reverse=True)
        patron = r"\b(" + "|".join(re.escape(_min_sin_tildes(x)) for x in nombres) + r")\b"
        apariciones = list(re.finditer(patron, n))
        niveles = sorted(conf["niveles"].items(), key=lambda kv: len(kv[0]), reverse=True)
        renombrar = {_min_sin_tildes(k): v for k, v in (conf.get("renombrar") or {}).items()}
        originales = {_min_sin_tildes(x): x for x in conf["nombres"]}
        vistos = set()

        for i, m in enumerate(apariciones):
            fin_tramo = apariciones[i + 1].start() if i + 1 < len(apariciones) else len(n)
            tramo = n[m.end(): fin_tramo]
            nivel = ""
            if c := RE_CEFR.search(tramo):
                nivel = c.group(1).upper()
            else:
                for palabra, equivalente in niveles:
                    if re.search(r"\b" + re.escape(_min_sin_tildes(palabra)) + r"\b", tramo):
                        nivel = str(equivalente)
                        break
            clave = m.group(1)
            nombre = renombrar.get(clave, originales.get(clave, clave.capitalize()))
            if nombre in vistos:
                continue
            vistos.add(nombre)
            cv.idiomas.append(Idioma(nombre, nivel, nivel, nivel))

    # ============================================================== avisos
    def _avisos(self, cv: CV) -> None:
        a = cv.avisos
        if not cv.nombre:
            a.append("No se ha encontrado el nombre del candidato.")
        if not cv.perfil:
            a.append("No se ha encontrado el perfil / resumen profesional.")
        if not cv.experiencia:
            a.append("No se ha encontrado experiencia laboral.")
        for e in cv.experiencia:
            ref = e.empresa or e.puesto or "(sin nombre)"
            if not e.empresa:
                a.append(f"Experiencia sin empresa: {ref}")
            if not e.puesto:
                a.append(f"Experiencia sin puesto: {ref}")
            if not e.inicio:
                a.append(f"Experiencia sin fechas: {ref}")
        if not cv.formacion and not cv.cursos:
            a.append("No se ha encontrado formación.")
        for i in cv.idiomas:
            if not i.comprension:
                a.append(f"Idioma sin nivel reconocido: {i.idioma}")
        if not cv.competencias:
            a.append("No se han encontrado competencias / skills.")
        for titulo in cv.secciones_no_usadas:
            a.append(f"Sección no incluida en el formato HI: {titulo}")
