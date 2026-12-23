"""Varios PDF de un mismo paciente (historia + descripción operatoria) y archivos de referencia.
Todos los datos son inventados."""
import sqlite3
import unicodedata

import pytest

from tesis_core.ingesta import agrupar, ingestar
from tesis_core.vault import inicializar, rutas

from ficticias import escribir_pdf

ENC_LOPEZ = ["Nombre: LÓPEZ FERNÁNDEZ, Ana Laura    C.I.: 2.345.678-9    Historia: 5550001",
             "Fecha de nacimiento: 20/07/1961    Sexo: F"]
ENC_SUAREZ = ["Nombre: SUÁREZ BENÍTEZ, Diego Martín    C.I.: 5.111.222-3    Historia: 5550002",
              "Fecha de nacimiento: 05/01/1975    Sexo: M"]
IDENTIFICADORES = ["lopez", "fernandez", "ana laura", "2.345.678", "5550001", "suarez", "benitez", "diego",
                   "5.111.222", "5550002", "20/07/1961", "05/01/1975", "rocio", "acosta", "9.876.543"]


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


def _armar(orig):
    # PDF sueltos: historia + descripción operatoria aparte
    escribir_pdf(orig / "HC Lopez.pdf", ENC_LOPEZ, [
        ["INGRESO A UCI", "Fecha de ingreso: 01/03/2022", "Ingresa por neumonía grave. IOT y VM."],
        ["EVOLUCIÓN 08/03/2022", "Sra. López persiste en VM. Se plantea TQT."],
    ])
    escribir_pdf(orig / "HC Lopez (DO).pdf", ENC_LOPEZ, [
        ["DESCRIPCIÓN OPERATORIA 09/03/2022", "TQT percutánea guiada por FBC. Un intento. Sin complicaciones."],
    ])
    # Registro de complicaciones hecho a mano: es referencia, no se ingresa
    escribir_pdf(orig / "Registro TQT percutánea.pdf", ["Nombre: ACOSTA, Rocío    C.I.: 9.876.543-2"], [
        ["Complicaciones precoces: no", "Complicaciones tardías: estenosis"],
    ])
    # Subcarpeta = un paciente; el principal es el más grande
    escribir_pdf(orig / "suarez" / "historia.pdf", ENC_SUAREZ, [
        ["INGRESO A UCI", "Fecha de ingreso: 10/10/2024", "TEC grave. Glasgow 7."],
        ["EVOLUCIÓN 15/10/2024", "Sr. Suárez sin cambios. Se indica TQT."],
        ["EVOLUCIÓN 16/10/2024", "Sin cambios."],
    ])
    escribir_pdf(orig / "suarez" / "descripcion operatoria.pdf", ENC_SUAREZ, [
        ["DESCRIPCIÓN OPERATORIA 17/10/2024", "TQT percutánea guiada por FBC. Dos intentos."],
    ])
    escribir_pdf(orig / "referencias" / "planilla.pdf", ["C.I.: 9.876.543-2"], [["Planilla de control"]])


@pytest.fixture()
def r(tmp_path):
    rr = rutas(tmp_path / "TesisVault", tmp_path / "TesisPrivado")
    inicializar(rr)
    _armar(rr.originales)
    return rr


def test_agrupar(r):
    grupos, referencias = agrupar(r.originales)
    assert referencias == 2
    assert [[p.name for p in g.archivos] for g in grupos] == [
        ["HC Lopez.pdf", "HC Lopez (DO).pdf"],
        ["historia.pdf", "descripcion operatoria.pdf"],
    ]


def test_un_paciente_por_grupo(r):
    res = ingestar(r, progreso=lambda *_: None)
    assert [(x["paciente"], x["archivos"], x["paginas"]) for x in res] == [("001", 2, 3), ("002", 2, 4)]
    con = sqlite3.connect(r.db)
    assert con.execute("SELECT count(*) FROM pacientes").fetchone()[0] == 2
    do = con.execute("SELECT texto FROM paginas WHERE paciente='001' AND pagina=3").fetchone()[0]
    assert "DESCRIPCIÓN OPERATORIA" in do
    texto = _plano(" ".join(x[0] for x in con.execute("SELECT texto FROM paginas")))
    assert [i for i in IDENTIFICADORES if i in texto] == []
    assert "complicaciones tardias" not in texto and "planilla" not in texto
    claves = r.claves.read_text(encoding="utf-8")
    assert "HC Lopez.pdf + HC Lopez (DO).pdf" in claves and "suarez/" in claves


