"""Visor de datos: una página HTML local (un solo archivo, sin internet) con el listado de pacientes y el
detalle de cada uno. Se genera en el Vault con los datos YA EXTRAÍDOS (anonimizados): nunca incluye el texto
de las historias ni nada de la carpeta privada. Se abre en el navegador de la computadora; no se sube a ningún
lado.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import criterios, db
from .diccionario import NO_CONSTA, cargar
from .servicio import MARCA_MANUAL
from .vault import Rutas

BLOQUES_COMPLICACION = ("complicaciones_procedimiento", "complicaciones_uci")


def _plano(x):
    """Valor guardado -> valor simple para mostrar."""
    if x is None:
        return None
    v = x["valor"]
    if isinstance(v, dict):  # puntaje calculado: {'valor': 14 | 'incompleto', 'faltan': [...]}
        return v.get("valor")
    return v


def _hay(v) -> bool:
    return v not in (None, "", NO_CONSTA)


def _complicaciones(vals: dict, bloque: str) -> list[str]:
    out = []
    for (b, var), x in vals.items():
        if b != bloque or var.startswith("dias_"):
            continue
        v = _plano(x)
        if v == "si":
            out.append(var)
        elif var == "otra" and _hay(v) and str(v).strip().lower() not in ("no", "ninguna"):
            out.append(str(v))
    return sorted(out)


def _bloques_tqt(d, tqts: dict) -> list[dict]:
    """Secciones de solo lectura para los pacientes con más de una TQT en la planilla."""
    out = []
    for n in sorted({n for x in tqts.values() for n in x}):
        variables = [{"clave": f"tqt_{n}.fecha", "nombre": "fecha", "tipo": "calculado"}]
        variables += [{"clave": f"tqt_{n}.{v.nombre}", "nombre": v.nombre, "tipo": "calculado", "unidad": v.unidad}
                      for v in d.variables() if v.bloque == "paraclinica_tqt"]
        out.append({"id": f"tqt_{n}", "titulo": f"Paraclínica de la TQT nº {n} (pacientes con más de una)",
                    "variables": [{"unidad": None, "nota": None, "valores": [], "rango": None, **v} for v in variables]})
    return out


def datos_visor(r: Rutas) -> dict:
    d = cargar(r.diccionario)
    variables = d.variables()
    cargables = [v for v in variables if v.tipo != "calculado"]
    con = db.conectar(r)
    try:
        info = [dict(f) for f in con.execute("SELECT id, paginas, estado, anonimizacion, nota FROM pacientes ORDER BY id")]
        todos = {p["id"]: db.valores_de(con, p["id"]) for p in info}
        from .paraclinicas import otras_tqt
        tqts = otras_tqt(con)
    finally:
        con.close()

    pacientes = []
    for p in info:
        vals = {k: x for k, x in todos[p["id"]].items() if f"{k[0]}.{k[1]}" in d.por_clave}  # sin variables quitadas
        g = lambda b, v: _plano(vals.get((b, v)))  # noqa: E731
        apache, apache_origen = g("apache_ii", "apache_ii"), "calculado"
        if not isinstance(apache, (int, float)) and _hay(g("apache_ii", "apache_ii_registrado")):
            apache, apache_origen = g("apache_ii", "apache_ii_registrado"), "registrado"
        sofa, sofa_origen = g("sofa", "sofa"), "calculado"
        if not isinstance(sofa, (int, float)) and _hay(g("sofa", "sofa_registrado")):
            sofa, sofa_origen = g("sofa", "sofa_registrado"), "registrado"
        tardia = g("seguimiento_orl", "complicacion_tardia")
        tardia = [t for t in tardia if t != "ninguna"] if isinstance(tardia, list) else []
        cargadas = sum(1 for v in cargables if (v.bloque, v.nombre) in vals)
        sin_dato = sum(1 for v in cargables if _plano(vals.get((v.bloque, v.nombre))) == NO_CONSTA)
        detalle = {}
        for v in variables:
            x = vals.get((v.bloque, v.nombre))
            valor = _plano(x)
            item = {"valor": valor, "pagina": (x or {}).get("pagina"), "nota": (x or {}).get("nota")}
            if x and isinstance(x["valor"], dict) and x["valor"].get("faltan"):
                item["faltan"] = x["valor"]["faltan"]
            if x and isinstance(x["valor"], dict) and x["valor"].get("contados_como_normales"):
                item["nota"] = ("Contados como normales (sin dato): "
                                + ", ".join(x["valor"]["contados_como_normales"]))
            if x and isinstance(x["valor"], dict) and x["valor"].get("criterio_del_medico"):
                item["nota"] = " · ".join(t for t in (
                    "Con el criterio del médico (" + x["valor"]["criterio_del_medico"] + ")", item["nota"]) if t)
            if x and isinstance(x["valor"], dict) and x["valor"].get("fijo"):
                item["nota"] = " · ".join(t for t in ("No se recalcula: " + x["valor"]["fijo"], item["nota"]) if t)
            detalle[v.clave] = item
        for n, x in tqts.get(p["id"], {}).items():
            for ex, valor in x.items():
                detalle[f"tqt_{n}.{ex}"] = {"valor": valor, "pagina": "planilla", "nota": None}
        pacientes.append({
            "id": p["id"], "estado": p["estado"], "anonimizacion": p["anonimizacion"], "paginas": p["paginas"],
            "nota": p["nota"],
            "resumen": {
                "edad": g("generales", "edad"), "sexo": g("generales", "sexo"),
                "diagnostico": g("generales", "categoria_diagnostico"),
                "apache_ii": apache, "apache_origen": apache_origen if _hay(apache) else None,
                "saps_3": g("saps_3", "saps_3"), "sofa_2": g("sofa_2", "sofa_2"),
                "sofa": sofa, "sofa_origen": sofa_origen if _hay(sofa) else None,
                "dias_iot_tqt": g("pre_tqt", "dias_iot_hasta_tqt"),
                "compl_procedimiento": _complicaciones(vals, "complicaciones_procedimiento"),
                "compl_uci": _complicaciones(vals, "complicaciones_uci"),
                "compl_tardia": tardia,
                "egreso": g("desenlace", "egreso_uci"),
                "cargadas": cargadas, "sin_dato": sin_dato,
            },
            "detalle": detalle,
        })
    return {
        "total_variables": len(cargables),
        "bloques": [{"id": b["id"], "titulo": b["titulo"],
                     "variables": [{"clave": v.clave, "nombre": v.nombre, "tipo": v.tipo, "unidad": v.unidad,
                                    "nota": v.nota, "valores": v.valores, "rango": v.rango}
                                   for v in b["variables"]]} for b in d.bloques] + _bloques_tqt(d, tqts),
        "pacientes": pacientes,
    }


def html(r: Rutas, editable: dict | None = None) -> str:
    """La página con los datos adentro. editable = {"token": ...} cuando la sirve el servidor local."""
    from datetime import datetime
    from importlib import resources

    datos = datos_visor(r)
    datos["generado"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    datos["editable"] = editable
    # "</" escapado para que ningún texto pueda cerrar el <script> que contiene los datos
    js = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    plantilla = resources.files("tesis_core.plantillas").joinpath("visor.html").read_text(encoding="utf-8")
    return plantilla.replace("/*__DATOS__*/null", js)


def generar(r: Rutas) -> Path:
    """Copia de solo lectura en exportes/visor.html (se abre sin servidor)."""
    r.exportes.mkdir(parents=True, exist_ok=True)
    destino = r.exportes / "visor.html"
    destino.write_text(html(r), encoding="utf-8")
    return destino


# ---------- edición desde la pantalla ----------



def editar(r: Rutas, pid: str, clave: str, valor, pagina=None, nota=None) -> dict:
    """Guarda un valor cambiado a mano. Queda registrado en 'ediciones' (antes/después) y la nota lo marca.
    Devuelve {"ok": True, "paciente": <datos del paciente para la pantalla>} o {"ok": False, "error": ...}."""
    from . import servicio as s

    pid = s.norm_id(pid)
    con = db.conectar(r)
    try:
        if not con.execute("SELECT 1 FROM pacientes WHERE id=?", (pid,)).fetchone():
            return {"ok": False, "error": f"No existe el Paciente {pid}."}
        bloque, _, var = clave.partition(".")
        antes = db.valores_de(con, pid).get((bloque, var))
    finally:
        con.close()

    pagina = str(pagina).strip() if pagina not in (None, "") else (antes or {}).get("pagina") or "manual"
    nota = (nota or "").strip()
    nota = f"{nota} · {MARCA_MANUAL}" if nota and MARCA_MANUAL not in nota else (nota or MARCA_MANUAL)
    res = s.guardar(r, pid, {clave: {"valor": valor, "pagina": pagina, "nota": nota}})
    if res["errores"]:
        error = next(iter(res["errores"].values()))
        return {"ok": False, "error": error.removeprefix(f"{clave}: ").replace(f"{clave} ", "Este dato ")}

    con = db.conectar(r)
    try:
        despues = db.valores_de(con, pid).get((bloque, var))
        con.execute("INSERT INTO ediciones VALUES (?,?,?,?,?)",
                    (pid, clave, json.dumps(antes, ensure_ascii=False) if antes else None,
                     json.dumps(despues, ensure_ascii=False), db.ahora()))
        con.commit()
    finally:
        con.close()
    from .bitacora import auto
    auto(r, f"Paciente {pid}: {clave} corregido a mano en la pantalla "
            f"({_plano(antes) if antes else 'vacío'} -> {_plano(despues)})", ambito="datos")
    try:  # si cambió un componente, recalcula los puntajes
        toca = {"sofa": {"sofa", "sofa_2"}, "generales": {"apache_ii", "saps_3", "sofa_2"}}.get(bloque, {bloque})
        s.calcular(r, pid, recalcular=toca | {k for k, c in criterios.leer(r).items()
                                              if isinstance(c, dict) and clave in json.dumps(c)})
    except Exception:  # noqa: BLE001 - el valor ya quedó guardado; el cálculo se puede rehacer después
        pass
    paciente = next(p for p in datos_visor(r)["pacientes"] if p["id"] == pid)
    return {"ok": True, "paciente": paciente}


class Servidor:
    """Servidor solo en 127.0.0.1 (no se ve desde otras computadoras). Pide un código secreto que va dentro
    de la página, así ninguna otra página web abierta en el navegador puede leer ni cambiar los datos."""

    def __init__(self, r: Rutas, puerto: int = 0):
        import secrets
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.r = r
        self.token = secrets.token_urlsafe(24)
        self._lock = threading.Lock()
        srv = self

        class Manejador(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silencio en la consola
                pass

            def _host_ok(self) -> bool:
                host = self.headers.get("Host", "")
                return host in (f"127.0.0.1:{srv.puerto}", f"localhost:{srv.puerto}")

            def _responder(self, codigo: int, cuerpo: bytes, tipo: str):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(cuerpo)

            def _json(self, codigo: int, obj):
                self._responder(codigo, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                                "application/json; charset=utf-8")

            def do_GET(self):
                from urllib.parse import parse_qs, urlparse
                u = urlparse(self.path)
                if not self._host_ok() or u.path != "/" or parse_qs(u.query).get("t", [""])[0] != srv.token:
                    return self._responder(404, "No encontrado".encode("utf-8"), "text/plain; charset=utf-8")
                pagina = html(srv.r, {"token": srv.token})
                self._responder(200, pagina.encode("utf-8"), "text/html; charset=utf-8")

            def do_POST(self):
                if (not self._host_ok() or self.path != "/guardar"
                        or self.headers.get("X-Token") != srv.token
                        or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                    return self._json(403, {"ok": False, "error": "No autorizado."})
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 100_000:
                        raise ValueError
                    p = json.loads(self.rfile.read(n) or b"{}")
                    with srv._lock:
                        res = editar(srv.r, str(p["paciente"]), str(p["clave"]), p.get("valor"),
                                     p.get("pagina"), p.get("nota"))
                except (ValueError, KeyError, TypeError):
                    return self._json(400, {"ok": False, "error": "Pedido inválido."})
                except Exception as e:  # noqa: BLE001
                    return self._json(500, {"ok": False, "error": f"No se pudo guardar: {e}"})
                self._json(200, res)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
        self.puerto = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.puerto}/?t={self.token}"

    def en_segundo_plano(self) -> "Servidor":
        import threading
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def cerrar(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


_activo: Servidor | None = None


def servir(r: Rutas) -> str:
    """Arranca (una sola vez por proceso) el servidor local y devuelve la dirección para abrir."""
    global _activo
    if _activo is None or _activo.r.db != r.db:
        if _activo is not None:
            _activo.cerrar()
        _activo = Servidor(r).en_segundo_plano()
    return _activo.url


def abrir_url(url: str) -> bool:
    """Abre en el navegador predeterminado (Windows, Mac y Linux). La salida de los comandos va a DEVNULL:
    el servidor MCP habla por stdout y cualquier texto ajeno lo rompería."""
    import os
    import subprocess
    import sys

    try:
        if sys.platform.startswith("win"):
            os.startfile(url)  # type: ignore[attr-defined]
            return True
        cmd = ["open", url] if sys.platform == "darwin" else ["xdg-open", url]
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def abrir(ruta: Path) -> bool:
    return abrir_url(str(ruta))
