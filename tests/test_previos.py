"""Puntajes y valores que el médico ya tiene: no cambian sin que él lo diga. Datos inventados."""
import json
import sqlite3

import pytest

from ficticias import generar
from tesis_core import criterios, db, mcp_server as m, previos, visor
from tesis_core import servicio as s
from tesis_core.ingesta import ingestar
from tesis_core.vault import inicializar, rutas

v = lambda x, p="1": {"valor": x, "pagina": p}  # noqa: E731


@pytest.fixture
def r(tmp_path, monkeypatch):
    r = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(r)
    generar(r.originales)
    ingestar(r, progreso=lambda *_: None)
    s.guardar(r, "1", {"sofa.creatinina": v(2.5), "sofa.plaquetas": v(90)})
    s.marcar(r, "1", "completo")
    monkeypatch.setattr(m, "_r", lambda: r)
    return r


def _x(r, pid, b, k=None):
    con = db.conectar(r)
    try:
        return db.valores_de(con, pid).get((b, k or b))
    finally:
        con.close()


def _n(r, pid, k):
    return previos.numero(_x(r, pid, k))


def test_no_cambia_sin_preguntar(r):
    assert _n(r, "001", "sofa") == 4
    assert json.loads(m.guardar_variables("1", {"sofa.bilirrubina": v(7)}))["guardadas"] == 1
    assert json.loads(m.calcular_puntajes())[0]["a_confirmar"]["sofa"] == {"tiene": 4, "daria_ahora": 7}
    assert "preguntale" in m.marcar_paciente("1", "completo") and _n(r, "001", "sofa") == 4
    assert json.loads(m.puntajes_ya_calculados())["distintos_o_conservados"]["001"]["sofa"]["daria_ahora"] == 7
    assert "¿Los dejo como están" in m.estado_inicial() and "1 paciente(s)" in m.estado_inicial()
    sofa_2 = _n(r, "001", "sofa_2")
    m.puntajes_ya_calculados("recalcular", ["SOFA"])
    assert _n(r, "001", "sofa") == 7 and _n(r, "001", "sofa_2") == sofa_2      # solo el que dijo
    assert "sofa" not in json.loads(m.calcular_puntajes("1"))[0].get("a_confirmar", {})
    assert "¿Los dejo como están" not in m.estado_inicial()


def test_dejarlos_y_despues_soltarlos(r):
    m.puntajes_ya_calculados("dejar", ["sofa"])
    s.guardar(r, "1", {"sofa.bilirrubina": v(7)})
    s.calcular(r)                                                     # ni pidiendo recalcular todo
    assert _n(r, "001", "sofa") == 4 and "sofa" in s.calcular(r, "1")[0]["se_dejaron_como_estaban"]
    visor.editar(r, "1", "sofa.creatinina", 6)
    criterios.cambiar(r, "sofa", "higado", quitar=True, aplicar=True)
    p = criterios.cambiar(r, "sofa", "renal", quitar=True)
    assert p["no_cambian_porque_el_medico_los_dejo"] == ["001"] and _n(r, "001", "sofa") == 4
    assert "No se recalcula" in visor.datos_visor(r)["pacientes"][0]["detalle"]["sofa.sofa"]["nota"]
    assert "no se recalcula" in s.ver(r, "1")
    m.puntajes_ya_calculados("recalcular", ["sofa"], ["1"])
    assert _n(r, "001", "sofa") == 2 + 4 and not previos.es_fijo(_x(r, "001", "sofa"))


