"""Puntajes calculados a partir de los componentes extraídos.

APACHE II: Knaus WA et al. Crit Care Med 1985;13:818-29.
SOFA:      Vincent JL et al. Intensive Care Med 1996;22:707-10.
APACHE II: si falta un componente, queda 'incompleto'.
SOFA: lo que falta se cuenta como normal (0 puntos) y se anota cuál.
"""
from __future__ import annotations

NC = "no_consta"


def _num(x):
    return None if x is None or x == NC else float(x)


def _por_umbral(x: float, altos: list[tuple[float, int]], bajos: list[tuple[float, int]]) -> int:
    """altos: [(umbral, puntos)] de mayor a menor, se aplica si x >= umbral.
    bajos: [(umbral, puntos)] de menor a mayor, se aplica si x < umbral."""
    for u, p in altos:
        if x >= u:
            return p
    for u, p in bajos:
        if x < u:
            return p
    return 0


def _temp(t):
    return _por_umbral(t, [(41, 4), (39, 3), (38.5, 1)], [(30, 4), (32, 3), (34, 2), (36, 1)])


def _pam(v):
    return _por_umbral(v, [(160, 4), (130, 3), (110, 2)], [(50, 4), (70, 2)])


def _fc(v):
    return _por_umbral(v, [(180, 4), (140, 3), (110, 2)], [(40, 4), (55, 3), (70, 2)])


def _fr(v):
    return _por_umbral(v, [(50, 4), (35, 3), (25, 1)], [(6, 4), (10, 2), (12, 1)])


def _oxigenacion(fio2, pao2, paco2, grad):
    if fio2 is None:
        return None
    if fio2 >= 0.5:
        if grad is None:
            if pao2 is None or paco2 is None:
                return None
            grad = fio2 * 713 - paco2 / 0.8 - pao2  # presión barométrica a nivel del mar, 47 mmHg de vapor
        return _por_umbral(grad, [(500, 4), (350, 3), (200, 2)], [])
    if pao2 is None:
        return None
    return _por_umbral(pao2, [(70.0001, 0)], [(55, 4), (61, 3), (70.0001, 1)])


def _ph(v):
    return _por_umbral(v, [(7.7, 4), (7.6, 3), (7.5, 1)], [(7.15, 4), (7.25, 3), (7.33, 2)])


def _na(v):
    return _por_umbral(v, [(180, 4), (160, 3), (155, 2), (150, 1)], [(111, 4), (120, 3), (130, 2)])


def _k(v):
    return _por_umbral(v, [(7, 4), (6, 3), (5.5, 1)], [(2.5, 4), (3, 2), (3.5, 1)])


def _creat(v, ira):
    p = _por_umbral(v, [(3.5, 4), (2, 3), (1.5, 2)], [(0.6, 2)])
    return p * 2 if ira else p


def _hto(v):
    return _por_umbral(v, [(60, 4), (50, 2), (46, 1)], [(20, 4), (30, 2)])


def _gb(v):
    return _por_umbral(v, [(40, 4), (20, 2), (15, 1)], [(1, 4), (3, 2)])


def _edad(v):
    return _por_umbral(v, [(75, 6), (65, 5), (55, 3), (45, 2)], [])


def apache_ii(c: dict, edad) -> dict:
    """c: componentes del bloque apache_ii (valores ya normalizados). Devuelve {'valor': int|'incompleto', 'faltan': [...], 'detalle': {...}}"""
    g = {k: _num(c.get(k)) if k not in ("insuficiencia_renal_aguda", "enfermedad_cronica_grave", "tipo_ingreso")
         else c.get(k) for k in c}
    faltan, det = [], {}

    def pts(nombre, fn, *args):
        if any(a is None for a in args):
            faltan.append(nombre)
            return
        det[nombre] = fn(*args)

    pts("temperatura", _temp, g.get("temperatura"))
    pts("pam", _pam, g.get("pam"))
    pts("fc", _fc, g.get("fc"))
    pts("fr", _fr, g.get("fr"))
    ox = _oxigenacion(g.get("fio2"), g.get("pao2"), g.get("paco2"), g.get("gradiente_aa"))
    if ox is None:
        faltan.append("oxigenacion (FiO2 + PaO2 [+ PaCO2 si FiO2 ≥ 0,5])")
    else:
        det["oxigenacion"] = ox
    pts("ph_arterial", _ph, g.get("ph_arterial"))
    pts("sodio", _na, g.get("sodio"))
    pts("potasio", _k, g.get("potasio"))
    ira = g.get("insuficiencia_renal_aguda")
    if ira in (None, NC):
        faltan.append("insuficiencia_renal_aguda")
    else:
        pts("creatinina", _creat, g.get("creatinina"), ira == "si")
    pts("hematocrito", _hto, g.get("hematocrito"))
    pts("leucocitos", _gb, g.get("leucocitos"))
    pts("glasgow", lambda x: 15 - int(x), g.get("glasgow"))
    pts("edad", _edad, _num(edad))
    ecg, tipo = g.get("enfermedad_cronica_grave"), g.get("tipo_ingreso")
    if ecg in (None, NC) or (ecg == "si" and tipo in (None, NC)):
        faltan.append("enfermedad_cronica_grave / tipo_ingreso")
    else:
        det["salud_cronica"] = 0 if ecg == "no" else (2 if tipo == "quirurgico_programado" else 5)
    if faltan:
        return {"valor": "incompleto", "faltan": faltan, "detalle": det}
    return {"valor": sum(det.values()), "faltan": [], "detalle": det}


