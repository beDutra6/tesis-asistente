"""Cómo se calculan SOFA, SOFA 2 y SAPS 3 en ESTE Vault. Por defecto, como en los artículos (calculos.py). Si el médico pide
otra cuenta, se guarda como reglas por componente y la calcula el programa: siempre igual y para todos los pacientes.

    sofa:
      faltantes: normal            # normal (0 puntos y se anota) | incompleto (no se da el puntaje)
      quitados: [neurologico]
      componentes:
        renal:
          descripcion: "con diálisis, 4 puntos"
          reglas:                  # vale la primera que se cumple; si ninguna, 0
            - {si: "sofa_2.dialisis == 'si' or creatinina >= 5", puntos: 4}
"""
from __future__ import annotations

import ast
import operator
import shutil
from datetime import datetime

import yaml

from . import calculos, db
from .diccionario import NO_CONSTA, Diccionario, cargar
from .vault import Rutas

PUNTAJES = {"sofa": "SOFA", "sofa_2": "SOFA 2", "saps_3": "SAPS 3"}
# bloques donde se busca un dato escrito sin su bloque
_BLOQUES = {"sofa": ("sofa", "sofa_2"), "sofa_2": ("sofa", "sofa_2"), "saps_3": ("saps_3",)}
COMPONENTES = {"sofa": ["respiratorio", "coagulacion", "higado", "cardiovascular", "neurologico", "renal"],
               "sofa_2": ["neurologico", "respiratorio", "cardiovascular", "higado", "renal", "hemostasia"],
               "saps_3": ["edad", "comorbilidades", "dias_internado_antes", "procedencia", "vasoactivos_antes",
                          "ingreso_programado", "situacion_quirurgica", "motivos", "sitio_de_cirugia",
                          "infeccion_nosocomial", "infeccion_respiratoria", "glasgow", "bilirrubina", "temperatura",
                          "creatinina", "fc", "leucocitos", "ph_arterial", "plaquetas", "pas", "oxigenacion"]}
# a qué componente pertenece cada dato que las cuentas por defecto anotan como faltante
_DE = {"PaO2/FiO2": "respiratorio", "soporte ventilatorio": "respiratorio", "ECMO": "respiratorio",
       "bilirrubina": "higado", "creatinina": "renal", "diuresis": "renal", "peso (para la diuresis)": "renal",
       "diálisis": "renal", "sedación": "neurologico", "Glasgow": "neurologico",
       "Glasgow previo a la sedación": "neurologico", "fármacos para delirio": "neurologico"}
_VASOACTIVOS = {"noradrenalina", "adrenalina", "dopamina", "dobutamina", "PAM", "otro vasopresor o inotrópico",
                "soporte circulatorio mecánico"}

