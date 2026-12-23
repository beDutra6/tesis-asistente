"""Segunda mirada a los "no consta": antes de dar por perdido un dato, el programa lo busca en el texto ya anonimizado y dice
en qué páginas podría estar. No carga nada solo: el asistente lee esas páginas y decide."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from . import db
from .anonimizar import sin_tildes
from .diccionario import NO_CONSTA, cargar
from .vault import Rutas

REVISADO = "revisado:"      # nota de un no_consta que ya se confirmó mirando las páginas
_N = r"[^\n]{0,14}?\d"
# nombre de la variable -> cómo aparece en una historia (sin tildes, en minúsculas)
PISTAS = {
    "peso": rf"\bpeso\b[^a-z\n]{{0,12}}\d{{2,3}}|\b\d{{2,3}}([.,]\d)? ?kgs?\b(?! ?/)", "talla": rf"\btalla\b[^a-z\n]{{0,10}}\d",
    "bilirrubina": rf"\b(bilirrubina|bili|bt)\b{_N}", "diuresis_24h": rf"\bdiuresis\b[^\n]{{0,25}}?\d{{2,}}",
    "pam": rf"\b(pam|tam|presion arterial media)\b{_N}", "pas": rf"\b(pas|pa sistolica|pa)\b{_N}",
    "plaquetas": rf"\b(plaquetas|plaq|plt)\b{_N}", "creatinina": rf"\b(creatinin\w*|crea|cr)\b{_N}",
    "leucocitos": rf"\b(leucocitos|leuco|gb|glob\w* blancos)\b{_N}", "hemoglobina": rf"\b(hemoglobina|hb|hgb)\b{_N}",
    "inr": rf"\binr\b{_N}", "tp": rf"\b(tp|tiempo de protrombina)\b{_N}",
    "pao2": rf"\bp[ao]?o2\b{_N}", "fio2": rf"\bfio2\b{_N}", "pao2_fio2": r"\b(pafi|pao2/fio2|pa/fi)\b", "paco2": rf"\bp(a)?co2\b{_N}",
    "ph": r"\bph\b[^\n]{0,8}[67][.,]\d", "ph_arterial": r"\bph\b[^\n]{0,8}[67][.,]\d", "peep": rf"\bpeep\b{_N}",
    "temperatura": rf"\b(temperatura|temp|tax|t ax)\b{_N}", "fc": rf"\b(fc|frecuencia cardiaca)\b{_N}",
    "fr": rf"\b(fr|frecuencia respiratoria)\b{_N}", "glasgow": rf"\b(glasgow|gcs|scg|ecg)\b{_N}",
    "antiagregacion": r"\b(aas|aspirina|clopidogrel|ticagrelor|prasugrel|antiagrega\w*)\b",
    "anticoagulacion": r"\b(enoxaparina|clexane|hbpm|heparina|bemiparina|fondaparinux|warfarina|anticoagula\w*)\b",
    "tecnica": r"\b(tq?t|tqt|traqueo\w*)\b[^\n]{0,40}\b(percutanea|quirurgica)\b|\b(ciaglia|griggs|blue rhino)\b",
    "numero_intentos": r"\b(primer|segundo|unico|\d+) intentos?\b|\bunica puncion\b",
    "exito_primer_intento": r"\bprimer intento\b|\bunica puncion\b",
    "hallazgos_endoscopicos": r"\b(fbc|fibrobroncoscopia|broncoscopia|endoscopia por canula)\b",
    "duracion_min": r"\bduracion\b[^\n]{0,20}\d+ ?min|\bhora (de )?(comienzo|inicio|fin)\b",
    "consulta_orl_posterior": r"\b(orl|otorrino\w*)\b", "egreso_hospitalario": r"\balta (a )?domicilio\b|\balta hospitalaria\b",
    "fecha_iot": r"\b(iot|intubacion|se intuba|intubado)\b", "infeccion_cultivo": r"\b(cultivo|antibiograma|se aisla)\b",
}
_DETALLE = {"antiagregacion_detalle": "antiagregacion", "anticoagulacion_detalle": "anticoagulacion"}
# variables que valen solo en una ventana: el día de la TQT y el anterior, o el ingreso y el día siguiente
_VENTANA = {"sofa": ("pre_tqt.fecha_tqt", -1, 0), "pre_tqt": ("pre_tqt.fecha_tqt", -3, 0), "procedimiento": ("pre_tqt.fecha_tqt", 0, 2),
            "saps3": ("generales.fecha_ingreso_uci", 0, 1), "saps_3": ("generales.fecha_ingreso_uci", 0, 1),
            "apache_ii": ("generales.fecha_ingreso_uci", 0, 1)}
_SIN_VENTANA = {"antiagregacion", "tecnica", "fecha_iot", "numero_intentos", "exito_primer_intento"}
_DIURESIS = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})(?:\s*\[[^\]]*\])?\s+(\d{1,2}:\d\d)\s+DIURESIS\b[^\d\n]{0,20}\n?[^\d\n]{0,12}([\d.,]+)\s*(?:ml|cc)", re.I)


def _fecha(vals: dict, clave: str) -> date | None:
    try:
        return date.fromisoformat(vals[tuple(clave.split("."))]["valor"])
    except (KeyError, TypeError, ValueError):
        return None


def _nombra(texto: str, dias: list[date]) -> bool:
    return any(f"{d:%d/%m/%Y}" in texto or f"{d.day}/{d.month}/{d.year}" in texto for d in dias)


def _numero(t: str) -> float:
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):              # 1.650 mL
        return float(re.sub(r"[.,]", "", t))
    return float(t.replace(",", "."))


def diuresis_del_dia(paginas: list[tuple[int, str]], dia: date) -> dict | None:
    """Suma de lo anotado por turno en un día. Un registro repetido (mismo horario y volumen) cuenta una vez."""
    registros = {}
    for i, (n, t) in enumerate(paginas):
        propio = len(sin_tildes(t))
        # un registro puede quedar cortado entre dos páginas
        junto = sin_tildes(t) + "\n" + (sin_tildes(paginas[i + 1][1])[:120] if i + 1 < len(paginas) else "")
        for m in _DIURESIS.finditer(junto):
            if m.start() >= propio:
                break                                        # es de la página siguiente
            try:
                cuando = datetime.strptime(f"{m[1]} {m[2]}", "%d/%m/%Y %H:%M")
                ml = _numero(m[3].rstrip(".,"))
            except ValueError:
                continue
            if cuando.date() == dia and ml <= 5000:
                registros.setdefault((cuando, ml), n)
    if not registros:
        return None
    return {"dia": f"{dia:%d/%m/%Y}", "suma_mL": round(sum(ml for _, ml in registros)), "registros": len(registros),
            "de": f"{min(registros)[0]:%H:%M}", "a": f"{max(registros)[0]:%H:%M}",
            "paginas": sorted(set(registros.values()))}


def _de_uno(con, pid: str, variables, vals: dict | None = None) -> list[dict]:
    vals = vals if vals is not None else db.valores_de(con, pid)
    pendientes = [v for v in variables if v.tipo != "calculado" and (x := vals.get((v.bloque, v.nombre)))
                  and x["valor"] == NO_CONSTA and not (x["nota"] or "").lower().startswith(REVISADO)
                  and _DETALLE.get(v.nombre, v.nombre) in PISTAS]
    if not pendientes:
        return []
    paginas = [(f["pagina"], f["texto"]) for f in con.execute("SELECT pagina, texto FROM paginas WHERE paciente=? ORDER BY pagina", (pid,))]
    planas = [(n, sin_tildes(t).lower()) for n, t in paginas]
    tqt = _fecha(vals, "pre_tqt.fecha_tqt")
    out = []
    for v in pendientes:
        nombre = _DETALLE.get(v.nombre, v.nombre)
        ventana, dias = _VENTANA.get(v.bloque), None
        if ventana and nombre not in _SIN_VENTANA and (base := _fecha(vals, ventana[0])):
            dias = [base + timedelta(k) for k in range(ventana[1], ventana[2] + 1)]
        patron, donde, muestra = re.compile(PISTAS[nombre]), [], None
        for n, t in planas:
            if dias and not _nombra(t, dias):
                continue
            if m := patron.search(t):
                donde.append(n)
                muestra = muestra or re.sub(r"\s+", " ", t[max(0, m.start() - 30):m.end() + 40]).strip()
        if donde:
            item = {"variable": v.clave, "paginas": donde[:6], "menciones_en_paginas": len(donde), "ejemplo": muestra}
            if nombre == "diuresis_24h" and tqt:
                if suma := diuresis_del_dia(paginas, tqt - timedelta(1)):
                    item["suma_del_dia_anterior_a_la_tqt"] = suma
            out.append(item)
    return out


def revisar(r: Rutas, pid: str | None = None) -> dict:
    """Los "no consta" que podrían estar en la historia, de un paciente o el recuento de todos los completos."""
    from .servicio import _paciente, norm_id
    variables = cargar(r.diccionario).variables()
    con = db.conectar(r)
    try:
        if pid:
            pid = norm_id(pid)
            _paciente(con, pid)
            return {"paciente": pid, "podrian_estar": _de_uno(con, pid, variables),
                    "que_hacer": "Leé esas páginas. Si el dato está, cargalo con su página. Si no sirve, guardá no_consta con "
                                 f"nota '{REVISADO} por qué'."}
        res = {f["id"]: len(_de_uno(con, f["id"], variables))
               for f in con.execute("SELECT id FROM pacientes WHERE estado='completo' ORDER BY id").fetchall()}
        return {"pacientes_completos_con_no_consta_para_revisar": {k: n for k, n in res.items() if n}}
    finally:
        con.close()
