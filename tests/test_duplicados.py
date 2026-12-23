"""Anonimización que no frena, historias repetidas y planilla entre dos internaciones. Todo inventado."""
import csv
import sqlite3
from datetime import date

import pytest

from tesis_core import db, duplicados as d, paraclinicas as pc, servicio as s
from tesis_core.anonimizar import Config, anonimizar
from tesis_core.ingesta import NOTA_SEPARADA, estado_general, ingestar
from tesis_core.vault import inicializar, rutas

from ficticias import escribir_pdf as pdf

A = ["Nombre: RIVERO PAZ, Marcela    C.I.: 1.234.567-8    Historia: 5550003"]
A_MAL = ["Nombre: RIVERO PAZ, Marcela    C.I.: 1.234.576-8    Historia: 5550003"]
OTRO = ["Nombre: OLIVERA SOSA, Nestor    C.I.: 6.543.210-1    Historia: 5550004"]
ING = [["INGRESO A UCI", "Fecha de ingreso: 01/02/2023", "Paciente de 63 años con sepsis urinaria y shock."]]
DO = [["DESCRIPCION OPERATORIA 10/02/2023", "TQT percutanea guiada por FBC sin complicaciones."]]
ING2 = [["INGRESO A UCI", "Fecha de ingreso: 05/08/2023", "Reingresa por neumonia grave, se decide intubar."]]


@pytest.fixture()
def r(tmp_path):
    rr = rutas(tmp_path / "vault", tmp_path / "privada")
    inicializar(rr)
    return rr


def cargar(r):
    return ingestar(r, progreso=lambda *_: None)


def base(r, sql):
    con = sqlite3.connect(r.db)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def edad(r, pid, v=60):
    s.guardar(r, pid, {"generales.edad": {"valor": v, "pagina": "1"}})


def _como_antes(r):
    """Deja las copias como las dejaba la 0.5.3: cada una, un paciente nuevo."""
    from tesis_core.ingesta import _escribir_claves, _leer_claves
    claves = _leer_claves(r)
    con = db.conectar(r)
    n = max(int(c["id"]) for c in claves.values())
    for c in claves.values():
        if c["repetida"] == "si":
            n += 1
            textos = [f["texto"] for f in con.execute("SELECT texto FROM paginas WHERE paciente=? ORDER BY pagina", (c["id"],))]
            db.guardar_paciente(con, f"{n:03d}", textos, "ok")
            c["id"] = f"{n:03d}"
        c["repetida"] = c["huella"] = ""
    con.close()
    _escribir_claves(r, claves)


def test_sin_nombre_reconocido_se_usa_el_del_archivo_y_no_frena(r):
    pdf(r.originales / "Rivero Marcela.pdf", ["Rivero Paz Marcela - cama 4"], ING)
    assert cargar(r)[0]["anonimizacion"] == "ok"
    texto = base(r, "SELECT texto FROM paginas")[0][0].lower()
    assert "rivero" not in texto and "marcela" not in texto and "sepsis" in texto


def test_nombre_de_archivo_no_tapa_palabras_clinicas(r):
    cfg = Config.cargar(r.anonimizacion)
    res = anonimizar(["Paciente con sepsis urinaria, ingreso por shock."], cfg, "Historia sepsis shock (DO)")
    assert "sepsis" in res.paginas[0] and res.estado == "con_aviso"


def test_escaneado_queda_sin_texto(r):
    pdf(r.originales / "a.pdf", [], [[""]])
    assert cargar(r)[0]["anonimizacion"] == "sin_texto"
    assert estado_general(r)["historias_sin_texto"] == ["001"]


def test_cedula_mal_escrita_es_la_misma_persona(r):
    pdf(r.originales / "c" / "h.pdf", A, ING)
    pdf(r.originales / "c" / "do.pdf", A_MAL, DO)
    assert [(x["paciente"], x["paginas"]) for x in cargar(r)] == [("001", 2)]


def test_al_separar_el_paciente_conserva_numero_texto_y_datos(r):
    pdf(r.originales / "c" / "h.pdf", A, ING)
    cargar(r)
    edad(r, "1")
    pdf(r.originales / "c" / "do.pdf", OTRO, DO)
    assert [(x["paciente"], x["anonimizacion"]) for x in cargar(r)] == [("001", "ok"), ("002", "ok")]
    assert "sepsis" in base(r, "SELECT texto FROM paginas WHERE paciente='001'")[0][0]
    assert d.posibles(r) == []
    # al sacar el PDF ajeno de la carpeta, el paciente sigue siendo el mismo
    (r.originales / "c" / "do.pdf").unlink()
    assert cargar(r)[0]["paciente"] == "001" and len(base(r, "SELECT id FROM pacientes")) == 2