def sofa(c: dict) -> dict:
    """SOFA. Lo que falta se cuenta como normal (0 puntos), como es habitual, y queda anotado en
    'contados_como_normales' para poder informarlo en la monografía."""
    g = {k: (_num(v) if k not in ("soporte_ventilatorio", "dobutamina") else v) for k, v in c.items()}
    normales, det = [], {}

    pf, sop = g.get("pao2_fio2"), g.get("soporte_ventilatorio")
    if pf is None:
        normales.append("PaO2/FiO2")
        det["respiratorio"] = 0
    else:
        p = _por_umbral(pf, [(400, 0)], [(100, 4), (200, 3), (300, 2), (400, 1)])
        if sop in (None, NC):
            normales.append("soporte ventilatorio")  # sin el dato, sin soporte: tope de 2 puntos
        det["respiratorio"] = p if sop == "si" else min(p, 2)

    if g.get("plaquetas") is None:
        normales.append("plaquetas")
        det["coagulacion"] = 0
    else:
        det["coagulacion"] = _por_umbral(g["plaquetas"], [], [(20, 4), (50, 3), (100, 2), (150, 1)])

    if g.get("bilirrubina") is None:
        normales.append("bilirrubina")
        det["higado"] = 0
    else:
        det["higado"] = _por_umbral(g["bilirrubina"], [(12, 4), (6, 3), (2, 2), (1.2, 1)], [])

    na, ad, do, dobu, pam = (g.get("noradrenalina"), g.get("adrenalina"), g.get("dopamina"),
                             g.get("dobutamina"), g.get("pam"))
    for nombre, x in (("noradrenalina", na), ("adrenalina", ad), ("dopamina", do)):
        if x is None:
            normales.append(nombre)
    if dobu in (None, NC):
        normales.append("dobutamina")
    if pam is None:
        normales.append("PAM")
    na, ad, do = na or 0, ad or 0, do or 0
    if do > 15 or ad > 0.1 or na > 0.1:
        cv = 4
    elif do > 5 or ad > 0 or na > 0:
        cv = 3
    elif do > 0 or dobu == "si":
        cv = 2
    elif pam is not None and pam < 70:
        cv = 1
    else:
        cv = 0
    det["cardiovascular"] = cv

    if g.get("glasgow") is None:
        normales.append("Glasgow")
        det["neurologico"] = 0
    else:
        det["neurologico"] = _por_umbral(g["glasgow"], [(15, 0)], [(6, 4), (10, 3), (13, 2), (15, 1)])

    cr, diu = g.get("creatinina"), g.get("diuresis_24h")
    if cr is None:
        normales.append("creatinina")
    if diu is None:
        normales.append("diuresis")
    p_cr = _por_umbral(cr, [(5, 4), (3.5, 3), (2, 2), (1.2, 1)], []) if cr is not None else 0
    p_diu = 4 if diu is not None and diu < 200 else (3 if diu is not None and diu < 500 else 0)
    det["renal"] = max(p_cr, p_diu)

    return {"valor": sum(det.values()), "faltan": [], "contados_como_normales": normales, "detalle": det}


def pafi(pao2, fio2):
    p, f = _num(pao2), _num(fio2)
    if p is None or f is None or f == 0:
        return None
    return round(p / f)


def imc(peso, talla):
    p, t = _num(peso), _num(talla)
    if p is None or t is None or t == 0:
        return None
    return round(p / (t / 100) ** 2, 1)
