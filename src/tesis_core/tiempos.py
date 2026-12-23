"""Cuánto lleva cargar cada historia y cuánto extraerla. Se cuenta el tiempo activo: una pausa larga (se cortó la sesión, el
médico tardó en contestar) no suma, así que se puede cortar y retomar."""
from __future__ import annotations

from datetime import datetime
from statistics import median

from . import db
from .vault import Rutas

PAUSA = 10 * 60             # segundos sin actividad a partir de los que se considera un corte


def anotar(con, pid: str, accion: str, segundos: float | None = None) -> None:
    con.execute("INSERT INTO actividad VALUES (?,?,?,?)", (pid, accion, segundos, datetime.now().isoformat(timespec="milliseconds")))
    con.commit()


def _min(s: float) -> str:
    return f"{s / 60:.1f} min" if s < 3600 else f"{int(s // 3600)} h {round(s % 3600 / 60)} min"


def resumen(r: Rutas) -> str:
    con = db.conectar(r)
    try:
        carga = con.execute("SELECT paciente, sum(segundos) AS s FROM actividad WHERE accion='carga' GROUP BY paciente").fetchall()
        filas = con.execute("SELECT paciente, fecha FROM actividad WHERE accion<>'carga' ORDER BY fecha").fetchall()
        info = {f["id"]: f for f in con.execute("SELECT id, paginas, estado FROM pacientes")}
    finally:
        con.close()
    out, activo, previa = [], {}, None
    for f in filas:                              # el tiempo entre dos pasos se le cuenta al paciente del segundo
        t = datetime.fromisoformat(f["fecha"])
        paso = (t - previa).total_seconds() if previa else 0
        activo[f["paciente"]] = activo.get(f["paciente"], 0) + (paso if paso <= PAUSA else 0)
        previa = t
    if carga:
        total = sum(f["s"] for f in carga)
        out.append(f"CARGA Y ANONIMIZACIÓN: {len(carga)} historias en {_min(total)} ({total / len(carga):.1f} s cada una)")
    completos = {p: s for p, s in activo.items() if p in info and info[p]["estado"] == "completo"}
    out.append(f"EXTRACCIÓN: {len(completos)} completos, {_min(sum(activo.values()))} de trabajo en total")
    if completos:
        m = median(completos.values())
        faltan = sum(x["estado"] != "completo" and x["paginas"] > 10 for x in info.values())
        out.append(f"  Por paciente: mediana {_min(m)}, de {_min(min(completos.values()))} a {_min(max(completos.values()))}")
        if faltan:
            out.append(f"  Faltan {faltan}: a este ritmo, unas {_min(m * faltan)}")
    for p, s in sorted(activo.items()):
        if p in info:
            out.append(f"  Paciente {p}: {_min(s)}, {info[p]['paginas']} páginas, {info[p]['estado']}")
    return "\n".join(out)
