"""SAPS 3 (Moreno 2005) y SOFA 2 (Ranzani 2025): umbrales de las tablas y casos sumados a mano. Datos inventados."""
import pytest

from ficticias import generar
from tesis_core import calculos as c
from tesis_core import servicio as s
from tesis_core.diccionario import cargar
from tesis_core.ingesta import ingestar
from tesis_core.vault import inicializar, rutas

NORMAL = {"glasgow": 15, "pao2_fio2": 400, "soporte_ventilatorio": "si", "pam": 80, "noradrenalina": 0, "adrenalina": 0,
          "dopamina": 0, "dobutamina": "no", "bilirrubina": 0.8, "creatinina": 0.9, "diuresis_24h": 2000, "plaquetas": 250}
PROPIOS = {"sedado": "no", "farmacos_delirio": "no", "ecmo": "sin_ecmo", "otro_vasoactivo": "no",
           "soporte_circulatorio_mecanico": "no", "dialisis": "no"}


def _s2(organo, peso=70, **k):
    propios = {**PROPIOS, **{a: b for a, b in k.items() if a not in NORMAL}}
    r = c.sofa_2({**NORMAL, **{a: b for a, b in k.items() if a in NORMAL}}, propios, peso)
    assert r["valor"] == sum(r["detalle"].values())
    return r["detalle"][organo]


@pytest.mark.parametrize("organo,var,pares", [
    ("neurologico", "glasgow", [(15, 0), (14, 1), (13, 1), (12, 2), (9, 2), (8, 3), (6, 3), (5, 4), (3, 4)]),
    ("respiratorio", "pao2_fio2", [(301, 0), (300, 1), (226, 1), (225, 2), (151, 2), (150, 3), (76, 3), (75, 4)]),
    ("higado", "bilirrubina", [(1.2, 0), (1.3, 1), (3, 1), (3.1, 2), (6, 2), (6.1, 3), (12, 3), (12.1, 4)]),
    ("renal", "creatinina", [(1.2, 0), (1.3, 1), (2, 1), (2.1, 2), (3.5, 2), (3.6, 3), (15, 3)]),
    ("hemostasia", "plaquetas", [(151, 0), (150, 1), (101, 1), (100, 2), (81, 2), (80, 3), (51, 3), (50, 4)]),
    ("cardiovascular", "noradrenalina", [(0, 0), (0.05, 2), (0.2, 2), (0.21, 3), (0.4, 3), (0.41, 4)]),
    ("cardiovascular", "dopamina", [(5, 2), (20, 2), (21, 3), (40, 3), (41, 4)]),
    ("cardiovascular", "pam", [(70, 0), (69, 1)]),
])
def test_sofa_2_umbrales(organo, var, pares):
    assert [(v, _s2(organo, **{var: v})) for v, _ in pares] == pares


def test_sofa_2_reglas():
    assert _s2("respiratorio", pao2_fio2=60, soporte_ventilatorio="no") == 2      # sin soporte, máximo 2
    assert _s2("respiratorio", pao2_fio2=None, spo2_fio2=200) == 3
    assert _s2("respiratorio", ecmo="respiratorio") == 4 and _s2("cardiovascular", ecmo="respiratorio") == 0
    assert _s2("cardiovascular", ecmo="cardiovascular") == 4 == _s2("respiratorio", ecmo="cardiovascular")
    assert _s2("cardiovascular", noradrenalina=0.1, adrenalina=0.1) == 2          # se suman: 0,2
    assert _s2("cardiovascular", noradrenalina=0.1, otro_vasoactivo="si") == 3
    assert _s2("cardiovascular", noradrenalina=0.3, dobutamina="si") == 4
    assert _s2("cardiovascular", dobutamina="si") == 2 and _s2("cardiovascular", soporte_circulatorio_mecanico="si") == 4
    assert _s2("neurologico", farmacos_delirio="si") == 1 and _s2("neurologico", glasgow=7, farmacos_delirio="si") == 3
    assert _s2("neurologico", glasgow=3, sedado="si") == 0                         # previo desconocido: 0
    assert _s2("neurologico", glasgow=3, sedado="si", glasgow_previo_sedacion=10) == 2
    assert _s2("renal", dialisis="si") == 4 == _s2("renal", criterios_de_dialisis="si")
    assert _s2("renal", diuresis_24h=800) == 2 and _s2("renal", diuresis_24h=400) == 3 and _s2("renal", diuresis_24h=0) == 3
    assert _s2("renal", diuresis_24h=400, peso=None) == 0
    assert _s2("renal", oliguria="menos_de_0_5_por_6_a_12_h") == 1
    r = c.sofa_2({}, {})
    assert r["valor"] == 0 and {"plaquetas", "diálisis", "Glasgow"} <= set(r["contados_como_normales"])


