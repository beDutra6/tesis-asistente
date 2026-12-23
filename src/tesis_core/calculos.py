"""Puntajes calculados a partir de los componentes extraídos.

APACHE II: Knaus WA et al. Crit Care Med 1985;13:818-29.
SOFA:      Vincent JL et al. Intensive Care Med 1996;22:707-10.
SOFA 2:    Ranzani OT et al. JAMA 2025;334(23):2090-2103 (tabla 2 y sus notas).
SAPS 3:    Moreno RP et al. Intensive Care Med 2005;31:1345-55 (tablas 1 y 2 y sus notas).
APACHE II: se calcula con lo que hay; lo que no figura se cuenta como normal (0 puntos) y se anota.
SOFA y SOFA 2: lo que falta se cuenta como normal (0 puntos) y se anota cuál.
SAPS 3: igual, como hicieron sus autores, salvo cuatro datos sin los que queda 'incompleto' (ver saps_3).
"""
from __future__ import annotations

from math import exp, log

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
    """c: componentes del bloque apache_ii (valores ya normalizados). El sodio, el potasio o el hematocrito casi nunca están en
    la historia: lo que falta suma 0 y queda en 'contados_como_normales'. Queda 'incompleto' solo mientras no se haya buscado la edad,
    el Glasgow o la enfermedad crónica (sin cargar, que no es lo mismo que no_consta)."""
    g = {k: _num(c.get(k)) if k not in ("insuficiencia_renal_aguda", "enfermedad_cronica_grave", "tipo_ingreso")
         else c.get(k) for k in c}
    faltan, normales, det = [], [], {}

    def pts(nombre, fn, *args):
        if any(a is None for a in args):
            sin_buscar = {"edad": edad, "glasgow": c.get("glasgow")}.get(nombre, NC) is None
            (faltan if sin_buscar else normales).append(nombre)
            return
        det[nombre] = fn(*args)

    pts("temperatura", _temp, g.get("temperatura"))
    pts("pam", _pam, g.get("pam"))
    pts("fc", _fc, g.get("fc"))
    pts("fr", _fr, g.get("fr"))
    ox = _oxigenacion(g.get("fio2"), g.get("pao2"), g.get("paco2"), g.get("gradiente_aa"))
    if ox is None:
        normales.append("oxigenacion (FiO2 + PaO2 [+ PaCO2 si FiO2 ≥ 0,5])")
    else:
        det["oxigenacion"] = ox
    pts("ph_arterial", _ph, g.get("ph_arterial"))
    pts("sodio", _na, g.get("sodio"))
    pts("potasio", _k, g.get("potasio"))
    ira = g.get("insuficiencia_renal_aguda")
    if ira in (None, NC):
        normales.append("insuficiencia_renal_aguda")
    pts("creatinina", _creat, g.get("creatinina"), ira == "si")
    pts("hematocrito", _hto, g.get("hematocrito"))
    pts("leucocitos", _gb, g.get("leucocitos"))
    pts("glasgow", lambda x: 15 - int(x), g.get("glasgow"))
    pts("edad", _edad, _num(edad))
    ecg, tipo = g.get("enfermedad_cronica_grave"), g.get("tipo_ingreso")
    if ecg == NC:
        normales.append("enfermedad_cronica_grave")
    elif ecg is None or (ecg == "si" and tipo in (None, NC)):
        faltan.append("enfermedad_cronica_grave / tipo_ingreso")
    else:
        det["salud_cronica"] = 0 if ecg == "no" else (2 if tipo == "quirurgico_programado" else 5)
    if faltan:
        return {"valor": "incompleto", "faltan": faltan, "contados_como_normales": normales, "detalle": det}
    return {"valor": sum(det.values()), "faltan": [], "contados_como_normales": normales, "detalle": det}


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