def _como_la_053(r, otro):
    """Lo que dejaba la 0.5.3: el paciente con datos sin texto, y dos nuevos a revisar."""
    pdf(r.originales / "c" / "h.pdf", A, ING)
    cargar(r)
    edad(r, "1")
    con = db.conectar(r)
    db.guardar_valor(con, "001", "generales", "fecha_ingreso_uci", "2023-02-01", "1", None)
    con.execute("DELETE FROM paginas")
    con.execute("DELETE FROM paginas_fts")
    con.execute("UPDATE pacientes SET anonimizacion='revisar', paginas=0, nota=?", (NOTA_SEPARADA,))
    con.commit()
    for i in ("002", "003"):
        db.guardar_paciente(con, i, ["x"], "revisar")
    con.close()
    pdf(r.originales / "c" / "do.pdf", otro, DO)
    with r.claves.open(encoding="utf-8") as f:
        fila = {k: v for k, v in list(csv.DictReader(f))[0].items() if k != "repetida"}
    with r.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fila)
        w.writeheader()
        w.writerows({**fila, "id": i, "grupo": f"c/#{a}", "archivo": a} for i, a in (("002", "h.pdf"), ("003", "do.pdf")))


@pytest.mark.parametrize("otro", [OTRO, A])
def test_lo_trabado_por_la_053_se_destraba_y_se_une(r, otro):
    _como_la_053(r, otro)
    assert estado_general(r)["historias_para_volver_a_cargar"] == ["001", "002", "003"]
    assert {x["anonimizacion"] for x in cargar(r)} == {"ok"}
    assert d.posibles(r) == [{"conservar": "001", "repetido": "002"}]
    d.unir(r, "1", "2", aplicar=True)
    assert base(r, "SELECT anonimizacion FROM pacientes WHERE id='001'") == [("ok",)]
    assert "sepsis" in s.leer(r, "1", 1) and s.buscar(r, "sepsis").startswith("Paciente 001")
    assert base(r, "SELECT valor FROM datos WHERE clave='generales.edad'") == [(60,)]
    n = len(base(r, "SELECT id FROM pacientes"))
    cargar(r)
    assert len(base(r, "SELECT id FROM pacientes")) == n and d.posibles(r) == []
    assert "historias_para_volver_a_cargar" not in estado_general(r)


def test_misma_historia_dos_veces_se_une_sin_perder(r):
    pdf(r.originales / "x.pdf", A, ING)
    pdf(r.originales / "c" / "h.pdf", A, ING)
    cargar(r)
    _como_antes(r)
    edad(r, "2", 63)
    s.guardar(r, "2", {"generales.peso": {"valor": 70, "pagina": "1"}})
    edad(r, "1", 60)
    s.guardar(r, "1", {"generales.sexo": {"valor": "F", "pagina": "1"}, "generales.talla": {"valor": 165, "pagina": "1"}})
    assert d.posibles(r) == [{"conservar": "001", "repetido": "002", "sin_nada_cargado": False}]
    ver = d.unir(r, "1", "2")
    assert ver["valores_que_se_suman"] == ["generales.peso"] and not ver["hecho"]
    assert ver["distintos_quedan_los_del_001"] == {"generales.edad": {"001": 60, "002": 63}}
    assert len(base(r, "SELECT id FROM pacientes")) == 2          # solo mostró
    d.unir(r, "1", "2", aplicar=True)
    assert dict(base(r, "SELECT clave, valor FROM datos WHERE clave IN ('generales.edad','generales.peso')")) == {
        "generales.edad": 60, "generales.peso": 70}
    assert list((r.vault / "historial").glob("*antes-de-unir-001-002*"))
    assert {x["paciente"] for x in cargar(r)} == {"001"}


def test_dos_internaciones_no_se_unen(r):
    pdf(r.originales / "a.pdf", A, ING)
    pdf(r.originales / "b.pdf", A, ING2)
    cargar(r)
    assert d.posibles(r) == []
    with pytest.raises(s.ErrorTesis):
        d.unir(r, "1", "2", aplicar=True)


def test_renglon_de_la_planilla_va_a_su_internacion():
    fechas = {"001": {"ingreso": date(2023, 2, 1)}, "002": {"ingreso": date(2023, 8, 5)}}
    cual = pc._cual_internacion
    assert cual(["001", "002"], date(2023, 8, 6), fechas, None) == "002"
    assert cual(["001", "002"], date(2023, 5, 1), fechas, None) is None
    assert cual(["001", "002"], None, fechas, None) is None
    assert cual(["001", "002"], date(2023, 2, 10), {}, lambda p, f: 5 if p == "001" else 0) == "001"
    assert cual(["001", "002"], date(2023, 2, 10), {}, lambda p, f: 3) is None