POR_DEFECTO = {
    "sofa": """SOFA (Vincent 1996), con los peores valores de las 24 h previas a la TQT. Suma 6 componentes de 0 a 4:
- Respiratorio (PaO2/FiO2): <400: 1 · <300: 2 · <200 con soporte ventilatorio: 3 · <100 con soporte: 4
- Coagulación (plaquetas, x10^3/µL): <150: 1 · <100: 2 · <50: 3 · <20: 4
- Hígado (bilirrubina, mg/dL): desde 1,2: 1 · desde 2: 2 · desde 6: 3 · desde 12: 4
- Cardiovascular: PAM <70: 1 · dopamina hasta 5 o dobutamina: 2 · dopamina >5, o noradrenalina o adrenalina hasta 0,1: 3 ·
  dopamina >15, o noradrenalina o adrenalina >0,1: 4
- Neurológico (Glasgow): 13-14: 1 · 10-12: 2 · 6-9: 3 · <6: 4
- Renal: creatinina desde 1,2: 1 · desde 2: 2 · desde 3,5 o diuresis <500 mL/día: 3 · desde 5 o diuresis <200: 4""",
    "sofa_2": """SOFA 2 (Ranzani 2025), con los peores valores de las 24 h previas a la TQT. Suma 6 componentes de 0 a 4:
- Neurológico (Glasgow; si está sedado, el previo a la sedación): 13-14 o fármacos para delirio: 1 · 9-12: 2 · 6-8: 3 · 3-5: 4
- Respiratorio (PaO2/FiO2): hasta 300: 1 · hasta 225: 2 · hasta 150 con soporte ventilatorio: 3 · hasta 75 con soporte, o ECMO: 4
- Cardiovascular: PAM <70: 1 · noradrenalina + adrenalina hasta 0,2, u otro vasoactivo: 2 · hasta 0,4: 3 · más de 0,4 o
  soporte mecánico: 4. Un segundo vasoactivo suma 1. Dopamina sola: hasta 20: 2 · hasta 40: 3 · más de 40: 4
- Hígado (bilirrubina, mg/dL): >1,2: 1 · >3: 2 · >6: 3 · >12: 4
- Renal: creatinina >1,2: 1 · >2: 2 · >3,5: 3 · en diálisis o con criterios: 4. También puntúa la oliguria (1 a 3)
- Hemostasia (plaquetas, x10^3/µL): hasta 150: 1 · hasta 100: 2 · hasta 80: 3 · hasta 50: 4""",
    "saps_3": """SAPS 3 (Moreno 2005), con los datos del ingreso a UCI (hora anterior o posterior). Suma 16 puntos de base más:
- Edad: desde 40: 5 · 60: 9 · 70: 13 · 75: 15 · 80: 18
- Comorbilidades (se suman): tratamiento oncológico o inmunosupresor 3 · insuficiencia cardíaca NYHA IV 6 · cáncer
  hematológico 6 · cirrosis 8 · sida 8 · cáncer metastásico 11
- Días internado antes: desde 14: 6 · desde 28: 7. Procedencia: emergencia 5 · otra UCI 7 · sala u otro 8 · block quirúrgico 0
- Vasoactivos antes de UCI: 3. Ingreso no programado: 3. Sin cirugía: 5 · cirugía urgente: 6
- Motivos (se suman): arritmia -5 · convulsiones -4 (con las dos, solo -4) · shock hipovolémico, abdomen agudo u otro
  digestivo 3 · alteración de conciencia 4 · shock séptico, anafiláctico, mixto o indefinido 5 · falla hepática 6 · déficit
  focal 7 · pancreatitis grave 9 · efecto de masa 10
- Sitio de cirugía: trasplante -11 · trauma -8 · bypass coronario sin válvula -6 · neurocirugía por ACV 5
- Infección al ingreso: nosocomial 4 · respiratoria 5
- Glasgow: 7-12: 2 · 6: 7 · 5: 10 · 3-4: 15. PAS: <120: 3 · <70: 8 · <40: 11. FC: desde 120: 5 · desde 160: 7
- Temperatura <35: 7. pH hasta 7,25: 3. Leucocitos desde 15: 2. Plaquetas: <100: 5 · <50: 8 · <20: 13
- Bilirrubina: desde 2: 4 · desde 6: 5. Creatinina: desde 1,2: 2 · desde 2: 7 · desde 3,5: 8
- Oxigenación: con ventilación mecánica, PaO2/FiO2 <100: 11, si no 7; sin ventilación, PaO2 <60: 5
Con el total se calcula la mortalidad hospitalaria esperada (ecuación global y la de América Central y del Sur)."""}

_FALTA = {"saps_3": "sin edad, tipo de ingreso, situación quirúrgica o motivo no se da el puntaje; lo demás que falte "
                    "cuenta como normal (0 puntos) y queda anotado cuál."}


class ErrorCriterio(ValueError):
    pass


# ---------- condiciones: un subconjunto mínimo y seguro de expresiones ----------

_COMPARAR = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
             ast.Eq: operator.eq, ast.NotEq: operator.ne}
_CUENTAS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _arbol(cond: str) -> ast.expr:
    try:
        return ast.parse(str(cond).strip(), mode="eval").body
    except (SyntaxError, ValueError):
        raise ErrorCriterio(f"No se entiende la condición '{cond}'. Ejemplo: creatinina >= 5 or dialisis == 'si'") from None