def test_parte_agregada_despues_reprocesa(r):
    (r.originales / "HC Lopez (DO).pdf").rename(r.privado / "do.pdf")
    primero = ingestar(r, progreso=lambda *_: None)
    assert primero[0]["paginas"] == 2
    (r.privado / "do.pdf").rename(r.originales / "HC Lopez (DO).pdf")
    segundo = ingestar(r, progreso=lambda *_: None)
    assert segundo[0]["paciente"] == "001" and segundo[0]["paginas"] == 3 and "aviso" in segundo[0]
    assert segundo[1] == {"paciente": "002", "resultado": "ya ingresado"}


def test_importar_desde_carpeta_externa(tmp_path):
    from tesis_core.ingesta import importar
    descargas = tmp_path / "descargas"
    _armar(descargas)
    rr = rutas(tmp_path / "TesisVault", tmp_path / "TesisPrivado")
    inicializar(rr)
    res = importar(rr, descargas, progreso=lambda *_: None)
    assert res["archivos_copiados"] == 6 and res["referencias_sin_ingresar"] == 2
    assert [(x["paciente"], x["paginas"], x["anonimizacion"]) for x in res["pacientes"]] == [
        ("001", 3, "ok"), ("002", 4, "ok")]
    salida = str(res)
    assert "Lopez" not in salida and "suarez" not in salida and "descargas" not in salida
    # cada paciente en su subcarpeta; referencias aparte
    assert (rr.originales / "HC Lopez" / "HC Lopez (DO).pdf").exists()
    assert (rr.originales / "referencias" / "Registro TQT percutánea.pdf").exists()
    # importar de nuevo no duplica
    otra = importar(rr, descargas, progreso=lambda *_: None)
    assert otra["archivos_copiados"] == 0
    assert [(x["paciente"], x["resultado"]) for x in otra["pacientes"]] == [("001", "ya ingresado"),
                                                                           ("002", "ya ingresado")]
    # un solo PDF nuevo
    nuevo = escribir_pdf(tmp_path / "otro" / "HC Nueva.pdf", ENC_SUAREZ, [["INGRESO A UCI"]])
    assert [x["paciente"] for x in importar(rr, nuevo, progreso=lambda *_: None)["pacientes"]] == ["003"]


def test_importar_no_acepta_carpeta_privada(r):
    from tesis_core.ingesta import importar
    with pytest.raises(ValueError):
        importar(r, r.originales, progreso=lambda *_: None)


def test_estado_general_y_numero(tmp_path):
    from tesis_core.ingesta import buscar_numero, estado_general
    rr = rutas(tmp_path / "TesisVault", tmp_path / "TesisPrivado")
    assert estado_general(rr) == {"configurado": False}
    inicializar(rr)
    _armar(rr.originales)
    e = estado_general(rr)
    assert e["configurado"] and e["historias_sin_cargar"] == 2 and e["referencias"] == 2
    ingestar(rr, progreso=lambda *_: None)
    e = estado_general(rr)
    assert e["historias_sin_cargar"] == 0 and e["pacientes"] == {"pendiente": 2}
    assert "pacientes_con_aviso_de_datos" not in e and "historias_repetidas" not in e
    assert buscar_numero(rr, "López") == ["001"]
    assert buscar_numero(rr, "diego suarez") == ["002"]
    assert buscar_numero(rr, "Gómez") == []


def test_herramientas_mcp_registradas():
    import asyncio
    from tesis_core.mcp_server import app
    nombres = {t.name for t in asyncio.run(app.list_tools())}
    assert {"estado_inicial", "abrir_carpeta_historias", "importar_historias", "numero_de_paciente",
            "ingestar_historias"} <= nombres


