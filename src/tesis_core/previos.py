"""Puntajes que el médico ya tiene: los que calculó una versión anterior o los que hizo aparte. Ninguno cambia sin que
él lo decida: se dejan como están o se vuelven a calcular. Los que se dejan llevan la marca 'fijo' y no se recalculan."""
from __future__ import annotations

from . import criterios, db
from .diccionario import cargar
from .vault import Rutas

PUNTAJES = {"apache_ii": "APACHE II", "sofa": "SOFA", "sofa_2": "SOFA 2", "saps_3": "SAPS 3"}
MAXIMO = {"apache_ii": 71, "sofa": 24, "sofa_2": 24, "saps_3": 250}
DEJADO, DEL_MEDICO = "el médico pidió dejarlo como estaba", "lo calculó el médico"


class ErrorPrevio(ValueError):
    pass


def numero(x: dict | None):
    """El puntaje guardado, si es un número. None si no hay o dice incompleto."""
    v = x["valor"] if x else None
    v = v.get("valor") if isinstance(v, dict) else v
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def es_fijo(x: dict | None) -> bool:
    """Lo que no se recalcula: lo que el médico dejó, y lo guardado ahí que no haya calculado el programa."""
    if not x:
        return False
    return numero(x) is not None and x["pagina"] != "calculado" or isinstance(x["valor"], dict) and bool(x["valor"].get("fijo"))


def en_duda(x: dict | None, nuevo) -> bool:
    """Hay un número guardado de un paciente ya completo y la cuenta de ahora da otra cosa."""
    n = numero(x)
    return n is not None and n != nuevo and not (isinstance(x["valor"], dict) and x["valor"].get("parcial"))


def _elegidos(puntajes) -> list[str]:
    alias = {v.lower().replace(" ", "_"): k for k, v in PUNTAJES.items()} | {
        "sofa2": "sofa_2", "saps3": "saps_3", "saps": "saps_3", "apache": "apache_ii"}
    out = []
    for p in puntajes or PUNTAJES:
        k = str(p).strip().lower().replace(" ", "_").replace("-", "_")
        k = alias.get(k, k)
        if k not in PUNTAJES:
            raise ErrorPrevio(f"Puntajes: {', '.join(PUNTAJES)}.")
        out.append(k)
    return out


