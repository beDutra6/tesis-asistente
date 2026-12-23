"""Planilla de paraclínicas en Excel. Todos los nombres, cédulas y valores son inventados."""
import json
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from tesis_core import db, paraclinicas as pc, servicio as s
from tesis_core.ingesta import estado_general, ingestar
from tesis_core.vault import inicializar, rutas

from ficticias import escribir_pdf, generar

LABS = ["Hb", "Leucocitos", "Plaquetas", "Creatininemia", "BT ", "TP", "INR"]
G_ING, G_TQT = [12.5, 16500, 210000, 1.6, 0.8, 78, 1.1], [9.8, 11.2, 95, 2.4, 1.5, 65, 1.3]
R_ING, R_TQT = [14, 9000, 180000, 0.9, 0.5, 90, 1], [11, 8000, 150000, 0.8, 0.6, 88, 1.05]
GON, ROD = ["González Pérez María Inés", "3.456.789-1"], ["Juan Pablo Rodríguez Silva", 49876543]
PERSONALES = ["gonz", "perez", "pérez", "maria", "maría", "rodr", "silva", "juan", "3456789", "3.456", "4987654",
              "registro", "acosta", "rocio"]


@pytest.fixture()
def r(tmp_path):
    rr = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(rr)
    generar(rr.originales)
    ingestar(rr, progreso=lambda *_: None)
    return rr


def _excel(r, *hojas, nombre="Registro paraclinicas.xlsx", carpeta=None):
    """hojas: (título, filas) o (título, filas, rangos combinados)"""
    wb = Workbook()
    wb.remove(wb.active)
    for titulo, filas, *comb in hojas:
        ws = wb.create_sheet(titulo)
        for f in filas:
            ws.append(f)
        for c in (comb[0] if comb else []):
            ws.merge_cells(c)
    ruta = (carpeta or r.originales) / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


def _vals(r, pid, bloque):
    con = db.conectar(r)
    try:
        return {k[1]: x["valor"] for k, x in db.valores_de(con, pid).items() if k[0] == bloque}
    finally:
        con.close()


def _sin_datos_personales(res):
    texto = json.dumps(res, ensure_ascii=False).lower()
    assert not [x for x in PERSONALES if x in texto], texto


ESPERADO = {
    ("001", "ingreso"): [12.5, 16.5, 210, 1.6, 0.8, 78, 1.1], ("001", "tqt"): [9.8, 11.2, 95, 2.4, 1.5, 65, 1.3],
    ("002", "ingreso"): [14, 9, 180, 0.9, 0.5, 90, 1], ("002", "tqt"): [11, 8, 150, 0.8, 0.6, 88, 1.05]}
CLAVES = ["hemoglobina", "leucocitos", "plaquetas", "creatinina", "bilirrubina", "tp", "inr"]


def _todo_bien(r, res):
    _sin_datos_personales(res)
    for (pid, m), valores in ESPERADO.items():
        assert _vals(r, pid, pc.BLOQUES[m]) == dict(zip(CLAVES, valores)), (pid, m)
    assert not {"filas_sin_paciente", "no_cargados", "falta_saber_el_momento"} & set(res), res


