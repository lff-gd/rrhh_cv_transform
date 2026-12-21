import datetime as dt
from pathlib import Path

import pytest
from conftest import poner_fecha_entrada

from kapito import caducidad
from kapito.espacios import RETENCIONES, ErrorEspacio, Espacios, fecha_entrada, ruta_reglas


def _fichero(ruta: Path, contenido: bytes = b"%PDF-1.4 prueba") -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    return ruta


@pytest.fixture
def espacios(tmp_path):
    return Espacios(tmp_path / "Kapito")


@pytest.fixture
def origen(tmp_path):
    """Carpeta de un 'explorador de archivos' con documentos de prueba."""
    base = tmp_path / "explorador"
    _fichero(base / "cv1.pdf")
    _fichero(base / "cv2.docx")
    _fichero(base / "notas.txt")
    _fichero(base / "lote" / "a.pdf")
    _fichero(base / "lote" / "sub" / "b.docx")
    _fichero(base / "lote" / "ignorar.png")
    _fichero(base / "P_Formato.docx")
    _fichero(base / "Formato QA.docx")
    return base


def test_estructura(espacios):
    for nombre in ("Lectura/Candidatos", "Lectura/Plantillas", "Papelera"):
        assert (espacios.raiz / nombre).is_dir()
    assert not (espacios.raiz / "Lectura" / "Documentos").exists()
    assert not (espacios.raiz / "Trabajo").exists() and not (espacios.raiz / "Kapito").exists()


def test_migracion_desde_la_version_anterior(tmp_path, origen):
    """Documentos pasa a Candidatos: cada carpeta, un candidato (con IDs 0001, 0002…);
    cada CV suelto, el suyo con sus K_; las subcarpetas se aplanan."""
    raiz = tmp_path / "Viejo"
    docs = raiz / "Lectura" / "Documentos"
    _fichero(docs / "Candidato_1" / "CV_ya.pdf")
    _fichero(docs / "Candidato_1" / "K_ya (HI).docx")
    _fichero(docs / "Candidato_2" / "sub" / "otro.docx")
    _fichero(docs / "Ana López.pdf")
    _fichero(docs / "K_Ana López (Plantilla HI).docx")
    _fichero(raiz / "Lectura" / "suelto.pdf")
    _fichero(raiz / "Lectura" / "Plantillas" / "QA" / "Formato.docx")
    _fichero(raiz / "Trabajo" / "Formato HI.docx")
    esp = Espacios(raiz)
    lec = esp.lectura
    assert not docs.exists()
    assert {p.relative_to(lec.candidatos_raiz).as_posix() for p in lec.candidatos_raiz.rglob("*") if p.is_file()} == {
        "0001-Candidato_1/CV_ya.pdf", "0001-Candidato_1/K_ya (HI).docx", "0002-Candidato_2/CV_otro.docx",
        "0003-Ana_López/CV_Ana López.pdf", "0003-Ana_López/K_Ana López (Plantilla HI).docx",
        "0004-suelto/CV_suelto.pdf"}
    assert sorted(p.name for p in lec.plantillas_disponibles()) == ["P_Formato HI.docx", "P_Formato.docx"]
    assert not (raiz / "Trabajo").exists() and not (lec.plantillas / "QA").exists()
    assert esp.migracion.documentos[docs / "Ana López.pdf"] == lec.candidatos_raiz / "0003-Ana_López" / "CV_Ana López.pdf"
    assert lec.nuevo_candidato("Nuevo").name == "0005-Nuevo"


def test_candidatos_con_id_y_conteo(espacios, origen):
    lec = espacios.lectura
    r = lec.anadir([origen / "cv1.pdf", origen / "cv2.docx"], lec.candidatos_raiz)
    uno, dos = r.candidatos
    assert (uno.name, dos.name) == ("0001-cv1", "0002-cv2")
    lec.anadir([origen / "cv1.pdf"], uno)                     # otro CV del mismo candidato: conviven
    assert [p.name for p in lec.documentos(uno)] == ["CV_cv1 (2).pdf", "CV_cv1.pdf"]
    assert lec.contar(lec.raiz) == 3
    assert [p.name for p in lec.subcarpetas(lec.raiz)] == ["Candidatos", "Plantillas"]
    assert lec.candidato_de(uno / "CV_cv1.pdf") == uno and lec.es_candidato(uno)

    with pytest.raises(ErrorEspacio):                         # no se crean carpetas
        lec.crear_carpeta(lec.candidatos_raiz, "Libre")
    for fija in (lec.candidatos_raiz, lec.plantillas, lec.raiz):
        with pytest.raises(ErrorEspacio):
            lec.renombrar_carpeta(fija, "Otro")
        assert not lec.se_puede_eliminar(fija)
    assert lec.se_puede_eliminar(uno)
    # Renombrar un candidato conserva su ID.
    assert lec.renombrar_carpeta(uno, "Juan Pérez").name == "0001-Juan_Pérez"