ENC_RIVERO = ["Nombre: RIVERO PAZ, Marcela    C.I.: 1.234.567-8    Historia: 5550003",
              "Fecha de nacimiento: 11/11/1955    Sexo: F"]
ENC_OTRO = ["Nombre: OLIVERA SOSA, Néstor    C.I.: 6.543.210-1    Historia: 5550004",
            "Fecha de nacimiento: 03/03/1949    Sexo: M"]


def _base(tmp_path):
    rr = rutas(tmp_path / "TesisVault", tmp_path / "TesisPrivado")
    inicializar(rr)
    return rr


def test_duplicado_de_navegador_es_otro_paciente(tmp_path):
    rr = _base(tmp_path)
    escribir_pdf(rr.originales / "Historia clinica.pdf", ENC_RIVERO,
                 [["INGRESO A UCI", "Fecha de ingreso: 01/02/2023"]])
    escribir_pdf(rr.originales / "Historia clinica (1).pdf", ENC_OTRO,
                 [["INGRESO A UCI", "Fecha de ingreso: 05/06/2023"]])
    escribir_pdf(rr.originales / "Historia clinica ( 2 ).pdf", ENC_LOPEZ,
                 [["INGRESO A UCI", "Fecha de ingreso: 07/07/2023"]])
    grupos, _ = agrupar(rr.originales)
    assert [len(g.archivos) for g in grupos] == [1, 1, 1]
    res = ingestar(rr, progreso=lambda *_: None)
    assert [(x["paciente"], x["paginas"], x["anonimizacion"]) for x in res] == [
        ("001", 1, "ok"), ("002", 1, "ok"), ("003", 1, "ok")]


def test_partes_con_identidad_distinta_no_se_unen(tmp_path):
    from tesis_core.ingesta import estado_general
    rr = _base(tmp_path)
    escribir_pdf(rr.originales / "HC Rivero.pdf", ENC_RIVERO,
                 [["INGRESO A UCI", "Fecha de ingreso: 01/02/2023"], ["EVOLUCIÓN", "Se plantea TQT."]])
    # la "DO" en realidad es de otro paciente
    escribir_pdf(rr.originales / "HC Rivero (DO).pdf", ENC_OTRO,
                 [["DESCRIPCIÓN OPERATORIA 10/06/2023", "TQT percutánea guiada por FBC."]])
    res = ingestar(rr, progreso=lambda *_: None)
    assert [(x["paciente"], x["paginas"], x["anonimizacion"]) for x in res] == [
        ("001", 2, "ok"), ("002", 1, "ok")]
    assert all("aviso" in x for x in res)
    con = sqlite3.connect(rr.db)
    assert [f[0] for f in con.execute("SELECT anonimizacion FROM pacientes ORDER BY id")] == ["ok", "ok"]
    texto = _plano(" ".join(x[0] for x in con.execute("SELECT texto FROM paginas")))
    assert not [i for i in ["rivero", "olivera", "nestor", "1.234.567", "6.543.210"] if i in texto]
    # la próxima vez no se vuelven a unir ni a duplicar
    assert estado_general(rr)["historias_sin_cargar"] == 0
    otra = ingestar(rr, progreso=lambda *_: None)
    assert otra == [{"paciente": "001", "resultado": "ya ingresado"}, {"paciente": "002", "resultado": "ya ingresado"}]


def test_parte_sin_encabezado_se_une(tmp_path):
    rr = _base(tmp_path)
    escribir_pdf(rr.originales / "HC Rivero.pdf", ENC_RIVERO, [["INGRESO A UCI", "Fecha de ingreso: 01/02/2023"]])
    escribir_pdf(rr.originales / "HC Rivero (DO).pdf", [], [["DESCRIPCIÓN OPERATORIA", "TQT percutánea."]])
    res = ingestar(rr, progreso=lambda *_: None)
    assert [(x["paciente"], x["archivos"], x["paginas"], x["anonimizacion"]) for x in res] == [("001", 2, 2, "ok")]
