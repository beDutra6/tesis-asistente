"""Documentos extranjeros, números sueltos y fechas sin año. Todos los datos son inventados."""
import unicodedata

from tesis_core.anonimizar import Config, anonimizar


def _cfg(tmp_path):
    ruta = tmp_path / "anonimizacion.yaml"
    ruta.write_text("{}", encoding="utf-8")
    return Config.cargar(ruta)


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


def _enc(doc):
    return f"HOSPITAL INVENTADO\nCTI.\nSOUZA LIMA, JOAO PEDRO Edad: 45 Sexo: M {doc}\n"


def test_documento_extranjero_en_el_encabezado(tmp_path):
    for doc, numero in [("CI: BRASI 987654321", "987654321"), ("CI: BRASI   9876543", "9876543"),
                        ("CI:BRASI9876543", "9876543"), ("Doc: BRASIL-12.345.678", "12345678"),
                        ("CI: BRASI 98765", "98765"), ("Pasaporte: FX123456", "123456"),
                        ("DNI 30.111.222", "30111222")]:
        paginas = [_enc(doc) + "Fecha de ingreso: 01/03/2023\nIngresa por neumonía.",
                   _enc(doc) + "Evolución sin cambios. Plaquetas 250000, GB 12000."]
        r = anonimizar(paginas, _cfg(tmp_path))
        texto = _plano(" ".join(r.paginas))
        assert numero not in texto.replace(".", "").replace("-", ""), doc
        assert "souza" not in texto and "joao" not in texto
        assert "plaquetas 250000" in texto and "gb 12000" in texto  # valores clínicos intactos
        assert r.restos == 0 and r.estado == "ok", (doc, r.detalle_restos)


def test_numero_largo_suelto_se_tapa(tmp_path):
    paginas = [_enc("CI: 41234567") + "Fecha de ingreso: 01/03/2023\nAfiliado 20231234567. Llamar al 24871234."]
    texto = _plano(anonimizar(paginas, _cfg(tmp_path)).paginas[0])
    assert "20231234567" not in texto and "24871234" not in texto


def test_fechas_sin_anio(tmp_path):
    paginas = [_enc("CI: 41234567") + "Fecha de ingreso: 20/06/2023\n"
               "Inicio de síntomas el 18/6. Ingresa a sala el 24/6 y se intuba el 25/06. "
               "Traqueostomía el 3 de julio. Alta el 11/7. TA 12/8, Glasgow 15/15, dolor 7/10."]
    texto = _plano(anonimizar(paginas, _cfg(tmp_path)).paginas[0])
    # las fechas reales se conservan y llevan el día relativo al lado
    for fecha in ["el 18/6 [dia -2]", "el 24/6 [dia 4]", "el 25/06 [dia 5]", "el 3 de julio [dia 13]",
                  "el 11/7 [dia 21]", "20/06/2023 [dia 0]"]:
        assert fecha in texto, fecha
    assert "ta 12/8" in texto and "15/15" in texto and "7/10" in texto  # valores clínicos


def test_fecha_sin_anio_cambio_de_anio(tmp_path):
    paginas = [_enc("CI: 41234567") + "Fecha de ingreso: 28/12/2023\nSe extuba el 2/1."]
    assert "el 2/1 [dia 5]" in _plano(anonimizar(paginas, _cfg(tmp_path)).paginas[0])


def test_no_corta_la_historia(tmp_path):
    # nombre partido con un guion raro que el reemplazo normal no toma: se tapa al final y la historia sigue
    paginas = [_enc("CI: 41234567") + "Fecha de ingreso: 01/03/2023\nFamiliar refiere que S­OUZA no tolera."]
    r = anonimizar(paginas, _cfg(tmp_path))
    assert r.estado == "ok"
