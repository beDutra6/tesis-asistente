"""La cuenta de SOFA y SOFA 2 que pide el médico: se guarda como reglas y la hace el programa. Datos inventados."""
import asyncio

import pytest

from ficticias import generar
from tesis_core import criterios as k
from tesis_core import db, mcp_server, visor
from tesis_core import servicio as s
from tesis_core.ingesta import ingestar
from tesis_core.vault import inicializar, rutas

RENAL = [{"si": "sofa_2.dialisis == 'si' or creatinina >= 5 or diuresis_24h < 200", "puntos": 4},
         {"si": "creatinina >= 3.5 or diuresis_24h < 500", "puntos": 3}, {"si": "creatinina >= 2", "puntos": 2},
         {"si": "creatinina >= 1.2", "puntos": 1}]


@pytest.fixture
def r(tmp_path):
    r = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(r)
    generar(r.originales)
    ingestar(r, progreso=lambda *_: None)
    v = lambda x: {"valor": x, "pagina": "1"}  # noqa: E731
    s.guardar(r, "1", {"sofa.creatinina": v(2.5), "sofa.diuresis_24h": v(1500), "sofa.plaquetas": v(90),
                       "sofa.glasgow": v(8), "sofa_2.dialisis": v("si"), "generales.comorbilidades": v(["hta", "epoc"])})
    s.guardar(r, "2", {"sofa.creatinina": v(1.3), "sofa.plaquetas": v(200), "sofa.glasgow": v(15)})
    s.calcular(r)
    return r


def _val(r, pid, p="sofa"):
    con = db.conectar(r)
    try:
        return db.valores_de(con, pid)[(p, p)]["valor"]
    finally:
        con.close()


def test_primero_muestra_y_despues_aplica(r):
    assert (_val(r, "001")["valor"], _val(r, "002")["valor"]) == (2 + 2 + 3, 1)
    dos = _val(r, "001", "sofa_2")
    prueba = k.cambiar(r, "SOFA", "renal", RENAL, "en diálisis, 4 puntos")
    assert prueba["pacientes_que_cambian"] == {"001": {"antes": 7, "ahora": 9}} and prueba["pacientes_iguales"] == 1
    assert not prueba["guardado"] and k.leer(r) == {} and _val(r, "001")["valor"] == 7
    k.cambiar(r, "sofa", "renal", RENAL, "en diálisis, 4 puntos", aplicar=True)
    x = _val(r, "001")
    assert x["valor"] == 9 and x["detalle"]["renal"] == 4 and "diálisis" in x["criterio_del_medico"]
    assert _val(r, "001", "sofa_2") == dos                    # SOFA 2 no se toca
    assert "dialisis" in _val(r, "002")["contados_como_normales"]
    assert "criterio del médico" in s.tabla(r, None, ["sofa"]) and "criterio" not in s.tabla(r, None, ["sofa_2"])
    assert "criterio del médico" in visor.datos_visor(r)["pacientes"][0]["detalle"]["sofa.sofa"]["nota"]
    # vale para lo que se cargue después
    s.guardar(r, "2", {"sofa_2.dialisis": {"valor": "si", "pagina": "1"}})
    assert s.calcular(r, "2")[0]["sofa"] == 4
    k.cambiar(r, "sofa", volver_al_original=True, aplicar=True)
    assert _val(r, "001")["valor"] == 7 and "criterio_del_medico" not in _val(r, "001")


def test_quitar_agregar_y_faltantes(r):
    k.cambiar(r, "sofa", "neurologico", quitar=True, aplicar=True)
    assert _val(r, "001")["valor"] == 4 and "Glasgow" not in _val(r, "001")["contados_como_normales"]
    k.cambiar(r, "sofa", "comorbilidad", [{"si": "'epoc' in generales.comorbilidades", "puntos": 1}], "EPOC suma 1", aplicar=True)
    assert _val(r, "001")["valor"] == 5 and _val(r, "001")["detalle"]["comorbilidad"] == 1
    k.cambiar(r, "sofa", faltantes="incompleto", aplicar=True)
    assert _val(r, "001")["valor"] == "incompleto" and "bilirrubina" in _val(r, "001")["faltan"]
    k.cambiar(r, "sofa", "neurologico", volver_al_original=True, faltantes="normal", aplicar=True)
    assert _val(r, "001")["valor"] == 8
    assert "EPOC suma 1" in k.explicar(r, "sofa") and "sin cambios" in k.explicar(r, "sofa 2")


@pytest.mark.parametrize("cond", ["creatinina", "creatinina >", "inventada > 2", "creatinina == 'si'", "sofa_2.dialisis == 'sí, claro'",
                                  "sofa.sofa > 3", "__import__('os').system('x') == 0", "creatinina.real > 1", "(lambda: 1)() > 0",
                                  "creatinina > 2 or 1", "open('x') == 1", "[1][0] > 0", "2 ** 99 > 1"])
def test_condiciones_que_no_van(r, cond):
    with pytest.raises(k.ErrorCriterio):
        k.cambiar(r, "sofa", "renal", [{"si": cond, "puntos": 1}], "x", aplicar=True)
    assert k.leer(r) == {}


def test_otros_errores(r):
    for args in (dict(puntaje="apache_ii", faltantes="normal"), dict(puntaje="sofa"), dict(puntaje="sofa", quitar=True),
                 dict(puntaje="sofa", componente="nada", quitar=True), dict(puntaje="sofa", faltantes="quizas"),
                 dict(puntaje="sofa", componente="renal", reglas=[{"si": "creatinina > 2", "puntos": "4"}], descripcion="x"),
                 dict(puntaje="sofa", componente="renal", reglas=[{"si": "creatinina > 2", "puntos": 4}])):
        with pytest.raises(k.ErrorCriterio):
            k.cambiar(r, aplicar=True, **args)


