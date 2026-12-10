"""Visor de datos: una página HTML local (un solo archivo, sin internet) con el listado de pacientes y el
detalle de cada uno. Se genera en el Vault con los datos YA EXTRAÍDOS (anonimizados): nunca incluye el texto
de las historias ni nada de la carpeta privada. Se abre en el navegador de la computadora; no se sube a ningún
lado.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import db
from .diccionario import NO_CONSTA, cargar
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


def datos_visor(r: Rutas) -> dict:
    d = cargar(r.diccionario)
    variables = d.variables()
    cargables = [v for v in variables if v.tipo != "calculado"]
    con = db.conectar(r)
    try:
        info = [dict(f) for f in con.execute("SELECT id, paginas, estado, anonimizacion, nota FROM pacientes ORDER BY id")]
        todos = {p["id"]: db.valores_de(con, p["id"]) for p in info}
    finally:
        con.close()

    pacientes = []
    for p in info:
        vals = todos[p["id"]]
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
            detalle[v.clave] = item
        pacientes.append({
            "id": p["id"], "estado": p["estado"], "anonimizacion": p["anonimizacion"], "paginas": p["paginas"],
            "nota": p["nota"],
            "resumen": {
                "edad": g("generales", "edad"), "sexo": g("generales", "sexo"),
                "diagnostico": g("generales", "categoria_diagnostico"),
                "apache_ii": apache, "apache_origen": apache_origen if _hay(apache) else None,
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
                                    "nota": v.nota} for v in b["variables"]]} for b in d.bloques],
        "pacientes": pacientes,
    }


def generar(r: Rutas) -> Path:
    from datetime import datetime
    from importlib import resources

    datos = datos_visor(r)
    datos["generado"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    # "</" escapado para que ningún texto pueda cerrar el <script> que contiene los datos
    js = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    plantilla = resources.files("tesis_core.plantillas").joinpath("visor.html").read_text(encoding="utf-8")
    r.exportes.mkdir(parents=True, exist_ok=True)
    destino = r.exportes / "visor.html"
    destino.write_text(plantilla.replace("/*__DATOS__*/null", js), encoding="utf-8")
    return destino


def abrir(ruta: Path) -> None:
    import os
    import subprocess
    import sys

    if sys.platform.startswith("win"):
        os.startfile(ruta)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(ruta)], check=False)
    else:
        subprocess.run(["xdg-open", str(ruta)], check=False)