def test_ids_suben_y_vuelven_a_cero(espacios):
    import json

    lec = espacios.lectura
    (lec.raiz / ".candidatos.json").write_text(json.dumps({"ultimo": 9998}), encoding="utf-8")
    assert [lec.nuevo_candidato(n).name for n in ("A", "B", "C")] == ["9999-A", "0000-B", "0001-C"]
    lec.nuevo_candidato("D")                                  # 0002
    (lec.raiz / ".candidatos.json").write_text(json.dumps({"ultimo": 9999}), encoding="utf-8")
    assert lec.nuevo_candidato("E").name == "0003-E"          # 0000-0002 ya están en uso: se saltan


def test_anadir_pone_prefijo_y_reparte_por_raiz(espacios, origen):
    lec = espacios.lectura
    r1 = lec.anadir([origen / "cv1.pdf", origen / "notas.txt"], lec.candidatos_raiz)
    assert [p.name for p in r1.anadidos] == ["CV_cv1.pdf"] and r1.renombrados == 1
    assert [p.name for p in r1.ignorados] == ["notas.txt"] and len(r1.candidatos) == 1
    assert (origen / "cv1.pdf").exists()

    # Plantillas: solo Word, con P_.
    r3 = lec.anadir([origen / "Formato QA.docx", origen / "cv1.pdf"], lec.plantillas)
    assert [p.name for p in r3.anadidos] == ["P_Formato QA.docx"] and [p.name for p in r3.ignorados] == ["cv1.pdf"]
    # En la raíz, el prefijo decide: P_ a Plantillas, el resto es un candidato nuevo.
    r4 = lec.anadir([origen / "P_Formato.docx", origen / "cv2.docx"], lec.raiz)
    assert [p.relative_to(lec.raiz).as_posix() for p in r4.anadidos] == [
        "Plantillas/P_Formato.docx", "Candidatos/0002-cv2/CV_cv2.docx"]


def test_anadir_fecha_de_entrada_es_la_de_la_copia(espacios, origen):
    import os
    import time

    antiguo = time.time() - 400 * 24 * 3600
    os.utime(origen / "cv1.pdf", (antiguo, antiguo))
    copia = espacios.lectura.anadir([origen / "cv1.pdf"], espacios.lectura.documentos_raiz).anadidos[0]
    assert abs(fecha_entrada(copia).timestamp() - time.time()) < 60
    assert abs((origen / "cv1.pdf").stat().st_mtime - antiguo) < 1   # el original no cambia


def test_anadir_carpeta_completa(espacios, origen):
    lec = espacios.lectura
    r = lec.anadir([origen / "lote"], lec.raiz)                      # una carpeta: un candidato
    assert sorted(p.relative_to(lec.candidatos_raiz).as_posix() for p in r.anadidos) == [
        "0001-lote/CV_a.pdf", "0001-lote/CV_b.docx"]


def test_mover_y_renombrar(espacios, origen):
    lec = espacios.lectura
    doc = lec.anadir([origen / "cv1.pdf"], lec.candidatos_raiz).anadidos[0]
    destino = lec.nuevo_candidato("Destino")
    movido = lec.mover(doc, destino)
    assert movido == destino / "CV_cv1.pdf" and not doc.exists()
    nueva = lec.renombrar_carpeta(destino, "Finalistas")
    assert (nueva / "CV_cv1.pdf").exists() and nueva.name.endswith("-Finalistas")
    with pytest.raises(ErrorEspacio):
        lec.mover(nueva / "CV_cv1.pdf", lec.plantillas)            # no se cambia de raíz
    with pytest.raises(ErrorEspacio):
        lec.mover(nueva / "CV_cv1.pdf", lec.candidatos_raiz)       # solo a la carpeta de un candidato
    with pytest.raises(ErrorEspacio):
        lec.mover(nueva, doc.parent)                               # los candidatos no se mueven


def test_renombrar_conserva_extension_y_prefijo(espacios, origen):
    lec = espacios.lectura
    doc = lec.anadir([origen / "cv1.pdf"], lec.candidatos_raiz).anadidos[0]
    nuevo = lec.renombrar(doc, "Candidata QA")
    assert nuevo.name == "CV_Candidata QA.pdf" and nuevo.exists() and not doc.exists()
    assert lec.renombrar(nuevo, "CV_otra.pdf").name == "CV_otra.pdf"
    lec.anadir([origen / "cv1.pdf"], doc.parent)
    with pytest.raises(ErrorEspacio):
        lec.renombrar(doc.parent / "CV_cv1.pdf", "CV_otra")
    with pytest.raises(ErrorEspacio):
        lec.renombrar(doc.parent / "CV_cv1.pdf", "con")