def test_dato_que_falta_no_cumple_la_condicion(r):
    # sin diuresis cargada, ni "diuresis baja" ni su negación se dan por ciertas
    k.cambiar(r, "sofa", "renal", [{"si": "not diuresis_24h >= 500", "puntos": 3}], "diuresis baja, 3", aplicar=True)
    assert _val(r, "002")["detalle"]["renal"] == 0 and "diuresis 24h" in _val(r, "002")["contados_como_normales"]


def _saps(r):
    v = lambda x: {"valor": x, "pagina": "1"}  # noqa: E731
    s.guardar(r, "1", {"generales.edad": v(65), "saps_3.motivos": v(["shock_septico"]), "saps_3.creatinina": v(2.5),
                       "saps_3.ingreso_programado": v("no"), "saps_3.situacion_quirurgica": v("sin_cirugia"),
                       "saps_3.ventilacion_mecanica": v("si"), "saps_3.pao2_fio2": v(180)})
    s.calcular(r)


def test_saps_3(r):
    _saps(r)
    base = 16 + 9 + 5 + 7 + 3 + 5 + 7
    assert _val(r, "001", "saps_3")["valor"] == base
    con = db.conectar(r)
    mort = lambda: db.valores_de(con, "001")[("saps_3", "saps_3_mortalidad")]["valor"]  # noqa: E731
    original = mort()
    assert original > 0
    # exigir todos los datos no cambia los puntos: la mortalidad sigue valiendo cuando hay puntaje
    k.cambiar(r, "saps 3", faltantes="incompleto", aplicar=True)
    assert _val(r, "001", "saps_3")["valor"] == "incompleto"
    k.cambiar(r, "saps_3", faltantes="normal", aplicar=True)
    assert mort() == original
    p = k.cambiar(r, "SAPS 3", "creatinina", [{"si": "creatinina >= 2", "puntos": 4}], "creatinina desde 2, 4 puntos")
    assert p["pacientes_que_cambian"] == {"001": {"antes": base, "ahora": base - 3}} and "mortalidad_esperada" in p
    k.cambiar(r, "SAPS 3", "creatinina", [{"si": "creatinina >= 2", "puntos": 4}], "creatinina desde 2, 4 puntos", aplicar=True)
    k.cambiar(r, "SAPS 3", "oxigenacion", quitar=True, aplicar=True)
    x = _val(r, "001", "saps_3")
    assert x["valor"] == base - 3 - 7 and mort() == "no_consta"
    assert "pao2" not in " ".join(x["contados_como_normales"]) and _val(r, "001")["valor"] == 7
    assert _val(r, "002", "saps_3")["valor"] == "incompleto"            # sin edad ni motivo sigue sin darse
    assert "no se calcula" in k.explicar(r, "saps_3")
    k.cambiar(r, "saps_3", volver_al_original=True, aplicar=True)
    assert _val(r, "001", "saps_3")["valor"] == base and mort() == original
    con.close()


def test_saps_3_nombres_y_componentes(r):
    from tesis_core import calculos
    _saps(r)
    for comp in ("base", "nada"):
        with pytest.raises(k.ErrorCriterio):
            k.cambiar(r, "saps_3", comp, quitar=True)
    with pytest.raises(k.ErrorCriterio):         # diuresis no es un dato de SAPS 3: hay que decir de qué bloque
        k.cambiar(r, "saps_3", "renal", [{"si": "diuresis_24h < 500", "puntos": 2}], "x")
    p = k.cambiar(r, "saps_3", "renal", [{"si": "sofa.diuresis_24h > 500", "puntos": 2}], "x")
    assert "componente_nuevo" in p and p["pacientes_que_cambian"]["001"]["ahora"] == 52 + 2
    # cada componente del cálculo original se puede nombrar
    lleno = {"comorbilidades": ["ninguna"], "motivos": ["otro"], "situacion_quirurgica": "cirugia_urgente", "sitio_de_cirugia": "otra",
             "procedencia": "emergencia", "ventilacion_mecanica": "no", "pao2": 80, "ingreso_programado": "no"}
    lleno.update({c: 10 for c in k.COMPONENTES["saps_3"] if c not in lleno})
    assert set(calculos.saps_3(lleno, 50)["detalle"]) == set(k.COMPONENTES["saps_3"]) | {"base"}


def test_si_despues_se_quita_el_dato(r):
    from tesis_core import variables
    k.cambiar(r, "sofa", "renal", RENAL, "en diálisis, 4 puntos", aplicar=True)
    variables.quitar(r, "sofa_2.dialisis")
    s.calcular(r)
    assert any("ya no está" in n for n in _val(r, "001")["contados_como_normales"])


def test_pregunta_una_sola_vez(r, monkeypatch):
    monkeypatch.setattr(mcp_server, "_r", lambda: r)
    assert "¿Me explicás cómo querés calcular el SOFA, el SOFA 2 o el SAPS 3" in mcp_server.estado_inicial()
    mcp_server.confirmar_calculo_puntajes()
    assert "como_calcular_puntajes" not in mcp_server.estado_inicial()
    nombres = {t.name for t in asyncio.run(mcp_server.app.list_tools())}
    assert {"ver_calculo_puntajes", "cambiar_calculo_puntaje", "confirmar_calculo_puntajes"} <= nombres
    assert mcp_server.cambiar_calculo_puntaje("sofa", "renal", [{"si": "x > 1", "puntos": 1}], "x").startswith("Error:")