FORMATOS = {
    "titulo_combinado": [("Hoja1", [["Nombre", "Cédula", "INGRESO"] + [None] * 6 + ["DÍA TQT"] + [None] * 6,
                                    [None, None] + LABS + LABS, GON + G_ING + G_TQT, ROD + R_ING + R_TQT],
                          ["A1:A2", "B1:B2", "C1:I1", "J1:P1"])],
    "titulo_sin_combinar": [("Hoja1", [["Nombre", "Cédula", "Ingreso"] + [None] * 6 + ["Traqueostomía"] + [None] * 6,
                                       [None, None] + LABS + LABS, GON + G_ING + G_TQT, ROD + R_ING + R_TQT])],
    "momento_en_cada_columna": [("Datos", [["Paciente", "CI"] + [f"{x} ingreso" for x in LABS]
                                           + [f"{x} TQT" for x in LABS], GON + G_ING + G_TQT, ROD + R_ING + R_TQT])],
    "columnas_alternadas": [("Datos", [["Paciente", "CI"] + [f"{x} {m}" for x in LABS for m in ("ingreso", "TQT")],
                                       GON + [x for p in zip(G_ING, G_TQT) for x in p],
                                       ROD + [x for p in zip(R_ING, R_TQT) for x in p]])],
    "una_hoja_por_momento": [("Ingreso", [["Nombre", "Cedula"] + LABS, GON + G_ING, ROD + R_ING]),
                             ("Dia de TQT", [["Nombre", "Cedula"] + LABS, ROD + R_TQT, GON + G_TQT])],
    "dos_renglones": [("Hoja1", [["Nombre", "Cedula", "Momento"] + LABS, GON + ["Ingreso"] + G_ING,
                                 [None, None, "TQT"] + G_TQT, ROD + ["Ingreso"] + R_ING, ROD + ["TQT"] + R_TQT])],
    "secciones": [("Hoja1", [["Nombre", "Cedula"] + LABS, ["INGRESO"], GON + G_ING, ROD + R_ING,
                             ["Día de la traqueostomía"], GON + G_TQT, ROD + R_TQT])],
    "fecha_antes_de_cada_grupo": [("Hoja1", [["Nombre", "CI", "Fecha ingreso"] + LABS + ["Fecha TQT"] + LABS,
                                             GON + [date(2023, 5, 10)] + G_ING + [date(2023, 5, 18)] + G_TQT,
                                             ROD + [date(2024, 2, 3)] + R_ING + [date(2024, 2, 10)] + R_TQT])],
}


@pytest.mark.parametrize("formato", FORMATOS)
def test_formatos(r, formato):
    _excel(r, *FORMATOS[formato])
    assert estado_general(r)["planilla_de_paraclinicas"] == "sin_cargar"
    _todo_bien(r, pc.cargar(r))
    assert estado_general(r)["planilla_de_paraclinicas"] == "cargada"


def test_completa_huecos_sin_pisar_la_historia(r):
    s.guardar(r, "1", {"sofa.creatinina": {"valor": 1.1, "pagina": "3"}, "sofa.plaquetas": {"valor": "no_consta", "nota": "revisado: prueba"},
                       "sofa.pam": {"valor": 75, "pagina": "3"}})
    s.marcar(r, "1", "completo")
    antes = _vals(r, "001", "sofa")["sofa"]["valor"]
    _excel(r, *FORMATOS["titulo_combinado"])
    res = pc.cargar(r)
    sofa = _vals(r, "001", "sofa")
    assert sofa["creatinina"] == 1.1 and sofa["plaquetas"] == 95 and sofa["bilirrubina"] == 1.5
    # el puntaje que ya tenía no cambia hasta que el médico lo diga: plaquetas 95 (2) + bilirrubina 1,5 (1)
    assert sofa["sofa"]["valor"] == antes
    assert res["puntajes_que_darian_distinto"]["001"]["sofa"] == {"tiene": antes, "daria_ahora": antes + 3}
    s.calcular(r, "1", recalcular={"sofa"})
    assert _vals(r, "001", "sofa")["sofa"]["valor"] == antes + 3
    assert res["distintos_a_lo_ya_cargado"] == [
        {"paciente": "001", "variable": "sofa.creatinina", "planilla": 2.4, "ya_cargado": 1.1, "origen": "3"}]
    assert _vals(r, "001", "pre_tqt")["hemoglobina"] == 9.8
    # lo que la historia no trae no borra lo de la planilla; lo que sí trae, manda
    g = s.guardar(r, "1", {"sofa.plaquetas": "no_consta", "sofa.bilirrubina": {"valor": 1.6, "pagina": "3"}})
    assert g["se_conserva_el_valor_de_la_planilla"] == ["sofa.plaquetas"]
    pc.cargar(r)
    assert _vals(r, "001", "sofa")["plaquetas"] == 95 and _vals(r, "001", "sofa")["bilirrubina"] == 1.6
    assert "[planilla]" in s.ver(r, "1") and "pplanilla" not in s.ver(r, "1")
    assert "(planilla)" in s.tabla(r, ["1"], ["sofa.plaquetas"], con_pagina=True)


