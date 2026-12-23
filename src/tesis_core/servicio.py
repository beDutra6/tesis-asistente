"""Operaciones del Vault. Las usan el CLI y el servidor MCP, así ambos se comportan igual.

Todas devuelven texto o estructuras simples, nunca datos de la carpeta privada.
"""
from __future__ import annotations

import json
import re
import sqlite3

from . import calculos, criterios, db, previos
from .anonimizar import sin_tildes
from .diccionario import NO_CONSTA, cargar, validar
from .tiempos import anotar
from .vault import Rutas

MAX_PAGINAS_LECTURA = 25
MARCA_MANUAL = "Corregido a mano en la pantalla"

SECCIONES = {
    "ingreso": ["ingreso"],
    "TQT": ["traqueostom", "tqt"],
    "FBC": ["fibrobroncosc", "broncoscop", "fbc"],
    "procedimiento": ["descripcion operatoria", "acto quirurgico", "parte operatorio", "procedimiento"],
    "laboratorio": ["hemograma", "plaquetas", "creatinina", "gasometria", "pao2", "inr"],
    "ventilacion": ["peep", "fio2", "ventilacion mecanica", "asistencia ventilatoria"],
    "ORL": ["otorrino", "orl"],
    "egreso": ["egreso", "alta de uci", "fallec", "obito"],
}


class ErrorTesis(Exception):
    pass


def norm_id(pid: str) -> str:
    d = re.sub(r"\D", "", str(pid))
    if not d:
        raise ErrorTesis(f"Identificador de paciente inválido: {pid}")
    return f"{int(d):03d}"


def _origen(pagina: str, prefijo: str) -> str:
    """'12' -> 'p12'; 'planilla' y 'manual' no son páginas."""
    return prefijo + pagina if pagina[:1].isdigit() else pagina


def _paciente(con, pid: str) -> sqlite3.Row:
    fila = con.execute("SELECT * FROM pacientes WHERE id=?", (pid,)).fetchone()
    if not fila:
        raise ErrorTesis(f"No existe el Paciente {pid}.")
    return fila


# ---------- lectura ----------

def pacientes(r: Rutas, estado: str | None = None) -> list[dict]:
    con = db.conectar(r)
    try:
        q = "SELECT p.*, (SELECT count(*) FROM valores v WHERE v.paciente=p.id) AS variables FROM pacientes p"
        filas = con.execute(q + (" WHERE estado=?" if estado else "") + " ORDER BY id",
                            (estado,) if estado else ()).fetchall()
        return [dict(f) for f in filas]
    finally:
        con.close()


def mapa(r: Rutas, pid: str) -> str:
    """Índice de páginas: primera línea y secciones detectadas. Para no leer las 600 páginas a ciegas."""
    pid = norm_id(pid)
    con = db.conectar(r)
    try:
        _paciente(con, pid)
        anotar(con, pid, "mapa")
        filas = con.execute("SELECT pagina, texto FROM paginas WHERE paciente=? ORDER BY pagina", (pid,)).fetchall()
        # líneas de encabezado/pie que se repiten en la mayoría de las páginas: no aportan al índice
        from collections import Counter
        conteo = Counter(l.strip() for f in filas for l in set(f["texto"].splitlines()) if l.strip())
        repetidas = {l for l, n in conteo.items() if len(filas) > 2 and n > len(filas) / 2}
        lineas = [f"Paciente {pid} — mapa de páginas"]
        for f in filas:
            cuerpo = [l.strip() for l in f["texto"].splitlines()
                      if l.strip() and l.strip() not in repetidas and not l.startswith("[Día 0 =")]
            plano = sin_tildes("\n".join(cuerpo)).lower()
            marcas = [s for s, claves in SECCIONES.items()
                      if any(re.search(rf"(?<![a-z]){re.escape(c)}", plano) for c in claves)]
            primera = cuerpo[0] if cuerpo else ""
            lineas.append(f"p{f['pagina']:>4} | {primera[:70]:<70} | {', '.join(marcas)}")
        return "\n".join(lineas)
    finally:
        con.close()


