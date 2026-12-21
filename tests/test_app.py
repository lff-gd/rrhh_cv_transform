"""Pruebas de la app de escritorio sin pantalla (Qt en modo offscreen)."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cv_transform.extractores import ExtractorReglas  # noqa: E402
from cv_transform.modelo import Tarea  # noqa: E402
from kapito.config import Configuracion  # noqa: E402
from kapito.servicios import Estado  # noqa: E402
from kapito.ui.conversion import tareas_a_texto, texto_a_parrafos, texto_a_tareas  # noqa: E402
from kapito.ui.editor_cv import EditorCV  # noqa: E402
from conftest import poner_fecha_entrada  # noqa: E402
from kapito.ui.ventana import VentanaPrincipal  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def config(tmp_path):
    s = QSettings(str(tmp_path / "kapito.ini"), QSettings.Format.IniFormat)
    c = Configuracion(s)
    c.plantilla = ""
    c.raiz_espacios = str(tmp_path / "espacios")
    c.carpeta_salida = str(tmp_path / "salida")
    return c


def _esperar(qapp, ventana):
    ventana.pool.waitForDone(10000)
    qapp.processEvents()


def test_conversion_tareas():
    tareas = [Tarea("Uno"), Tarea("Sub", nivel=1), Tarea("Párrafo", vineta=False)]
    texto = tareas_a_texto(tareas)
    assert texto == "- Uno\n    - Sub\nPárrafo"
    assert texto_a_tareas(texto) == tareas
    assert texto_a_parrafos("a\nb\n\n\nc") == ["a b", "c"]


def test_editor_ida_y_vuelta(qapp, cv_docx, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    editor = EditorCV()
    editor.cargar(cv)
    assert editor.leer() == cv


def test_editor_cambios(qapp, cv_docx, hoy):
    cv = ExtractorReglas(hoy=hoy).extraer(cv_docx)
    editor = EditorCV()
    editor.cargar(cv)
    editor.iniciales.setText("X.Y.Z")
    exp = editor.experiencia
    exp.lista.setCurrentRow(1)
    exp.entradas["puesto"].setText("Jefa de Proyecto")
    exp.tareas.setPlainText("- Nueva tarea\n    - Detalle")
    exp.lista.setCurrentRow(0)          # al cambiar de fila se guarda la anterior
    exp._mover(1)                       # la primera pasa a segunda posición
    leido = editor.leer()
    assert leido.iniciales == "X.Y.Z"
    assert leido.experiencia[0].puesto == "Jefa de Proyecto"
    assert [t.texto for t in leido.experiencia[0].tareas] == ["Nueva tarea", "Detalle"]
    assert leido.experiencia[1].empresa == "Acme Software"


def test_error_de_reglas_se_explica(qapp, config, cv_docx, monkeypatch):
    def sin_reglas(*_a, **_k):
        raise FileNotFoundError(2, "No such file", "reglas_por_defecto.yaml")

    monkeypatch.setattr(config, "cargar_reglas", sin_reglas)
    ventana = VentanaPrincipal(config)
    ventana.anadir_documentos([str(cv_docx)])
    [doc] = ventana.documentos.values()
    assert doc.estado == Estado.ERROR
    assert "Falta el fichero de reglas" in doc.error
    assert "reglas_por_defecto.yaml" in ventana.panel.texto_documento(doc.ruta)
    ventana.close()


def test_ventana_extrae_y_genera(qapp, config, cv_docx, cv_pdf, tmp_path):
    ventana = VentanaPrincipal(config)
    assert "Kapito" in ventana.windowTitle()
    ventana.anadir_documentos([str(cv_docx), str(cv_pdf), str(tmp_path / "nota.txt")])
    _esperar(qapp, ventana)

    # Cada CV es un candidato nuevo, con su carpeta «ID-Nombre»; los originales siguen en su sitio.
    lec = ventana.espacios.lectura
    c1, c2 = lec.candidatos()
    assert (c1.name, c2.name) == ("0001-ficticio", "0002-ficticio")
    assert [p.name for p in lec.documentos(c1)] == ["CV_ficticio.docx"]
    assert [p.name for p in lec.documentos(c2)] == ["CV_ficticio.pdf"]
    assert cv_docx.exists() and cv_pdf.exists()
    assert ventana.panel.conteo(c1) == "1" and ventana.panel.conteo(c2) == "1"

    docs = list(ventana.documentos.values())
    assert len(docs) == 2 and all(d.cv is not None for d in docs)
    assert ventana.editor.nombre.text() == "Ana María García de la Fuente"

    # Antes de convertir: estado azul (sin convertir) en los dos CVs.
    ventana.panel.poner_modo("docs")
    assert all(ventana.panel._items[p].toolTip(1).startswith("Sin convertir") for p in lec.documentos_cv())
    ventana.panel.poner_modo("todo")
    ventana.editor.iniciales.setText("A.G.")
    ventana.generar_todos()
    # En la carpeta de su candidato, junto a su CV, con K_.
    salidas = ventana.espacios.lectura.convertidos()
    assert len(salidas) == 2 and {p.parent for p in salidas} == {c1, c2}
    assert all(p.name.startswith("K_ficticio") for p in salidas)
    assert all(d.estado == Estado.GENERADO for d in docs)
    assert ventana._actual.cv.iniciales == "A.G."               # lo editado se usa al generar
    assert ventana._avisos and ventana._avisos[-1].exito           # aviso blanco hielo
    # El ojo: Ver Docs (solo CVs), Ver Kapito (solo generados), Ver Plantillas, Ver Todo.
    panel = ventana.panel
    panel.poner_modo("docs")
    assert sorted(panel.documentos_mostrados()) == sorted(lec.documentos_cv())
    assert {panel.tabla.topLevelItem(i).text(3) for i in range(2)} == {"0001", "0002"}   # columna ID
    assert panel.tabla.header().visualIndex(3) == 2                   # ID, justo después de Estado
    assert all(panel._items[p].toolTip(1).startswith("Convertido") for p in lec.documentos_cv())   # verde
    panel.poner_modo("kapito")
    assert sorted(panel.documentos_mostrados()) == salidas and config.lectura_modo == "kapito"
    assert ventana._texto_estado(salidas[0]).startswith("Convertido: de «CV_ficticio")
    assert ventana._actual is not None and ventana.conversor.original is not None   # el filtro no lo quita
    panel.poner_modo("plantillas")
    assert all(lec.es_plantilla(p) for p in panel.documentos_mostrados())
    assert panel.tabla.isColumnHidden(3)
    panel.poner_modo("todo")
    assert panel.ruta.isHidden()                       # sin ruta: se sube con «..»
    ventana.close()


def test_candidatos_mover_y_papelera(qapp, config, cv_docx, cv_pdf, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from kapito.ui.arrastre import mime_documentos

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    lec = ventana.espacios.lectura
    ventana.anadir_documentos([cv_docx, cv_pdf])
    _esperar(qapp, ventana)
    c1, c2 = lec.candidatos()
    doc_pdf = c2 / "CV_ficticio.pdf"
    cv_antes = ventana.documentos[doc_pdf.resolve()].cv
    assert cv_antes is not None

    # Arrastrar un documento a otro candidato: se mueve (y conserva lo extraído).
    panel._soltado(c1, mime_documentos([doc_pdf]))
    movido = c1 / "CV_ficticio.pdf"
    assert movido.exists() and not doc_pdf.exists()
    assert ventana.documentos[movido.resolve()].cv is cv_antes
    assert panel.conteo(c1) == "2" and panel.conteo(c2) == "0"
    # Suelto en «Candidatos» (fuera de un candidato) no se mueve.
    mensajes = []
    panel.mensaje.connect(mensajes.append)
    panel._soltado(lec.candidatos_raiz, mime_documentos([movido]))
    assert movido.exists() and mensajes

    # Soltar en la zona de papelera.
    docx = c1 / "CV_ficticio.docx"
    ventana.zona_papelera.enviar.emit([docx])
    assert not docx.exists() and ventana.zona_papelera.cantidad == 1
    assert panel.conteo(c1) == "1"
    assert docx.resolve() not in ventana.documentos

    # Restaurar desde la papelera.
    entrada = ventana.espacios.papelera.entradas()[0]
    ventana.espacios.papelera.restaurar(entrada.id)
    ventana._papelera_cambiada()
    assert docx.exists() and ventana.zona_papelera.cantidad == 0

    # Eliminar un candidato: sus documentos, a la papelera; se puede deshacer.
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    panel.eliminar_carpeta(c1)
    assert not c1.exists() and ventana.zona_papelera.cantidad == 2
    panel.acc_deshacer.trigger()
    assert (c1 / "CV_ficticio.docx").exists() and ventana.zona_papelera.cantidad == 0
    ventana.close()


def test_papelera_retencion_y_purga_al_arrancar(qapp, config, cv_docx):
    import datetime as dt

    from kapito.espacios import Espacios

    assert config.retencion_papelera == "mes"             # valor por defecto: 30 días
    esp = Espacios(config.raiz_espacios)
    copia = esp.lectura.anadir([cv_docx], esp.lectura.raiz).anadidos[0]
    esp.papelera.enviar([copia], ahora=dt.datetime.now() - dt.timedelta(days=95))

    ventana = VentanaPrincipal(config)        # al arrancar se purga lo caducado (> 30 días)
    assert len(ventana.espacios.papelera) == 0 and ventana.zona_papelera.cantidad == 0

    copia = esp.lectura.anadir([cv_docx], esp.lectura.raiz).anadidos[0]
    esp.papelera.enviar([copia], ahora=dt.datetime.now() - dt.timedelta(days=10))
    ventana.cambiar_retencion("anio")
    assert len(ventana.espacios.papelera) == 1
    ventana.cambiar_retencion("semana")       # 10 días > 1 semana: se borra
    assert len(ventana.espacios.papelera) == 0
    assert config.retencion_papelera == "semana"
    assert ventana._acciones_retencion["semana"].isChecked()
    ventana.close()


def test_iconos_dibujados(qapp):
    from kapito.ui.iconos import icono_bloque, icono_carpeta, icono_dividir, icono_filtro

    for icono in (icono_carpeta("+"), icono_carpeta("-"), icono_carpeta("editar"), icono_dividir(),
                  icono_filtro(), icono_bloque("maximizar"), icono_bloque("flotar")):
        assert not icono.isNull() and not icono.pixmap(24, 24).isNull()
    from kapito.ui.iconos import ESTADOS_ICONO, icono_estado, icono_subir

    for icono in (icono_subir(), *(icono_estado(t) for t in ESTADOS_ICONO)):
        assert not icono.isNull() and not icono.pixmap(18, 18).isNull()


def test_bloques_disposiciones_y_maximizar(qapp, config):
    from PySide6.QtWidgets import QMenu

    ventana = VentanaPrincipal(config)
    ventana.resize(1300, 760)
    ventana.show()
    qapp.processEvents()
    gestor = ventana.gestor
    e, o, d, p = ventana.bloques
    assert all(b.abierto for b in ventana.bloques)
    # Por defecto: 1 Espacio arriba y 2 Conversor debajo | 3 Documentos | 4 Editor de plantillas.
    assert o.titulo == "Documentos"
    ge, gd, go, gp = e.grupo, d.grupo, o.grupo, p.grupo
    assert len({ge, gd, go, gp}) == 4
    assert ge.geometry().bottom() < gd.geometry().top() and abs(ge.geometry().left() - gd.geometry().left()) < 5
    assert gd.geometry().right() < go.geometry().left() < gp.geometry().left()
    ventana.aplicar_disposicion("columnas")
    qapp.processEvents()
    # Tres columnas: Espacios | Documentos | Conversor y Editor en pestañas.
    g0, g1, g2 = e.grupo, o.grupo, d.grupo
    assert g0.geometry().right() < g1.geometry().left() < g2.geometry().left()
    assert g2.bloques == [d, p] and g2.activo is d and g2.pila.currentWidget() is d
    # La tira reserva su alto: el contenido empieza debajo de ella.
    assert e.mapTo(g0, e.rect().topLeft()).y() >= g0.tira.height()

    # Botones: la pestaña activa con maximizar y cerrar; cerrar el bloque entero, siempre
    # (también con una sola pestaña).
    t2 = g2.tira
    assert t2.btn_maximizar.isVisibleTo(t2) and t2.btn_cerrar.isVisibleTo(t2)
    assert t2.btn_cerrar_todo.isVisibleTo(t2) and g0.tira.btn_cerrar_todo.isVisibleTo(g0.tira)
    assert "este bloque" in g0.tira.btn_cerrar_todo.toolTip()
    assert not t2.btn_acoplar.isVisibleTo(t2)

    # Maximizar: el grupo ocupa la ventana y los demás se ocultan; otra pulsación restaura.
    assert g1.tira.btn_ocultos.isHidden() and g1.tira.btn_restaurar.isHidden()
    g1.tira.btn_maximizar.click()
    qapp.processEvents()
    assert g1.isVisible() and not g0.isVisible() and not g2.isVisible() and g1.maximizado
    assert ventana.acc_restaurar_bloques.isEnabled()
    # Se ve que hay bloques ocultos (cuántos y cuáles) y cómo salir (botón y Esc).
    ocultos = gestor.ocultos()
    assert set(ocultos) == {b for g in (g0, g2) for b in g.bloques}
    assert not g1.tira.btn_ocultos.isHidden() and not g1.tira.btn_ocultos.icon().isNull()
    assert g1.tira.btn_ocultos.toolTip().count("•") == len(ocultos)      # cuáles, en el aviso
    assert not g1.tira.btn_restaurar.isHidden()
    assert "Esc" in [s.toString() for s in ventana.acc_restaurar_bloques.shortcuts()]
    menu = QMenu()
    gestor.rellenar_menu_ocultos(menu)
    textos = [a.text() for a in menu.actions() if a.text()]
    assert textos[-1].startswith("Restaurar todos") and len(textos) == len(ocultos) + 1
    next(a for a in menu.actions() if a.text() == f"Mostrar «{d.titulo}»").trigger()   # ver uno
    qapp.processEvents()
    assert not g1.maximizado and g2.isVisible() and d.grupo.activo is d
    g1.tira.btn_maximizar.click()
    qapp.processEvents()
    g1.tira.btn_restaurar.click()                        # o el botón de restaurar
    qapp.processEvents()
    assert g0.isVisible() and not g1.maximizado
    g1.tira.btn_maximizar.click()
    qapp.processEvents()
    g1.tira.btn_maximizar.click()
    qapp.processEvents()
    assert g0.isVisible() and g2.isVisible() and not g1.maximizado

    # Reordenar pestañas y cambiar la activa.
    g2.mover(0, 1)
    g2.activar(d)
    assert g2.bloques == [p, d] and g2.pila.currentWidget() is d

    # «+»: los bloques cerrados; se añaden como pestaña a ese grupo.
    t2.btn_cerrar.click()                                    # cierra la activa (Conversor)
    assert not d.abierto and g2.activo is p and not d.accion_ver.isChecked()
    menu = QMenu()
    gestor.rellenar_menu_anadir(g0, menu)
    assert [a.text() for a in menu.actions()] == ["Añadir «Conversor»"]
    menu.actions()[0].trigger()
    assert d.grupo is g0 and g0.activo is d
    # «cerrar todo» cierra el grupo; el menú Ver los vuelve a abrir.
    g0.tira.btn_cerrar_todo.click()
    qapp.processEvents()
    assert not e.abierto and not d.abierto and g0.isHidden()
    e.accion_ver.trigger()
    assert e.abierto and e.grupo.isVisible()

    # Ventana aparte y de vuelta a la ventana con su botón.
    ventana.aplicar_disposicion("columnas")
    qapp.processEvents()
    gestor._hacer_flotante(o.grupo, o.grupo.size(), o.grupo.mapToGlobal(o.grupo.rect().topLeft()))
    assert o.grupo.isFloating() and o.grupo.tira.btn_acoplar.isVisibleTo(o.grupo.tira)
    o.grupo.tira.btn_acoplar.click()
    qapp.processEvents()
    assert not o.grupo.isFloating() and o.grupo.isVisible()

    # «+»: el primero de la tira; con todos los bloques abiertos no hace falta y no se ve.
    ventana.aplicar_disposicion("columnas")
    qapp.processEvents()
    assert all(g.tira.btn_anadir.isHidden() for g in gestor.visibles())
    gestor.cerrar(p)
    qapp.processEvents()
    t = e.grupo.tira
    assert not t.btn_anadir.isHidden() and t._derecha()[0] is t.btn_anadir
    gestor.abrir(p, d.grupo)
    qapp.processEvents()

    # Cerrar el bloque maximizado (con «cerrar todo»): se sale de maximizado y los demás vuelven.
    gm = o.grupo
    gestor.alternar_maximizado(gm)
    qapp.processEvents()
    gm.tira.btn_cerrar_todo.click()
    qapp.processEvents()
    assert not gestor.maximizado and not o.abierto and e.grupo.isVisible() and d.grupo.isVisible()
    assert ventana.sin_bloques.isHidden()

    # Sin ningún bloque a la vista: en el centro, «Abrir un bloque».
    for g in list(gestor.visibles()):
        gestor.cerrar_grupo(g)
    qapp.processEvents()
    assert not ventana.sin_bloques.isHidden()
    menu = QMenu()
    ventana._rellenar_menu_abrir(menu)
    next(a for a in menu.actions() if a.text() == f"Abrir «{e.titulo}»").trigger()
    qapp.processEvents()
    assert e.abierto and e.grupo.isVisible() and ventana.sin_bloques.isHidden()

    # Disposiciones: Conversor arriba y dos debajo, sin agrandar la ventana; y «Dos zonas».
    ventana.aplicar_disposicion("filas")
    qapp.processEvents()
    assert d.grupo.geometry().bottom() < e.grupo.geometry().top()
    assert e.grupo.geometry().right() < o.grupo.geometry().left()
    assert ventana.height() <= 760
    sel = ventana.selector_disposicion
    assert set(sel.botones) == {"estandar", "columnas", "filas", "pestanas"}
    sel.botones["pestanas"].click()
    qapp.processEvents()
    assert o.grupo is d.grupo is p.grupo and o.grupo.bloques == [o, d, p] and d.grupo.activo is d
    ventana.close()

    # La disposición (zonas y pestañas) se guarda al cerrar y se recupera al abrir.
    otra = VentanaPrincipal(config)
    oe, oo, od, op = otra.bloques
    assert oo.grupo is od.grupo is op.grupo and oo.grupo.bloques == [oo, od, op] and od.grupo.activo is od
    assert oe.grupo is not oo.grupo
    otra.close()


def test_visor_muestra_el_original(qapp, config, cv_pdf, cv_docx):
    ventana = VentanaPrincipal(config)
    ventana.show()
    ventana.anadir_documentos([cv_pdf])
    _esperar(qapp, ventana)
    documentos = ventana.visor                       # bloque «Documentos», con pestañas
    visor = documentos.pestanas.currentWidget()
    assert documentos.ruta.name == "CV_ficticio.pdf" and documentos.es_rapida(documentos.ruta)
    assert visor.paginas_mostradas() >= 1
    visor.cambiar_zoom(1.25)
    assert not visor.btn_ajustar.isChecked()

    # El PDF se lee en memoria: se puede enviar a la papelera mientras se ve (su pestaña se cierra).
    assert ventana.panel.enviar_a_papelera([documentos.ruta]) == 1
    assert documentos.ruta is None and documentos.pestanas.count() == 0

    ventana.anadir_documentos([cv_docx])
    _esperar(qapp, ventana)
    visor = documentos.pestanas.currentWidget()
    assert visor.pila.currentWidget() is visor.texto
    assert "Ana María García de la Fuente" in visor.texto.toPlainText()

    # Vista rápida: elegir otro la sustituye; dejarlo abierto (doble clic, arrastrar o «+») no.
    cv = documentos.ruta
    otro = ventana.espacios.lectura.anadir([cv_pdf], ventana.espacios.lectura.candidatos_raiz).anadidos[0]
    documentos.cargar(otro)
    assert documentos.pestanas.count() == 1 and documentos.ruta == otro
    documentos.fijar(0)                                # doble clic en su pestaña
    documentos.cargar(cv)
    assert documentos.pestanas.count() == 2 and documentos.es_rapida(cv) and not documentos.es_rapida(otro)
    documentos.anadir(cv)                              # arrastrarlo / «+»: queda fijo
    assert not documentos.es_rapida(cv)
    documentos.cargar(otro)                            # ya abierto: solo se activa
    assert documentos.pestanas.count() == 2 and documentos.ruta == otro
    ventana.close()


def test_lectura_vistas_fecha_y_filtros(qapp, config, cv_docx, cv_pdf):
    import datetime as dt

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    lec = ventana.espacios.lectura
    assert panel.modo == "todo" and not panel.dividida        # «Ver Todo» por defecto: las carpetas
    assert set(panel.botones_modo) == {"docs", "plantillas", "kapito", "todo"}
    assert list(panel.botones_modo) == ["todo", "docs", "plantillas", "kapito"]     # Todo, el primero
    assert [b.text() for b in panel.botones_modo.values()] == ["Todo", "Candidatos", "Plantillas", "Convertidos"]
    # Solo el activo despliega su nombre junto al icono (los demás, al pasar el ratón).
    todo, docs = panel.botones_modo["todo"], panel.botones_modo["docs"]
    assert todo.nombre_visible and not docs.nombre_visible
    assert todo.sizeHint().width() > docs.sizeHint().width()
    docs._ajustar(True)                                            # ratón encima
    assert docs.nombre_visible
    docs._ajustar(False)
    c1 = lec.nuevo_candidato("Candidato_1")
    c2 = lec.nuevo_candidato("Candidato_2")
    docx = lec.anadir([cv_docx], c1).anadidos[0]
    viejo = lec.anadir([cv_pdf], c2).anadidos[0]
    poner_fecha_entrada(viejo, dt.datetime(2026, 1, 10, 9, 30))
    panel.refrescar(lec.candidatos_raiz)

    # Explorador: candidatos y documentos en el mismo árbol, con fecha, recuento e icono de su tipo.
    assert set(panel.documentos_mostrados()) == {docx, viejo}
    assert panel.conteo(lec.candidatos_raiz) == "2" and panel.conteo(c1) == "1"
    assert panel._items[viejo].text(2) == "10/01/2026"
    assert not panel._items[viejo].icon(0).isNull()

    # Buscador por nombre: oculta lo que no coincide (y las carpetas vacías).
    panel.buscador.setText("DOCX")
    assert panel.documentos_mostrados() == [docx]
    assert panel.conteo(lec.candidatos_raiz) == "1" and panel.conteo(c2) == ""
    panel.buscador.clear()

    # Cabecera: ojo, filtro y lupa en columna, del mismo tamaño; recuentos junto al ojo.
    assert panel.ojo.size() == panel.embudo.size() == panel.lupa.size()
    assert panel.ojo.x() == panel.embudo.x() == panel.lupa.x()
    total = len(panel._fechas)                     # «Todo»: los CVs y las plantillas
    assert (panel.num_candidatos.text(), panel.num_documentos.text()) == ("2", str(total))

    # Calendario: emerge encima (no ensancha el panel); con un intervalo, el filtro se pone, el
    # botón se pinta de azul y aparecen el intervalo y quitar filtros.
    assert not panel.btn_quitar_filtros.isEnabled() and panel.texto_resumen.isHidden()
    assert not panel.btn_calendario.property("activo")
    panel.abrir_calendario()
    assert panel.filtros.isVisible() and panel.filtros.isWindow()
    assert not panel.filtros.chk_fechas.isChecked()
    panel.filtros.poner_rango(dt.date(2026, 1, 1), dt.date(2026, 1, 31))
    assert panel.documentos_mostrados() == [viejo] and panel.num_documentos.text() == f"1/{total}"
    assert panel.texto_resumen.text() == "01/01/2026 – 31/01/2026" and panel.btn_quitar_filtros.isEnabled()
    assert panel.btn_calendario.property("activo")
    panel.filtros.hide()                           # cerrar el calendario no quita el filtro
    assert panel.documentos_mostrados() == [viejo] and not panel.texto_resumen.isHidden()
    panel.btn_quitar_filtros.click()
    assert len(panel.documentos_mostrados()) == 2 and panel.texto_resumen.isHidden()
    assert not panel.btn_calendario.property("activo")

    # Papelera y Descargar: si uno resume su texto, el otro también.
    t1, t2 = ventana.zona_papelera.texto, ventana.zona_descarga.texto
    t1.resize(115, 40)                             # ahí no caben las 2 líneas del texto largo
    t2.resize(400, 40)
    t1.ajustar_grupo()
    assert t1.text().replace("\n", " ") == t2.text().replace("\n", " ") == "Arrastra Ficheros"
    from PySide6.QtGui import QFontMetrics

    from kapito.ui.papelera import TEXTO_CORTO

    ancho = next(w for w in range(200, 30, -1)     # ancho en el que el texto corto ocupa 2 líneas…
                 if t1.lineas(TEXTO_CORTO, w) == 2
                 and QFontMetrics(t1.font()).horizontalAdvance("Arrastra") <= w)
    t1.resize(ancho, 40)
    t1.ajustar_grupo()
    assert t1.lineas(t1.text(), t1.width()) == 2
    assert t2.text() == "Arrastra\nFicheros"       # … y la otra zona también se parte en 2

    # Ver Docs: lista de todos los CVs con su candidato; se recuerda al volver a abrir.
    panel.botones_modo["docs"].click()
    assert panel.dividida and panel.ruta.isHidden() and panel.tabla.isVisibleTo(panel)
    assert set(panel.documentos_mostrados()) == {docx, viejo} and config.lectura_modo == "docs"
    assert "candidatos" in panel.btn_nueva.toolTip()
    panel.buscador.setText("pdf")
    assert panel.documentos_mostrados() == [viejo]
    ventana.close()

    otra = VentanaPrincipal(config)
    assert otra.panel.modo == "docs"
    otra.close()


def test_lectura_navegar_con_ruta_y_doble_clic(qapp, config, cv_docx, cv_pdf):
    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    lec = ventana.espacios.lectura
    cands = lec.candidatos_raiz
    ana = lec.nuevo_candidato("Ana")
    dentro = lec.anadir([cv_pdf], ana).anadidos[0]
    [luis] = lec.anadir([cv_docx], cands).candidatos

    # En la raíz solo están las dos carpetas fijas, que no se renombran ni eliminan.
    panel.poner_modo("todo")
    panel.refrescar(lec.raiz)
    assert panel.ruta.nombres == ["Kapito"] and not panel.ruta.btn_subir.isEnabled()
    assert [panel.explorador.topLevelItem(i).text(0) for i in range(2)] == ["Candidatos", "Plantillas"]
    assert "candidatos" in panel.btn_nueva.toolTip()            # en la raíz se añaden candidatos
    panel.refrescar(marcar=cands)
    assert panel.carpeta_seleccionada() == cands and not panel.btn_renombrar.isEnabled()   # fija

    # Doble clic en una carpeta: se entra en ella y la ruta la muestra.
    panel.explorador.itemDoubleClicked.emit(panel._buscar_carpeta(panel.explorador, cands), 0)
    assert panel.carpeta_actual == cands
    panel.refrescar(marcar=ana)
    assert panel.btn_renombrar.isEnabled()                         # un candidato sí se renombra
    panel._abrir(panel._buscar_carpeta(panel.explorador, ana))
    assert panel.ruta.nombres == ["Kapito", "Candidatos", ana.name]
    assert panel.documentos_mostrados() == [dentro] and panel.documentos_de_carpeta() == [dentro]
    assert ana.name in panel.btn_nueva.toolTip()                  # dentro, se añade a ese candidato

    # Un tramo de la ruta lleva a esa carpeta; subir deja marcada la carpeta de la que se viene.
    panel.ruta.segmentos[-2].click()
    assert panel.carpeta_actual == cands
    panel.navegar(ana)
    panel.subir()
    assert panel.carpeta_actual == cands and panel.carpeta_seleccionada() == ana

    # Soltar un documento en otro candidato (fila de la carpeta o «..» no valen fuera de un candidato).
    from kapito.ui.arrastre import mime_documentos

    panel._soltado(luis, mime_documentos([dentro]))
    assert (luis / dentro.name).exists() and not dentro.exists()
    # Las reglas de una plantilla se ven debajo de ella; elegirlas es elegir la plantilla.
    [plantilla] = lec.anadir([cv_docx], lec.plantillas).anadidos
    from kapito.espacios import ruta_reglas

    ruta_reglas(plantilla).write_text("nombre: {}\n", encoding="utf-8")
    panel.navegar(lec.plantillas)
    item = panel._items[plantilla]
    assert item.childCount() == 1 and item.child(0).text(0).endswith(".reglas.yaml")
    ventana.close()


def test_lectura_estados_con_iconos_e_informe(qapp, config, cv_docx, monkeypatch):
    def sin_reglas(*_a, **_k):
        raise FileNotFoundError(2, "No such file", "reglas_por_defecto.yaml")

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    ventana.anadir_documentos([cv_docx])
    _esperar(qapp, ventana)
    [doc] = ventana.documentos.values()
    item = panel._items[doc.ruta]
    assert not item.icon(1).isNull() and item.text(1) == ""
    assert ventana._texto_estado(doc.ruta).startswith("Revisar")     # el CV de prueba tiene avisos
    # Sin Plantilla HI configurada (ni junto a la app), un documento correcto lleva un aviso.
    config.plantilla = ""                                # sin plantilla: no es un aviso (no hay de base)
    doc.estado = Estado.LISTO
    assert ventana._texto_estado(doc.ruta).startswith("Listo")
    config.plantilla = str(cv_docx)                      # cualquier fichero existente
    assert ventana._texto_estado(doc.ruta).startswith("Listo")
    # Generado, pero el Word se ha borrado: se ha roto el vínculo.
    doc.estado, doc.salida = Estado.GENERADO, cv_docx.parent / "no_existe_HI.docx"
    assert "vínculo" in ventana._texto_estado(doc.ruta)

    # Con error: clic en el documento -> informe con el detalle.
    monkeypatch.setattr(config, "cargar_reglas", sin_reglas)
    ventana.reprocesar_actual()
    assert ventana._texto_estado(doc.ruta).startswith("Error")
    pedidos = []
    panel.informe_error.connect(pedidos.append)
    panel._clic(panel._items[doc.ruta], 0)
    assert pedidos == [doc.ruta]
    dialogo = ventana.mostrar_informe(doc.ruta)
    assert "reglas_por_defecto.yaml" in dialogo.detalle.toPlainText()
    dialogo.copiar()
    assert "Falta el fichero de reglas" in QApplication.clipboard().text()
    dialogo.close()
    ventana.close()


def test_lectura_copiar_pegar_deshacer_rehacer_y_renombrar(qapp, config, cv_docx, cv_pdf, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    lec = ventana.espacios.lectura
    destino = lec.nuevo_candidato("Destino")
    doc = lec.anadir([cv_pdf], lec.candidatos_raiz).anadidos[0]
    panel.refrescar(seleccionar_documento=doc)

    # Copiar y pegar en otro candidato; deshacer quita la copia y rehacer la devuelve.
    panel.copiar()
    assert [u.toLocalFile() for u in QApplication.clipboard().mimeData().urls()] == [doc.as_posix()]
    panel.navegar(destino)
    panel.pegar()
    copia = destino / doc.name
    assert copia.exists() and doc.exists()
    panel.acc_deshacer.trigger()
    assert not copia.exists() and doc.exists()
    panel.acc_rehacer.trigger()
    assert copia.exists()
    assert panel.acc_deshacer.shortcuts()[0].toString() == "Ctrl+Z"
    assert [s.toString() for s in panel.acc_rehacer.shortcuts()][0] == "Ctrl+Shift+Z"

    # Renombrar (Ctrl+R) y deshacer.
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Candidata QA", True))
    assert panel.acc_renombrar.shortcuts()[0].toString() == "Ctrl+R"
    panel.renombrar(copia)
    renombrada = destino / "CV_Candidata QA.pdf"
    assert renombrada.exists() and not copia.exists()
    panel.acc_deshacer.trigger()
    assert copia.exists() and not renombrada.exists()
    # Renombrar un candidato conserva su ID.
    panel.renombrar(destino)
    nuevo_nombre = destino.with_name(destino.name[:5] + "Candidata_QA")
    assert nuevo_nombre.is_dir() and not destino.exists()
    panel.acc_deshacer.trigger()
    assert destino.is_dir()

    # Mover y quitar a la papelera también se deshacen; añadir un candidato, también.
    panel.navegar(lec.candidatos_raiz)
    panel.mover_a([doc], destino)
    movido = destino / doc.name
    assert not doc.exists() and ruta_existe(destino, " (2)")
    panel.acc_deshacer.trigger()
    assert doc.exists()
    panel.enviar_a_papelera([doc])
    assert not doc.exists() and ventana.zona_papelera.cantidad == 1
    panel.acc_deshacer.trigger()
    assert doc.exists() and ventana.zona_papelera.cantidad == 0
    resultado = panel.anadir_rutas([cv_docx])
    _esperar(qapp, ventana)                              # que termine de leerlo antes de deshacer
    [nuevo] = resultado.candidatos
    assert nuevo.is_dir() and lec.candidatos_raiz.is_dir()
    panel.acc_deshacer.trigger()
    assert not nuevo.exists() and lec.candidatos_raiz.is_dir() and destino.is_dir()   # solo el candidato nuevo
    assert movido.parent == destino
    ventana.close()


def ruta_existe(carpeta, sufijo):
    """Al mover a una carpeta con un documento del mismo nombre, se renombra con « (2)»."""
    return any(sufijo in p.stem for p in carpeta.iterdir())


def test_conversor_formulario_vista_y_generar(qapp, config, cv_docx, cv_pdf, monkeypatch):
    ventana = VentanaPrincipal(config)
    ventana.show()                                       # los visores cargan al verse
    conv = ventana.conversor
    lec = ventana.espacios.lectura
    import shutil

    shutil.copy(cv_docx, cv_docx.with_name("Plantilla QA.docx"))      # cualquier Word sirve de plantilla
    [plantilla] = lec.anadir([cv_docx.with_name("Plantilla QA.docx")], lec.plantillas).anadidos
    conv.poner_plantillas()
    assert "P_Plantilla QA.docx" in [conv.combo_plantilla.itemText(i) for i in range(conv.combo_plantilla.count())]
    # Sin barra superior ni botones de «Volver a extraer» / «Generar todos» en el formulario.
    from PySide6.QtWidgets import QToolBar

    assert not ventana.findChildren(QToolBar)
    assert not hasattr(conv, "btn_reextraer") and not hasattr(conv, "btn_generar_todos")
    assert conv.btn_generar.text() == "CV » Kapito"

    # Paso 1: el original sigue a la selección del Espacio de Lectura y está en la lista.
    ventana.anadir_documentos([cv_docx, cv_pdf])
    _esperar(qapp, ventana)
    assert conv.original is not None and conv.combo_original.count() == 2
    otro_cv = next(Path(conv.combo_original.itemData(i)) for i in range(2)
                   if Path(conv.combo_original.itemData(i)) != conv.original)
    conv._soltar_cv(conv._elegir_cv([otro_cv], False), False)     # arrastrar un CV de Lectura
    _esperar(qapp, ventana)
    assert conv.original == otro_cv
    assert conv.nombre_salida.text().startswith(f"K_{conv.original.stem[3:]}")
    # Pasos: con los tres documentos, todos en azul y «CV » Kapito» activo; si falta uno, no.
    assert [p.property("estado") for p in (conv.paso1, conv.paso2, conv.paso3)] == ["completo"] * 3
    conv.nombre_salida.setText("")
    assert conv.paso1.property("estado") == "elegido" and conv.paso3.property("estado") == "vacio"
    assert not conv.btn_generar.isEnabled()
    conv._proponer_nombre()

    # Columnas 1 · 2 · 3: el documento [folio] o su código [</>].
    assert [c.titulo.text() for c in (conv.col_datos, conv.col_plantilla, conv.col_convertido)] == [
        "1 · Doc Candidato (CV)", "2 · Doc Plantilla", "3 · Doc Kapito"]
    conv.codigo_original.setChecked(True)
    conv.ver_codigo_plantilla.setChecked(True)
    assert conv.pila_candidato.currentWidget() is conv.editor
    assert "Reglas de conversión" in conv.codigo_plantilla.toPlainText()
    conv.ver_original.setChecked(True)
    conv.ver_plantilla.setChecked(True)
    assert conv.pila_candidato.currentWidget() is conv.visor_original
    assert conv.pila_plantilla.currentWidget() is conv.visor_plantilla and config.conversor_ver("plantilla")

    # Paso 2: cambiar de plantilla, también arrastrándola desde Lectura.
    conv.cambiar_plantilla(plantilla)
    assert config.plantilla == str(plantilla)
    otra = lec.anadir([cv_docx.with_name("Plantilla QA.docx")], lec.plantillas).anadidos[0]
    ventana.panel.refrescar()                                # una plantilla nueva aparece sola
    assert str(otra) in [conv.combo_plantilla.itemData(i) for i in range(conv.combo_plantilla.count())]
    assert conv._elegir_plantilla([conv.original], False) is None   # un CV no vale como plantilla
    conv._soltar_plantilla(conv._elegir_plantilla([otra], False), False)
    assert config.plantilla == str(otra)
    externa = conv._elegir_plantilla([cv_docx], True)           # desde el Explorador: se copia
    conv._soltar_plantilla(externa, True)
    assert Path(config.plantilla).parent == lec.plantillas and Path(config.plantilla).name.startswith("P_")
    conv.cambiar_plantilla(plantilla)

    # Paso 3: la vista previa se genera (sin Word, como texto) y refleja lo editado.
    ventana.editor.iniciales.setText("P.F.Q.")             # el formato HI muestra las iniciales
    conv.actualizar_previa()
    assert conv.visor_convertido.ruta is not None and conv.visor_convertido.ruta.suffix == ".docx"
    assert "P.F.Q." in conv.visor_convertido.texto.toPlainText()

    # Generar: se guarda junto al CV, con las referencias del CV y la plantilla dentro.
    from kapito.referencias import leer_referencias

    assert conv.nombre_salida.text() == f"K_{conv.original.stem[3:]}.docx"           # (sin la plantilla)
    conv.btn_generar.click()
    salida = conv.original.parent / conv.nombre_salida.text()
    assert salida.exists() and ventana._actual.estado == Estado.GENERADO
    refs = leer_referencias(salida)
    assert refs.cv.endswith(conv.original.name) and refs.plantilla == plantilla.name and refs.expira
    assert ventana.espacios.vinculos.de_convertido(salida).plantilla == plantilla.name
    assert not conv.btn_abrir_generado.isVisibleTo(conv)                # (sin Abrir/PDF/Descargar)
    assert "(" not in salida.name and salida.name.startswith("K_")       # sin la plantilla en el nombre
    # Si ya existe, se pregunta: guardar como copia.
    from PySide6.QtWidgets import QMessageBox

    def pulsar_copia(caja):
        next(b for b in caja.buttons() if b.text() == "Guardar como copia").click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", pulsar_copia)
    otra = ventana.generar_actual()
    assert otra is not None and otra != salida and otra.exists()

    temporal = conv._carpeta_temporal
    assert temporal is not None and temporal.exists()
    ventana.close()
    assert not temporal.exists()                             # las vistas previas se borran al cerrar
    _ = lec


def test_editor_de_plantillas_reglas_propias(qapp, config, cv_docx, monkeypatch):
    import shutil

    from kapito.espacios import ruta_reglas

    ventana = VentanaPrincipal(config)
    lec = ventana.espacios.lectura
    shutil.copy(cv_docx, cv_docx.with_name("Formato QA.docx"))
    [plantilla] = lec.anadir([cv_docx.with_name("Formato QA.docx")], lec.plantillas).anadidos
    ventana.conversor.cambiar_plantilla(plantilla)
    ventana.anadir_documentos([cv_docx])
    _esperar(qapp, ventana)
    [doc] = [d for d in ventana.documentos.values() if lec.es_cv(d.ruta)]
    assert doc.cv.idiomas[0].comprension == "C2 (Lengua materna)"               # «Lengua materna» -> C2 (general)

    # Seleccionar la plantilla en Lectura la abre en el editor (no se extrae como un CV).
    ventana.panel.refrescar(seleccionar_documento=plantilla)
    ed = ventana.editor_plantillas
    assert ed.plantilla == plantilla and ventana._actual is doc

    # Equivalencias de nivel, cabecera y secciones: solo se guarda lo que cambia.
    filas = {ed.tabla_niveles.item(i, 0).text(): i for i in range(ed.tabla_niveles.rowCount())}
    ed.tabla_niveles.item(filas["lengua materna"], 1).setText("C1")
    ed.cabecera_idioma.setText("Idioma")
    ed.cabecera_idioma.textEdited.emit("Idioma")
    competencias = next(i for i in range(ed.lista_secciones.count())
                        if ed.lista_secciones.item(i).data(Qt.ItemDataRole.UserRole) == "competencias")
    ed.lista_secciones.item(competencias).setCheckState(Qt.CheckState.Unchecked)
    assert ed.modificado and ed.propias["idiomas"]["niveles"] == {"lengua materna": "C1"}
    assert "competencias" not in ed.propias["salida"]["secciones"]
    assert ed.guardar() and ruta_reglas(plantilla).exists()

    # Al guardar las reglas de la plantilla en uso, el CV se vuelve a leer con ellas.
    _esperar(qapp, ventana)
    assert doc.cv.idiomas[0].comprension == "C1 (Lengua materna)"
    reglas = config.cargar_reglas()
    assert reglas["salida"]["tabla_idiomas"]["cabecera_idioma"] == "Idioma"

    # Un documento editado a mano no se vuelve a leer sin pedirlo.
    doc.editado = True
    ed.tabla_niveles.item(filas["lengua materna"], 1).setText("C2")
    ed.guardar()
    _esperar(qapp, ventana)
    assert doc.cv.idiomas[0].comprension == "C1 (Lengua materna)"
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    ventana.close()


def test_caducidad_fila_naranja_y_por_expirar(qapp, config, cv_docx, cv_pdf):
    import datetime as dt

    from kapito import caducidad
    from kapito.ui.papelera import DialogoPapelera

    ventana = VentanaPrincipal(config)
    lec = ventana.espacios.lectura
    viejo, nuevo = lec.anadir([cv_docx, cv_pdf], lec.documentos_raiz).anadidos
    ahora = dt.datetime.now()
    poner_fecha_entrada(viejo, ahora - dt.timedelta(days=2 * 365 - 20))
    ventana.panel.navegar(lec.documentos_raiz)
    _esperar(qapp, ventana)                                          # que terminen de leerse
    color = ventana.panel._items[viejo].background(0).color()
    assert color.red() > 200 and color.alpha() > 0                   # fila naranja
    assert ventana.panel._items[nuevo].background(0).style() == Qt.BrushStyle.NoBrush
    assert "Caduca el" in ventana.panel._items[viejo].toolTip(2)

    # A una semana: a «Por expirar»; en la papelera no se puede restaurar.
    from kapito.espacios import fecha_entrada

    expira = caducidad.fecha_caducidad(fecha_entrada(viejo))
    caducidad.revisar(ventana.espacios, config.dias_papelera, expira - dt.timedelta(days=3))
    ventana._actualizar_papelera()
    assert ventana.zona_papelera.por_expirar == 1
    dialogo = DialogoPapelera(ventana.espacios.papelera, config, ventana)
    assert dialogo.tabla_expirar.rowCount() == 1 and dialogo.tabla.rowCount() == 0
    dialogo.secciones.setCurrentIndex(1)
    assert not dialogo.btn_restaurar.isEnabled() and dialogo.btn_eliminar.isEnabled()
    dialogo.close()
    ventana.close()


def test_descargar_documento(qapp, config, cv_docx, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    ventana.anadir_documentos([cv_docx])
    _esperar(qapp, ventana)
    [doc] = panel.seleccionados()
    panel._menu_descarga()                               # clic en la zona «Descargar»
    textos = [a.text() for a in panel.menu_descargar.actions() if a.text()]
    assert textos == ["Como Word (.docx)…", "Como PDF…", "Mostrar en el Explorador"]
    destino = tmp_path / "descargas" / "copia.docx"
    destino.parent.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(destino), ""))
    panel.menu_descargar.actions()[0].trigger()
    assert destino.read_bytes() == doc.read_bytes()
    pedidos = []
    panel.exportar_pdf.connect(pedidos.append)
    panel.menu_descargar.actions()[1].trigger()
    assert pedidos == [doc]

    # Zona «Descargar» (junto a la papelera): en reposo, texto blanco; con documentos encima, la
    # flecha salta; al soltarlos, se copian a la carpeta elegida.
    zona = ventana.zona_descarga
    assert "#F2F8FB" in zona.styleSheet() and "#F2F8FB" in ventana.zona_papelera.styleSheet()
    zona._estilo(True)
    from PySide6.QtCore import QAbstractAnimation

    assert zona.icono.animacion.state() == QAbstractAnimation.State.Running
    assert zona.icono.postura(0.2)[0] < 0 and zona.icono.postura(0.62)[2] < zona.icono.postura(0.2)[2] < 1
    zona._estilo(False)
    assert zona.icono.animacion.state() == QAbstractAnimation.State.Stopped
    carpeta = tmp_path / "bajadas"
    carpeta.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(carpeta))
    zona.descargar.emit([doc])
    assert (carpeta / doc.name).read_bytes() == doc.read_bytes()
    ventana.close()


def test_marca_icono_y_barra(qapp, config):
    from kapito.ui import marca

    assert marca._colorref("#8FD3EE") == 0xEED38F          # COLORREF = 0x00BBGGRR
    icono = marca.icono_app()
    assert not icono.isNull() and len(icono.availableSizes()) >= 5
    assert not marca.pixmap_foca(120).isNull()
    coloreador = marca.ColoreadorBarras()
    qapp.installEventFilter(coloreador)
    ventana = VentanaPrincipal(config)
    ventana.show()                                          # sin pantalla real no se colorea, pero no falla
    assert marca.colorear_barra(ventana) is False
    qapp.removeEventFilter(coloreador)
    ventana.close()


def test_build_incluye_la_marca():
    import sys
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(raiz / "tools"))
    import build

    esperados = build._esperados(raiz, build.FICHEROS_DATOS)
    assert "cv_transform/reglas_por_defecto.yaml" in esperados
    assert "kapito/recursos/kapito_256.png" in esperados and "kapito/recursos/kapito_foca.png" in esperados
    assert build._destino_datos(raiz, "src/kapito/recursos") == "kapito/recursos"
    assert (raiz / build.ICONO).exists()

def test_conversor_pdf_cierra_su_word():
    """Al salir, ConversorPdf invoca el slot «cerrar» del trabajador: si no existiera, el Word
    oculto se quedaría abierto (un WINWORD sin ventana por cada sesión)."""
    from kapito.ui.pdf_word import _Trabajador

    assert _Trabajador.staticMetaObject.indexOfSlot("cerrar()") >= 0


def test_eliminar_y_seleccion_con_mayus_y_ctrl(qapp, config, cv_docx, cv_pdf, monkeypatch):
    """Mayús: intervalo dentro de una carpeta (no mezcla carpetas); Ctrl: sueltos. Eliminar y
    renombrar solo con algo seleccionado; eliminar lleva lo seleccionado a la papelera."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox

    ventana = VentanaPrincipal(config)
    panel = ventana.panel
    lec = ventana.espacios.lectura
    ana = lec.nuevo_candidato("Ana")
    docs_ana = [lec.anadir([cv_pdf if i % 2 else cv_docx], ana).anadidos[0] for i in range(5)]
    [luis] = lec.anadir([cv_docx], lec.candidatos_raiz).candidatos
    [l1] = lec.documentos(luis)
    ventana.show()
    panel.poner_modo("todo")
    panel.refrescar(lec.candidatos_raiz)
    for i in range(panel.explorador.topLevelItemCount()):
        panel.explorador.topLevelItem(i).setExpanded(True)
    qapp.processEvents()
    vista = panel.explorador
    assert panel.btn_nueva.x() < panel.btn_eliminar_carpeta.x() < panel.btn_renombrar.x()

    def clic(ruta, mods=Qt.KeyboardModifier.NoModifier):
        item = panel._items[ruta]
        vista.scrollToItem(item)
        QTest.mouseClick(vista.viewport(), Qt.MouseButton.LeftButton, mods, vista.visualItemRect(item).center())

    vista.clearSelection()
    panel._actualizar_controles()
    assert not panel.btn_eliminar_carpeta.isEnabled() and not panel.btn_renombrar.isEnabled()
    orden = [Path(panel._items[d].parent().child(k).data(0, 0x0100)) for d in docs_ana[:1]
             for k in range(panel._items[d].parent().childCount())]
    clic(orden[1])
    assert panel.btn_renombrar.isEnabled() and panel.btn_eliminar_carpeta.isEnabled()
    clic(orden[3], Qt.KeyboardModifier.ShiftModifier)               # del 2.º al 4.º, ambos incluidos
    assert sorted(panel.rutas_seleccionadas()) == sorted(orden[1:4])
    assert not panel.btn_renombrar.isEnabled()                       # renombrar: solo uno
    clic(l1, Qt.KeyboardModifier.ShiftModifier)                       # otra carpeta: no hace intervalo
    assert panel.rutas_seleccionadas() == [l1]
    clic(orden[0], Qt.KeyboardModifier.ControlModifier)               # Ctrl: añade sueltos
    clic(orden[4], Qt.KeyboardModifier.ControlModifier)
    assert sorted(panel.rutas_seleccionadas()) == sorted([l1, orden[0], orden[4]])
    clic(orden[4], Qt.KeyboardModifier.ControlModifier)               # … y los quita
    assert sorted(panel.rutas_seleccionadas()) == sorted([l1, orden[0]])

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    panel.btn_eliminar_carpeta.click()
    assert not l1.exists() and not orden[0].exists() and ventana.zona_papelera.cantidad == 2
    # Un candidato seleccionado se va entero.
    panel.refrescar(lec.candidatos_raiz)
    vista.clearSelection()
    panel._buscar_carpeta(vista, ana).setSelected(True)
    panel.btn_eliminar_carpeta.click()
    assert not ana.exists() and ventana.zona_papelera.cantidad == 6
    ventana.close()