def _variable(nodo, d: Diccionario, k: str):
    """El nombre solo se busca en los datos de ese puntaje (_BLOQUES); los demás van como bloque.variable."""
    if isinstance(nodo, ast.Name):
        claves = [f"{b}.{nodo.id}" for b in _BLOQUES[k]]
        nombre = nodo.id
    elif isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name):
        nombre = f"{nodo.value.id}.{nodo.attr}"
        claves = [nombre]
    else:
        return None
    v = next((d.por_clave[c] for c in claves if c in d.por_clave), None)
    if v is None:
        raise ErrorCriterio(f"No existe el dato '{nombre}'. Si hace falta uno nuevo, agregalo antes al diccionario.")
    if v.tipo == "calculado":
        raise ErrorCriterio(f"'{nombre}' es un resultado calculado: usá los datos de los que sale.")
    return v


def _revisar(nodo, d: Diccionario, k: str) -> str:
    """Valida la condición y devuelve su tipo: 'logico', 'numero', 'texto' o 'lista'."""
    v = _variable(nodo, d, k)
    if v is not None:
        return {"entero": "numero", "decimal": "numero", "lista": "lista"}.get(v.tipo, "texto")
    if isinstance(nodo, ast.Constant):
        if isinstance(nodo.value, bool) or not isinstance(nodo.value, (int, float, str)):
            raise ErrorCriterio("Solo se pueden usar números y textos.")
        return "texto" if isinstance(nodo.value, str) else "numero"
    if isinstance(nodo, ast.BoolOp):
        if any(_revisar(x, d, k) != "logico" for x in nodo.values):
            raise ErrorCriterio("A cada lado de 'and' y 'or' va una comparación completa.")
        return "logico"
    if isinstance(nodo, ast.UnaryOp) and isinstance(nodo.op, ast.Not):
        if _revisar(nodo.operand, d, k) != "logico":
            raise ErrorCriterio("Después de 'not' va una comparación.")
        return "logico"
    if isinstance(nodo, ast.UnaryOp) and isinstance(nodo.op, ast.USub) and _revisar(nodo.operand, d, k) == "numero":
        return "numero"
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _CUENTAS:
        if (_revisar(nodo.left, d, k), _revisar(nodo.right, d, k)) != ("numero", "numero"):
            raise ErrorCriterio("Las cuentas son solo entre números.")
        return "numero"
    if isinstance(nodo, ast.Compare):
        lados = [nodo.left, *nodo.comparators]
        tipos = [_revisar(x, d, k) for x in lados]
        for op, a, b, ta, tb in zip(nodo.ops, lados, lados[1:], tipos, tipos[1:]):
            if isinstance(op, ast.In):
                bien = (ta, tb) == ("texto", "lista") and isinstance(a, ast.Constant)
            elif isinstance(op, (ast.Eq, ast.NotEq)):
                bien = ta == tb and ta in ("numero", "texto")
            else:
                bien = type(op) in _COMPARAR and (ta, tb) == ("numero", "numero")
            if not bien:
                raise ErrorCriterio("La comparación mezcla cosas distintas (número con texto) o usa algo no permitido.")
            for x, otro in ((a, b), (b, a)):     # el texto tiene que ser una opción que exista
                v = _variable(otro, d, k) if isinstance(x, ast.Constant) and isinstance(x.value, str) else None
                opciones = (["si", "no"] if v.tipo == "estado" else v.valores) if v is not None else None
                if opciones and x.value not in opciones:
                    raise ErrorCriterio(f"'{x.value}' no es una opción de {v.nombre}. Opciones: {', '.join(opciones)}.")
        return "logico"
    raise ErrorCriterio("La condición usa algo que no está permitido: solo datos, números, comparaciones, and, or y not.")