def leer(r: Rutas, pid: str, desde: int, hasta: int | None = None) -> str:
    pid = norm_id(pid)
    hasta = hasta or desde
    if hasta < desde:
        desde, hasta = hasta, desde
    recortado = hasta - desde + 1 > MAX_PAGINAS_LECTURA
    hasta = min(hasta, desde + MAX_PAGINAS_LECTURA - 1)
    con = db.conectar(r)
    try:
        total = _paciente(con, pid)["paginas"]
        anotar(con, pid, "leer")
        filas = con.execute("SELECT pagina, texto FROM paginas WHERE paciente=? AND pagina BETWEEN ? AND ? "
                            "ORDER BY pagina", (pid, desde, hasta)).fetchall()
        partes = [f"=== Paciente {pid} · página {f['pagina']} de {total} ===\n{f['texto'].strip()}" for f in filas]
        if recortado:
            partes.append(f"[Se muestran como máximo {MAX_PAGINAS_LECTURA} páginas por lectura. Seguí desde la {hasta + 1}.]")
        return "\n\n".join(partes) or "Sin páginas en ese rango."
    finally:
        con.close()


def buscar(r: Rutas, consulta: str, pid: str | None = None, limite: int = 20) -> str:
    con = db.conectar(r)
    try:
        q = sin_tildes(consulta)
        # palabras sueltas -> búsqueda por prefijo (traqueo* encuentra traqueostomía)
        if not re.search(r'["*()]|\b(AND|OR|NOT|NEAR)\b', q):
            q = " ".join(f"{t}*" for t in re.findall(r"\w+", q))
        sql = ("SELECT paciente, pagina, snippet(paginas_fts, 0, '«', '»', ' … ', 16) AS frag "
               "FROM paginas_fts WHERE paginas_fts MATCH ?")
        args: list = [q]
        if pid:
            sql += " AND paciente=?"
            args.append(norm_id(pid))
            anotar(con, norm_id(pid), "buscar")
        sql += " ORDER BY paciente, pagina LIMIT ?"
        args.append(int(limite))
        try:
            filas = con.execute(sql, args).fetchall()
        except sqlite3.OperationalError as e:
            raise ErrorTesis(f"Búsqueda inválida: {e}") from None
        if not filas:
            return "Sin resultados."
        return "\n".join(f"Paciente {f['paciente']} · p{f['pagina']}: {f['frag'].replace(chr(10), ' ')}" for f in filas)
    finally:
        con.close()


def diccionario(r: Rutas, bloque: str | None = None) -> str:
    d = cargar(r.diccionario)
    out = ["REGLAS:"] + [f"- {x}" for x in d.reglas]
    for b in d.bloques:
        if bloque and b["id"] != bloque:
            continue
        out.append(f"\n## {b['id']} — {b['titulo']}")
        for v in b["variables"]:
            det = [v.tipo]
            if v.unidad:
                det.append(v.unidad)
            if v.rango:
                det.append(f"rango {v.rango[0]}–{v.rango[1]}")
            if v.valores:
                det.append("valores: " + " | ".join(v.valores))
            if v.tipo == "estado":
                det.append("si | no | no_consta")
            linea = f"- {v.clave}: {'; '.join(det)}"
            if v.nota:
                linea += f"  ({v.nota})"
            out.append(linea)
    return "\n".join(out)