def test_calendario_de_intervalo(qapp):
    """Un límite, luego el otro (con vista previa); agarrar un límite para moverlo; fuera de él,
    desde cero; mismo día = un solo día. El ratón cae en el día que se dibuja."""
    import datetime as dt

    from PySide6.QtTest import QTest

    from kapito.ui.calendario import CalendarioIntervalo

    d = dt.date
    cal = CalendarioIntervalo()
    elegidos = []
    cal.intervalo.connect(lambda a, b: elegidos.append((a, b)))
    cal.pulsar(d(2026, 12, 10))
    assert cal.pendiente == d(2026, 12, 10) and not elegidos
    assert cal.intervalo_visible(d(2026, 12, 3)) == (d(2026, 12, 3), d(2026, 12, 10), True)   # vista previa
    cal.pulsar(d(2026, 12, 3))
    assert elegidos[-1] == (d(2026, 12, 3), d(2026, 12, 10))                # da igual el orden
    cal.pulsar(d(2026, 12, 10))                                             # agarrar el final…
    assert cal.agarrado == "hasta" and cal.limite_agarrado() == d(2026, 12, 10)
    assert cal.intervalo_visible(d(2026, 12, 20))[:2] == (d(2026, 12, 3), d(2026, 12, 20))
    cal.pulsar(d(2026, 12, 20))                                             # … y moverlo
    assert elegidos[-1] == (d(2026, 12, 3), d(2026, 12, 20)) and cal.agarrado is None
    cal.pulsar(d(2026, 12, 25))                                             # fuera: desde cero
    assert cal.pendiente == d(2026, 12, 25) and len(elegidos) == 2
    cal.pulsar(d(2026, 12, 25))                                             # mismo día: solo ese
    assert elegidos[-1] == (d(2026, 12, 25), d(2026, 12, 25))
    cal.pulsar(d(2026, 12, 1))
    cal.cancelar()                                                          # Esc / clic derecho
    assert cal.pendiente is None and (cal.desde, cal.hasta) == (d(2026, 12, 25), d(2026, 12, 25))

    cal.poner(d(2026, 12, 3), d(2026, 12, 20))
    cal.show()
    rejilla = cal.rejilla
    for dia in (d(2026, 12, 1), d(2026, 12, 17), d(2027, 1, 3)):
        assert rejilla.dia_en(rejilla.rect_dia(dia).center()) == dia
    QTest.mouseClick(rejilla, Qt.MouseButton.LeftButton, pos=rejilla.rect_dia(d(2026, 12, 3)).center())
    assert cal.agarrado == "desde"                                          # con el ratón de verdad
    cal.close()