def _planilla(r, *filas):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Nombre", "Cedula", "Fecha", "Hb", "Leucocitos", "Plaquetas", "Creatininemia", "BT", "TP", "INR"])
    for f in filas:
        ws.append(f)
    wb.save(r.originales / "Registro.xlsx")
    return pc.cargar(r)


def test_planilla_entre_dos_internaciones_de_punta_a_punta(r):
    from datetime import datetime
    pdf(r.originales / "a.pdf", A, ING)
    # la primera internación ya está extraída; de la segunda solo está el texto
    pdf(r.originales / "b.pdf", A, ING2 + [["DESCRIPCION OPERATORIA 15/08/2023", "TQT percutanea."]])
    cargar(r)
    s.guardar(r, "1", {"generales.fecha_ingreso_uci": {"valor": "2023-02-01", "pagina": "1"},
                       "pre_tqt.fecha_tqt": {"valor": "2023-02-10", "pagina": "1"}})
    quien = ["Rivero Paz Marcela", "1.234.567-8"]
    res = _planilla(r, quien + [datetime(2023, 2, 1), 9.5, 17000, 216000, 5.1, 0.9, 67, 1.3],
                    quien + [datetime(2023, 2, 10), 10.8, 10000, 441000, 1.7, 0.5, 84, 1.1],
                    quien + [datetime(2023, 8, 5), 11.5, 9000, 300000, 1.1, 0.5, 90, 1.0],
                    quien + [datetime(2023, 8, 15), 12.5, 8000, 310000, 1.0, 0.5, 91, 1.0])
    filas = base(r, "SELECT paciente, momento, valor FROM paraclinicas WHERE examen='hemoglobina' ORDER BY 1, 2")
    assert filas == [("001", "ingreso", 9.5), ("001", "tqt", 10.8), ("002", "ingreso", 11.5), ("002", "tqt", 12.5)], res
    assert "filas_sin_paciente" not in res


def test_fecha_de_la_planilla_distinta_se_avisa(r):
    from datetime import datetime
    pdf(r.originales / "a.pdf", A, ING)
    cargar(r)
    s.guardar(r, "1", {"generales.fecha_ingreso_uci": {"valor": "2023-02-01", "pagina": "1"},
                       "pre_tqt.fecha_tqt": {"valor": "2023-02-10", "pagina": "1"}})
    q = ["Rivero Paz Marcela", "1.234.567-8"]
    res = _planilla(r, q + [datetime(2023, 2, 1), 9.5, 17000, 216000, 5.1, 0.9, 67, 1.3],
                    q + [datetime(2023, 2, 14), 10.5, 9000, 300000, 1.1, 0.5, 90, 1.0])
    assert res["fechas_distintas_a_la_historia"] == {"001": {"tqt": {"planilla": "14/02/2023", "historia": "10/02/2023"}}}


# ---------- la carpeta con todas las historias juntas, y los "no consta" ----------

def _larga(titulo, n=12):
    return [[titulo, f"Hoja numero {i} de la internacion con texto propio de {titulo}"] for i in range(n)]