def sofa_2(c: dict, x: dict, peso=None) -> dict:
    """SOFA 2. c: componentes del bloque sofa (sirven para los dos puntajes); x: los propios de SOFA 2.
    Los umbrales no son los de SOFA y los límites van incluidos (<=)."""
    c = {k: (None if v == NC else v) for k, v in c.items()}
    x = {k: (None if v == NC else v) for k, v in x.items()}
    normales, det = [], {}

    def falta(nombre):
        normales.append(nombre)

    def hasta(v, cortes):  # [(umbral, puntos)] de menor a mayor: se aplica el primero con v <= umbral
        return next((p for u, p in cortes if v <= u), 0)

    # neurológico: con sedación vale el Glasgow previo; si no se conoce, 0
    if x.get("sedado") is None:
        falta("sedación")
    g = _num(x.get("glasgow_previo_sedacion") if x.get("sedado") == "si" else c.get("glasgow"))
    if g is None:
        falta("Glasgow previo a la sedación" if x.get("sedado") == "si" else "Glasgow")
    det["neurologico"] = 0 if g is None else hasta(g, [(5, 4), (8, 3), (12, 2), (14, 1)])
    if x.get("farmacos_delirio") is None:
        falta("fármacos para delirio")
    elif x["farmacos_delirio"] == "si":
        det["neurologico"] = max(1, det["neurologico"])

    # respiratorio: 3 y 4 puntos solo con soporte ventilatorio avanzado
    pf, sf, sop, ecmo = _num(c.get("pao2_fio2")), _num(x.get("spo2_fio2")), c.get("soporte_ventilatorio"), x.get("ecmo")
    if ecmo is None:
        falta("ECMO")
    if pf is not None:
        resp = hasta(pf, [(75, 4), (150, 3), (225, 2), (300, 1)])
    elif sf is not None:
        resp = hasta(sf, [(120, 4), (200, 3), (250, 2), (300, 1)])
    else:
        resp = 0
        falta("PaO2/FiO2")
    if sop is None:
        falta("soporte ventilatorio")
    det["respiratorio"] = 4 if ecmo in ("respiratorio", "cardiovascular") else resp if sop == "si" else min(resp, 2)

    # cardiovascular
    na, ad, do = (_num(c.get(k)) for k in ("noradrenalina", "adrenalina", "dopamina"))
    for nombre, v in (("noradrenalina", na), ("adrenalina", ad), ("dopamina", do), ("dobutamina", c.get("dobutamina")),
                      ("otro vasopresor o inotrópico", x.get("otro_vasoactivo")),
                      ("soporte circulatorio mecánico", x.get("soporte_circulatorio_mecanico"))):
        if v is None:
            falta(nombre)
    suma, do, pam = round((na or 0) + (ad or 0), 6), do or 0, _num(c.get("pam"))
    otro = "si" in (c.get("dobutamina"), x.get("otro_vasoactivo"))
    if pam is None:
        falta("PAM")
    if x.get("soporte_circulatorio_mecanico") == "si" or ecmo == "cardiovascular":
        cv = 4
    elif suma > 0:
        cv = min(4, (2 if suma <= 0.2 else 3 if suma <= 0.4 else 4) + (1 if otro or do > 0 else 0))
    elif do > 0:                                 # dopamina como único vasopresor
        cv = 2 if do <= 20 else 3 if do <= 40 else 4
    elif otro:
        cv = 2
    else:
        cv = 1 if pam is not None and pam < 70 else 0
    det["cardiovascular"] = cv

    b = _num(c.get("bilirrubina"))
    if b is None:
        falta("bilirrubina")
    det["higado"] = 0 if b is None else 4 if b > 12 else hasta(b, [(1.2, 0), (3, 1), (6, 2), (12, 3)])

    # renal
    cr, diu, kg = _num(c.get("creatinina")), _num(c.get("diuresis_24h")), _num(peso)
    if cr is None:
        falta("creatinina")
    p_cr = 0 if cr is None else 3 if cr > 3.5 else hasta(cr, [(1.2, 0), (2, 1), (3.5, 2)])
    olig = {"menos_de_0_5_por_6_a_12_h": 1, "menos_de_0_5_por_12_h_o_mas": 2,
            "menos_de_0_3_por_24_h_o_anuria_12_h": 3}.get(x.get("oliguria"), 0)
    if x.get("oliguria") is None:
        if diu == 0:
            olig = 3
        elif diu is not None and kg:
            ritmo = diu / kg / 24                # mL/kg/h
            olig = 3 if ritmo < 0.3 else 2 if ritmo < 0.5 else 0
        else:
            falta("diuresis" if diu is None else "peso (para la diuresis)")
    if x.get("dialisis") is None:
        falta("diálisis")
    det["renal"] = 4 if "si" in (x.get("dialisis"), x.get("criterios_de_dialisis")) else max(p_cr, olig)

    pl = _num(c.get("plaquetas"))
    if pl is None:
        falta("plaquetas")
    det["hemostasia"] = 0 if pl is None else hasta(pl, [(50, 4), (80, 3), (100, 2), (150, 1)])
    return {"valor": sum(det.values()), "faltan": [], "contados_como_normales": normales, "detalle": det}


_SAPS_COMORBILIDADES = {"tratamiento_oncologico_o_inmunosupresor": 3, "insuficiencia_cardiaca_nyha_iv": 6,
                        "cancer_hematologico": 6, "cirrosis": 8, "sida": 8, "cancer_metastasico": 11, "ninguna": 0}
_SAPS_PROCEDENCIA = {"block_quirurgico": 0, "emergencia": 5, "otra_uci": 7, "sala_u_otro": 8}
_SAPS_QUIRURGICO = {"cirugia_programada": 0, "sin_cirugia": 5, "cirugia_urgente": 6}
_SAPS_MOTIVOS = {"arritmia": -5, "convulsiones": -4, "shock_hipovolemico_hemorragico": 3,
                 "shock_hipovolemico_no_hemorragico": 3, "abdomen_agudo": 3, "otro_digestivo": 3,
                 "alteracion_de_conciencia": 4, "shock_septico": 5, "shock_anafilactico_mixto_o_indefinido": 5,
                 "falla_hepatica": 6, "deficit_focal": 7, "pancreatitis_grave": 9, "efecto_de_masa": 10, "otro": 0}