def test_icono_de_estado_se_pinta(qapp):
    """El icono de la columna Estado se dibuja de verdad (centrado), no solo se asigna."""
    from kapito.ui.espacio_lectura import COL_ESTADO, Elemento, VistaDocumentos
    from kapito.ui.iconos import icono_estado

    vista = VistaDocumentos(["Nombre", "Estado", "Fecha", "ID"])
    vista.resize(400, 200)
    fila = Elemento(["doc", "", "", ""])
    fila.setIcon(COL_ESTADO, icono_estado("sin_convertir"))
    vista.addTopLevelItem(fila)
    vista.show()
    qapp.processEvents()
    caja = vista.visualRect(vista.indexFromItem(fila, COL_ESTADO))
    imagen = vista.viewport().grab().toImage()
    azules = sum(1 for x in range(caja.left(), caja.right()) for y in range(caja.top(), caja.bottom())
                 if imagen.pixelColor(x, y).blue() > 150 and imagen.pixelColor(x, y).red() < 90)
    assert azules > 20
    vista.close()


def test_zoom_de_los_visores():
    """Rueda: de 5 en 5 hasta el 100 % y de 15 en 15 hasta el 400 %. Lupas: 16 en 16 hasta el
    100 %, 25 en 25 hasta el 200 % y 50 en 50 hasta el 400 %. Siempre entre el 20 y el 400 %."""
    from kapito.ui.visor import paso_lupa, paso_rueda

    assert [paso_rueda(p, True) for p in (20, 95, 100, 385, 400)] == [25, 100, 115, 400, 400]
    assert [paso_rueda(p, False) for p in (20, 100, 115, 400)] == [20, 95, 100, 385]
    subir, p = [], 20
    while p < 400:
        p = paso_lupa(p, True)
        subir.append(p)
    assert subir == [36, 52, 68, 84, 100, 125, 150, 175, 200, 250, 300, 350, 400]
    assert paso_lupa(57, True) == 68 and paso_lupa(57, False) == 52 and paso_lupa(20, False) == 20