def test_corregido_a_mano_se_respeta_y_planilla_corregida_se_actualiza(r):
    from tesis_core.visor import editar
    _excel(r, *FORMATOS["una_hoja_por_momento"])
    pc.cargar(r)
    assert editar(r, "001", "paraclinica_tqt.inr", 1.4)["ok"]
    cambiados = list(G_TQT)
    cambiados[0], cambiados[2] = 10.1, None
    _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + G_ING, ROD + R_ING]),
           ("TQT", [["Nombre", "Cedula"] + LABS, GON + cambiados, ROD + R_TQT]))
    assert estado_general(r)["planilla_de_paraclinicas"] == "sin_cargar"
    pc.cargar(r)
    v = _vals(r, "001", "paraclinica_tqt")
    assert v["inr"] == 1.4 and v["hemoglobina"] == 10.1 and "plaquetas" not in v
    assert "plaquetas" not in _vals(r, "001", "sofa")


def test_historia_nueva_toma_la_planilla(r):
    nueva = ["Acosta Paz, Rocío", "9.876.543-2"]
    _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + G_ING, nueva + R_ING]))
    res = pc.cargar(r)
    assert res["filas_sin_paciente"] == [
        {"donde": "hoja 1, fila 3", "motivo": "no coincide con ninguna historia cargada"}]
    _sin_datos_personales(res)
    escribir_pdf(r.originales / "HC nueva.pdf",
                 ["Nombre: ACOSTA PAZ, Rocío    C.I.: 9.876.543-2    Historia: 5550009"],
                 [["INGRESO A UCI", "Fecha de ingreso: 01/02/2025"]])
    pid = next(x["paciente"] for x in ingestar(r, progreso=lambda *_: None) if "paginas" in x)
    assert "filas_sin_paciente" not in pc.cargar_si_hay(r)
    assert _vals(r, pid, "paraclinica_ingreso")["hemoglobina"] == 14


def test_momento_desconocido_se_pregunta(r):
    _excel(r, ("Hoja1", [["Nombre", "Cedula"] + LABS + LABS, GON + G_ING + G_TQT, ROD + R_ING + R_TQT]))
    res = pc.cargar(r)
    assert res["falta_saber_el_momento"]["pacientes"] == ["001", "002"]
    assert _vals(r, "001", "paraclinica_ingreso") == {}
    assert pc.estado(r) == "sin_cargar"
    _todo_bien(r, pc.cargar(r, "ingreso_primero"))
    assert pc.estado(r) == "cargada"
    _todo_bien(r, pc.cargar(r))  # queda recordado


def test_momento_por_fecha_de_la_historia(r):
    for pid, i, t in (("1", "10/05/2023", "18/05/2023"), ("2", "03/02/2024", "10/02/2024")):
        s.guardar(r, pid, {"generales.fecha_ingreso_uci": {"valor": i, "pagina": "1"},
                           "pre_tqt.fecha_tqt": {"valor": t, "pagina": "3"}})
    f = datetime
    _excel(r, ("Hoja1", [["Nombre", "Cedula", "Fecha"] + LABS, GON + [f(2023, 5, 10)] + G_ING,
                         GON + [f(2023, 5, 18)] + G_TQT, ROD + [f(2024, 2, 3)] + R_ING,
                         ROD + [f(2024, 2, 10)] + R_TQT]))
    _todo_bien(r, pc.cargar(r))


@pytest.mark.parametrize("persona,pid", [
    (["González, María", "3.456.789-1"], "001"), ([None, "34567891"], "001"),
    (["María Inés González Pérez CI 3.456.789-1", None], "001"),
    (["Rodríguez Silva, Juan", "3.456.789-1"], "001"),           # manda la cédula
    (["González Pérez María Inés", None], None),                 # sin cédula no se carga
    (["González Pérez María Inés", "3.456.788-1"], None), (["González Pérez María Inés", "3456789"], None),
])
def test_manda_la_cedula(r, persona, pid):
    _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, persona + G_ING]))
    res = pc.cargar(r)
    _sin_datos_personales(res)
    con_datos = [p for p in ("001", "002") if _vals(r, p, "paraclinica_ingreso")]
    assert con_datos == ([pid] if pid else [])
    assert bool(res.get("filas_sin_paciente")) == (pid is None)
    assert ("001" in res.get("filas_que_podrian_ser_de", {})) == (pid is None and persona[1] is not None)