_SAPS_CIRUGIA = {"trasplante": -11, "trauma": -8, "bypass_coronario_sin_valvula": -6, "neurocirugia_por_acv": 5,
                 "otra": 0, "ninguna": 0}


def saps_3(c: dict, edad) -> dict:
    """SAPS 3 al ingreso. Los autores contaron lo que faltaba como normal; se hace igual y se anota. Pero sin edad,
    tipo de ingreso, situación quirúrgica o motivo no se da un número: queda 'incompleto'."""
    c = {k: (None if v == NC else v) for k, v in c.items()}
    faltan, normales, det = [], [], {"base": 16}

    def suma(k, v, fn, obligatorio=False):
        if v is None:
            (faltan if obligatorio else normales).append(k)
        else:
            det[k] = fn(v)

    si = lambda p: lambda v: p if v == "si" else 0  # noqa: E731
    alto = lambda cortes: lambda v: _por_umbral(float(v), cortes, [])  # noqa: E731
    bajo = lambda cortes: lambda v: _por_umbral(float(v), [], cortes)  # noqa: E731

    # I: el paciente antes del ingreso
    suma("edad", _num(edad), alto([(80, 18), (75, 15), (70, 13), (60, 9), (40, 5)]), True)
    suma("comorbilidades", c.get("comorbilidades"), lambda v: sum(_SAPS_COMORBILIDADES[k] for k in set(v)))
    suma("dias_internado_antes", c.get("dias_internado_antes"), alto([(28, 7), (14, 6)]))
    suma("procedencia", c.get("procedencia"), _SAPS_PROCEDENCIA.get)
    suma("vasoactivos_antes", c.get("vasoactivos_antes"), si(3))
    # II: circunstancias del ingreso
    suma("ingreso_programado", c.get("ingreso_programado"), lambda v: 0 if v == "si" else 3, True)
    suma("situacion_quirurgica", c.get("situacion_quirurgica"), _SAPS_QUIRURGICO.get, True)

    def motivos(v):
        v = set(v)
        if {"arritmia", "convulsiones"} <= v:    # si están las dos cuenta solo la peor (-4)
            v.discard("arritmia")
        return sum(_SAPS_MOTIVOS[k] for k in v)
    suma("motivos", c.get("motivos"), motivos, True)
    if c.get("situacion_quirurgica") != "sin_cirugia":
        suma("sitio_de_cirugia", c.get("sitio_de_cirugia"), _SAPS_CIRUGIA.get)
    suma("infeccion_nosocomial", c.get("infeccion_nosocomial"), si(4))
    suma("infeccion_respiratoria", c.get("infeccion_respiratoria"), si(5))
    # III: fisiología en la hora anterior o posterior al ingreso
    suma("glasgow", c.get("glasgow"), bajo([(5, 15), (6, 10), (7, 7), (13, 2)]))
    suma("bilirrubina", c.get("bilirrubina"), alto([(6, 5), (2, 4)]))
    suma("temperatura", c.get("temperatura"), bajo([(35, 7)]))
    suma("creatinina", c.get("creatinina"), alto([(3.5, 8), (2, 7), (1.2, 2)]))
    suma("fc", c.get("fc"), alto([(160, 7), (120, 5)]))
    suma("leucocitos", c.get("leucocitos"), alto([(15, 2)]))
    suma("ph_arterial", c.get("ph_arterial"), lambda v: 3 if float(v) <= 7.25 else 0)
    suma("plaquetas", c.get("plaquetas"), bajo([(20, 13), (50, 8), (100, 5)]))
    suma("pas", c.get("pas"), bajo([(40, 11), (70, 8), (120, 3)]))
    vm = c.get("ventilacion_mecanica")
    if vm is None:
        normales.append("ventilacion_mecanica / oxigenacion")
    else:
        k, cortes = ("pao2_fio2", [(100, 11), (float("inf"), 7)]) if vm == "si" else ("pao2", [(60, 5)])
        if c.get(k) is None:
            normales.append(k)
        else:
            det["oxigenacion"] = bajo(cortes)(c[k])
    return {"valor": "incompleto" if faltan else sum(det.values()), "faltan": faltan,
            "contados_como_normales": normales, "detalle": det}


def saps_3_mortalidad(puntos, region: str = "global") -> float | None:
    """Mortalidad hospitalaria esperada (%), con la ecuación global o la de América Central y del Sur."""
    if not isinstance(puntos, (int, float)):
        return None
    a, b, k = {"global": (-32.6659, 20.5958, 7.3068), "sudamerica": (-64.5990, 71.0599, 13.2322)}[region]
    logit = a + log(puntos + b) * k
    return round(100 * exp(logit) / (1 + exp(logit)), 1)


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
