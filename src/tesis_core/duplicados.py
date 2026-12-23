"""La misma historia cargada en dos pacientes: detectarla y unirla sin perder lo ya cargado. Acá nunca sale un dato
personal, solo números de paciente. Dos internaciones de la misma persona no son un duplicado: quedan separadas."""
from __future__ import annotations

import re
import shutil
from collections import defaultdict
from datetime import date, datetime

from . import db
from .diccionario import NO_CONSTA
from .ingesta import CORTO, NOTA_REUNIDA, NOTA_SEPARADA, _escribir_claves, _leer_claves, contenido, parecidas
from .previos import es_fijo
from .servicio import ErrorTesis, _paciente, norm_id
from .vault import Rutas


def _paginas(con, pid: str) -> set[str]:
    return contenido(f["texto"] for f in con.execute("SELECT texto FROM paginas WHERE paciente=?", (pid,)))


def _misma_historia(con, a: str, b: str) -> bool:
    return parecidas(_paginas(con, a), _paginas(con, b))


def _parte_de(r: Rutas, con, a: str, b: str) -> bool:
    """b es un informe corto que estaba en la misma carpeta que la historia a."""
    carpetas = {p: {k.split("#")[0] for k, c in _leer_claves(r).items() if "#" in k and c["id"] == p} for p in (a, b)}
    return bool(carpetas[a] & carpetas[b]) and _paciente(con, b)["paginas"] <= CORTO


def unir_vacios(r: Rutas) -> list[dict]:
    """Junta sola las repetidas que no tienen nada cargado: no hay ningún valor que se pueda perder. El resto lo decide el médico."""
    listas = [x for x in posibles(r) if x.get("sin_nada_cargado")]
    if listas:
        db.copia(r, f"antes-de-juntar-{datetime.now():%H%M%S}")
        shutil.copy2(r.claves, r.claves.with_name(f"{r.claves.stem}-{datetime.now():%Y%m%d-%H%M%S}.anterior"))
    for x in listas:
        unir(r, x["conservar"], x["repetido"], aplicar=True, respaldar=False)
    return [{"queda": x["conservar"], "se_quito_el_repetido": x["repetido"]} for x in listas]


def misma_persona(r: Rutas) -> list[set[str]]:
    """Grupos de pacientes con el mismo documento."""
    por_doc = defaultdict(set)
    for c in _leer_claves(r).values():
        for d in (c.get("documento_detectado") or "").split():
            if len(d) >= 6:
                por_doc[d.lstrip("0")].add(c["id"])
    grupos: list[set[str]] = []
    for ids in por_doc.values():
        if 1 < len(ids) <= 8:                    # un número que está en muchas historias no es de una persona
            juntos = [g for g in grupos if g & ids]
            grupos = [g for g in grupos if not g & ids] + [ids.union(*juntos)]
    return grupos


def _hermana_de(con, viejo: str, candidatos: list[str]) -> str | None:
    """A qué paciente nuevo fue a parar el texto de uno que se separó: el que nombra las fechas que ya tenía cargadas."""
    fechas = []
    for f in con.execute("SELECT valor FROM datos WHERE paciente=?", (viejo,)):
        try:
            fechas.append(date.fromisoformat(str(f["valor"])))
        except ValueError:
            continue
    puntos = {}
    for c in candidatos:
        texto = " ".join(f["texto"] for f in con.execute("SELECT texto FROM paginas WHERE paciente=?", (c,)))
        puntos[c] = sum(any(f"{f:{k}}" in texto for k in ("%d/%m/%Y", "%d/%m/%y")) for f in set(fechas))
    orden = sorted(puntos, key=puntos.get, reverse=True)
    if not orden or not puntos[orden[0]] or len(orden) > 1 and puntos[orden[0]] == puntos[orden[1]]:
        return None
    return orden[0]


