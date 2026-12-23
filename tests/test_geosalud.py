"""Formato de encabezado tipo Geo Salud (nombre sin etiqueta antes de "Edad:") y firmas de profesionales.
Todos los datos son inventados."""
import unicodedata

from tesis_core.anonimizar import Config, anonimizar


def _cfg(tmp_path, texto="{}"):
    ruta = tmp_path / "anonimizacion.yaml"
    ruta.write_text(texto, encoding="utf-8")
    return Config.cargar(ruta)


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


ENCABEZADO = ("HOSPITAL INVENTADO\nCreada:\n2023\nEmitido: 15/03/2023 10:20\nCTI.\n"
              "DE LA FUENTE BARRIOS, MARÍA JOSÉ Edad: 71 Sexo: F CI: 41234567\n")


def test_nombre_sin_etiqueta_antes_de_edad(tmp_path):
    paginas = [ENCABEZADO + "Fecha de ingreso: 01/03/2023\nIngresa por neumonía grave.",
               ENCABEZADO + "Realizado por GÓMEZ PIRÌZ, ANDRÉS - 02/03/2023 08:00\n"
                            "Evolución: la Sra. Fuente persiste en VM. Comentado con Dr. Pirìz.",
               ENCABEZADO + "Control: relación 0.8/12 y 7.2/35 sin cambios."]
    r = anonimizar(paginas, _cfg(tmp_path))
    texto = _plano(" ".join(r.paginas))
    for dato in ["fuente", "barrios", "maria", "jose", "41234567"]:
        assert dato not in texto, dato
    # la partícula del apellido ("DE LA") también se borra
    assert "de la [paciente]" not in texto and "\n[paciente] [paciente], [paciente] [paciente] edad: 71" in texto
    # los nombres de los médicos se conservan: la monografía los incluye
    assert "gomez piriz, andres" in texto and "dr. piriz" in texto
    assert "edad: 71" in texto and "neumonia" in texto
    assert "la sra. [paciente]" in texto  # texto común, no partícula de apellido
    assert "[dia 0 = fecha de ingreso" in texto
    assert "0.8/12" in texto  # valor clínico, no fecha
    assert r.estado == "ok" and r.restos == 0


def test_texto_clinico_en_mayusculas_no_es_nombre(tmp_path):
    paginas = ["Nombre: PEREZ, ANA  CI: 3.111.222-3\nFecha de ingreso: 01/03/2023\n"
               "PACIENTE ESTABLE Edad: 60\nINDICADO POR DOLOR, FIEBRE Y TOS"]
    r = anonimizar(paginas, _cfg(tmp_path))
    texto = _plano(r.paginas[0])
    assert "estable" in texto and "dolor" in texto and "fiebre" in texto


def test_configuracion_vieja_toma_valores_nuevos(tmp_path):
    vieja = "etiquetas_nombre: [Nombre]\npalabras_comunes: [de, la]\n"
    cfg = _cfg(tmp_path, vieja)
    assert cfg.etiquetas_nombre == ["Nombre"]
    assert "Edad" in cfg.campos_tras_nombre and "Realizado por" in cfg.etiquetas_firma


def test_paciente_con_aviso_se_reprocesa_al_ajustar(tmp_path):
    import yaml
    from ficticias import escribir_pdf
    from tesis_core.ingesta import ingestar
    from tesis_core.vault import inicializar, rutas
    rr = rutas(tmp_path / "V", tmp_path / "P")
    inicializar(rr)
    escribir_pdf(rr.originales / "HC.pdf", ["Beneficiario: SILVERA, OMAR   CI: 4.555.666-7"],
                 [["Fecha de ingreso: 01/03/2023", "Ingresa por TEC."]])
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "con_aviso"
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "con_aviso"  # se reintenta, no se saltea
    cfg = yaml.safe_load(rr.anonimizacion.read_text(encoding="utf-8"))
    cfg["etiquetas_nombre"].append("Beneficiario")
    rr.anonimizacion.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "ok"
    assert ingestar(rr, progreso=lambda *_: None)[0] == {"paciente": "001", "resultado": "ya ingresado"}


def test_particula_minuscula_en_texto_clinico_no_se_toca(tmp_path):
    paginas = ["Nombre: SOSA, LUIS  CI: 3.111.222-3\nFecha de ingreso: 01/03/2023\n"
               "Evolución de Sosa: estable. Hermano de Luis Sosa refiere mejoría."]
    texto = _plano(anonimizar(paginas, _cfg(tmp_path)).paginas[0])
    assert "evolucion de [paciente]" in texto and "sosa" not in texto and "luis" not in texto


def test_dia0_sin_fecha_de_ingreso_lo_aclara(tmp_path):
    paginas = ["Nombre: SOSA, LUIS  CI: 3.111.222-3\nConsulta 10/05/2020.\nCTI 01/03/2023."]
    texto = anonimizar(paginas, _cfg(tmp_path)).paginas[0]
    assert "más antigua" in texto and "2020" in texto.splitlines()[0]


def test_paciente_ya_ingresado_se_rehace_si_mejora_la_anonimizacion(tmp_path):
    import csv
    from ficticias import escribir_pdf
    from tesis_core import db
    from tesis_core.ingesta import ingestar
    from tesis_core.vault import inicializar, rutas
    rr = rutas(tmp_path / "V", tmp_path / "P")
    inicializar(rr)
    escribir_pdf(rr.originales / "HC.pdf", ["Nombre: SOSA, LUIS   CI: 3.111.222-3"],
                 [["Fecha de ingreso: 01/03/2023", "Ingresa por TEC."]])
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "ok"
    con = db.conectar(rr)
    db.guardar_valor(con, "001", "generales", "edad", 40, 1, "")
    con.commit(); con.close()
    # simula una clave procesada con una versión anterior del anonimizador
    filas = list(csv.DictReader(rr.claves.open(encoding="utf-8")))
    filas[0]["version_anonimizacion"] = "1"
    with rr.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0])); w.writeheader(); w.writerows(filas)
    res = ingestar(rr, progreso=lambda *_: None)[0]
    assert res["anonimizacion"] == "ok" and "paginas" in res  # se volvió a procesar
    con = db.conectar(rr)
    assert con.execute("SELECT COUNT(*) FROM valores WHERE paciente='001'").fetchone()[0] == 1
    con.close()
    assert ingestar(rr, progreso=lambda *_: None)[0] == {"paciente": "001", "resultado": "ya ingresado"}


def test_diccionario_viejo_suma_variables_nuevas(tmp_path):
    import yaml
    from importlib import resources
    from tesis_core.diccionario import cargar
    base = yaml.safe_load(resources.files("tesis_core.plantillas").joinpath("diccionario.yaml").read_text(encoding="utf-8"))
    base["version"] = 1
    for b in base["bloques"]:
        b["variables"].pop("apache_ii_registrado", None)
        if b["id"] == "generales":
            b["variables"]["edad"]["nota"] = "propia"
    ruta = tmp_path / "diccionario.yaml"
    ruta.write_text(yaml.safe_dump(base, allow_unicode=True), encoding="utf-8")
    d = cargar(ruta)
    assert "apache_ii.apache_ii_registrado" in d.por_clave
    assert d.por_clave["generales.edad"].nota == "propia"