BASE = {"comorbilidades": ["ninguna"], "dias_internado_antes": 0, "procedencia": "block_quirurgico",
        "vasoactivos_antes": "no", "ingreso_programado": "si", "situacion_quirurgica": "cirugia_programada",
        "sitio_de_cirugia": "otra", "motivos": ["otro"], "infeccion_nosocomial": "no", "infeccion_respiratoria": "no",
        "glasgow": 15, "bilirrubina": 0.8, "temperatura": 36.5, "creatinina": 0.9, "fc": 80, "leucocitos": 9,
        "ph_arterial": 7.4, "plaquetas": 250, "pas": 130, "ventilacion_mecanica": "no", "pao2": 90}


def _s3(edad=30, **k):
    r = c.saps_3({**BASE, **k}, edad)
    return r["valor"] if r["valor"] == "incompleto" else r["valor"] - 16


@pytest.mark.parametrize("var,pares", [
    ("edad", [(39, 0), (40, 5), (59, 5), (60, 9), (69, 9), (70, 13), (75, 15), (79, 15), (80, 18)]),
    ("dias_internado_antes", [(13, 0), (14, 6), (27, 6), (28, 7)]),
    ("procedencia", [("emergencia", 5), ("otra_uci", 7), ("sala_u_otro", 8)]),
    ("situacion_quirurgica", [("cirugia_programada", 0), ("sin_cirugia", 5), ("cirugia_urgente", 6)]),
    ("ingreso_programado", [("si", 0), ("no", 3)]), ("vasoactivos_antes", [("si", 3)]),
    ("infeccion_nosocomial", [("si", 4)]), ("infeccion_respiratoria", [("si", 5)]),
    ("sitio_de_cirugia", [("trasplante", -11), ("trauma", -8), ("bypass_coronario_sin_valvula", -6), ("neurocirugia_por_acv", 5)]),
    ("glasgow", [(13, 0), (12, 2), (7, 2), (6, 7), (5, 10), (4, 15), (3, 15)]),
    ("bilirrubina", [(1.9, 0), (2, 4), (5.9, 4), (6, 5)]),
    ("temperatura", [(34.9, 7), (35, 0)]),
    ("creatinina", [(1.1, 0), (1.2, 2), (1.9, 2), (2, 7), (3.4, 7), (3.5, 8)]),
    ("fc", [(119, 0), (120, 5), (159, 5), (160, 7)]), ("leucocitos", [(14.9, 0), (15, 2)]),
    ("ph_arterial", [(7.25, 3), (7.26, 0)]),
    ("plaquetas", [(19, 13), (20, 8), (49, 8), (50, 5), (99, 5), (100, 0)]),
    ("pas", [(39, 11), (40, 8), (69, 8), (70, 3), (119, 3), (120, 0)]), ("pao2", [(59, 5), (60, 0)]),
])
def test_saps_3_umbrales(var, pares):
    assert [(v, _s3(**{var: v})) for v, _ in pares] == pares


def test_saps_3_reglas_y_caso_a_mano():
    assert _s3(ventilacion_mecanica="si", pao2_fio2=99) == 11 and _s3(ventilacion_mecanica="si", pao2_fio2=300) == 7
    assert _s3(motivos=["shock_septico", "alteracion_de_conciencia"]) == 9         # se suman
    assert _s3(motivos=["arritmia", "convulsiones"]) == -4                         # solo la peor
    assert _s3(comorbilidades=["cirrosis", "cancer_metastasico"]) == 19
    # 16 + edad 9 + emergencia 5 + no programado 3 + sin cirugía 5 + séptico 5 + respiratoria 5 + Glasgow 2
    # + creatinina 7 + FC 5 + leucocitos 2 + PAS 3 + PaFi con ventilación 7 = 74
    caso = {**BASE, "procedencia": "emergencia", "ingreso_programado": "no", "situacion_quirurgica": "sin_cirugia",
            "sitio_de_cirugia": "ninguna", "motivos": ["shock_septico"], "infeccion_respiratoria": "si", "glasgow": 10,
            "creatinina": 2.4, "fc": 130, "leucocitos": 18, "pas": 95, "ventilacion_mecanica": "si", "pao2_fio2": 180}
    assert c.saps_3(caso, 65)["valor"] == 74
    # el mínimo posible es 0, como dice el artículo
    assert c.saps_3({**BASE, "sitio_de_cirugia": "trasplante", "motivos": ["arritmia"]}, 20)["valor"] == 0