def ver(r: Rutas, pid: str) -> str:
    pid = norm_id(pid)
    d = cargar(r.diccionario)
    con = db.conectar(r)
    try:
        p = _paciente(con, pid)
        vals = db.valores_de(con, pid)
        from .paraclinicas import otras_tqt
        tqts = otras_tqt(con).get(pid, {})
    finally:
        con.close()
    out = [f"Paciente {pid} — estado: {p['estado']} · anonimización: {p['anonimizacion']} · {p['paginas']} páginas"]
    if p["nota"]:
        out.append(f"Nota: {p['nota']}")
    faltan = []
    for b in d.bloques:
        out.append(f"\n## {b['titulo']}")
        for v in b["variables"]:
            x = vals.get((v.bloque, v.nombre))
            if x is None:
                if v.tipo != "calculado":
                    faltan.append(v.clave)
                out.append(f"- {v.nombre}: —")
            else:
                val = x["valor"]
                if isinstance(val, list):
                    val = ", ".join(val)
                if isinstance(val, dict):  # puntaje calculado
                    val = (f"{val.get('valor')}" + (f" (faltan: {', '.join(val['faltan'])})" if val.get("faltan") else "")
                           + (f" (contados como normales: {', '.join(val['contados_como_normales'])})"
                              if val.get("contados_como_normales") else "")
                           + (f" (no se recalcula: {val['fijo']})" if val.get("fijo") else ""))
                origen = f" [{_origen(x['pagina'], 'p')}]" if x["pagina"] and x["pagina"] != "calculado" else ""
                nota = f" — {x['nota']}" if x["nota"] else ""
                out.append(f"- {v.nombre}: {val}{origen}{nota}")
    if tqts:
        out.append("\n## Paraclínica de cada TQT (planilla del médico)")
        for n, x in tqts.items():
            out.append(f"- TQT nº {n} ({x['fecha'] or 'sin fecha'}): "
                       + ", ".join(f"{k} {v:g}" for k, v in x.items() if k != "fecha"))
    out.append(f"\nSin cargar ({len(faltan)}): {', '.join(faltan) if faltan else 'ninguna'}")
    return "\n".join(out)


def _buscar_variables(d, pedidas: list[str]) -> tuple[list, list[str]]:
    """Acepta 'bloque.variable', el nombre solo ('edad') o parte del nombre ('apache'). Devuelve las variables
    encontradas (en el orden pedido) y las que no se encontraron."""
    todas = d.variables()
    elegidas, no = [], []
    for q in pedidas:
        qn = sin_tildes(q).strip().lower().replace(" ", "_")
        if not qn:
            continue
        exactas = [v for v in todas if qn in (v.clave, v.nombre)]
        parciales = exactas or [v for v in todas if qn in v.clave]
        if not parciales:
            no.append(q)
        for v in parciales:
            if v not in elegidas:
                elegidas.append(v)
    return elegidas, no


