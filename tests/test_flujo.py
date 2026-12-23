"""Prueba de punta a punta con historias FICTICIAS: ingesta, anonimización, extracción, cálculos y exportación."""
import re
import sqlite3
import unicodedata

import pytest

from tesis_core import calculos, servicio as s
from tesis_core.ingesta import ingestar
from tesis_core.vault import inicializar, rutas

from ficticias import generar

IDENTIFICADORES = ["maria", "gonzalez", "perez", "ines", "carlos", "martinez", "juan", "pablo", "rodriguez",
                   "silva", "3.456.789", "3456789", "1234567", "7654321", "099 123", "correo.com", "italia",
                   "14/03/1958", "02/11/1980"]  # nacimientos (las demás fechas se conservan)


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


@pytest.fixture(scope="module")
def r(tmp_path_factory):
    base = tmp_path_factory.mktemp("t")
    rr = rutas(base / "TesisVault", base / "TesisPrivado")
    inicializar(rr)
    generar(rr.originales)
    ingestar(rr, progreso=lambda *_: None)
    return rr


def test_privado_fuera_del_vault(tmp_path):
    with pytest.raises(ValueError):
        inicializar(rutas(tmp_path / "V", tmp_path / "V" / "P"))


def test_no_quedan_identificadores(r):
    con = sqlite3.connect(r.db)
    texto = _plano(" ".join(x[0] for x in con.execute("SELECT texto FROM paginas")))
    assert [i for i in IDENTIFICADORES if i in texto] == []
    assert "[dia 8]" in texto and "edad 65 anos" in texto and "sexo: f" in texto


def test_claves_en_privado(r):
    claves = r.claves.read_text(encoding="utf-8")
    assert "001,HC_gonzalez.pdf" in claves and "002,HC_rodriguez.pdf" in claves
    assert not list(r.vault.rglob("claves.csv"))


def test_pacientes_y_mapa(r):
    ps = s.pacientes(r)
    assert [p["id"] for p in ps] == ["001", "002"] and all(p["anonimizacion"] == "ok" for p in ps)
    assert re.search(r"p\s+4 \| DESCRIPCIÓN OPERATORIA [\d/]*\s*\[Día 8\].*FBC", s.mapa(r, "1"))


def test_buscar_sin_tildes(r):
    assert "Paciente 001 · p4" in s.buscar(r, "traqueostomia")


def test_guardar_valida(r):
    res = s.guardar(r, "1", {"generales.edad": {"valor": 250, "pagina": 1}, "generales.imc": 20,
                             "procedimiento.guia_fbc": {"valor": "si"}, "generales.sexo": {"valor": "F", "pagina": 1},
                             "complicaciones_procedimiento.neumotorax": "no_consta"})
    assert res["guardadas"] == 2
    assert set(res["errores"]) == {"generales.edad", "generales.imc", "procedimiento.guia_fbc"}


def test_consultar_solo_lectura(r):
    with pytest.raises(s.ErrorTesis):
        s.consultar(r, "DELETE FROM valores")


def test_apache_ii_caso_conocido():
    c = {"temperatura": 38.7, "pam": 62, "fc": 118, "fr": 30, "fio2": 0.6, "pao2": 70, "paco2": 45,
         "ph_arterial": 7.30, "sodio": 138, "potasio": 4.2, "creatinina": 1.6, "insuficiencia_renal_aguda": "no",
         "hematocrito": 36, "leucocitos": 16.5, "glasgow": 15, "enfermedad_cronica_grave": "no",
         "tipo_ingreso": "medico"}
    assert calculos.apache_ii(c, 65)["valor"] == 18
    c["insuficiencia_renal_aguda"] = "si"  # creatinina 1,6 con IRA: puntos dobles (2 -> 4)
    assert calculos.apache_ii(c, 65)["valor"] == 20
    c.update(hematocrito="no_consta", potasio=None, sodio=112)  # lo que falta suma 0 y se anota; sodio 112: 3 puntos
    x = calculos.apache_ii(c, 65)
    assert x["valor"] == 23 and x["contados_como_normales"] == ["potasio", "hematocrito"]
    c.update(glasgow="no_consta", enfermedad_cronica_grave="no_consta")  # se buscaron y no están: se calcula con lo que hay
    x = calculos.apache_ii(c, 65)
    assert x["valor"] == 23 and {"glasgow", "enfermedad_cronica_grave"} <= set(x["contados_como_normales"])
    for k in ("glasgow", "enfermedad_cronica_grave"):                    # todavía no se buscó
        assert calculos.apache_ii({a: b for a, b in c.items() if a != k}, 65)["faltan"]
    assert calculos.apache_ii(c, None)["valor"] == "incompleto"


def test_sofa_caso_conocido():
    c = {"pao2_fio2": 212, "soporte_ventilatorio": "si", "plaquetas": 210, "bilirrubina": 0.8, "pam": 75,
         "noradrenalina": 0, "adrenalina": 0, "dopamina": 0, "dobutamina": "no", "glasgow": 10,
         "creatinina": 1.1, "diuresis_24h": 1800}
    assert calculos.sofa(c)["valor"] == 4
    c.update(pao2_fio2=150, noradrenalina=0.2, plaquetas=40)  # resp 3 + coag 3 + cv 4 + neuro 2
    assert calculos.sofa(c)["valor"] == 12
    c["soporte_ventilatorio"] = "no"  # sin soporte ventilatorio el respiratorio se limita a 2
    assert calculos.sofa(c)["valor"] == 11


def test_exportar(r):
    s.calcular(r)
    archivos = s.exportar(r)
    assert any(a.endswith("dataset.xlsx") for a in archivos)
    assert (r.exportes / "resumenes" / "Paciente_001.md").exists()


def test_sofa_cuenta_como_normal_lo_que_falta():
    # caso del médico: PaFi 340 con soporte (1) + Glasgow 14 (1); sin PAM ni diuresis
    c = {"pao2_fio2": 340, "soporte_ventilatorio": "si", "plaquetas": 210, "bilirrubina": 0.8,
         "noradrenalina": 0, "adrenalina": 0, "dopamina": 0, "dobutamina": "no", "glasgow": 14,
         "creatinina": 0.9, "pam": "no_consta"}
    r = calculos.sofa(c)
    assert r["valor"] == 2 and r["contados_como_normales"] == ["PAM", "diuresis"]
    assert calculos.sofa({})["valor"] == 0