def test_editor_varias_plantillas_y_documento(qapp, config, cv_docx, monkeypatch):
    """Varias plantillas abiertas en pestañas; cabecera, pie y márgenes se guardan como reglas."""
    import shutil

    from docx import Document
    from docx.shared import Cm

    from kapito.espacios import ruta_reglas

    ventana = VentanaPrincipal(config)
    lec = ventana.espacios.lectura
    for nombre in ("Uno", "Dos"):
        d = Document()
        d.sections[0].top_margin = Cm(2)
        d.sections[0].header.paragraphs[0].text = f"Cabecera {nombre}"
        d.save(str(lec.plantillas / f"P_{nombre}.docx"))
    uno, dos = lec.plantillas / "P_Uno.docx", lec.plantillas / "P_Dos.docx"
    editor = ventana.editor_plantillas
    editor.cargar(uno)
    editor.cargar(dos)
    editor.cargar(uno)                                   # ya abierta: solo se activa
    abiertas = [e.plantilla.name for e in editor.editores()]
    assert "P_Uno.docx" in abiertas and "P_Dos.docx" in abiertas and abiertas.count("P_Uno.docx") == 1
    assert editor.plantilla == uno
    assert [editor.partes.tabText(i) for i in range(editor.partes.count())] == ["Cuerpo", "Márgenes"]
    # Zonas de Márgenes: varias a la vez, siempre al menos una; sin marcar, solo el icono.
    zb = editor.actual.btn_zona
    assert list(zb) == ["cabecera", "laterales", "pie"] and editor.actual.zonas_elegidas() == ["cabecera"]
    assert zb["pie"].text() == "" and zb["cabecera"].text() == "1 · Cabecera"
    zb["pie"].setChecked(True)
    assert editor.actual.zonas_elegidas() == ["cabecera", "pie"] and zb["pie"].text() == "3 · Pie de página"
    zb["cabecera"].setChecked(False)
    zb["pie"].setChecked(False)                          # la última no se puede desmarcar
    assert editor.actual.zonas_elegidas() == ["pie"]
    zb["cabecera"].setChecked(True)
    zb["pie"].setChecked(False)
    # Las pestañas de las plantillas, en la barra del visor (junto a las lupas), no junto a las
    # del bloque; la barra de iconos es del bloque y no depende de que haya plantillas abiertas.
    assert editor.actual.visor.isAncestorOf(editor.cabecera_pestanas)
    assert editor.actual.visor.nombre.isHidden()

    actual = editor.actual
    actual.margenes["superior"].setValue(3.0)            # cambia un margen…
    campo = next(c for (zona, _i), c in actual.campos_cabecera.items() if zona == "cabecera")
    campo.setText("Cabecera cambiada")
    campo.textEdited.emit("Cabecera cambiada")           # … y un texto de la cabecera
    assert actual.propias["documento"]["margenes"]["superior"] == 3.0
    i = editor.indice(actual)
    assert editor.barra.tabText(i).endswith("•")                     # cambios sin guardar
    actual.deshacer()                                    # deshacer: vuelve la cabecera original
    assert "cabecera" not in actual.propias.get("documento", {}) and editor.btn_rehacer.isEnabled()
    actual.rehacer()
    assert actual.propias["documento"]["cabecera"]
    actual.margenes["superior"].setValue(2.0)            # vuelve al de la plantilla: no se guarda
    assert "margenes" not in actual.propias.get("documento", {})
    assert actual.guardar() and ruta_reglas(uno).exists()
    assert not editor.barra.tabText(i).endswith("•")
    assert "Cabecera cambiada" in ruta_reglas(uno).read_text(encoding="utf-8")
    # Lo seleccionado vuelve a su original con el botón de su sección (y se ilumina al elegirlo).
    campo = next(c for (zona, _i), c in actual.campos_cabecera.items() if zona == "cabecera")
    assert campo.text() == "Cabecera cambiada"
    registro = next(r for r in actual._elementos_vista if r["zona"] == "cabecera" and r["seccion"] == "texto")
    acciones = actual._acciones_seccion[(registro["grupo"], "texto")]
    assert not acciones["restaurar"].isEnabled()
    registro["casilla"].setChecked(True)
    assert acciones["restaurar"].isEnabled() and acciones["quitar"].isEnabled()
    acciones["restaurar"].click()
    campo = next(c for (zona, _i), c in actual.campos_cabecera.items() if zona == "cabecera")
    assert campo.text() == "Cabecera Uno" and "cabecera" not in actual.propias.get("documento", {})
    # Laterales con simetría: el derecho sigue al izquierdo (un solo paso de deshacer).
    actual.chk_simetria.setChecked(True)
    actual.margenes["izquierdo"].setValue(4.0)
    assert actual.margenes["derecho"].value() == 4.0 and not actual.margenes["derecho"].isEnabled()
    assert actual.propias["documento"]["margenes"] == {"izquierdo": 4.0, "derecho": 4.0}
    actual.btn_restablecer_margen["izquierdo"].click()
    assert "margenes" not in actual.propias.get("documento", {})
    actual.chk_simetria.setChecked(False)
    actual.margenes["izquierdo"].setValue(3.0)
    assert actual.margenes["derecho"].value() != 3.0
    actual.btn_restablecer_margen["izquierdo"].click()
    # Resaltar: uno a la vez (el de arriba, el ojo o el rotulador de un elemento).
    rotulador = actual._resaltar_campos[0][0]            # (el de la sección: lo seleccionado)
    assert not actual._resaltar_fijos                   # (las medidas no tienen rotulador)
    actual.btn_resaltar.setChecked(True)
    rotulador.setChecked(True)
    assert not actual.btn_resaltar.isChecked() and rotulador.isChecked()
    actual.btn_ojo.setChecked(True)
    assert not rotulador.isChecked()
    actual.btn_ojo.setChecked(False)
    assert actual.margenes["izquierdo"].value() == pytest.approx(2.54, abs=0.05) or \
        "margenes" not in actual.propias.get("documento", {})
    # Elementos: añadir un texto, darle formato, subirlo, quitar uno original y deshacer.
    from kapito.ui import editor_plantillas as ep
    actual.btn_zona["cabecera"].setChecked(True)
    actual._anadir_elemento("cabecera", "texto")
    zonas = actual.propias["documento"]["zonas"]["cabecera"]
    [nuevo] = zonas["nuevos"]
    assert zonas["nuevos"][nuevo]["texto"] == "Texto nuevo" and zonas["orden"][-1] == nuevo
    actual.campos_cabecera[("cabecera", nuevo)].textEdited.emit("Departamento ficticio")
    assert actual.propias["documento"]["zonas"]["cabecera"]["nuevos"][nuevo]["texto"] == "Departamento ficticio"
    monkeypatch.setattr(ep.DialogoFormato, "exec", lambda self: (self.negrita.setChecked(True), 1)[1])
    actual._editar_formato("cabecera", nuevo, {"negrita": False, "tamano": 11.0}, {})
    assert actual.propias["documento"]["zonas"]["cabecera"]["formato"][nuevo]["negrita"] is True
    actual._mover_elemento("cabecera", "cabecera", nuevo, -1)
    assert actual._orden_zona("cabecera")[0] == nuevo
    original = next(l.id for l in actual.estructura.cabecera)
    actual._quitar_elemento("cabecera", original, True)
    assert actual.propias["documento"]["zonas"]["cabecera"]["quitados"] == [original]
    # «Restaurar» del bloque: vuelve lo original (lo quitado y el texto cambiado); lo nuevo se queda.
    actual._linea_cambiada("cabecera", actual.estructura.cabecera[0], "Cabecera tocada")
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    assert actual.btn_restaurar_bloque["cabecera"].isEnabled()
    actual.btn_restaurar_bloque["cabecera"].click()
    doc = actual.propias["documento"]
    assert "cabecera" not in doc and "quitados" not in doc["zonas"]["cabecera"] and nuevo in doc["zonas"]["cabecera"]["nuevos"]
    assert not actual.btn_restaurar_bloque["cabecera"].isEnabled()
    for _ in range(7):
        actual.deshacer()
    assert "zonas" not in actual.propias.get("documento", {})
    # Una tabla nueva en la cabecera: 2 × 2, se le cambian las filas y se quita.
    actual._anadir_elemento("cabecera", "tabla")
    nuevos = actual.propias["documento"]["zonas"]["cabecera"]["nuevos"]
    tabla = next(k for k, v in nuevos.items() if v["tipo"] == "tabla")
    assert nuevos[tabla]["celdas"] == [["", ""], ["", ""]]
    registro = next(r for r in actual._elementos_vista if r["clave"] == tabla)
    assert registro["seccion"] == "tabla"
    registro["casilla"].setChecked(True)
    actual._acciones_seccion[(registro["grupo"], "tabla")]["quitar"].click()
    assert tabla not in actual.propias["documento"]["zonas"]["cabecera"].get("nuevos", {})
    # Numerar las páginas del pie: una casilla (y deshacer la quita).
    actual.casillas_numeracion["pie"].setChecked(True)
    assert actual.propias["documento"]["zonas"]["pie"]["numeracion"]["formato"]["alineacion"] == "derecha"
    actual.casillas_numeracion["pie"].setChecked(False)
    assert "pie" not in actual.propias.get("documento", {}).get("zonas", {})
    # La vista previa usa un CV de ejemplo, no el elegido en el Conversor.
    assert "ejemplo" in actual._titulo_visor()
    # Sin plantillas abiertas, la barra de iconos sigue ahí.
    for e in list(editor.editores()):
        e.modificado = False
        editor.cerrar_pestana(editor.indice(e))
    assert not editor.editores() and not editor.btn_guardar.isHidden() and editor.btn_nueva.isEnabled()
    ventana.close()


