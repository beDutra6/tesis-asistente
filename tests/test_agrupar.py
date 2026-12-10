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