def _evaluar(nodo, d: Diccionario, k: str, vals: dict, faltan: list[str]):
    """None = no se puede saber, porque falta un dato."""
    v = _variable(nodo, d, k)
    if v is not None:
        x = vals.get(v.clave)
        if x is None or x == NO_CONSTA:
            nombre = v.nombre.replace("_", " ")
            if nombre not in faltan:
                faltan.append(nombre)
            return None
        return x
    if isinstance(nodo, ast.Constant):
        return nodo.value
    if isinstance(nodo, ast.BoolOp):
        xs = [_evaluar(x, d, k, vals, faltan) for x in nodo.values]
        corta = isinstance(nodo.op, ast.Or)
        return corta if corta in xs else None if None in xs else not corta
    if isinstance(nodo, ast.UnaryOp):
        x = _evaluar(nodo.operand, d, k, vals, faltan)
        return None if x is None else not x if isinstance(nodo.op, ast.Not) else -x
    if isinstance(nodo, ast.BinOp):
        a, b = _evaluar(nodo.left, d, k, vals, faltan), _evaluar(nodo.right, d, k, vals, faltan)
        return None if a is None or b is None or (isinstance(nodo.op, ast.Div) and b == 0) else _CUENTAS[type(nodo.op)](a, b)
    xs = [_evaluar(x, d, k, vals, faltan) for x in (nodo.left, *nodo.comparators)]
    if None in xs:
        return None
    return all((a in b) if isinstance(op, ast.In) else _COMPARAR[type(op)](a, b) for op, a, b in zip(nodo.ops, xs, xs[1:]))


# ---------- guardado ----------

def _ruta(r: Rutas):
    return r.vault / "criterios_puntajes.yaml"


def leer(r: Rutas) -> dict:
    p = _ruta(r)
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