def posibles(r: Rutas) -> list[dict]:
    """[{"conservar": "006", "repetido": "162"}] y, si no se sabe cuál es, {"conservar": "006", "puede_ser": [...]}."""
    if not r.db.exists():
        return []
    con = db.conectar(r)
    try:
        n = {f["paciente"]: f["n"] for f in con.execute(      # un puntaje que cargó o dejó el médico también es un dato
            "SELECT paciente, count(*) AS n FROM valores WHERE pagina IS NOT 'calculado' OR valor LIKE '%\"fijo\"%' GROUP BY paciente")}
        existen = {f["id"]: f["nota"] for f in con.execute("SELECT id, nota FROM pacientes ORDER BY id")}
        claves = _leer_claves(r)
        propias = {c["id"] for k, c in claves.items() if "#" not in k}      # tienen su carpeta o su archivo
        out, vistos = [], set()
        for grupo in misma_persona(r):
            ids = sorted((p for p in grupo if p in existen), key=lambda p: (-n.get(p, 0), not existen[p], p not in propias, p))
            paginas = {p: _paginas(con, p) for p in ids}
            quedan: list[str] = []
            for p in ids:
                if igual := next((q for q in quedan if parecidas(paginas[q], paginas[p])), None):
                    out.append({"conservar": igual, "repetido": p, "sin_nada_cargado": not n.get(p)})
                    vistos.add(p)
                else:
                    quedan.append(p)
        por_carpeta = defaultdict(set)
        for k, c in claves.items():
            if "#" in k and c["id"] in existen and c["id"] not in vistos:
                por_carpeta[k.split("#")[0]].add(c["id"])
        separados = sorted(set().union(*por_carpeta.values()))
        largo = {f["id"]: f["paginas"] for f in con.execute("SELECT id, paginas FROM pacientes")}
        for ids in por_carpeta.values():         # una historia y un informe suelto en la misma carpeta, con identidades distintas
            grandes = [p for p in ids if largo[p] > CORTO]
            if len(grandes) == 1 and 2 <= len(ids) <= 4:
                out += [{"historia": grandes[0], "parte_suelta": p} for p in sorted(ids) if p != grandes[0] and not n.get(p)]
        separados += [f["id"] for f in con.execute("SELECT id FROM pacientes WHERE nota=? ORDER BY id", (NOTA_REUNIDA,))
                      if f["id"] not in separados and f["id"] not in vistos]
        for f in con.execute("SELECT id FROM pacientes WHERE nota LIKE ? AND id NOT IN (SELECT paciente FROM paginas)",
                             (NOTA_SEPARADA + "%",)).fetchall():
            c = _hermana_de(con, f["id"], separados)
            out.append({"conservar": f["id"], "repetido": c} if c else {"conservar": f["id"], "puede_ser": separados})
        return out
    finally:
        con.close()