def test_resaltar_zonas_y_ajustar_a_la_pagina(qapp, tmp_path):
    """Las zonas de cada parte (y lo que hay dentro) se calculan sobre la vista previa; el visor
    ajusta la página entera a su espacio."""
    import pymupdf

    from PySide6.QtWidgets import QFrame

    from kapito.ui.editor_plantillas import zonas_documento
    from kapito.ui.visor import VisorDocumento

    ruta = tmp_path / "previa.pdf"
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=595, height=842)                 # A4
    pagina.insert_text((80, 40), "Empresa ficticia")              # en la cabecera
    pagina.insert_text((80, 400), "Contenido del cuerpo")
    pagina.insert_text((80, 820), "Pie ficticio")
    pdf.save(str(ruta))
    margenes = {"superior": 2.0, "inferior": 2.0, "izquierdo": 2.0, "derecho": 2.0, "cabecera": 1.0, "pie": 1.0}
    doc = pymupdf.open(str(ruta))
    cabecera = zonas_documento(doc, margenes, "cabecera")
    assert any("Empresa ficticia" in z[2] for z in cabecera)
    assert not any("Contenido" in z[2] for z in cabecera)
    assert any(z[3:] == ("zona",) for z in cabecera)                    # su zona general (naranja)
    assert any("Pie ficticio" in z[2] for z in zonas_documento(doc, margenes, "pie"))
    assert sum(1 for z in zonas_documento(doc, margenes, "laterales") if z[3:] == ("zona",)) == 2
    assert len([z for z in zonas_documento(doc, margenes, "margenes") if z[3:] == ("zona",)]) == 4
    # Un elemento solo: ese texto (amarillo), o la franja de una medida.
    solo = zonas_documento(doc, margenes, "", ("texto", "cabecera", "Empresa ficticia"))
    assert len(solo) == 1 and "Empresa ficticia" in solo[0][2] and solo[0][3:] == ()
    assert zonas_documento(doc, margenes, "", ("margen", "superior"))[0][2].startswith("Margen superior")

    visor = VisorDocumento()
    visor.resize(400, 500)
    visor.show()
    visor.cargar(ruta)
    qapp.processEvents()
    assert visor.btn_ajustar.isChecked()
    ancho, alto = 595 * visor.zoom * 96 / 72, 842 * visor.zoom * 96 / 72
    hueco = visor.scroll.viewport()
    assert ancho <= hueco.width() and alto <= hueco.height() + 1          # la página entera, a la vista
    visor.poner_resaltados(cabecera)
    marcos = [m for e in visor._etiquetas for m in e.findChildren(QFrame, "resaltado")]
    assert marcos and any("Empresa ficticia" in m.toolTip() for m in marcos)
    visor.close()