def test_valores_raros(r):
    fila = ["9,8 g/dl", "16.500", "150.000", datetime(2024, 1, 1), "-", "78%", "< 1"]
    _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + fila, ROD + [98, 11.2, 3456789, 35, None, "s/d", 110]]))
    res = pc.cargar(r)
    assert _vals(r, "001", "paraclinica_ingreso") == {"hemoglobina": 9.8, "leucocitos": 16.5, "plaquetas": 150,
                                                      "tp": 78}
    assert _vals(r, "002", "paraclinica_ingreso") == {"hemoglobina": 9.8, "leucocitos": 11.2}
    assert {(x["donde"][-1], x["examen"]) for x in res["no_cargados"]} == {
        ("2", "creatinina"), ("2", "inr"), ("3", "plaquetas"), ("3", "creatinina"), ("3", "inr")}
    _sin_datos_personales(res)


def test_dos_valores_para_el_mismo_momento(r):
    otra = [13] + G_ING[1:]
    _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + G_ING, GON + otra]))
    res = pc.cargar(r)
    assert [x["examen"] for x in res["no_cargados"]] == ["hemoglobina"]
    assert "hemoglobina" not in _vals(r, "001", "paraclinica_ingreso")


def test_hoja_no_reconocida_sale_enmascarada(r):
    _excel(r, ("González", [["María González", "3.456.789-1"], ["Hb", 12]]))
    res = pc.cargar(r)
    assert res["hojas"] == [{"hoja": "hoja 1", "reconocida": False,
                             "forma_enmascarada": [["XXXXX XXXXXXXX", "9.999.999-9"], ["XX", "99"]]}]
    _sin_datos_personales(res)


@pytest.mark.parametrize("titulos", [[None, None, None], ["Caso", "Registro", "Cuándo"]])
def test_columnas_sin_titulo_se_reconocen_por_contenido(r, titulos):
    _excel(r, ("Hoja1", [titulos + LABS, GON + ["Ingreso"] + G_ING, GON + ["TQT"] + G_TQT,
                         ROD + ["Ingreso"] + R_ING, ROD + ["TQT"] + R_TQT]))
    _todo_bien(r, pc.cargar(r))


def _como_la_del_doctor(*pacientes):
    """Sin títulos salvo los exámenes, encabezado en la fila 23 y dos renglones por paciente: el primero con nombre
    numerado, cédula y fecha de ingreso; el segundo solo con la fecha de la TQT."""
    filas = [[None]] * 22 + [[None] * 4 + LABS]
    for n, (nombre, doc, *renglones) in enumerate(pacientes, 1):
        for k, (f, vals) in enumerate(renglones):
            filas.append([None, f"{n}-{nombre} " if not k else None, doc if not k else None, f] + vals)
    return ("Hoja1", filas)


F1, F2, F3, F4 = datetime(2023, 5, 10), datetime(2023, 5, 18), datetime(2024, 2, 3), datetime(2024, 2, 10)