def test_cargar_los_que_hizo_aparte(r):
    res = json.loads(m.puntajes_ya_calculados("cargar", valores={"1": {"SAPS 3": 54, "sofa": 9}, "2": {"saps_3": 61}}))
    assert res["pacientes"] == {"001": ["saps_3", "sofa"], "002": ["saps_3"]}
    s.marcar(r, "2", "completo")
    s.calcular(r)
    assert (_n(r, "001", "saps_3"), _n(r, "001", "sofa"), _n(r, "002", "saps_3")) == (54, 9, 61)
    from tesis_core import calculos
    assert _x(r, "001", "saps_3", "saps_3_mortalidad")["valor"] == calculos.saps_3_mortalidad(54, "global")
    assert "| 54 |" in s.tabla(r, ["1"], ["saps_3.saps_3"])
    s.exportar(r)
    visor.datos_visor(r)


@pytest.mark.parametrize("valores", [None, {}, {"9": {"sofa": 4}}, {"1": {"sofa": 30}}, {"1": {"sofa": "8"}}, {"1": {"sofa": 7.5}},
                                     {"1": {"otro": 3}}, {"1": 54}, {"1": {"sofa": 5}, "9": {"sofa": 5}}])
def test_cargar_mal_no_guarda_nada(r, valores):
    assert m.puntajes_ya_calculados("cargar", valores=valores).startswith("Error:") and _n(r, "001", "sofa") == 4


def test_paciente_en_proceso_no_pregunta(r):
    s.guardar(r, "2", {"sofa.creatinina": v(2.5)})
    assert _n(r, "002", "sofa") is None
    m.calcular_puntajes("2")
    s.guardar(r, "2", {"sofa.plaquetas": v(90)})
    assert m.marcar_paciente("2", "completo") == "Paciente 002: completo" and _n(r, "002", "sofa") == 4


def test_corregir_en_la_pantalla_si_recalcula(r):
    visor.editar(r, "1", "sofa.creatinina", 6)
    assert _n(r, "001", "sofa") == 6


def test_no_reemplaza_lo_cargado(r):
    res = json.loads(m.guardar_variables("1", {"sofa.creatinina": v(1.1, "7"), "sofa.plaquetas": "no_consta", "sofa.glasgow": v(15)}))
    assert res["guardadas"] == 1 and set(res["ya_cargadas_con_otro_valor"]) == {"sofa.creatinina", "sofa.plaquetas"}
    assert _x(r, "001", "sofa", "creatinina")["valor"] == 2.5
    assert json.loads(m.guardar_variables("1", {"sofa.creatinina": v(1.1, "7")}, True))["guardadas"] == 1
    # en uno sin completar puede corregirse solo, menos lo que se corrigió a mano
    s.guardar(r, "2", {"sofa.creatinina": v(2.5), "sofa.plaquetas": v(90)})
    visor.editar(r, "2", "sofa.plaquetas", 80)
    res = json.loads(m.guardar_variables("2", {"sofa.creatinina": v(3), "sofa.plaquetas": v(90)}))
    assert res["guardadas"] == 1 and res["ya_cargadas_con_otro_valor"]["sofa.plaquetas"]["corregido_a_mano"]


def test_copia_antes_del_primer_cambio(r):
    m.guardar_variables("1", {"sofa.creatinina": v(1.1)}, True)
    m.guardar_variables("1", {"sofa.creatinina": v(1.2)}, True)
    copias = list((r.vault / "historial").glob("tesis-*.sqlite"))
    assert len(copias) == 1
    con = sqlite3.connect(copias[0])
    assert con.execute("SELECT valor FROM valores WHERE paciente='001' AND bloque='sofa' AND variable='creatinina'").fetchone() == ("2.5",)
    con.close()
    for n in range(9):
        db.copia(r, f"x{n}")
    assert len(list((r.vault / "historial").glob("tesis-*.sqlite"))) == 7


def test_la_planilla_no_cambia_un_puntaje_sin_preguntar(r):
    import test_paraclinicas as t
    t._excel(r, t._como_la_del_doctor(("María Gonzalez", 34567891.0, (t.F1, t.G_ING), (t.F2, t.G_TQT))))
    res = t.pc.cargar(r)
    assert res["puntajes_que_darian_distinto"]["001"]["sofa"]["tiene"] == 4 == _n(r, "001", "sofa")