def unir(r: Rutas, conservar: str, repetido: str, aplicar: bool = False, respaldar: bool = True) -> dict:
    """Pasa a `conservar` lo que solo tiene `repetido` y lo saca de la lista. Donde los dos tienen un valor distinto, queda
    el de `conservar` y se informa. Sin aplicar, solo muestra."""
    a, b = norm_id(conservar), norm_id(repetido)
    if a == b:
        raise ErrorTesis("Son el mismo paciente.")
    con = db.conectar(r)
    try:
        pa, pb = _paciente(con, a), _paciente(con, b)
        con_texto = [p for p in (a, b) if con.execute("SELECT 1 FROM paginas WHERE paciente=? LIMIT 1", (p,)).fetchone()]
        parte = len(con_texto) == 2 and not _misma_historia(con, a, b)
        if parte and not _parte_de(r, con, a, b):
            raise ErrorTesis(f"El {a} y el {b} tienen historias distintas (otra internación u otra persona): no se unen.")
        va, vb = db.valores_de(con, a), db.valores_de(con, b)
        pasan, distintos = {}, {}
        for k, x in vb.items():
            y, clave = va.get(k), ".".join(k)
            if x["pagina"] == "calculado" and not es_fijo(x) or x["valor"] == NO_CONSTA and y:
                continue
            if y is None or y["valor"] == NO_CONSTA:
                pasan[clave] = x
            elif y["valor"] != x["valor"]:
                distintos[clave] = {a: y["valor"], b: x["valor"]}
        res = {"queda": a, "sale_de_la_lista": b, "valores_que_ya_tenia": len(va), "valores_que_se_suman": sorted(pasan),
               "distintos_quedan_los_del_" + a: distintos, "hecho": aplicar}
        if parte:
            res["se_agregan_sus_paginas_al_final"] = pb["paginas"]
        if not aplicar:
            return res
    finally:
        con.close()
    if respaldar:
        db.copia(r, f"antes-de-unir-{a}-{b}")
    con = db.conectar(r)
    try:
        for clave, x in pasan.items():
            pagina = x["pagina"]
            if parte and pagina and pagina.isdigit():
                pagina = str(int(pagina) + pa["paginas"])
            db.guardar_valor(con, a, *clave.split(".", 1), x["valor"], pagina, x["nota"])
        if parte:
            for tabla in ("paginas", "paginas_fts"):
                con.execute(f"UPDATE {tabla} SET paciente=?, pagina=pagina+? WHERE paciente=?", (a, pa["paginas"], b))
            con.execute("UPDATE pacientes SET paginas=? WHERE id=?", (pa["paginas"] + pb["paginas"], a))
        if a not in con_texto:
            for tabla in ("paginas", "paginas_fts"):
                con.execute(f"UPDATE {tabla} SET paciente=? WHERE paciente=?", (a, b))
            con.execute("UPDATE pacientes SET paginas=?, anonimizacion=? WHERE id=?", (pb["paginas"], pb["anonimizacion"], a))
        con.execute("INSERT OR IGNORE INTO paraclinicas SELECT ?, momento, numero, fecha, examen, valor FROM paraclinicas "
                    "WHERE paciente=?", (a, b))
        con.execute("UPDATE ediciones SET paciente=? WHERE paciente=?", (a, b))
        nota = (pa["nota"] or "").replace(NOTA_SEPARADA, "").strip(" ;")
        orden = ["pendiente", "en_proceso", "completo"]
        estado = pa["estado"] if va else max(pa["estado"], pb["estado"], key=orden.index)
        if estado == "pendiente" and pasan:
            estado = "en_proceso"
        con.execute("UPDATE pacientes SET nota=?, estado=? WHERE id=?",
                    ("; ".join(x for x in (nota, pb["nota"], f"unido con el {b}, que era " + ("parte de esta historia" if parte else "la misma historia")) if x), estado, a))
        for tabla, col in (("paginas", "paciente"), ("paginas_fts", "paciente"), ("valores", "paciente"),
                           ("paraclinicas", "paciente"), ("pacientes", "id")):
            con.execute(f"DELETE FROM {tabla} WHERE {col}=?", (b,))
        # la tabla privada se escribe antes de confirmar la base: si falla, no cambia ninguna de las dos
        claves = _leer_claves(r)
        if respaldar:
            shutil.copy2(r.claves, r.claves.with_name(f"{r.claves.stem}-{datetime.now():%Y%m%d-%H%M%S}.anterior"))
        tiene_propia = not parte and any(c["id"] == a for c in claves.values())
        for c in claves.values():
            if c["id"] == b:
                c["id"] = a
                if parte:
                    c["repetida"] = "parte"
                elif tiene_propia and c.get("repetida") == "parte":
                    c["huella"] = "falta sumarla"            # la próxima carga agrega ese informe al que quedó
                else:
                    c["repetida"] = "si" if tiene_propia else c.get("repetida", "")
        _escribir_claves(r, claves)
        con.commit()
    finally:
        con.close()
    from .bitacora import auto
    from .servicio import calcular
    if estado == "completo":
        res["puntajes"] = calcular(r, a, recalcular=False)[0]
    auto(r, f"Paciente {b} unido al {a}: era la misma historia", ambito="datos", tipo="cambio")
    return res
