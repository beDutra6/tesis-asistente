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
    for dato in ["fuente", "barrios", "maria", "jose", "41234567", "gomez", "piriz", "andres"]:
        assert dato not in texto, dato
    assert "[profesional]" in texto and "edad: 71" in texto and "neumonia" in texto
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


def test_paciente_en_revisar_se_reprocesa_al_ajustar(tmp_path):
    import yaml
    from ficticias import escribir_pdf
    from tesis_core.ingesta import ingestar
    from tesis_core.vault import inicializar, rutas
    rr = rutas(tmp_path / "V", tmp_path / "P")
    inicializar(rr)
    escribir_pdf(rr.originales / "HC.pdf", ["Beneficiario: SILVERA, OMAR   CI: 4.555.666-7"],
                 [["Fecha de ingreso: 01/03/2023", "Ingresa por TEC."]])
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "revisar"
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "revisar"  # se reintenta, no se saltea
    cfg = yaml.safe_load(rr.anonimizacion.read_text(encoding="utf-8"))
    cfg["etiquetas_nombre"].append("Beneficiario")
    rr.anonimizacion.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    assert ingestar(rr, progreso=lambda *_: None)[0]["anonimizacion"] == "ok"
    assert ingestar(rr, progreso=lambda *_: None)[0] == {"paciente": "001", "resultado": "ya ingresado"}