def ver(r: Rutas, puntajes=None, pacientes=None) -> dict:
    """Lo guardado y lo que daría la cuenta de ahora, por paciente. No cambia nada."""
    from . import servicio as s
    d, crit, elegidos = cargar(r.diccionario), criterios.leer(r), _elegidos(puntajes)
    con = db.conectar(r)
    try:
        ids = [s.norm_id(p) for p in pacientes] if pacientes else [
            f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        filas, iguales = {}, 0
        for p in ids:
            vals = db.valores_de(con, p)
            calc = s.puntajes_de(d, crit, vals)
            for k in elegidos:
                x, y = vals.get((k, k)), calc.get((k, k))
                if numero(x) is None or y is None:
                    continue
                if es_fijo(x) or en_duda(x, y["valor"]):
                    filas.setdefault(p, {})[k] = {"tiene": numero(x), "daria_ahora": y["valor"],
                                                  "contados_como_normales": y["contados_como_normales"],
                                                  **({"se_deja_como_esta": True} if es_fijo(x) else {})}
                else:
                    iguales += 1
    finally:
        con.close()
    otras = [v.clave for v in d.variables() if v.clave not in {f"{k}.{k}" for k in PUNTAJES} and v.tipo != "calculado"
             and any(t in v.nombre.lower() for t in ("sofa", "saps", "apache"))]
    return {"distintos_o_conservados": filas, "puntajes_que_dan_igual": iguales,
            "el_medico_ya_decidio": bool(criterios.leer(r).get("previos")),
            "otras_variables_con_puntajes_anotados": otras}


def decidir(r: Rutas, accion: str, puntajes=None, pacientes=None, valores: dict | None = None) -> dict:
    """dejar | recalcular los que ya están, o cargar los que el médico calculó aparte ({'001': {'saps_3': 54}})."""
    from . import servicio as s
    from .bitacora import auto
    if accion not in ("dejar", "recalcular", "cargar"):
        raise ErrorPrevio("accion: ver | dejar | recalcular | cargar")
    if accion == "cargar" and not valores:
        raise ErrorPrevio("Faltan los valores: {'001': {'saps_3': 54, 'sofa': 8}}")
    elegidos, tocados = _elegidos(puntajes), {}
    d = cargar(r.diccionario)
    con = db.conectar(r)
    try:
        existen = [f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        if accion == "cargar":
            limpios = {}
            for p, xs in valores.items():
                pid = s.norm_id(p)
                if pid not in existen:
                    raise ErrorPrevio(f"No existe el Paciente {pid}.")
                if not isinstance(xs, dict):
                    raise ErrorPrevio("Los valores van por paciente: {'001': {'saps_3': 54}}")
                for nombre, n in xs.items():
                    k = _elegidos([nombre])[0]
                    if isinstance(n, bool) or not isinstance(n, (int, float)) or not 0 <= n <= MAXIMO[k] or n != int(n):
                        raise ErrorPrevio(f"{PUNTAJES[k]} del Paciente {pid}: tiene que ser un número entero de 0 a {MAXIMO[k]}.")
                    if f"{k}.{k}" not in d.por_clave:
                        raise ErrorPrevio(f"{PUNTAJES[k]} no está en la lista de variables.")
                    limpios[(pid, k)] = int(n)
            for (pid, k), n in limpios.items():
                db.guardar_valor(con, pid, k, k, {"valor": n, "faltan": [], "contados_como_normales": [], "detalle": {},
                                                  "fijo": DEL_MEDICO}, "calculado", None)
                tocados.setdefault(pid, []).append(k)
        else:
            for pid in [s.norm_id(p) for p in pacientes] if pacientes else existen:
                vals = db.valores_de(con, pid)
                for k in elegidos:
                    x = vals.get((k, k))
                    if numero(x) is None or x["pagina"] != "calculado" or not isinstance(x["valor"], dict):
                        continue
                    v = {a: b for a, b in x["valor"].items() if a not in ("fijo", "parcial")}
                    if accion == "dejar":
                        if x["valor"].get("fijo"):
                            continue
                        v["fijo"] = DEJADO
                    db.guardar_valor(con, pid, k, k, v, "calculado", x["nota"])
                    tocados.setdefault(pid, []).append(k)
        con.commit()
    finally:
        con.close()
    if accion == "recalcular":
        for pid in tocados:
            s.calcular(r, pid, recalcular=set(tocados[pid]))
    elif tocados:
        for pid in tocados:                      # la mortalidad esperada sale del SAPS 3 que quedó
            s.calcular(r, pid, recalcular=False)
    criterios.anotar(r, previos=accion)
    if tocados:
        que = {"dejar": "se dejan como estaban", "recalcular": "se volvieron a calcular",
               "cargar": "se cargaron los que calculó el médico"}[accion]
        nombres = [PUNTAJES[k] for k in PUNTAJES if any(k in t for t in tocados.values())]
        auto(r, f"Puntajes ya calculados ({', '.join(nombres)}, {len(tocados)} pacientes): {que}", ambito="datos", tipo="decision")
    return {"accion": accion, "pacientes": tocados}


def aviso(r: Rutas) -> str | None:
    """Para el inicio, hasta que el médico diga qué hacer con los puntajes que ya tiene."""
    if criterios.leer(r).get("previos"):
        return None
    con = db.conectar(r)
    try:
        hay = con.execute("SELECT count(*) FROM pacientes WHERE estado='completo'").fetchone()[0]
    finally:
        con.close()
    if not hay:
        return None
    n = len(ver(r)["distintos_o_conservados"])
    return ("Antes de extraer o calcular, preguntale: '¿Ya tenés puntajes calculados, como SOFA o SAPS 3? ¿Los dejo como están "
            "o los vuelvo a calcular?' (puntajes_ya_calculados, skill puntajes)."
            + (f" En {n} paciente(s) la cuenta de ahora da distinto a lo guardado." if n else ""))