def tabla(r: Rutas, pacientes: list[str] | str | None, variables: list[str] | str, con_pagina: bool = False) -> str:
    """Tabla markdown compacta: una fila por paciente, una columna por variable. pacientes=None o 'todos'."""
    d = cargar(r.diccionario)
    if isinstance(variables, str):
        variables = re.split(r"[,;]\s*", variables)
    vs, no = _buscar_variables(d, variables)
    if not vs:
        raise ErrorTesis(f"No encontré esas variables en el diccionario: {', '.join(no)}.")
    con = db.conectar(r)
    try:
        if pacientes in (None, "", "todos") or pacientes == ["todos"]:
            ids = [f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        else:
            if isinstance(pacientes, str):
                pacientes = re.split(r"[,;\s]+", pacientes)
            ids = [norm_id(p) for p in pacientes if str(p).strip()]
            for p in ids:
                _paciente(con, p)
        vals = {p: db.valores_de(con, p) for p in ids}
    finally:
        con.close()

    def celda(x):
        if x is None:
            return "—"
        v = x["valor"]
        if isinstance(v, dict):
            v = v.get("valor")
        if isinstance(v, list):
            v = ", ".join(v)
        v = {NO_CONSTA: "s/d", "si": "Sí", "no": "No"}.get(v, v) if isinstance(v, str) else v
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        txt = str(v).replace("|", "/").replace("\n", " ")
        if con_pagina and x.get("pagina") and x["pagina"] != "calculado":
            txt += f" ({_origen(x['pagina'], 'p. ')})"
        return txt

    repetidos = {v.nombre for v in vs if sum(w.nombre == v.nombre for w in vs) > 1}

    def titulo(v):
        nombre = f"{v.nombre} [{v.bloque}]" if v.nombre in repetidos else v.nombre
        return nombre + (f" ({v.unidad})" if v.unidad and v.tipo in ("entero", "decimal", "calculado") else "")

    out = ["| Paciente | " + " | ".join(titulo(v) for v in vs) + " |",
           "|---|" + "---|" * len(vs)]
    for p in ids:
        out.append(f"| {p} | " + " | ".join(celda(vals[p].get((v.bloque, v.nombre))) for v in vs) + " |")
    crit = criterios.leer(r)
    for k, titulo_puntaje in criterios.PUNTAJES.items():
        if crit.get(k) and any(v.clave == f"{k}.{k}" for v in vs):
            out.append(f"\n{titulo_puntaje} con el criterio del médico ({criterios._resumen(crit[k])}).")
    if no:
        out.append(f"\nNo encontradas: {', '.join(no)}")
    return "\n".join(out)


# ---------- escritura ----------

def guardar(r: Rutas, pid: str, datos: dict, reemplazar: bool = True) -> dict:
    """datos: {"bloque.variable": {"valor": x, "pagina": "12", "nota": "..."}}  (o {"bloque.variable": x} para no_consta)
    Guarda lo válido y devuelve los errores para corregir. Con reemplazar=False no cambia lo que ya tenía un paciente
    completo ni lo corregido a mano (salvo lo que vino de la planilla)."""
    pid = norm_id(pid)
    d = cargar(r.diccionario)
    ok, errores, conservadas, distintas = [], {}, [], {}
    con = db.conectar(r)
    try:
        completo = _paciente(con, pid)["estado"] == "completo"
        antes = db.valores_de(con, pid)
        for clave, entrada in datos.items():
            v = d.por_clave.get(clave)
            if v is None:
                errores[clave] = "Variable desconocida. Usá la forma bloque.variable del diccionario."
                continue
            if not isinstance(entrada, dict):
                entrada = {"valor": entrada}
            try:
                valor = validar(v, entrada.get("valor"))
            except ValueError as e:
                errores[clave] = str(e)
                continue
            pagina = entrada.get("pagina")
            pagina = None if pagina in (None, "") else str(pagina)
            if valor != NO_CONSTA and not pagina:
                errores[clave] = "Falta 'pagina' de origen (obligatoria salvo para no_consta)."
                continue
            if valor == NO_CONSTA and not pagina and (antes.get((v.bloque, v.nombre)) or {}).get("pagina") == "planilla":
                conservadas.append(clave)  # no está en la historia, pero sí en la planilla del médico
                continue
            x = antes.get((v.bloque, v.nombre))
            if not reemplazar and x and x["valor"] not in (NO_CONSTA, valor) and (
                    MARCA_MANUAL in (x["nota"] or "") or completo and x["pagina"] != "planilla"):
                distintas[clave] = {"cargado": x["valor"], "pagina": x["pagina"], "nuevo": valor, "pagina_nueva": pagina,
                                    **({"corregido_a_mano": True} if MARCA_MANUAL in (x["nota"] or "") else {})}
                continue
            db.guardar_valor(con, pid, v.bloque, v.nombre, valor, pagina, entrada.get("nota"))
            ok.append(clave)
        if ok:
            con.execute("UPDATE pacientes SET estado='en_proceso' WHERE id=? AND estado='pendiente'", (pid,))
            anotar(con, pid, "guardar")
        con.commit()
    finally:
        con.close()
    res = {"guardadas": len(ok), "errores": errores}
    if conservadas:
        res["se_conserva_el_valor_de_la_planilla"] = conservadas
    if distintas:
        res["ya_cargadas_con_otro_valor"] = distintas
        res["que_hacer"] = "No se cambiaron. Mostrale al médico los dos valores y preguntale cuál vale."
    return res


def marcar(r: Rutas, pid: str, estado: str, nota: str | None = None) -> str:
    pid = norm_id(pid)
    if estado not in ("pendiente", "en_proceso", "completo"):
        raise ErrorTesis("Estado: pendiente | en_proceso | completo")
    con = db.conectar(r)
    try:
        antes = _paciente(con, pid)["estado"]
        if antes != "completo":
            anotar(con, pid, estado)
        if estado == "completo" and antes != "completo":
            from .revision import REVISADO, _de_uno
            if quedan := _de_uno(con, pid, cargar(r.diccionario).variables()):
                con.execute("UPDATE pacientes SET estado='en_proceso', nota=COALESCE(?, nota) WHERE id=?", (nota, pid))
                con.commit()
                return (f"Paciente {pid}: todavía no quedó completo. Estos datos figuran como no_consta, pero la historia los "
                        f"menciona: {json.dumps(quedan, ensure_ascii=False)}. Leé esas páginas vos, sin preguntarle al médico: si "
                        f"el dato está, cargalo; si no sirve, guardá no_consta con nota '{REVISADO} por qué'. Después marcalo "
                        "completo de nuevo.")
        con.execute("UPDATE pacientes SET estado=?, nota=COALESCE(?, nota) WHERE id=?", (estado, nota, pid))
        con.commit()
    finally:
        con.close()
    duda = None
    if estado == "completo":
        duda = calcular(r, pid, recalcular=False)[0].get("a_confirmar")
        from .bitacora import auto
        auto(r, f"Paciente {pid} extraído completo" + (f" (nota: {nota})" if nota else ""), "extraccion", "avance")
    return f"Paciente {pid}: {estado}" + (f". Ya tenía puntajes y ahora dan distinto: {json.dumps(duda, ensure_ascii=False)}. "
                                          "Quedaron los que tenía; preguntale al médico si los deja o los recalcula."
                                          if duda else "")


def sin_extraer(vals: dict) -> bool:
    """No tiene nada leído de la historia, ni un puntaje que haya cargado o dejado el médico."""
    return all(x["pagina"] == "calculado" and not previos.es_fijo(x) for x in vals.values())


def puntajes_de(d, crit: dict, vals: dict) -> dict:
    """Los puntajes y cocientes de un paciente según sus datos, sin guardar nada: {(bloque, variable): resultado}."""
    bloque = lambda b: {k[1]: x["valor"] for k, x in vals.items()  # noqa: E731
                        if k[0] == b and x["pagina"] != "calculado"}
    gen, pre, calc = bloque("generales"), bloque("pre_tqt"), {}
    # si el médico sacó sus componentes del diccionario, no hay nada que calcular
    if {"apache_ii.apache_ii", "apache_ii.glasgow"} <= d.por_clave.keys():
        calc[("apache_ii", "apache_ii")] = calculos.apache_ii(bloque("apache_ii"), gen.get("edad"))
    for k in criterios.PUNTAJES:
        if f"{k}.{k}" in d.por_clave:
            calc[(k, k)] = criterios.calcular(k, criterios.valores(vals), crit.get(k), d)
    if "pre_tqt.pafi" in d.por_clave:
        calc[("pre_tqt", "pafi")] = calculos.pafi(pre.get("pao2"), pre.get("fio2"))
    if "generales.imc" in d.por_clave:
        calc[("generales", "imc")] = calculos.imc(gen.get("peso"), gen.get("talla"))
    return calc


def calcular(r: Rutas, pid: str | None = None, recalcular: bool | set[str] = True) -> list[dict]:
    """recalcular: si un paciente ya completo tiene un puntaje y ahora da otro, ¿se reemplaza? True, False o cuáles. Los que
    no, quedan como estaban y van en 'a_confirmar'. Los que el médico pidió dejar no se tocan nunca."""
    d = cargar(r.diccionario)
    crit = criterios.leer(r)
    con = db.conectar(r)
    try:
        estados = {f["id"]: f["estado"] for f in con.execute("SELECT id, estado FROM pacientes ORDER BY id")}
        res = []
        for p in [norm_id(pid)] if pid else list(estados):
            vals = db.valores_de(con, p)
            if sin_extraer(vals):                # sin nada extraído no hay puntaje: un 0 no es un dato
                con.execute("DELETE FROM valores WHERE paciente=?", (p,))
                res.append({"paciente": p, "sin_datos": True})
                continue
            calc, duda, fijos = puntajes_de(d, crit, vals), {}, []
            for k in previos.PUNTAJES:
                nuevo, x = calc.get((k, k)), vals.get((k, k))
                if nuevo is None:
                    if x and x["pagina"] == "calculado" and not previos.es_fijo(x) and previos.numero(x) is None:
                        con.execute("DELETE FROM valores WHERE paciente=? AND bloque=? AND variable=?", (p, k, k))  # un "incompleto" viejo
                    continue
                if previos.es_fijo(x):
                    fijos.append(k)
                elif not (recalcular is True or recalcular and k in recalcular) and previos.en_duda(x, nuevo["valor"]):
                    duda[k] = {"tiene": previos.numero(x), "daria_ahora": nuevo["valor"]}
                else:
                    if estados.get(p) != "completo":
                        nuevo["parcial"] = True
                    continue
                calc[(k, k)] = x["valor"] if isinstance(x["valor"], dict) else {"valor": x["valor"]}
            for var, region in (("saps_3_mortalidad", "global"), ("saps_3_mortalidad_sudamerica", "sudamerica")):
                if f"saps_3.{var}" in d.por_clave and ("saps_3", "saps_3") in calc:
                    calc[("saps_3", var)] = (None if criterios.cambia_los_puntos(crit.get("saps_3"))
                                             else calculos.saps_3_mortalidad(calc[("saps_3", "saps_3")]["valor"], region))
            for (b, var), valor in calc.items():
                x = vals.get((b, var))
                if b == var and (b in duda or b in fijos) or x and x["pagina"] != "calculado" and x["valor"] != NO_CONSTA:
                    continue
                db.guardar_valor(con, p, b, var, NO_CONSTA if valor is None else valor, "calculado", None)
            res.append({"paciente": p, **{k: calc.get((k, k), {}).get("valor") for k in ("apache_ii", "saps_3", "sofa", "sofa_2")},
                        "pafi": calc.get(("pre_tqt", "pafi")), "imc": calc.get(("generales", "imc")),
                        **({"a_confirmar": duda} if duda else {}), **({"se_dejaron_como_estaban": fijos} if fijos else {})})
        con.commit()
        return res
    finally:
        con.close()


# ---------- calidad, consulta y exportación ----------

def reporte(r: Rutas) -> str:
    d = cargar(r.diccionario)
    cargables = [v for v in d.variables() if v.tipo != "calculado"]
    con = db.conectar(r)
    try:
        filas = con.execute("SELECT * FROM pacientes ORDER BY id").fetchall()
        out = [f"{'Paciente':<9} {'estado':<11} {'anonim.':<14} {'cargadas':>9} {'no_consta':>9}  APACHE II  SAPS 3      SOFA  SOFA 2"]
        for p in filas:
            vals = db.valores_de(con, p["id"])
            cargadas = sum(1 for v in cargables if (v.bloque, v.nombre) in vals)
            nc = sum(1 for v in cargables if vals.get((v.bloque, v.nombre), {}).get("valor") == NO_CONSTA)
            pun = [vals.get((k, k), {}).get("valor") or {} for k in ("apache_ii", "saps_3", "sofa", "sofa_2")]
            ap, s3, so, s2 = (str(x.get("valor", "—") if isinstance(x, dict) else x) for x in pun)
            out.append(f"{p['id']:<9} {p['estado']:<11} {p['anonimizacion']:<14} "
                       f"{cargadas:>4}/{len(cargables):<4} {nc:>9}  {ap:<10} {s3:<11} {so:<5} {s2}")
        n = len(filas)
        out.append(f"\nTotal: {n} pacientes · completos: {sum(p['estado'] == 'completo' for p in filas)} · "
                   f"con aviso de datos o sin texto: {sum(p['anonimizacion'] != 'ok' for p in filas)}")
        return "\n".join(out)
    finally:
        con.close()


_SQL_PROHIBIDO = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum)\b", re.I)


