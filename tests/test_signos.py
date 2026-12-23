"""El peor valor de cada período, sacado de los signos con fecha y hora. Datos inventados."""
import pytest

from tesis_core import servicio as s
from tesis_core import signos
from tesis_core.diccionario import cargar

E = "10/03/2024 [Día 0] 08:00\n"
PAGINAS = [
    (1, "[Día 0 = la fecha más antigua.]\n" + E + "11/03/2024 [Día 1] 09:00 PRESION ARTERIAL MEDIA Valor 82 mmHg\n"
        "11/03/2024 [Día 1] 10:00 PRESIÓN ARTERIAL\nMEDIA Valor 61 mmHg\n11/03/2024 [Día 1] 10:00 FRECUENCIA CARDIACA (FC) Valor 58\ncpm\n"
        "11/03/2024 [Día 1] 11:00 PRESION ARTERIAL MEDIA Valor 0 mmHg\n11/03/2024 [Día 1] 12:00 FRECUENCIA RESPIRATORIA (FR)"),
    (2, E + "Valor 31 rpm\n11/03/2024 [Día 1] 13:00 FRECUENCIA CARDIACA (FC) Valor 145 cpm\n"
        "11/03/2024 [Día 1] 13:00 FIO2 Valor 50 %\n11/03/2024 [Día 1] 13:00 PAFI Valor 50\n11/03/2024 [Día 1] 14:00 PAFI Valor 210\n"
        "11/03/2024 [Día 1] 14:00 PH ARTERIAL Valor 7,29\n11/03/2024 [Día 1] 14:00 DIURESIS BH Valor 300.00 mL\n"
        "11/03/2024 [Día 1] 14:00 DIURESIS BH Valor 300.00 mL\n11/03/2024 [Día 1] 20:00 DIURESIS BH Valor 250.00 mL\n"
        "12/03/2024 [Día 2] 09:30 PRESION ARTERIAL MEDIA Valor 40 mmHg"),
]


@pytest.fixture
def peores(tmp_path, monkeypatch):
    from tesis_core import db
    from tesis_core.vault import inicializar, rutas
    r = rutas(tmp_path / "v", tmp_path / "p")
    inicializar(r)
    con = db.conectar(r)
    con.execute("INSERT INTO pacientes (id, paginas, ingresado) VALUES ('001', 2, '2024-03-12')")
    con.executemany("INSERT INTO paginas (paciente, pagina, texto) VALUES ('001', ?, ?)", PAGINAS)
    con.commit()
    con.close()
    return lambda a, b: signos.peores(r, "1", a, b)


def test_peores_del_periodo(peores):
    x = peores("11/03/2024 09:00", "12/03/2024 09:00")
    v = x["valores"]
    assert v["pam"]["mas_bajo"] == {"valor": 61.0, "cuando": "11/03/2024 10:00", "pagina": 1}   # el 0 no, ni el 40 de después
    assert v["fc"]["da_mas_puntos_en_apache_ii"]["valor"] == 145 and v["fc"]["mas_bajo"]["valor"] == 58
    assert v["fr"]["mas_alto"] == {"valor": 31.0, "cuando": "11/03/2024 12:00", "pagina": 1}    # cortado entre dos páginas
    assert v["pao2_fio2"]["mas_bajo"]["valor"] == 210                                           # el 50 era la FiO2
    assert v["ph_arterial"]["mas_bajo"]["valor"] == 7.29
    assert v["diuresis_mL"]["suma"] == 550                                                      # lo repetido, una vez
    assert {(d["variable"], d["valor"]) for d in x["descartados_por_imposibles"]} == {("pam", 0.0), ("pao2_fio2", 50.0)}
    assert peores("2024-03-12", "2024-03-12")["valores"]["pam"]["mas_bajo"]["valor"] == 40
    with pytest.raises(s.ErrorTesis):
        peores("12/03/2024", "10/03/2024")
    with pytest.raises(s.ErrorTesis):
        peores("ayer", "hoy")


def test_vuelven_los_datos_de_apache(tmp_path):
    """Un diccionario de la 0.5.5 sin los componentes de APACHE II los recupera una vez. Si después se quitan, no vuelven."""
    import yaml

    from tesis_core import db, variables
    from tesis_core.vault import inicializar, rutas
    r = rutas(tmp_path / "v", tmp_path / "p")
    inicializar(r)
    datos = yaml.safe_load(r.diccionario.read_text(encoding="utf-8"))
    datos["version"] = 5
    for b in datos["bloques"]:
        if b["id"] == "apache_ii":
            b["variables"] = {"apache_ii": {"tipo": "calculado"}}
        if b["id"] == "generales":
            del b["variables"]["talla"]                      # esto lo quitó el médico: no vuelve
    r.diccionario.write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    d = cargar(r.diccionario)
    assert {"apache_ii.glasgow", "apache_ii.hematocrito"} <= d.por_clave.keys() and "generales.talla" not in d.por_clave
    con = db.conectar(r)
    con.execute("INSERT INTO pacientes (id, paginas, ingresado, estado) VALUES ('001', 1, '2024-03-12', 'completo')")
    con.commit()
    con.close()
    assert "apache_ii.glasgow" in variables.completos_con_faltantes(r)["001"]
    hoy = {"generales.edad": 60, "apache_ii.glasgow": 10, "apache_ii.enfermedad_cronica_grave": "no", "apache_ii.fc": 120}
    assert not s.guardar(r, "1", {k: {"valor": v, "pagina": "1"} for k, v in hoy.items()})["errores"]
    assert s.calcular(r, "1")[0]["apache_ii"] == 3 + 5 + 2
    variables.quitar(r, "apache_ii.hematocrito")
    assert "apache_ii.hematocrito" not in cargar(r.diccionario).por_clave


def test_sin_componentes_no_hay_apache():
    """El médico sacó los componentes de APACHE II: no se muestra un 'incompleto' que nunca se va a completar."""
    from pathlib import Path
    d = cargar(Path(s.__file__).parent / "plantillas" / "diccionario.yaml")
    assert ("apache_ii", "apache_ii") in s.puntajes_de(d, {}, {})
    del d.por_clave["apache_ii.glasgow"]
    assert ("apache_ii", "apache_ii") not in s.puntajes_de(d, {}, {})
