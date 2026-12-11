"""Pantalla de pacientes (HTML local). Datos inventados."""
import json
import re

from tesis_core import db
from tesis_core import servicio as s
from tesis_core import visor
from tesis_core.vault import inicializar, rutas


def vault_ficticio(tmp_path, n=3):
    r = rutas(tmp_path / "V", tmp_path / "P")
    inicializar(r)
    con = db.conectar(r)
    for i in range(1, n + 1):
        db.guardar_paciente(con, f"{i:03d}", [f"Texto anonimizado {i}"], "ok")
    con.close()
    s.guardar(r, "001", {
        "generales.edad": {"valor": 58, "pagina": "1"}, "generales.sexo": {"valor": "F", "pagina": "1"},
        "generales.categoria_diagnostico": {"valor": "neurocritico", "pagina": "1"},
        "apache_ii.apache_ii_registrado": {"valor": 14, "pagina": "391"},
        "complicaciones_uci.obstruccion_canula": {"valor": "si", "pagina": "400", "nota": "</script><b>x</b>"},
        "sofa.plaquetas": {"valor": "no_consta"},
    })
    s.guardar(r, "002", {"generales.edad": {"valor": 71, "pagina": "2"},
                         "complicaciones_procedimiento.hemorragia": {"valor": "no", "pagina": "5"}})
    s.marcar(r, "001", "completo")
    return r


def test_datos_resumen_y_detalle(tmp_path):
    d = visor.datos_visor(vault_ficticio(tmp_path))
    p1, p2, p3 = d["pacientes"]
    assert p1["resumen"]["apache_ii"] == 14 and p1["resumen"]["apache_origen"] == "registrado"
    assert p1["resumen"]["compl_uci"] == ["obstruccion_canula"] and p2["resumen"]["compl_procedimiento"] == []
    assert p1["detalle"]["sofa.plaquetas"]["valor"] == "no_consta"
    assert isinstance(p1["detalle"]["sofa.sofa"]["valor"], int) and "plaquetas" in p1["detalle"]["sofa.sofa"]["nota"]
    assert p3["resumen"]["cargadas"] == 0 and p1["estado"] == "completo"
    # nunca el texto de las páginas
    assert "Texto anonimizado" not in json.dumps(d, ensure_ascii=False)


def test_html_local_con_datos_embebidos_y_escapados(tmp_path):
    ruta = visor.generar(vault_ficticio(tmp_path))
    html = ruta.read_text(encoding="utf-8")
    assert ruta.name == "visor.html" and ruta.parent.name == "exportes"
    assert "/*__DATOS__*/" not in html
    # un texto con </script> no puede cerrar el bloque de datos
    bloque = re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S).group(1)
    assert json.loads(bloque.replace("<\\/", "</"))["pacientes"][0]["id"] == "001"
    # sin recursos de internet
    assert not re.search(r'(src|href)="https?://', html)


def test_herramienta_registrada():
    import asyncio
    from tesis_core import mcp_server
    nombres = {t.name for t in asyncio.run(mcp_server.app.list_tools())}
    assert "abrir_visor" in nombres


def test_tabla_valores_compacta(tmp_path):
    r = vault_ficticio(tmp_path)
    t = s.tabla(r, ["1", "2"], ["edad", "apache_ii_registrado", "obstruccion_canula", "plaquetas", "inexistente"])
    filas = t.splitlines()
    assert filas[0].startswith("| Paciente | edad (años) | apache_ii_registrado |")
    assert "| 001 | 58 | 14 | Sí | s/d |" in t and "| 002 | 71 | — | — |" in t
    assert "No encontradas: inexistente" in t
    # "apache" trae todas las variables del bloque que lo contienen; con_pagina agrega la página
    assert "apache_ii" in s.tabla(r, None, "apache").splitlines()[0]
    assert "(p. 391)" in s.tabla(r, "1", ["apache_ii_registrado"], con_pagina=True)


def test_editar_guarda_marca_y_registra(tmp_path):
    r = vault_ficticio(tmp_path)
    res = visor.editar(r, "1", "generales.edad", "61", "", "")
    assert res["ok"] and res["paciente"]["detalle"]["generales.edad"]["valor"] == 61
    assert res["paciente"]["detalle"]["generales.edad"]["pagina"] == "1"  # conserva la página anterior
    assert visor.MARCA_MANUAL in res["paciente"]["detalle"]["generales.edad"]["nota"]
    assert visor.editar(r, "2", "generales.talla", "no_consta")["ok"]
    nuevo = visor.editar(r, "2", "generales.peso", "80")["paciente"]["detalle"]["generales.peso"]
    assert nuevo["pagina"] == "manual"
    # errores claros, sin guardar
    assert "fuera de rango" in visor.editar(r, "1", "generales.edad", "300")["error"]
    assert not visor.editar(r, "1", "apache_ii.apache_ii", "10")["ok"]  # calculado: no se edita
    assert not visor.editar(r, "99", "generales.edad", "40")["ok"]
    con = db.conectar(r)
    hist = con.execute("SELECT paciente, clave, antes, despues FROM ediciones ORDER BY rowid").fetchall()
    con.close()
    assert [(h["paciente"], h["clave"]) for h in hist] == [("001", "generales.edad"), ("002", "generales.talla"),
                                                          ("002", "generales.peso")]
    assert json.loads(hist[0]["antes"])["valor"] == 58 and json.loads(hist[0]["despues"])["valor"] == 61


def test_servidor_local_con_codigo(tmp_path):
    import urllib.error
    import urllib.request

    r = vault_ficticio(tmp_path)
    srv = visor.Servidor(r).en_segundo_plano()
    try:
        base = f"http://127.0.0.1:{srv.puerto}"
        pagina = urllib.request.urlopen(srv.url).read().decode("utf-8")
        assert srv.token in pagina and '"editable": {"token"' in pagina

        def post(token, cuerpo, host=None):
            req = urllib.request.Request(base + "/guardar", data=json.dumps(cuerpo).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Token": token})
            if host:
                req.add_header("Host", host)
            try:
                return json.loads(urllib.request.urlopen(req).read())
            except urllib.error.HTTPError as e:
                return {"codigo": e.code}

        assert post(srv.token, {"paciente": "1", "clave": "sofa.plaquetas", "valor": "150", "pagina": "20"})["ok"]
        assert post("otro", {"paciente": "1", "clave": "sofa.plaquetas", "valor": "1"}) == {"codigo": 403}
        assert post(srv.token, {"paciente": "1", "clave": "sofa.plaquetas", "valor": "1"},
                    host="malicioso.com") == {"codigo": 403}
        for url in (base + "/", base + "/?t=otro"):
            try:
                urllib.request.urlopen(url)
                raise AssertionError("debió rechazar")
            except urllib.error.HTTPError as e:
                assert e.code == 404
        con = db.conectar(r)
        assert json.loads(con.execute("SELECT valor FROM valores WHERE paciente='001' AND variable='plaquetas'")
                          .fetchone()[0]) == 150
        con.close()
    finally:
        srv.cerrar()
    assert srv.httpd.server_address[0] == "127.0.0.1"