def _base_grande(r):
    """Todas las historias en una sola carpeta, como la primera carga del médico."""
    pdf(r.originales / "todas" / "1.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    pdf(r.originales / "todas" / "2.pdf", OTRO, _larga("Fecha de ingreso: 05/08/2023"))
    pdf(r.originales / "todas" / "2b.pdf", OTRO, DO)


def test_carpeta_con_todas_junta_cada_informe_con_su_historia(r):
    _base_grande(r)
    assert sorted((x["archivos"], x["paginas"]) for x in cargar(r)) == [(1, 12), (2, 13)]
    assert len(cargar(r)) == 2 and len(base(r, "SELECT id FROM pacientes")) == 2


def test_repetidas_sin_nada_cargado_se_juntan_solas(r):
    _base_grande(r)
    cargar(r)
    pdf(r.originales / "paciente uno" / "1.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    pdf(r.originales / "paciente dos" / "2.pdf", OTRO, _larga("Fecha de ingreso: 05/08/2023"))
    cargar(r)
    assert len(base(r, "SELECT id FROM pacientes")) == 2
    _como_antes(r)
    assert len(base(r, "SELECT id FROM pacientes")) == 4
    s.calcular(r)                                                 # puntajes sueltos no cuentan como datos
    con_datos = base(r, "SELECT paciente FROM paginas WHERE texto LIKE '%01/02/2023%' ORDER BY paciente DESC LIMIT 1")[0][0]
    edad(r, con_datos)
    assert len(d.unir_vacios(r)) == 2 and len(base(r, "SELECT id FROM pacientes")) == 2
    assert base(r, "SELECT paciente FROM datos WHERE clave='generales.edad'") == [(con_datos,)]
    for _ in range(2):
        cargar(r)
        assert len(base(r, "SELECT id FROM pacientes")) == 2 and d.unir_vacios(r) == []
    ingestar(r, rehacer=True, progreso=lambda *_: None)
    assert len(base(r, "SELECT id FROM pacientes")) == 2


def test_informe_con_otra_identidad_se_suma_con_el_si_del_medico(r):
    pdf(r.originales / "c" / "h.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    pdf(r.originales / "c" / "do.pdf", OTRO, DO)
    cargar(r)
    assert d.posibles(r) == [{"historia": "001", "parte_suelta": "002"}] and d.unir_vacios(r) == []
    d.unir(r, "1", "2", aplicar=True)
    assert "percutanea" in s.leer(r, "1", 13)
    ingestar(r, rehacer=True, progreso=lambda *_: None)            # al volver a procesar siguen juntos
    assert base(r, "SELECT id, paginas FROM pacientes") == [("001", 13)] and "percutanea" in s.leer(r, "1", 13)


def test_paciente_sin_extraer_no_tiene_puntajes(r):
    pdf(r.originales / "a.pdf", A, ING)
    cargar(r)
    con = db.conectar(r)
    db.guardar_valor(con, "001", "sofa", "sofa", {"valor": 0}, "calculado", None)
    con.commit()
    con.close()
    from openpyxl import load_workbook
    s.exportar(r)
    ws = load_workbook(r.exportes / "dataset.xlsx")["datos"]
    assert [c for c in list(ws.iter_rows(values_only=True))[1][1:] if c is not None] == []
    s.calcular(r)
    assert base(r, "SELECT count(*) FROM valores") == [(0,)]


def test_no_consta_que_si_esta(r):
    from tesis_core import revision
    pdf(r.originales / "a.pdf", A, ING + [
        ["09/02/2023 01:10 DIURESIS BH Valor 450.00 mL", "09/02/2023 13:20 DIURESIS BH Valor 1650.00 mL",
         "09/02/2023 13:20 DIURESIS BH Valor 1650.00 mL", "10/02/2023 07:00 DIURESIS BH Valor 300.00 mL"],
        ["EVOLUCION 10/02/2023", "PAM 88 mmHg. Se realiza TQT percutanea."], ["EVOLUCION 25/02/2023", "INR 1,9"]])
    cargar(r)
    s.guardar(r, "1", {"pre_tqt.fecha_tqt": {"valor": "2023-02-10", "pagina": "3"}, "generales.peso": "no_consta",
                       "sofa.diuresis_24h": "no_consta", "sofa.pam": "no_consta", "procedimiento.tecnica": "no_consta",
                       "pre_tqt.inr": "no_consta"})
    msg = s.marcar(r, "1", "completo")
    assert "todavía no quedó completo" in msg and base(r, "SELECT estado FROM pacientes") == [("en_proceso",)]
    x = {i["variable"]: i for i in revision.revisar(r, "1")["podrian_estar"]}
    assert set(x) == {"sofa.diuresis_24h", "sofa.pam", "procedimiento.tecnica"}   # el INR es de otra fecha; el peso no está
    assert x["sofa.pam"]["paginas"] == [3]
    suma = x["sofa.diuresis_24h"]["suma_del_dia_anterior_a_la_tqt"]
    assert (suma["suma_mL"], suma["registros"], suma["paginas"]) == (2100, 2, [2])
    s.guardar(r, "1", {"sofa.diuresis_24h": {"valor": 2100, "pagina": "2"}, "sofa.pam": {"valor": 88, "pagina": "3"},
                       "procedimiento.tecnica": {"valor": "no_consta", "nota": "revisado: no dice qué set"}})
    assert s.marcar(r, "1", "completo").startswith("Paciente 001: completo")


def test_tiempos_no_cuentan_las_pausas(r):
    from tesis_core import tiempos
    pdf(r.originales / "a.pdf", A, ING)
    cargar(r)
    con = db.conectar(r)
    for h in ("10:00:00", "10:04:00", "15:00:00", "15:02:00"):            # se cortó cinco horas
        con.execute("INSERT INTO actividad VALUES ('001','leer',NULL,?)", (f"2026-01-01T{h}",))
    con.execute("UPDATE pacientes SET estado='completo'")
    con.commit()
    con.close()
    out = tiempos.resumen(r)
    assert "Paciente 001: 6.0 min" in out and "CARGA Y ANONIMIZACIÓN: 1 historias" in out


def test_puntaje_del_medico_en_paciente_sin_extraer_no_se_pierde(r):
    from tesis_core import previos
    pdf(r.originales / "x.pdf", A, ING)
    pdf(r.originales / "c" / "h.pdf", A, ING)
    cargar(r)
    _como_antes(r)
    previos.decidir(r, "cargar", valores={"2": {"sofa": 9}})
    assert d.posibles(r) == [{"conservar": "002", "repetido": "001", "sin_nada_cargado": True}]
    d.unir_vacios(r)
    s.calcular(r)
    assert base(r, "SELECT paciente, valor FROM datos WHERE clave='sofa.sofa'") == [("002", 9)]


# ---------- cargar de nuevo actualiza, no crea ----------

def _mover(r, a, b):
    (r.originales / b).parent.mkdir(exist_ok=True)
    (r.originales / a).rename(r.originales / b)


CAMBIOS = {
    "nada": (lambda r, enc: None, 12),
    "otro nombre": (lambda r, enc: _mover(r, "h.pdf", "otro.pdf"), 12),
    "otra carpeta": (lambda r, enc: _mover(r, "h.pdf", "caso 1/h.pdf"), 12),
    "una copia": (lambda r, enc: pdf(r.originales / "c" / "z.pdf", enc, _larga("Fecha de ingreso: 01/02/2023")), 12),
    "mas larga": (lambda r, enc: pdf(r.originales / "h.pdf", enc, _larga("Fecha de ingreso: 01/02/2023", 15)), 15),
    "mas larga y otro nombre": (lambda r, enc: ((r.originales / "h.pdf").unlink(),
                                pdf(r.originales / "n.pdf", enc, _larga("Fecha de ingreso: 01/02/2023", 15))), 15),
    "informe suelto": (lambda r, enc: pdf(r.originales / "do.pdf", enc, DO), 13),
    "informe en su carpeta": (lambda r, enc: (_mover(r, "h.pdf", "c/h.pdf"), pdf(r.originales / "c" / "do.pdf", enc, DO)), 13),
}


@pytest.mark.parametrize("cambio", CAMBIOS)
def test_cargar_de_nuevo_no_crea_pacientes(r, cambio):
    hacer, paginas = CAMBIOS[cambio]
    pdf(r.originales / "h.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    pdf(r.originales / "otro paciente.pdf", OTRO, _larga("Fecha de ingreso: 05/08/2023"))
    cargar(r)
    edad(r, "1")
    hacer(r, A)
    for _ in range(3):
        cargar(r)
        assert base(r, "SELECT id, paginas FROM pacientes") == [("001", paginas), ("002", 12)]
        assert base(r, "SELECT paciente, valor FROM datos WHERE clave='generales.edad'") == [("001", 60)]
        assert estado_general(r)["historias_sin_cargar"] == 0
    assert ingestar(r, progreso=lambda *_: None) == [{"paciente": "001", "resultado": "ya ingresado"},
                                                     {"paciente": "002", "resultado": "ya ingresado"}]


def test_sin_cedula_reconocible_tambien_se_reconoce(r):
    pdf(r.originales / "h.pdf", ["Historia sin encabezado"], _larga("Fecha de ingreso: 01/02/2023"))
    cargar(r)
    _mover(r, "h.pdf", "otro.pdf")
    cargar(r)
    assert len(base(r, "SELECT id FROM pacientes")) == 1


def test_otra_internacion_es_otro_paciente(r):
    pdf(r.originales / "h.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    cargar(r)
    pdf(r.originales / "h2.pdf", A, _larga("Fecha de ingreso: 05/08/2023"))
    for _ in range(2):
        cargar(r)
        assert len(base(r, "SELECT id FROM pacientes")) == 2


def test_si_se_corta_la_carga_sigue_sin_duplicar(r):
    pdf(r.originales / "a.pdf", A, _larga("Fecha de ingreso: 01/02/2023"))
    pdf(r.originales / "b.pdf", OTRO, _larga("Fecha de ingreso: 05/08/2023"))

    def cortar(m):
        if "Paciente" in m:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        ingestar(r, progreso=cortar)
    assert len(base(r, "SELECT id FROM pacientes")) == 1
    cargar(r)
    assert [x[0] for x in base(r, "SELECT id FROM pacientes")] == ["001", "002"]