def consultar(r: Rutas, sql: str, limite: int = 200) -> str:
    """SQL de solo lectura. Tablas: pacientes, paginas, valores y la vista 'datos'."""
    if _SQL_PROHIBIDO.search(sql) or ";" in sql.strip().rstrip(";"):
        raise ErrorTesis("Solo se permiten consultas SELECT de una sentencia.")
    db.conectar(r).close()
    con = sqlite3.connect(f"file:{r.db}?mode=ro", uri=True)
    try:
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description or []]
        filas = cur.fetchmany(limite + 1)
    except sqlite3.Error as e:
        raise ErrorTesis(f"Error SQL: {e}") from None
    finally:
        con.close()
    mas = len(filas) > limite
    filas = filas[:limite]
    salida = [" | ".join(cols)] + [" | ".join("" if x is None else str(x) for x in f) for f in filas]
    if mas:
        salida.append(f"[recortado a {limite} filas]")
    return "\n".join(salida)


def exportar(r: Rutas) -> list[str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    d = cargar(r.diccionario)
    variables = d.variables()
    con = db.conectar(r)
    try:
        ps = [f["id"] for f in con.execute("SELECT id FROM pacientes ORDER BY id")]
        todos = {p: db.valores_de(con, p) for p in ps}
        for p, x in todos.items():               # puntajes de un paciente sin extraer (los dejaba hasta la 0.5.3)
            if sin_extraer(x):
                todos[p] = {}
        info = {f["id"]: dict(f) for f in con.execute("SELECT * FROM pacientes")}
        filas_planilla = [tuple(f) for f in con.execute(
            "SELECT paciente, momento, numero, fecha, examen, valor FROM paraclinicas ORDER BY 1, 2, 3, 5")]
    finally:
        con.close()

    def plano(x):
        if x is None:
            return None
        v = x["valor"]
        if isinstance(v, dict):
            return v.get("valor")
        if isinstance(v, list):
            return ", ".join(v)
        return v

    from datetime import date
    fechas = {v.clave for v in variables if v.tipo == "fecha"}

    def celda(var, x):
        val = plano(x)
        if var.clave in fechas and isinstance(val, str) and val != "no_consta":
            try:
                return date.fromisoformat(val)  # en Excel queda como fecha real
            except ValueError:
                pass
        return val

    wb = Workbook()
    hoja = wb.active
    hoja.title = "datos"
    hoja.append(["paciente"] + [v.clave for v in variables])
    origen = wb.create_sheet("origen_pagina")
    origen.append(["paciente"] + [v.clave for v in variables])
    for p in ps:
        hoja.append([f"Paciente {p}"] + [celda(v, todos[p].get((v.bloque, v.nombre))) for v in variables])
        origen.append([f"Paciente {p}"] + [(todos[p].get((v.bloque, v.nombre)) or {}).get("pagina")
                                           for v in variables])
    dic = wb.create_sheet("diccionario")
    dic.append(["variable", "bloque", "tipo", "unidad", "valores", "nota"])
    for v in variables:
        dic.append([v.clave, v.bloque, v.tipo, v.unidad, " | ".join(v.valores), v.nota])
    cal = wb.create_sheet("calidad")
    cal.append(["paciente", "estado", "anonimizacion", "paginas", "nota"])
    for p in ps:
        cal.append([f"Paciente {p}", info[p]["estado"], info[p]["anonimizacion"], info[p]["paginas"], info[p]["nota"]])
    if filas_planilla:  # una fila por paciente y momento: acá están todas las TQT, no solo la usada en 'datos'
        examenes = list(dict.fromkeys(f[4] for f in filas_planilla))
        pc = wb.create_sheet("paraclinicas")
        pc.append(["paciente", "momento", "numero_tqt", "fecha"] + examenes)
        juntas: dict = {}
        for p, m, n, f, ex, val in filas_planilla:
            juntas.setdefault((p, m, n, f), {})[ex] = val
        for (p, m, n, f), v in juntas.items():
            pc.append([f"Paciente {p}", m, n or None, date.fromisoformat(f) if f else None] + [v.get(e) for e in examenes])
    for ws in wb.worksheets:
        for c in ws[1]:
            c.font = Font(bold=True)
        ws.freeze_panes = "B2"
    r.exportes.mkdir(parents=True, exist_ok=True)
    xlsx = r.exportes / "dataset.xlsx"
    wb.save(xlsx)

    archivos = [str(xlsx)]
    carpeta = r.exportes / "resumenes"
    carpeta.mkdir(exist_ok=True)
    for p in ps:
        ruta = carpeta / f"Paciente_{p}.md"
        ruta.write_text(ver(r, p), encoding="utf-8")
        archivos.append(str(ruta))
    (r.exportes / "dataset.json").write_text(
        json.dumps({f"Paciente {p}": {v.clave: plano(todos[p].get((v.bloque, v.nombre))) for v in variables}
                    for p in ps}, ensure_ascii=False, indent=1), encoding="utf-8")
    archivos.append(str(r.exportes / "dataset.json"))
    return archivos