def test_dos_renglones_con_fecha_sin_titulos(r):
    _excel(r, _como_la_del_doctor(("Persona Ajena", 11111111.0, (F1, G_ING), (F2, G_TQT)),
                                  ("María Gonzalez", 34567891.0, (F1, G_ING), (F2, G_TQT)),
                                  ("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT))))
    res = pc.cargar(r)
    assert res.pop("filas_sin_paciente") == [
        {"donde": "hoja 1, filas 24-25", "motivo": "no coincide con ninguna historia cargada"}]
    _todo_bien(r, res)
    con = db.conectar(r)
    nota = db.valores_de(con, "001")[("paraclinica_tqt", "inr")]["nota"]
    con.close()
    assert "18/05/2023" in nota


def test_fecha_que_no_cierra_no_se_adivina(r):
    _excel(r, _como_la_del_doctor(("María Gonzalez", 34567891.0, (F2, G_ING), (F1, G_TQT))))
    res = pc.cargar(r)
    assert "no es posterior" in res["filas_sin_paciente"][0]["motivo"]
    assert not _vals(r, "001", "paraclinica_ingreso")


@pytest.mark.parametrize("rotulos", [["*TQT nº1", "*TQT nº2", "*TQT nº3"], [None, None, None]])
def test_varias_tqt(r, rotulos):
    f5, f6 = datetime(2024, 3, 7), datetime(2024, 5, 1)
    otra, tercera = [9.3, 8400, 290000, 0.74, None, 0.93, 1.04], [8, 7000, 300000, 0.7, None, 0.9, 1]
    hoja = _como_la_del_doctor(("María Gonzalez", 34567891.0, (F1, G_ING), (F2, G_TQT)),
                               ("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT), (f5, otra), (f6, tercera)))
    for fila, rot in zip(hoja[1][-3:], rotulos):
        fila[2] = rot
    _excel(r, hoja)
    res = pc.cargar(r)
    varias = res.pop("pacientes_con_varias_tqt")
    assert varias == {"002": {"tqt": {"1": "10/02/2024", "2": "07/03/2024", "3": "01/05/2024"},
                              "usada_en_variables_y_puntajes": 1, "elegida_por": "es la primera: confirmar con el médico"}}
    _todo_bien(r, res)
    con = db.conectar(r)
    assert {n: x["hemoglobina"] for n, x in pc.otras_tqt(con)["002"].items()} == {1: 11, 2: 9.3, 3: 8}
    assert con.execute("SELECT count(*) FROM paraclinicas WHERE paciente='001'").fetchone()[0] == 14
    con.close()
    assert "TQT nº 3 (2024-05-01)" in s.ver(r, "2") and "de cada TQT" not in s.ver(r, "1")
    # la fecha de TQT de la historia elige cuál va a las variables
    s.guardar(r, "2", {"pre_tqt.fecha_tqt": {"valor": "07/03/2024", "pagina": "3"}})
    res = pc.cargar(r)
    assert res["pacientes_con_varias_tqt"]["002"]["usada_en_variables_y_puntajes"] == 2
    assert _vals(r, "002", "paraclinica_tqt")["hemoglobina"] == 9.3 and _vals(r, "002", "sofa")["plaquetas"] == 290
    # exportación y pantalla
    from openpyxl import load_workbook
    from tesis_core.visor import datos_visor
    s.exportar(r)
    assert len(list(load_workbook(r.exportes / "dataset.xlsx")["paraclinicas"].rows)) == 1 + 2 + 4
    d = datos_visor(r)
    assert [b["id"] for b in d["bloques"]][-3:] == ["tqt_1", "tqt_2", "tqt_3"]
    assert d["pacientes"][1]["detalle"]["tqt_3.hemoglobina"]["valor"] == 8


def test_segunda_tqt_con_el_nombre_repetido_y_sin_cedula(r):
    f5, f6 = datetime(2024, 5, 1), datetime(2024, 5, 20)
    otra, tercera = [9.3, 8400, 290000, 0.74, None, 0.93, 1.04], [8, 7000, 300000, 0.7, None, 0.9, 1]
    hoja = _como_la_del_doctor(("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT)),
                               ("Juan Rodriguez (TQT 2)", None, (f5, otra), (f6, tercera)),
                               ("María Gonzalez", 34567891.0, (F1, G_ING), (F2, G_TQT)))
    hoja[1][25][1] = "Juan Rodriguez (TQT 2)"  # sin número, como lo escribe el médico
    _excel(r, hoja)
    res = pc.cargar(r)
    assert res.pop("pacientes_con_varias_tqt")["002"] == {
        "tqt": {"1": "10/02/2024", "2": "20/05/2024"}, "usada_en_variables_y_puntajes": 1,
        "elegida_por": "es la primera: confirmar con el médico", "con_ingreso_propio": {"2": "01/05/2024"}}
    _todo_bien(r, res)
    s.guardar(r, "2", {"pre_tqt.fecha_tqt": {"valor": "20/05/2024", "pagina": "3"}})
    pc.cargar(r)
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == 9.3
    assert _vals(r, "002", "paraclinica_tqt")["hemoglobina"] == 8
    # si la segunda TQT trae un solo renglón, es el de la TQT
    del hoja[1][26]
    _excel(r, hoja)
    assert pc.cargar(r)["pacientes_con_varias_tqt"]["002"]["tqt"] == {"1": "10/02/2024", "2": "01/05/2024"}


@pytest.mark.parametrize("titulos", [[None] * 4, ["Nº paciente", None, None, None], ["Número de paciente", "Nombre", None, None],
                                     ["Paciente", None, "Cédula", "Fecha"], ["N°", "Paciente", "CI", "Fecha"]])
@pytest.mark.parametrize("en_todas", [True, False])
def test_columna_con_el_numero_de_paciente(r, titulos, en_todas):
    f5, f6 = datetime(2024, 5, 1), datetime(2024, 5, 20)
    hoja = _como_la_del_doctor(("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT)),
                               ("", None, (f5, R_ING), (f6, R_TQT)),
                               ("María Gonzalez", 34567891.0, (F1, G_ING), (F2, G_TQT)))
    hoja[1][22][:4] = titulos
    hoja[1][25][1] = "Juan Rodriguez (TQT 2)"
    for n, i in ((1, 23), (1, 24), (1, 25), (1, 26), (2, 27), (2, 28)):
        if en_todas or hoja[1][i][1]:
            hoja[1][i][0] = n
    _excel(r, hoja)
    res = pc.cargar(r)
    assert res.pop("pacientes_con_varias_tqt")["002"]["con_ingreso_propio"] == {"2": "01/05/2024"}
    _todo_bien(r, res)


@pytest.mark.parametrize("primera", ["Juan Rodriguez", "Juan Rodriguez (TQT 1)"])
def test_dos_renglones_con_el_mismo_rotulo(r, primera):
    f5, f6 = datetime(2024, 5, 1), datetime(2024, 5, 20)
    otros = [(f"Ana Perez{c}", 51111111.0 + k, (F1, G_ING), (F2, G_TQT)) for k, c in enumerate("abc")]
    hoja = _como_la_del_doctor(*otros, (primera, 49876543.0, (F3, R_ING), (F4, R_TQT)),
                               ("x", None, (f5, G_ING), (f6, G_TQT)))
    hoja[1][-2][1] = "Juan Rodriguez"
    hoja[1][-2][2] = hoja[1][-1][2] = "TQT 2"       # como una celda combinada de dos renglones
    _excel(r, hoja)
    res = pc.cargar(r)
    varias = res["pacientes_con_varias_tqt"]["002"]
    assert varias["tqt"] == {"1": "10/02/2024", "2": "20/05/2024"}
    assert varias["con_ingreso_propio"]["2"] == "01/05/2024"
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == R_ING[0]
    assert _vals(r, "002", "paraclinica_tqt")["hemoglobina"] == R_TQT[0]


@pytest.mark.parametrize("ultimo", [None, "*TQT nº2", "Juan Rodriguez (TQT 2)"])
def test_nombre_con_tqt_2_en_la_columna_de_la_cedula(r, ultimo):
    """Como lo escribe el médico: "27-Nombre (TQT 1)" en su columna y, dos renglones abajo, "Nombre (TQT 2)" en la de la cédula."""
    f5, f6 = datetime(2024, 5, 1), datetime(2024, 5, 20)
    otros = [(f"Ana Perez{c}", 51111111.0 + k, (F1, G_ING), (F2, G_TQT)) for k, c in enumerate("abc")]
    hoja = _como_la_del_doctor(*otros, ("Juan Rodriguez (TQT 1)", 49876543.0, (F3, R_ING), (F4, R_TQT), (f5, G_ING), (f6, G_TQT)))
    hoja[1][-2][2], hoja[1][-1][2] = "Juan Rodriguez (TQT 2)", ultimo
    _excel(r, hoja)
    res = pc.cargar(r)
    _sin_datos_personales(res)
    varias = res["pacientes_con_varias_tqt"]["002"]
    assert varias["tqt"] == {"1": "10/02/2024", "2": "20/05/2024"} and "falta_saber_el_momento" not in res
    assert varias["con_ingreso_propio"] == {"1": "03/02/2024", "2": "01/05/2024"}
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == R_ING[0]
    s.guardar(r, "2", {"pre_tqt.fecha_tqt": {"valor": "20/05/2024", "pagina": "3"}})
    pc.cargar(r)
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == G_ING[0]
    assert _vals(r, "002", "paraclinica_tqt")["hemoglobina"] == G_TQT[0]


def test_otra_persona_en_la_columna_de_la_cedula_no_hereda(r):
    hoja = _como_la_del_doctor(("María Gonzalez", 34567891.0, (F1, G_ING), (F2, G_TQT)),
                               ("Juan Rodriguez (TQT 1)", 49876543.0, (F3, R_ING), (F4, R_TQT), (datetime(2024, 5, 1), G_ING)))
    hoja[1][-1][2] = "Pedro Acosta (TQT 2)"
    _excel(r, hoja)
    res = pc.cargar(r)
    _sin_datos_personales(res)
    assert res["filas_sin_paciente"] == [{"donde": "hoja 1, fila 28", "motivo": "la fila no tiene cédula"}]
    assert not res.get("pacientes_con_varias_tqt") and _vals(r, "002", "paraclinica_tqt")["hemoglobina"] == R_TQT[0]


def test_tqt_numeradas_en_la_columna_de_la_cedula(r):
    otros = [(f"Ana Perez{c}", 51111111.0 + k, (F1, G_ING), (F2, G_TQT)) for k, c in enumerate("abc")]
    hoja = _como_la_del_doctor(*otros, ("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT), (datetime(2024, 5, 1), G_TQT)))
    hoja[1][-2][2], hoja[1][-1][2] = "*TQT nº1", "*TQT nº2"
    _excel(r, hoja)
    varias = pc.cargar(r)["pacientes_con_varias_tqt"]["002"]
    assert varias["tqt"] == {"1": "10/02/2024", "2": "01/05/2024"} and "con_ingreso_propio" not in varias
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == R_ING[0]


def test_fecha_imposible_no_se_adivina(r):
    otros = [(f"Ana Perez{c}", 51111111.0 + k, (F1, G_ING), (F2, G_TQT)) for k, c in enumerate("abc")]
    hoja = _como_la_del_doctor(*otros, ("Juan Rodriguez", 49876543.0, (F3, R_ING), (F4, R_TQT)),
                               ("x", None, ("1/8/0203", R_ING), (datetime(2024, 5, 20), R_TQT)))
    hoja[1][-2][1] = "Juan Rodriguez (TQT 2)"
    _excel(r, hoja)
    res = pc.cargar(r)
    _sin_datos_personales(res)
    assert res["fechas_a_corregir"] == [{"donde": "hoja 1, fila 32", "motivo": "la fecha es imposible (revisar el año)"}]
    assert res["falta_saber_el_momento"]["pacientes"] == ["002"]
    assert not res.get("pacientes_con_varias_tqt")      # el ingreso con la fecha rota no pasa por TQT 2
    assert _vals(r, "002", "paraclinica_ingreso")["hemoglobina"] == R_ING[0]
    hoja[1][-2][3] = datetime(2024, 5, 1)               # corregida
    _excel(r, hoja)
    res = pc.cargar(r)
    assert "falta_saber_el_momento" not in res and "fechas_a_corregir" not in res
    assert res["pacientes_con_varias_tqt"]["002"]["con_ingreso_propio"] == {"2": "01/05/2024"}


def test_nombre_mal_escrito_y_pistas(r):
    _excel(r, _como_la_del_doctor(("Mria Gonzales", 34567891.0, (F1, G_ING), (F2, G_TQT)),
                                  ("Juan Rodriguez", 49876553.0, (F3, R_ING), (F4, R_TQT))))
    res = pc.cargar(r)
    _sin_datos_personales(res)
    assert _vals(r, "001", "paraclinica_ingreso")["hemoglobina"] == 12.5
    assert res["pacientes_sin_fila_en_la_planilla"] == ["002"]
    assert not _vals(r, "002", "paraclinica_ingreso")


def test_numeros_con_formato_de_fecha_y_tp_en_fraccion(r):
    from openpyxl import load_workbook
    ruta = _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + [12.5, 16500, 210000, 0.9, None, 0.85, 1.1],
                                  ROD + [9.8, 9000, 180000, 1.25, None, 1, 1]]))
    wb = load_workbook(ruta)
    for c in ("C2", "F2", "C3", "F3"):
        wb.active[c].number_format = "dd/mm/yyyy"
    wb.save(ruta)
    assert "no_cargados" not in pc.cargar(r)
    a, b = _vals(r, "001", "paraclinica_ingreso"), _vals(r, "002", "paraclinica_ingreso")
    assert (a["hemoglobina"], a["creatinina"], a["tp"]) == (12.5, 0.9, 85)
    assert (b["hemoglobina"], b["creatinina"], b["tp"]) == (9.8, 1.25, 100)


def test_si_no_se_pudo_usar_muestra_la_estructura_enmascarada(r):
    _excel(r, ("Hoja1", [["María González"], ["x"] + LABS, [1] + G_ING, [2] + R_ING]))
    res = pc.cargar(r)
    e = res["hojas"][0]["estructura"]
    assert e["filas_de_titulos"] == [2] and e["filas_enmascaradas"]["1"] == {"1": "XXXXX XXXXXXXX"}
    assert e["filas_enmascaradas"]["3"]["2"] == "99.9"
    _sin_datos_personales(res)


def test_archivo_roto_o_formato_viejo_no_revela_nada(r):
    ruta = r.originales / "Registro González.xlsx"
    ruta.write_bytes(b"esto no es un excel de Gonzalez")
    res = pc.cargar(r)
    assert res["archivos_que_no_se_pudieron_abrir"] == 1
    _sin_datos_personales(res)
    ruta.rename(ruta.with_suffix(".xls"))
    assert pc.estado(r) == "formato_no_legible"
    with pytest.raises(ValueError, match="xlsx") as e:
        pc.cargar(r)
    assert "Gonz" not in str(e.value)


def test_traer_reemplaza_la_version_anterior(r, tmp_path):
    _excel(r, *FORMATOS["titulo_combinado"])
    nueva = _excel(r, ("Ingreso", [["Nombre", "Cedula"] + LABS, GON + G_ING]), carpeta=tmp_path / "descargas")
    pc.traer(r, nueva)
    assert len(pc._candidatos(r)) == 1
    assert pc.cargar(r)["pacientes_con_datos_en_la_planilla"] == 1


def test_vault_anterior_recibe_los_bloques_sin_recuperar_lo_quitado(r):
    import yaml
    from tesis_core.diccionario import cargar
    from tesis_core.variables import completos_con_faltantes
    dic = yaml.safe_load(r.diccionario.read_text(encoding="utf-8"))
    dic["version"] = 3
    dic["bloques"] = [b for b in dic["bloques"] if not b["id"].startswith("paraclinica_")]
    del next(b for b in dic["bloques"] if b["id"] == "generales")["variables"]["talla"]  # la quitó el médico
    r.diccionario.write_text(yaml.safe_dump(dic, allow_unicode=True), encoding="utf-8")
    claves = cargar(r.diccionario).por_clave
    assert "paraclinica_tqt.tp" in claves and "generales.talla" not in claves
    s.marcar(r, "1", "completo")
    assert not [c for c in completos_con_faltantes(r)["001"] if c.startswith("paraclinica_")]


def test_herramientas_mcp(r, monkeypatch):
    from tesis_core import mcp_server as m
    monkeypatch.setattr(m, "_r", lambda: r)
    _excel(r, *FORMATOS["titulo_combinado"])
    res = json.loads(m.ingestar_historias())
    assert len(res["pacientes"]) == 2 and res["planilla_de_paraclinicas"]["valores_nuevos_o_cambiados"] == 28
    _todo_bien(r, json.loads(m.cargar_paraclinicas()))
    assert m.cargar_paraclinicas(valores_sin_momento="x").startswith("Error")
