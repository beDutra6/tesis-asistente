"""Variables editables, reglas del médico y guía de la monografía. Datos inventados."""
import asyncio
import zipfile

import pytest

from tesis_core import db
from tesis_core import monografia as m
from tesis_core import servicio as s
from tesis_core import variables as v
from tesis_core.diccionario import cargar
from tesis_core.vault import inicializar, rutas


@pytest.fixture
def r(tmp_path):
    r = rutas(tmp_path / "V", tmp_path / "P")
    inicializar(r)
    con = db.conectar(r)
    for i in (1, 2):
        db.guardar_paciente(con, f"00{i}", ["texto"], "ok")
    con.close()
    s.guardar(r, "001", {"generales.edad": {"valor": 50, "pagina": "1"}})
    return r


def test_agregar_cambiar_quitar_variable(r):
    msg = v.agregar(r, "pre_tqt", "Días de VM previa", "entero", unidad="días", rango="0-90",
                    nota="Desde la IOT hasta la TQT")
    assert "pre_tqt.dias_de_vm_previa" in msg and "2 pacientes" in msg
    d = cargar(r.diccionario)
    x = d.por_clave["pre_tqt.dias_de_vm_previa"]
    assert (x.tipo, x.unidad, x.rango) == ("entero", "días", [0, 90])
    assert (r.vault / "historial").glob("diccionario-*.yaml")
    # nueva sección con opciones
    v.agregar(r, "ventilacion", "modo", "categoria", opciones=["VCV", "PCV", "Presión soporte"],
              titulo_bloque="Ventilación")
    assert cargar(r.diccionario).por_clave["ventilacion.modo"].valores == ["vcv", "pcv", "presion_soporte"]
    with pytest.raises(v.ErrorVariable):
        v.agregar(r, "ventilacion", "modo", "texto")
    with pytest.raises(v.ErrorVariable):
        v.agregar(r, "inexistente", "x1", "texto")
    with pytest.raises(v.ErrorVariable):
        v.agregar(r, "ventilacion", "otra", "lista")  # lista sin opciones
    # cambiar el rango avisa los valores que quedan afuera
    assert "001" in v.cambiar(r, "generales.edad", rango=[60, 110])
    with pytest.raises(v.ErrorVariable):
        v.cambiar(r, "apache_ii.apache_ii", nota="x")
    # quitar no borra lo cargado y se puede guardar de nuevo
    v.quitar(r, "generales.edad")
    assert "generales.edad" not in cargar(r.diccionario).por_clave
    con = db.conectar(r)
    assert con.execute("SELECT count(*) FROM valores WHERE variable='edad'").fetchone()[0] == 1
    con.close()
    assert v.pacientes_sin(r, "pre_tqt.dias_de_vm_previa") == ["001", "002"]
    assert "ventilacion" in v.tabla(r) and "| modo | categoria | vcv, pcv, presion_soporte |" in v.tabla(r, "ventilacion")


def test_variables_revisadas(r):
    assert not v.revisadas(r)
    v.confirmar(r)
    assert v.revisadas(r)
    v.agregar(r, "generales", "tabaquismo", "estado")
    assert not v.revisadas(r)  # cambió el diccionario: se vuelve a mostrar


def test_reglas(r):
    assert m.ver_reglas(r) == "No hay reglas guardadas."
    assert m.agregar_regla(r, "Las complicaciones tardías se informan con denominador de pacientes con seguimiento",
                           "monografia") == "Regla 1 guardada."
    m.agregar_regla(r, "Mostrar la edad sin decimales", "datos", obligatoria=False)
    assert m.agregar_regla(r, "mostrar la edad sin decimales", "datos") == "Esa regla ya estaba guardada."
    with pytest.raises(m.ErrorMonografia):
        m.agregar_regla(r, "x regla", "otra_cosa")
    assert "preferencia" in m.ver_reglas(r)
    assert "Mostrar la edad" not in m.ver_reglas(r, "monografia")
    m.cambiar_regla(r, 2, obligatoria=True)
    m.quitar_regla(r, 1)
    assert "[2·datos]" in m.resumen_reglas(r)
    assert (r.vault / "reglas.yaml").exists()


def test_guia_y_documentos(r):
    base = m.preparar(r)
    assert {p.name for p in base.iterdir()} == {"normas", "protocolo", "ejemplos", "bibliografia", "guia"}
    assert not m.estado(r)["lista"]
    for sec in m.SECCIONES_GUIA:
        m.guardar_guia(r, sec, f"# {sec}\ncontenido inventado")
    m.guardar_guia(r, "estilo", "# estilo\nversión 2")
    assert m.estado(r)["lista"] and "versión 2" in m.ver_guia(r, "estilo")
    assert list((base / "guia" / "anteriores").glob("estilo-*.md"))
    with pytest.raises(m.ErrorMonografia):
        m.guardar_guia(r, "otra", "x")
    # documentos: txt y docx
    (base / "ejemplos" / "ejemplo uno.txt").write_text("Introducción de ejemplo. " * 10, encoding="utf-8")
    with zipfile.ZipFile(base / "normas" / "normas.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>Márgenes de 2,5 cm &amp; Arial 12'
                   '</w:t></w:r></w:p></w:body></w:document>')
    assert m.estado(r)["documentos"]["normas"] == ["normas.docx"]
    assert "Márgenes de 2,5 cm & Arial 12" in m.leer_documento(r, "normas")
    assert "Introducción de ejemplo" in m.leer_documento(r, "ejemplo uno.txt")
    # nunca fuera de las carpetas de la monografía
    with pytest.raises(m.ErrorMonografia):
        m.leer_documento(r, "../diccionario.yaml")


def test_herramientas_registradas():
    from tesis_core import mcp_server
    nombres = {t.name for t in asyncio.run(mcp_server.app.list_tools())}
    assert {"tabla_variables", "agregar_variable", "cambiar_variable", "quitar_variable", "confirmar_variables",
            "agregar_regla", "ver_reglas", "guardar_guia", "ver_guia", "leer_documento",
            "abrir_carpeta_monografia", "estado_monografia"} <= nombres