def _escribir(r: Rutas, datos: dict) -> None:
    p = _ruta(r)
    if p.exists():
        hist = r.vault / "historial"
        hist.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, hist / f"criterios_puntajes-{datetime.now():%Y%m%d-%H%M%S-%f}.yaml")
    p.write_text("# Criterio del médico para SOFA, SOFA 2 y SAPS 3. Lo que no figura acá se calcula como en el artículo.\n"
                 + yaml.safe_dump(datos, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8")


def _puntaje(texto: str) -> str:
    k = str(texto).strip().lower().replace(" ", "_").replace("-", "_")
    k = {"sofa2": "sofa_2", "saps3": "saps_3", "saps": "saps_3"}.get(k, k)
    if k not in PUNTAJES:
        raise ErrorCriterio("Solo se puede cambiar la cuenta de SOFA, SOFA 2 y SAPS 3.")
    return k


# ---------- cálculo ----------

def calcular(puntaje: str, vals: dict, crit: dict | None, d: Diccionario) -> dict:
    """vals: {'bloque.variable': valor} de un paciente. crit: criterio del médico para ese puntaje, o None."""
    bloque = lambda b: {k.split(".", 1)[1]: v for k, v in vals.items() if k.startswith(b + ".")}  # noqa: E731
    base = (calculos.saps_3(bloque("saps_3"), vals.get("generales.edad")) if puntaje == "saps_3"
            else calculos.sofa(bloque("sofa")) if puntaje == "sofa"
            else calculos.sofa_2(bloque("sofa"), bloque("sofa_2"), vals.get("generales.peso")))
    if not crit:
        return base
    det, propios, quitados = base["detalle"], crit.get("componentes") or {}, set(crit.get("quitados") or [])
    de = lambda n: (("oxigenacion" if n.startswith(("ventilacion", "pao2")) else n) if puntaje == "saps_3" else  # noqa: E731
                    "cardiovascular" if n in _VASOACTIVOS else COMPONENTES[puntaje][1 if puntaje == "sofa" else 5]
                    if n == "plaquetas" else _DE.get(n))
    sigue = lambda n: de(n) not in propios and de(n) not in quitados  # noqa: E731
    normales = [n for n in base["contados_como_normales"] if sigue(n)]
    obligatorios = [n for n in base["faltan"] if sigue(n)]
    for comp, c in propios.items():
        faltan: list[str] = []
        det[comp] = 0
        for regla in c["reglas"]:
            try:
                cumple = _evaluar(_arbol(regla["si"]), d, puntaje, vals, faltan)
            except ErrorCriterio:                # el médico quitó después ese dato del diccionario
                cumple = None
                faltan.append(f"un dato de {comp} que ya no está en el diccionario")
            if cumple is True:
                det[comp] = regla["puntos"]
                break
        normales += [n for n in faltan if n not in normales]
    for comp in quitados:
        det.pop(comp, None)
    total = sum(det.values())
    total = int(total) if float(total).is_integer() else total
    out = {"valor": "incompleto" if obligatorios else total, "faltan": obligatorios, "contados_como_normales": normales, "detalle": det,
           "criterio_del_medico": _resumen(crit)}
    if crit.get("faltantes") == "incompleto" and normales:
        out.update(valor="incompleto", faltan=obligatorios + normales, contados_como_normales=[])
    return out


def cambia_los_puntos(crit: dict | None) -> bool:
    """La mortalidad esperada solo vale para el SAPS 3 original: con otros puntos no se calcula."""
    return bool(crit and (crit.get("componentes") or crit.get("quitados")))


def _resumen(crit: dict) -> str:
    partes = [f"{k}: {c.get('descripcion') or 'reglas propias'}" for k, c in (crit.get("componentes") or {}).items()]
    if crit.get("quitados"):
        partes.append("no se cuenta: " + ", ".join(crit["quitados"]))
    if crit.get("faltantes") == "incompleto":
        partes.append("si falta un dato, no se da el puntaje")
    return "; ".join(partes)


# ---------- operaciones ----------

def explicar(r: Rutas, puntaje: str | None = None) -> str:
    datos, out = leer(r), []
    for k in [_puntaje(puntaje)] if puntaje else PUNTAJES:
        crit = datos.get(k)
        out.append(POR_DEFECTO[k])
        falt = (crit or {}).get("faltantes") == "incompleto"
        out.append("Si falta un dato: " + ("no se da el puntaje (criterio del médico)." if falt
                                           else _FALTA.get(k, "cuenta como normal (0 puntos) y queda anotado cuál.")))
        if not crit:
            out.append("Se usa así, sin cambios.\n")
            continue
        out.append(f"CAMBIOS DEL MÉDICO, que mandan sobre lo anterior en {PUNTAJES[k]}:")
        for comp, c in (crit.get("componentes") or {}).items():
            out.append(f"- {comp}: {c.get('descripcion') or ''}")
            out += [f"    {x['puntos']} puntos si {x['si']}" for x in c["reglas"]]
        if crit.get("quitados"):
            out.append("- No se cuenta: " + ", ".join(crit["quitados"]))
        if k == "saps_3" and cambia_los_puntos(crit):
            out.append("- La mortalidad esperada no se calcula: la ecuación solo vale para el SAPS 3 original.")
        out.append("")
    out.append("El médico ya confirmó cómo se calculan." if datos.get("confirmado")
               else "El médico todavía no confirmó cómo quiere calcularlos: explicáselo y preguntale.")
    return "\n".join(out)


def cambiar(r: Rutas, puntaje: str, componente: str | None = None, reglas: list[dict] | None = None,
            descripcion: str | None = None, quitar: bool = False, faltantes: str | None = None,
            volver_al_original: bool = False, aplicar: bool = False) -> dict:
    """Sin aplicar=True no guarda nada: devuelve cómo cambiaría cada paciente."""
    from . import previos
    k, d, datos = _puntaje(puntaje), cargar(r.diccionario), leer(r)
    antes = datos.get(k)
    crit = {"faltantes": (antes or {}).get("faltantes", "normal"), "quitados": list((antes or {}).get("quitados") or []),
            "componentes": dict((antes or {}).get("componentes") or {})}
    comp = str(componente).strip().lower().replace(" ", "_") if componente else None
    if (reglas is not None or quitar) and not comp:
        raise ErrorCriterio(f"Falta decir qué componente. Los de {PUNTAJES[k]}: {', '.join(COMPONENTES[k])}.")
    if comp == "base":
        raise ErrorCriterio("Los 16 puntos de base de SAPS 3 no se cambian.")
    if volver_al_original:
        if comp:
            crit["componentes"].pop(comp, None)
            crit["quitados"] = [x for x in crit["quitados"] if x != comp]
        else:
            crit = {"faltantes": "normal", "quitados": [], "componentes": {}}
    elif quitar:
        if comp not in COMPONENTES[k] and comp not in crit["componentes"]:
            raise ErrorCriterio(f"No existe ese componente. Los de {PUNTAJES[k]}: {', '.join(COMPONENTES[k])}.")
        crit["componentes"].pop(comp, None)
        if comp in COMPONENTES[k] and comp not in crit["quitados"]:
            crit["quitados"].append(comp)
    elif reglas is not None:
        if not reglas or not descripcion:
            raise ErrorCriterio("Hacen falta las reglas y la descripción en palabras del médico.")
        limpias = []
        for x in reglas:
            if not isinstance(x, dict) or set(x) != {"si", "puntos"}:
                raise ErrorCriterio("Cada regla lleva 'si' (la condición) y 'puntos'.")
            if isinstance(x["puntos"], bool) or not isinstance(x["puntos"], (int, float)) or not -20 <= x["puntos"] <= 20:
                raise ErrorCriterio("Los puntos tienen que ser un número.")
            if _revisar(_arbol(x["si"]), d, k) != "logico":
                raise ErrorCriterio(f"'{x['si']}' no es una comparación.")
            limpias.append({"si": str(x["si"]).strip(), "puntos": x["puntos"]})
        crit["componentes"][comp] = {"descripcion": descripcion.strip(), "reglas": limpias}
        crit["quitados"] = [x for x in crit["quitados"] if x != comp]
    elif faltantes is None:
        raise ErrorCriterio("No se indicó ningún cambio.")
    if faltantes is not None:
        if faltantes not in ("normal", "incompleto"):
            raise ErrorCriterio("faltantes: 'normal' o 'incompleto'.")
        crit["faltantes"] = faltantes
    nuevo = crit if crit["componentes"] or crit["quitados"] or crit["faltantes"] != "normal" else None

    con = db.conectar(r)
    try:
        ids = [f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        cambian, igual, fijos = {}, 0, []
        for p in ids:
            vals = db.valores_de(con, p)
            if previos.es_fijo(vals.get((k, k))):
                fijos.append(p)
                continue
            v = valores(vals)
            a, b = calcular(k, v, antes, d)["valor"], calcular(k, v, nuevo, d)["valor"]
            if a == b:
                igual += 1
            else:
                cambian[p] = {"antes": a, "ahora": b}
    finally:
        con.close()
    res = {"puntaje": PUNTAJES[k], "criterio": _resumen(nuevo) if nuevo else "el del artículo, sin cambios",
           "pacientes_que_cambian": cambian, "pacientes_iguales": igual, "guardado": bool(aplicar)}
    if fijos:
        res["no_cambian_porque_el_medico_los_dejo"] = fijos
    if reglas is not None and comp not in COMPONENTES[k]:
        res["componente_nuevo"] = f"'{comp}' no es uno de los originales: se suma a ellos, no reemplaza a ninguno."
    if k == "saps_3" and cambia_los_puntos(nuevo):
        res["mortalidad_esperada"] = "deja de calcularse: la ecuación solo vale para el SAPS 3 original. Avisale."
    if not aplicar:
        res["que_hacer"] = "Mostrale al médico la cuenta y el antes y después. Si está de acuerdo, repetí con aplicar=True."
        return res
    datos.pop(k, None)
    if nuevo:
        datos[k] = nuevo
    datos["confirmado"] = True
    _escribir(r, datos)
    from . import servicio
    from .bitacora import auto
    servicio.calcular(r, recalcular={k})
    auto(r, f"Cuenta de {PUNTAJES[k]}: {res['criterio']}", ambito="datos", tipo="decision")
    return res


def anotar(r: Rutas, **cosas) -> None:
    datos = leer(r)
    if any(datos.get(k) != v for k, v in cosas.items()):
        _escribir(r, {**datos, **cosas})


def confirmar(r: Rutas) -> str:
    anotar(r, confirmado=True)
    return "Listo: el médico confirmó cómo se calculan SOFA, SOFA 2 y SAPS 3."


def valores(vals: dict) -> dict:
    """De db.valores_de a {'bloque.variable': valor}, sin los calculados."""
    return {f"{b}.{v}": x["valor"] for (b, v), x in vals.items() if x["pagina"] != "calculado"}


def aviso(r: Rutas) -> str | None:
    """Recordatorio para el asistente mientras el médico no haya dicho cómo quiere las cuentas."""
    if leer(r).get("confirmado"):
        return None
    return ("Contale al médico en pocas líneas cómo se calculan SOFA, SOFA 2 y SAPS 3 (ver_calculo_puntajes) y preguntale "
            "si los quiere así. Si no: '¿Me explicás cómo querés calcular el SOFA, el SOFA 2 o el SAPS 3?'. Si no lo tiene claro, guialo vos en la charla. Skill puntajes.")