def test_ajustar_secciones_del_cv(qapp, config, cv_pdf):
    """«Ajustar secciones»: zonas propuestas sobre el CV, editables; al aplicar se guardan (solo
    coordenadas) y el CV se vuelve a extraer con ellas."""
    ventana = VentanaPrincipal(config)
    ventana.show()                                       # (el visor carga el PDF al estar a la vista)
    conv = ventana.conversor
    ventana.anadir_documentos([cv_pdf])
    _esperar(qapp, ventana)
    assert conv.original is not None and conv.original.suffix == ".pdf"
    conv.btn_secciones.setChecked(True)
    for _ in range(20):
        qapp.processEvents()
        if conv.barra_zonas.isVisibleTo(conv):
            break
    assert conv.barra_zonas.isVisibleTo(conv) and conv.pila_candidato.currentWidget() is conv.visor_original
    assert conv._zonas, "debería proponer zonas por los títulos"
    assert "contacto" in conv._chips and set(conv._chips) <= {"contacto", "perfil", "experiencia", "proyectos",
                                                             "formacion", "idiomas", "competencias"}
    # Dibujar a mano: toda la página es «Competencias».
    conv._zonas_editadas({"competencias": [(0, 0.0, 0.0, 600.0, 850.0)]})
    conv._editar()
    # Elegir la zona (se elige su sección), quitarla con Supr, deshacer y rehacer.
    conv.visor_original.elegir_zona("competencias", 0)
    assert conv._seccion_elegida() == "competencias" and conv.btn_zona_quitar.isEnabled()
    conv._quitar_zona()
    assert "competencias" not in conv._zonas
    conv._deshacer_zonas()
    assert conv._zonas == {"competencias": [(0, 0.0, 0.0, 600.0, 850.0)]}
    conv._rehacer_zonas()
    assert "competencias" not in conv._zonas
    conv._deshacer_zonas()
    assert conv.visor_original.isAncestorOf(conv.btn_secciones)     # (en la barra del visor del CV)
    recibidas = []
    conv.zonas_aplicadas.connect(lambda ruta, textos: recibidas.append(textos))
    conv.btn_aplicar_zonas.click()
    _esperar(qapp, ventana)
    assert not conv.btn_secciones.isChecked() and not conv.barra_zonas.isVisibleTo(conv)
    assert config.zonas(conv.original) == {"competencias": [[0, 0.0, 0.0, 600.0, 850.0]]}
    assert recibidas and recibidas[0]["competencias"]
    doc = ventana.documentos[ventana._clave(conv.original)]
    assert doc.cv.competencias and not doc.cv.experiencia
    # «Por títulos»: sin zonas.
    conv.btn_secciones.setChecked(True)
    conv._quitar_zonas()
    _esperar(qapp, ventana)
    assert config.zonas(conv.original) == {}
    ventana.close()
