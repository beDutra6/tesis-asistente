"""Los valores más altos y más bajos de los signos que la historia trae registrados con fecha y hora, dentro de un período.
Los puntajes piden el peor valor de 24 h: buscarlo a ojo entre cientos de registros deja pasar alguno. No carga nada."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import calculos, db
from .anonimizar import sin_tildes
from .vault import Rutas

# cómo se llama en la historia (sin tildes, en mayúsculas) -> variable, y qué valores son posibles
SIGNOS = {"TEMPERATURA AXILAR": ("temperatura", 28, 44), "TEMPERATURA": ("temperatura", 28, 44), "TEMPERATURA RECTAL": ("temperatura", 28, 44),
          "PRESION ARTERIAL MEDIA": ("pam", 20, 200), "PRESION ARTERIAL SISTOLICA": ("pas", 30, 300),
          "FRECUENCIA CARDIACA": ("fc", 20, 250), "FRECUENCIA RESPIRATORIA": ("fr", 3, 70), "SATURACION O2": ("spo2", 30, 100),
          "FIO2": ("fio2_porcentaje", 21, 100), "PAO2": ("pao2", 20, 650), "PACO2": ("paco2", 8, 160), "PAFI": ("pao2_fio2", 30, 700),
          "PH ARTERIAL": ("ph_arterial", 6.7, 7.9), "HCO3": ("bicarbonato", 2, 60), "GLASGOW SCORES": ("glasgow", 3, 15),
          "DIURESIS BH": ("diuresis_mL", 0, 5000)}
_REGISTRO = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})(?:\s*\[[^\]]*\])?\s+(\d{1,2}:\d\d)\s+([A-Za-z][A-Za-z0-9 /.\n]{2,45}?)\s*(?:\([A-Za-z]+\))?\s+"
                       r"Valor\s+(-?\d+(?:[.,]\d+)?)")
_ENCABEZADO = re.compile(r"\A(?:\[Dia 0 =[^\n]*\n)?\s*\d{1,2}/\d{1,2}/\d{4}(?:\s*\[[^\]]*\])?\s+\d{1,2}:\d\d[ \t]*\n")
_PUNTOS = {"temperatura": calculos._temp, "pam": calculos._pam, "fc": calculos._fc, "fr": calculos._fr, "ph_arterial": calculos._ph}


def registros(paginas: list[tuple[int, str]]):
    """(cuándo, variable, valor, página, posible) de cada signo registrado."""
    planas = [(n, _ENCABEZADO.sub("", sin_tildes(t))) for n, t in paginas]
    vistos = set()
    for i, (n, t) in enumerate(planas):
        # un registro puede quedar cortado entre dos páginas
        for m in _REGISTRO.finditer(t.rstrip() + "\n" + (planas[i + 1][1][:120] if i + 1 < len(planas) else "")):
            if m.start() >= len(t.rstrip()):
                break                                        # es de la página siguiente
            signo = SIGNOS.get(re.sub(r"\s+", " ", m[3]).strip().upper())
            if not signo:
                continue
            try:
                cuando = datetime.strptime(f"{m[1]} {m[2]}", "%d/%m/%Y %H:%M")
            except ValueError:
                continue
            x = float(m[4].replace(",", "."))
            if (cuando, signo[0], x) not in vistos:          # el mismo registro repetido cuenta una vez
                vistos.add((cuando, signo[0], x))
                yield cuando, signo[0], x, n, signo[1] <= x <= signo[2]


def _momento(texto: str, fin: bool = False) -> datetime:
    from .servicio import ErrorTesis
    t = str(texto).strip().replace("T", " ")
    for f in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, f)
        except ValueError:
            pass
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t, f) + (timedelta(hours=23, minutes=59) if fin else timedelta(0))
        except ValueError:
            pass
    raise ErrorTesis("Fecha y hora como 15/01/2020 10:30.")


def peores(r: Rutas, pid: str, desde: str, hasta: str) -> dict:
    from .servicio import ErrorTesis, _paciente, norm_id
    pid, a, b = norm_id(pid), _momento(desde), _momento(hasta, True)
    if b < a:
        raise ErrorTesis("El período termina antes de empezar.")
    con = db.conectar(r)
    try:
        _paciente(con, pid)
        paginas = [(f["pagina"], f["texto"]) for f in con.execute("SELECT pagina, texto FROM paginas WHERE paciente=? ORDER BY pagina", (pid,))]
    finally:
        con.close()
    dentro = [x for x in registros(paginas) if a <= x[0] <= b]
    fio2 = {(c, v) for c, k, v, _, _ in dentro if k == "fio2_porcentaje"}
    poner = lambda x: {"valor": x[2], "cuando": f"{x[0]:%d/%m/%Y %H:%M}", "pagina": x[3]}  # noqa: E731
    por, dudosos = {}, []
    for x in dentro:
        if not x[4] or x[1] == "pao2_fio2" and (x[0], x[2]) in fio2:      # la FiO2 anotada en el lugar de la PaFi
            dudosos.append({"variable": x[1], **poner(x)})
        else:
            por.setdefault(x[1], []).append(x)
    valores = {}
    for k, xs in sorted(por.items()):
        if k == "diuresis_mL":
            valores[k] = {"suma": round(sum(x[2] for x in xs)), "registros": len(xs), "primero": f"{min(xs)[0]:%d/%m/%Y %H:%M}",
                          "ultimo": f"{max(xs)[0]:%d/%m/%Y %H:%M}", "paginas": sorted({x[3] for x in xs})}
            continue
        valores[k] = {"registros": len(xs), "mas_bajo": poner(min(xs, key=lambda x: x[2])), "mas_alto": poner(max(xs, key=lambda x: x[2]))}
        if k in _PUNTOS and any(_PUNTOS[k](x[2]) for x in xs):
            valores[k]["da_mas_puntos_en_apache_ii"] = poner(max(xs, key=lambda x: _PUNTOS[k](x[2])))
    return {"paciente": pid, "desde": f"{a:%d/%m/%Y %H:%M}", "hasta": f"{b:%d/%m/%Y %H:%M}", "valores": valores,
            **({"descartados_por_imposibles": dudosos} if dudosos else {}),
            "aviso": "Solo lo registrado con fecha y hora. Falta mirar lo escrito en las notas de ese período: Glasgow, PaFi, PA al "
                     "ingreso, drogas y dosis pueden ser peores que esto. Un valor aislado muy distinto de los demás puede ser un error de registro."}