def test_plantilla_viaja_con_sus_reglas(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    plantilla = lec.anadir([origen / "Formato QA.docx"], lec.plantillas).anadidos[0]
    ruta_reglas(plantilla).write_text("nombre: {mostrar: completo}\n", encoding="utf-8")
    renombrada = lec.renombrar(plantilla, "Formato Java")
    assert renombrada.name == "P_Formato Java.docx" and ruta_reglas(renombrada).exists()
    [entrada] = pap.enviar([renombrada])
    assert not ruta_reglas(renombrada).exists() and entrada.reglas
    restaurada = pap.restaurar(entrada.id)
    assert "completo" in ruta_reglas(restaurada).read_text(encoding="utf-8")
    copia = lec.anadir([restaurada], lec.plantillas).anadidos[0]
    assert ruta_reglas(copia).exists()


def test_trasladar_y_apartado(espacios, origen):
    lec = espacios.lectura
    doc = lec.anadir([origen / "cv1.pdf"], lec.candidatos_raiz).anadidos[0]
    carpeta = lec.nuevo_candidato("QA")
    movido = lec.trasladar(doc, carpeta / doc.name)
    assert movido == carpeta / doc.name and not doc.exists()
    with pytest.raises(ErrorEspacio):
        lec.trasladar(carpeta, carpeta / "sub" / "QA")      # dentro de sí misma
    guardado = espacios.apartado.apartar(movido)
    assert not movido.exists() and guardado.exists()
    assert espacios.apartado.recuperar(guardado, movido) == movido and movido.exists()


def test_papelera_enviar_y_restaurar(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    doc = lec.anadir([origen / "cv1.pdf"], lec.candidatos_raiz).anadidos[0]
    carpeta = doc.parent
    [entrada] = pap.enviar([doc])
    assert not doc.exists() and len(pap) == 1 and entrada.origen == f"Lectura/Candidatos/{carpeta.name}"
    assert entrada.fecha_expira is not None                 # un CV recuerda cuándo caduca
    carpeta.rmdir()                                          # aunque ya no exista, se vuelve a crear
    restaurado = pap.restaurar(entrada.id)
    assert restaurado == carpeta / "CV_cv1.pdf" and restaurado.exists() and len(pap) == 0


def test_papelera_restaura_lo_de_la_version_anterior(espacios, origen):
    """Algo eliminado cuando existía «Documentos» vuelve a un candidato (no recrea Documentos)."""
    lec, pap = espacios.lectura, espacios.papelera
    doc = lec.anadir([origen / "cv1.pdf"], lec.candidatos_raiz).anadidos[0]
    [entrada] = pap.enviar([doc])
    import json
    indice = pap.carpeta / "papelera.json"
    datos = json.loads(indice.read_text(encoding="utf-8"))
    datos[0]["origen"] = "Lectura/Documentos/Ventas"
    indice.write_text(json.dumps(datos), encoding="utf-8")
    restaurado = pap.restaurar(entrada.id)
    assert lec.candidato_de(restaurado).name.endswith("-Ventas")
    assert not (lec.raiz / "Documentos").exists()


def test_papelera_candidato_completo(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    [candidato] = lec.anadir([origen / "lote"], lec.candidatos_raiz).candidatos
    entradas = pap.retirar_carpeta(candidato)
    assert sorted(e.nombre for e in entradas) == ["CV_a.pdf", "CV_b.docx"]
    assert not candidato.exists()
    for e in entradas:
        pap.restaurar(e.id)
    assert (candidato / "CV_b.docx").exists()                 # vuelve con su ID


def test_papelera_purga_por_retencion(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    docs = lec.anadir([origen / "cv1.pdf", origen / "cv2.docx"], lec.documentos_raiz).anadidos
    hoy = dt.datetime.now()
    pap.enviar([docs[0]], ahora=hoy - dt.timedelta(days=100))   # antiguo
    pap.enviar([docs[1]], ahora=hoy - dt.timedelta(days=10))    # reciente
    assert pap.purgar(RETENCIONES["3meses"][1], ahora=hoy) == 1
    assert [e.nombre for e in pap.entradas()] == ["CV_cv2.docx"]
    assert pap.purgar(RETENCIONES["semana"][1], ahora=hoy) == 1
    assert [p.name for p in pap.carpeta.iterdir()] == ["papelera.json"]


def test_papelera_eliminar_vaciar_e_indice_danado(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    docs = lec.anadir([origen / "cv1.pdf", origen / "cv2.docx"], lec.documentos_raiz).anadidos
    e1, e2 = pap.enviar(docs)
    pap.eliminar(e1.id)
    assert [e.id for e in pap.entradas()] == [e2.id]
    assert pap.vaciar() == 1 and len(pap) == 0
    (pap.carpeta / "papelera.json").write_text("{no es json", encoding="utf-8")
    assert pap.entradas() == []


# ================================================================ caducidad
def test_fecha_de_caducidad():
    assert caducidad.fecha_caducidad(dt.datetime(2026, 3, 5, 9)) == dt.datetime(2028, 3, 5, 9)
    assert caducidad.fecha_caducidad(dt.datetime(2028, 2, 29)) == dt.datetime(2030, 2, 28)
    assert caducidad.dias_restantes(dt.datetime(2026, 1, 10), dt.datetime(2026, 1, 1)) == 9


def test_caducidad_avisa_retira_y_borra(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    viejo, nuevo = lec.anadir([origen / "cv1.pdf", origen / "cv2.docx"], lec.documentos_raiz).anadidos
    ahora = dt.datetime.now()
    poner_fecha_entrada(viejo, ahora - dt.timedelta(days=2 * 365 - 20))   # caduca en ~20 días
    expira = caducidad.fecha_caducidad(fecha_entrada(viejo))
    convertido = _fichero(viejo.parent / "K_cv1.docx")
    espacios.vinculos.registrar(convertido, viejo, expira)

    # A un mes: aviso (CV y su convertido), nada se mueve.
    rev = caducidad.revisar(espacios, 90, ahora)
    assert {c.ruta for c in rev.avisos} == {viejo, convertido} and not rev.retirados
    assert nuevo not in {c.ruta for c in rev.avisos}

    # A una semana: pasan a «Por expirar» y no se pueden restaurar.
    rev = caducidad.revisar(espacios, 90, expira - dt.timedelta(days=6))
    assert {c.ruta for c in rev.retirados} == {viejo, convertido}
    assert not viejo.exists() and not convertido.exists()
    assert len(pap.por_expirar()) == 2
    with pytest.raises(ErrorEspacio):
        pap.restaurar(pap.por_expirar()[0].id)

    # Llegado el día se borran (aunque la retención de la papelera sea mayor).
    rev = caducidad.revisar(espacios, 365, expira + dt.timedelta(minutes=1))
    assert rev.borrados == 2 and len(pap) == 0


def test_vinculos_siguen_al_cv(espacios, origen):
    lec = espacios.lectura
    cv = lec.anadir([origen / "cv1.pdf"], lec.documentos_raiz).anadidos[0]
    convertido = _fichero(cv.parent / "K_cv1.docx")
    espacios.vinculos.registrar(convertido, cv, None, "P_Formato.docx")
    assert espacios.vinculos.convertidos_de(cv) == [convertido]
    assert lec.es_convertido(convertido) and not lec.es_cv(convertido) and lec.documentos_cv() == [cv]
    nuevo = lec.renombrar(cv, "CV_Ana")
    otro = lec.renombrar(convertido, "Ana")                  # un convertido conserva su K_
    assert otro.name == "K_Ana.docx"
    espacios.vinculos.mover({cv: nuevo, convertido: otro})
    v = espacios.vinculos.de_convertido(otro)
    assert v.cv == nuevo and v.plantilla == "P_Formato.docx"


def test_migracion_del_antiguo_espacio_kapito(tmp_path):
    import json

    raiz = tmp_path / "Viejo"
    _fichero(raiz / "Lectura" / "Documentos" / "ana.pdf")
    _fichero(raiz / "Kapito" / "ana_HI.docx")
    _fichero(raiz / "Kapito" / "suelto_HI.docx")
    (raiz / "Kapito" / ".vinculos.json").write_text(json.dumps(
        {"ana_HI.docx": {"cv": "Lectura/Documentos/ana.pdf", "expira": "2028-01-01T00:00:00"}}), encoding="utf-8")
    esp = Espacios(raiz)
    cv = esp.lectura.candidatos_raiz / "0001-ana" / "CV_ana.pdf"
    assert cv.exists() and not (raiz / "Kapito").exists()
    junto = cv.parent / "K_ana_HI.docx"                       # junto a su CV
    assert junto.exists() and (esp.lectura.candidatos_raiz / "0002-suelto_HI" / "K_suelto_HI.docx").exists()
    v = esp.vinculos.de_convertido(junto)
    assert v.cv == cv and v.expira == dt.datetime(2028, 1, 1)


def test_vinculos_siguen_a_la_migracion(tmp_path):
    raiz = tmp_path / "Viejo"
    cv = _fichero(raiz / "Lectura" / "Documentos" / "QA" / "CV_x.pdf")
    k = _fichero(raiz / "Lectura" / "Documentos" / "QA" / "K_x.docx")
    from kapito.espacios import Vinculos
    Vinculos(raiz).registrar(k, cv, dt.datetime(2028, 1, 1))
    esp = Espacios(raiz)
    nuevo_k = esp.lectura.candidatos_raiz / "0001-QA" / "K_x.docx"
    assert esp.vinculos.de_convertido(nuevo_k).cv == esp.lectura.candidatos_raiz / "0001-QA" / "CV_x.pdf"


def test_referencias_dentro_del_word(tmp_path):
    from docx import Document

    from kapito.referencias import escribir_referencias, leer_referencias

    ruta = tmp_path / "K_x.docx"
    Document().save(str(ruta))
    assert leer_referencias(ruta) is None
    escribir_referencias(ruta, "Lectura/Documentos/CV_x.pdf", "P_Formato.docx", dt.datetime(2028, 5, 1))
    refs = leer_referencias(ruta)
    assert refs.cv == "Lectura/Documentos/CV_x.pdf" and refs.plantilla == "P_Formato.docx"
    assert refs.expira == dt.datetime(2028, 5, 1) and refs.generado is not None


def test_papelera_registra_lo_movido_aunque_uno_falle(espacios, origen):
    lec, pap = espacios.lectura, espacios.papelera
    bueno, bloqueado = lec.anadir([origen / "cv1.pdf", origen / "cv2.docx"], lec.documentos_raiz).anadidos
    with open(bloqueado, "rb"):                           # abierto: Windows no deja moverlo
        with pytest.raises(OSError):
            pap.enviar([bueno, bloqueado])
        assert [e.nombre for e in pap.entradas()] == ["CV_cv1.pdf"] and bloqueado.exists()
        assert pap.enviar([bloqueado], tolerante=True) == []


def test_migracion_con_un_fichero_abierto_se_completa_despues(tmp_path):
    """Un K_ abierto en Word al migrar: no se copia a medias ni se crean candidatos repetidos;
    se queda donde estaba y la próxima vez va al mismo candidato (y su vínculo, a su CV)."""
    from kapito.espacios import Vinculos

    raiz = tmp_path / "Viejo"
    docs = raiz / "Lectura" / "Documentos"
    cv = _fichero(docs / "Candidato_1" / "CV_x.pdf")
    k = _fichero(docs / "Candidato_1" / "K_x.docx")
    _fichero(docs / "Candidato_2" / "CV_y.pdf")
    Vinculos(raiz).registrar(k, cv, dt.datetime(2028, 1, 1))
    with open(k, "rb"):                                   # abierto: Windows no deja moverlo
        lec = Espacios(raiz).lectura
        assert lec.pendientes == [k] and k.exists()
        assert [c.name for c in lec.candidatos()] == ["0001-Candidato_1", "0002-Candidato_2"]
        assert [p.name for p in (lec.candidatos_raiz / "0001-Candidato_1").iterdir()] == ["CV_x.pdf"]
    esp = Espacios(raiz)                                  # se vuelve a abrir, ya cerrado
    uno = esp.lectura.candidatos_raiz / "0001-Candidato_1"
    assert [c.name for c in esp.lectura.candidatos()] == ["0001-Candidato_1", "0002-Candidato_2"]
    assert sorted(p.name for p in uno.iterdir()) == ["CV_x.pdf", "K_x.docx"] and not docs.exists()
    assert esp.vinculos.de_convertido(uno / "K_x.docx").cv == uno / "CV_x.pdf"


def test_vinculo_roto_por_la_migracion_se_repara(tmp_path):
    """Un vínculo que aún apunta a «Documentos/Candidato_1/CV_x.pdf» se une al CV migrado."""
    raiz = tmp_path / "Esp"
    esp = Espacios(raiz)
    uno = esp.lectura.nuevo_candidato("Candidato_1")
    cv = _fichero(uno / "CV_x.pdf")
    otro = esp.lectura.nuevo_candidato("Candidato_1")      # repetido, sin el CV
    k = _fichero(otro / "K_x.docx")
    esp.vinculos.registrar(k, raiz / "Lectura" / "Documentos" / "Candidato_1" / "CV_x.pdf", None)
    assert Espacios(raiz).vinculos.de_convertido(k).cv == cv