def test_saps_3_lo_que_falta():
    r = c.saps_3({k: BASE[k] for k in ("ingreso_programado", "situacion_quirurgica", "motivos")}, 30)
    assert r["valor"] == 16 and "creatinina" in r["contados_como_normales"]
    r = c.saps_3({"creatinina": 2.4}, None)
    assert r["valor"] == "incompleto" and set(r["faltan"]) == {"edad", "ingreso_programado", "situacion_quirurgica", "motivos"}


def test_mortalidad_esperada():
    # logit = -32.6659 + ln(74 + 20.5958) * 7.3068 = 0,577 -> 64,0 %
    assert c.saps_3_mortalidad(74) == pytest.approx(64.0, abs=0.1)
    assert c.saps_3_mortalidad(74, "sudamerica") > c.saps_3_mortalidad(74) > c.saps_3_mortalidad(50)
    assert c.saps_3_mortalidad("incompleto") is None


def test_opciones_y_calculo_en_el_vault(tmp_path):
    r = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(r)
    generar(r.originales)
    ingestar(r, progreso=lambda *_: None)
    d = cargar(r.diccionario)
    for clave, puntos in (("saps_3.comorbilidades", c._SAPS_COMORBILIDADES), ("saps_3.motivos", c._SAPS_MOTIVOS),
                          ("saps_3.procedencia", c._SAPS_PROCEDENCIA), ("saps_3.sitio_de_cirugia", c._SAPS_CIRUGIA),
                          ("saps_3.situacion_quirurgica", c._SAPS_QUIRURGICO)):
        assert set(d.por_clave[clave].valores) == set(puntos)
    s.guardar(r, "1", {"generales.edad": {"valor": 65, "pagina": "1"}, "sofa.plaquetas": {"valor": 80, "pagina": "2"},
                       "saps_3.motivos": {"valor": ["shock_septico"], "pagina": "1"},
                       "saps_3.ingreso_programado": {"valor": "no", "pagina": "1"},
                       "saps_3.situacion_quirurgica": {"valor": "sin_cirugia", "pagina": "1"}})
    x = s.calcular(r, "1")[0]
    assert (x["saps_3"], x["sofa"], x["sofa_2"]) == (16 + 9 + 5 + 3 + 5, 2, 3)
    assert "SAPS 3" in s.reporte(r)
    t = s.tabla(r, "1", ["saps_3", "sofa_2", "saps_3_mortalidad"])
    assert "| 38 | 3 |" in t.replace("  ", " ")


def test_la_planilla_alimenta_los_dos(tmp_path):
    from test_paraclinicas import G_ING, G_TQT, GON, LABS, _excel, _vals
    from tesis_core import paraclinicas as pc
    r = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(r)
    generar(r.originales)
    ingestar(r, progreso=lambda *_: None)
    _excel(r, ("Hoja1", [["Nombre", "Cedula", "Momento"] + LABS, GON + ["Ingreso"] + G_ING, GON + ["TQT"] + G_TQT]))
    pc.cargar(r)
    s.calcular(r, "1")
    saps = _vals(r, "001", "saps_3")
    assert (saps["creatinina"], saps["leucocitos"], saps["plaquetas"], saps["bilirrubina"]) == (1.6, 16.5, 210, 0.8)
    assert saps["saps_3"]["valor"] == "incompleto"
    # plaquetas 95 (2) + creatinina 2,4 (2) + bilirrubina 1,5 (1)
    assert _vals(r, "001", "sofa_2")["sofa_2"]["valor"] == 5
