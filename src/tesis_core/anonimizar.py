"""Anonimización del texto de una historia clínica.

Corre localmente, ANTES de que cualquier IA vea el texto.
Detecta nombre, documento, nº de historia y contactos y los borra. Las fechas se conservan y se les agrega
el día relativo al día 0 (ingreso): "24/06/2023 [Día 4]". La fecha de nacimiento se cambia por la edad.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

# Subir cuando cambia lo que se borra: los pacientes ya ingresados se vuelven a anonimizar solos.
VERSION_ANONIMIZACION = 4

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}

_FECHA_NUM = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b")
_FECHA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_FECHA_TXT = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+(?:de|del)\s+(\d{4})\b", re.I)
_CEDULA = re.compile(r"\b\d\.?\d{3}\.?\d{3}\s?[-‐–]\s?\d\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_CELULAR = re.compile(r"\b09\d[\s-]?\d{3}[\s-]?\d{3}\b")
# Fechas sin año ("el 24/6", "del 3/07", "el 24 de junio"). Sin contexto, "12/8" puede ser una presión arterial:
# se toman como fecha si van después de una palabra de fecha o si el día o el mes van con cero ("24/06").
_FECHA_CORTA = re.compile(
    r"(?:(?P<pre>\b(?:el|del|al|desde|hasta|d[ií]a|fecha|entre|y|e)[ \t]+)(?P<d1>\d{1,2})/(?P<m1>\d{1,2})"
    r"|(?<![\d/.,])(?P<d2>\d{1,2})/(?P<m2>0\d)|(?<![\d/.,])(?P<d3>0\d)/(?P<m3>\d{1,2}))(?![\d/])", re.I)
_FECHA_TXT_CORTA = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\b(?!\s+(?:de|del)\s+\d{4})", re.I)
# Red de seguridad: números largos (7 o más dígitos, con o sin puntos/guiones) nunca son datos clínicos;
# documentos, teléfonos, números de historia o de afiliado.
_NUMERO_LARGO = re.compile(r"(?<![\d\w])\d(?:[.\-‐–]?\d){6,}(?![\d\w])")
# Documentos extranjeros o pasaportes: país o tipo de documento seguido de un número ("BRASI 123456789",
# "DNI 30.123.456", "Pasaporte FX123456"), y códigos de letras + 6 o más dígitos.
_PAISES = (r"BRASI\w*|BRA|BR|ARGEN\w*|ARG|AR|PARAG\w*|PRY|PY|URUG\w*|URY|UY|CHIL\w*|CHL|PERU|PER|BOLIV\w*|BOL|"
           r"VENEZ\w*|VEN|COLOM\w*|COL|CUBA|CUB|ECUAD\w*|ECU|MEXIC\w*|MEX|ESPA\w*|ESP|EXTRAN\w*|EXT|"
           r"PASAP\w*|PASSAP\w*|DNI|RG|CPF|RUT|RUN|CIC|CEDULA|DOC\w*")
_DOC_CON_PAIS = re.compile(r"(?<![\w])(?:" + _PAISES + r")\.?[ \t:#ºNnro°.\-]*([A-Z]{0,3}\d(?:[.\-‐–]?[\dA-Z]){4,})(?![\w])", re.I)
_DOC_LETRAS = re.compile(r"(?<![\w])[A-Z]{1,3}\d{6,10}(?![\w])")


_MARCAS = {i: None for i in range(sys.maxunicode + 1) if unicodedata.category(chr(i)) == "Mn"}


def sin_tildes(s: str) -> str:
    return s if s.isascii() else unicodedata.normalize("NFD", s).translate(_MARCAS)


_TODAS: list[str] = []  # todas las etiquetas conocidas (se completa al cargar la configuración)


def _patron_etiquetas(etiquetas: list[str]) -> re.Pattern:
    partes = sorted((re.escape(sin_tildes(e)) for e in etiquetas), key=len, reverse=True)
    conocidas = sorted((re.escape(sin_tildes(e)) for e in _TODAS), key=len, reverse=True)
    siguiente = "|".join(conocidas + [r"[^\s:|]+"])
    # Etiqueta al inicio de línea o tras un espacio, seguida de ':' y el valor.
    # Se exige ':' para no confundir texto clínico ("Paciente estable...") con un campo.
    # El valor termina antes del próximo campo "Etiqueta:" de la misma línea (los PDF suelen colapsar espacios):
    # una etiqueta conocida o una sola palabra seguida de ':'.
    return re.compile(r"(?:^|(?<=\s)|(?<=\|))(" + "|".join(partes)
                      + r")[ \t]*:[ \t]*([^\n]+?)(?=[ \t]+(?:" + siguiente + r")[ \t]*:(?!\d)|[ \t]{2,}|\t|\||$)",
                      re.I | re.M)


@dataclass
class Config:
    etiquetas_nombre: list[str]
    etiquetas_documento: list[str]
    etiquetas_historia: list[str]
    etiquetas_nacimiento: list[str]
    etiquetas_ingreso: list[str]
    etiquetas_borrar_valor: list[str]
    etiquetas_familiares: list[str]
    palabras_comunes: list[str]
    nombres_extra: list[str] = field(default_factory=list)
    campos_tras_nombre: list[str] = field(default_factory=list)
    etiquetas_firma: list[str] = field(default_factory=list)

    @classmethod
    def cargar(cls, ruta: Path) -> "Config":
        d = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
        # Las claves que falten (configuraciones creadas con una versión anterior) toman el valor de la plantilla.
        from importlib import resources
        base = yaml.safe_load(resources.files("tesis_core.plantillas").joinpath("anonimizacion.yaml")
                              .read_text(encoding="utf-8")) or {}
        d = {**base, **{k: v for k, v in d.items() if v is not None}}
        cfg = cls(**{k: list(d.get(k) or []) for k in cls.__dataclass_fields__})
        _TODAS[:] = [e for k in cls.__dataclass_fields__ if k.startswith("etiquetas_") for e in getattr(cfg, k)]
        return cfg


@dataclass
class Identidad:
    nombres: set[str] = field(default_factory=set)     # tokens a borrar
    nombre_completo: str = ""
    documentos: set[str] = field(default_factory=set)  # solo dígitos
    historias: set[str] = field(default_factory=set)
    nacimiento: date | None = None
    referencia: date | None = None
    referencia_es_ingreso: bool = False  # True si salió de una etiqueta de ingreso; si no, es la fecha más antigua


@dataclass
class Resultado:
    paginas: list[str]
    identidad: Identidad
    restos: int                 # identificadores que siguen apareciendo después de anonimizar
    detalle_restos: list[str]   # tipo + página, SIN el dato
    tapados: int = 0            # datos que tapó el barrido final (se avisa, pero la historia se puede usar)

    @property
    def estado(self) -> str:
        """ok | con_aviso (se usa igual, pero puede haber quedado algún dato) | sin_texto (PDF escaneado: no hay qué leer).
        Ninguno frena la extracción: así lo decidió Bruno."""
        if sum(c.isalpha() for p in self.paginas for c in re.sub(r"\[[^\]]*\]", "", p)) < 20 * max(1, len(self.paginas)):
            return "sin_texto"
        return "con_aviso" if self.restos or not self.identidad.nombres else "ok"


def _parse_fecha(m: re.Match, tipo: str) -> date | None:
    try:
        if tipo == "num":
            d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if y < 100:
                y += 2000 if y < 50 else 1900
            return date(y, mth, d)
        if tipo == "iso":
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return date(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def _fechas(texto: str) -> list[date]:
    out = []
    for pat, tipo in ((_FECHA_NUM, "num"), (_FECHA_ISO, "iso"), (_FECHA_TXT, "txt")):
        out += [f for m in pat.finditer(texto) if (f := _parse_fecha(m, tipo))]
    return out


def detectar(texto: str, cfg: Config) -> Identidad:
    ident = Identidad()
    plano = sin_tildes(texto)
    comunes = {sin_tildes(p).lower() for p in cfg.palabras_comunes}

    for m in _patron_etiquetas(cfg.etiquetas_nombre).finditer(plano):
        valor = re.split(r"\s{2,}|\d", m.group(2))[0]
        tokens = [t for t in re.findall(r"[A-Za-zÑñ']+", valor) if len(t) >= 3 and t.lower() not in comunes]
        if tokens and not ident.nombre_completo:
            ident.nombre_completo = " ".join(tokens)
        ident.nombres.update(t.lower() for t in tokens)

    # Nombre sin etiqueta, al principio de la línea y justo antes de un campo como "Edad:" (formato Geo Salud:
    # "APELLIDO APELLIDO, NOMBRE Edad: 70 Sexo: F CI: ..."). Solo en mayúsculas y con coma, para no tomar texto
    # clínico ("PACIENTE ESTABLE Edad: 60").
    if cfg.campos_tras_nombre:
        campos = "|".join(re.escape(sin_tildes(c)) for c in cfg.campos_tras_nombre)
        for m in re.finditer(r"(?m)^[ \t]*([^\n:]{3,80}?)[ \t]+(?:" + campos + r")[ \t]*:", plano):
            valor = m.group(1).strip()
            # "APELLIDOS, NOMBRES": mayúsculas y con coma
            if not re.fullmatch(r"[A-Z\u00d1' .\-]+,[A-Z\u00d1' .\-]+", valor) or not re.search(r"[A-Z]{3}", valor):
                continue
            tokens = [t for t in re.findall(r"[A-Za-zÑñ']+", valor) if len(t) >= 3 and t.lower() not in comunes]
            if tokens and not ident.nombre_completo:
                ident.nombre_completo = " ".join(tokens)
            ident.nombres.update(t.lower() for t in tokens)
            # el resto de esa línea del encabezado ("Edad: 70 Sexo: F CI: BRASI 123456789"): todo número de 5 o
            # más dígitos es un documento, sea cual sea su etiqueta o formato
            linea = plano[m.end(1):].split("\n")[0]
            _numeros_de(re.sub(r"(?i)\bedad[ \t]*:[ \t]*\d+", "", linea), ident)

    # Los nombres de los profesionales (firmas) NO se borran: la monografía los incluye.


    for m in _patron_etiquetas(cfg.etiquetas_familiares).finditer(plano):
        tokens = [t for t in re.findall(r"[A-Za-zÑñ']+", m.group(2)) if len(t) >= 3 and t[0].isupper()
                  and t.lower() not in comunes]
        ident.nombres.update(t.lower() for t in tokens)

    for m in _patron_etiquetas(cfg.etiquetas_documento).finditer(plano):
        # todos los números del campo (no solo el primero: "CI: BRASI 123456789")
        _numeros_de(m.group(2) + plano[m.end(2):m.end(2) + 40].split("\n")[0], ident)
    for m in _DOC_CON_PAIS.finditer(plano):
        _numeros_de(m.group(1), ident)
    for m in _CEDULA.finditer(plano):
        ident.documentos.add(re.sub(r"\D", "", m.group(0)))

    for m in _patron_etiquetas(cfg.etiquetas_historia).finditer(plano):
        tok = m.group(2).split()[0] if m.group(2).split() else ""
        digitos = re.sub(r"\D", "", tok)
        if len(digitos) >= 4:
            ident.historias.add(digitos)

    for m in _patron_etiquetas(cfg.etiquetas_nacimiento).finditer(plano):
        fs = _fechas(m.group(2))
        if fs:
            ident.nacimiento = fs[0]
            break

    for m in _patron_etiquetas(cfg.etiquetas_ingreso).finditer(plano):
        fs = _fechas(m.group(2))
        if fs:
            ident.referencia = fs[0]
            ident.referencia_es_ingreso = True
            break
    if ident.referencia is None:
        candidatas = [f for f in _fechas(plano) if f != ident.nacimiento and f.year >= 2015]
        ident.referencia = min(candidatas) if candidatas else None

    for n in cfg.nombres_extra:
        ident.nombres.update(t.lower() for t in re.findall(r"[A-Za-zÑñ']+", sin_tildes(n)) if len(t) >= 3)
    return ident


def _numeros_de(texto: str, ident: Identidad) -> None:
    """Agrega como documento cada número de 5 o más dígitos (puede llevar letras, puntos o guiones)."""
    for tok in re.findall(r"[A-Za-z]{0,3}\d[\d.\-‐–A-Za-z]*", texto):
        digitos = re.sub(r"\D", "", tok)
        if _FECHA_NUM.fullmatch(tok) or _FECHA_ISO.fullmatch(tok):
            continue
        if 5 <= len(digitos) <= 12:
            ident.documentos.add(digitos)


def _anio_mas_cercano(d: int, mth: int, ref: date) -> date | None:
    """Fecha sin año: el año que la deja más cerca de la fecha de referencia."""
    mejores = []
    for y in (ref.year - 1, ref.year, ref.year + 1):
        try:
            mejores.append(date(y, mth, d))
        except ValueError:
            pass
    return min(mejores, key=lambda f: abs((f - ref).days)) if mejores else None


def _regex_digitos(d: str) -> re.Pattern:
    # el número con o sin puntos, guiones o espacios entre dígitos
    return re.compile(r"(?<!\d)" + r"[\s.\-‐–]?".join(d) + r"(?!\d)")


def _regex_nombre(token: str) -> re.Pattern:
    # coincide con o sin tildes, cualquier mayúscula
    variantes = "".join(f"[{c}{_con_tilde(c)}]" if _con_tilde(c) else re.escape(c) for c in token)
    return re.compile(r"(?<![\wÁÉÍÓÚáéíóúÑñÜü])" + variantes + r"(?![\wÁÉÍÓÚáéíóúÑñÜü])", re.I)


def _con_tilde(c: str) -> str:
    return {"a": "áàâäÁÀÂÄ", "e": "éèêëÉÈÊË", "i": "íìîïÍÌÎÏ", "o": "óòôöÓÒÔÖ", "u": "úùûüÚÙÛÜ",
            "n": "ñÑ", "c": "çÇ"}.get(c.lower(), "")


# Partículas de apellido ("DE LOS", "Del", "Da") pegadas a un nombre borrado: también se borran, porque
# junto con la edad y el sexo ayudan a identificar. Solo en mayúscula inicial o todo mayúsculas, para no
# tocar texto clínico ("evolución de [PACIENTE]" no es un apellido).
_PARTICULA = r"(?:DE|De|DEL|Del|DA|Da|DO|Do|DOS|Dos|VAN|Van|VON|Von)(?:[ \t]+(?:LA|La|la|LOS|Los|los|LAS|Las|las))?"
_PARTICULA_ANTES = re.compile(r"(?<![\wÁÉÍÓÚáéíóúÑñ])" + _PARTICULA + r"[ \t]+(?=\[PACIENTE\])")
_PARTICULA_ENTRE = re.compile(r"(\[PACIENTE\][ \t,]+)(?:" + _PARTICULA + r"|[Yy]|de|del|de la|de los|de las)[ \t]+(?=\[PACIENTE\])")


def _sin_particulas(t: str) -> str:
    t = _PARTICULA_ENTRE.sub(r"\1", t)
    return _PARTICULA_ANTES.sub("", t)


def _edad(nac: date, ref: date) -> int:
    return ref.year - nac.year - ((ref.month, ref.day) < (nac.month, nac.day))


_NO_ES_NOMBRE = set("""historia historias clinica clinico completa completo copia descripcion operatoria operatorio parte paciente
    ingreso egreso evolucion evoluciones epicrisis resumen alta cti uci tqt fbc final nueva nuevo documento archivo registro caso
    internacion primera segunda tercera traqueostomia laboratorio informe hospital sanatorio pdf con sin""".split())


def nombres_del_archivo(pista: str, texto: str, cfg: Config) -> set[str]:
    """Cuando la historia no trae el nombre en un lugar conocido: palabras del nombre del archivo o de su carpeta que en el
    texto están escritas como un nombre (con mayúscula). Solo se usan para tapar."""
    comunes = {sin_tildes(p).lower() for p in cfg.palabras_comunes} | _NO_ES_NOMBRE
    plano = sin_tildes(texto)
    return {t for t in re.findall(r"[a-zñ]{3,}", sin_tildes(pista).lower()) if t not in comunes
            and re.search(rf"(?<![A-Za-zÑñ])(?:{t.upper()}|{t.capitalize()})(?![A-Za-zÑñ])", plano)}


def anonimizar(paginas: list[str], cfg: Config, pista: str = "") -> Resultado:
    """pista: nombre del archivo y de su carpeta. No sale de acá."""
    paginas = [unicodedata.normalize("NFC", p) for p in paginas]
    ident = detectar("\n".join(paginas), cfg)
    if not ident.nombres and pista:
        ident.nombres |= nombres_del_archivo(pista, "\n".join(paginas), cfg)
    ref = ident.referencia

    def dia(f: date | None, original: str) -> str:
        if f is None:
            return original
        if ident.nacimiento and f == ident.nacimiento:
            return f"[edad {_edad(f, ref)} años]" if ref else "[FECHA NACIMIENTO]"
        if ref is None:
            return original
        return f"{original} [Día {(f - ref).days}]"

    p_nacimiento = _patron_etiquetas(cfg.etiquetas_nacimiento)
    p_borrar = _patron_etiquetas(cfg.etiquetas_borrar_valor + cfg.etiquetas_familiares)
    p_nombre = _patron_etiquetas(cfg.etiquetas_nombre)
    p_doc = _patron_etiquetas(cfg.etiquetas_documento + cfg.etiquetas_historia)
    r_nombres = [_regex_nombre(t) for t in sorted(ident.nombres, key=len, reverse=True)]
    r_docs = [_regex_digitos(d) for d in ident.documentos]
    r_hist = [_regex_digitos(h) for h in ident.historias]

    def corta(d: int, mth: int, original: str) -> str:
        if not (1 <= d <= 31 and 1 <= mth <= 12):
            return original
        if ref is None:
            return original
        f = _anio_mas_cercano(d, mth, ref)
        return dia(f, original) if f else original

    salida = []
    tapados = 0
    for texto in paginas:
        t = unicodedata.normalize("NFC", texto)
        # 1) campos con etiqueta (se ubica sobre la versión sin tildes, que tiene el mismo largo en NFC)
        for patron, reemplazo in ((p_nacimiento, None), (p_borrar, "[DATO PERSONAL]"),
                                  (p_nombre, "[PACIENTE]"), (p_doc, "[IDENTIFICADOR]")):
            plano = sin_tildes(t)
            cambios = []
            for m in patron.finditer(plano):
                ini, fin = m.span(2)
                if reemplazo is None:  # nacimiento -> edad
                    fs = _fechas(m.group(2))
                    nuevo = dia(fs[0], "") if fs else "[DATO PERSONAL]"
                else:
                    nuevo = reemplazo
                cambios.append((ini, fin, nuevo))
            for ini, fin, nuevo in reversed(cambios):
                t = t[:ini] + nuevo + t[fin:]
        # 2) identificadores sueltos en cualquier parte del texto
        for r in r_nombres:
            t = r.sub("[PACIENTE]", t)
        if r_nombres:
            t = _sin_particulas(t)
        for r in r_docs:
            t = r.sub("[DOCUMENTO]", t)
        for r in r_hist:
            t = r.sub("[HISTORIA]", t)
        t = _CEDULA.sub("[DOCUMENTO]", t)
        t = _EMAIL.sub("[EMAIL]", t)
        t = _CELULAR.sub("[TELEFONO]", t)
        # 3) fechas -> días relativos
        t = _FECHA_TXT.sub(lambda m: dia(_parse_fecha(m, "txt"), m.group(0)), t)
        t = _FECHA_ISO.sub(lambda m: dia(_parse_fecha(m, "iso"), m.group(0)), t)
        t = _FECHA_NUM.sub(lambda m: dia(_parse_fecha(m, "num"), m.group(0)), t)
        t = _FECHA_TXT_CORTA.sub(lambda m: corta(int(m.group(1)), MESES[m.group(2).lower()], m.group(0)), t)
        t = _FECHA_CORTA.sub(lambda m: (m.group("pre") or "") + corta(*_dia_mes(m), m.group(0)[len(m.group("pre") or ""):]), t)
        # 4) red de seguridad: documentos con país o letras y cualquier número largo que haya quedado
        t = _DOC_CON_PAIS.sub(lambda m: m.group(0)[:m.start(1) - m.start(0)] + "[DOCUMENTO]", t)
        t = _DOC_LETRAS.sub("[DOCUMENTO]", t)
        t = _NUMERO_LARGO.sub(lambda m: m.group(0) if _es_fecha(m.group(0)) else "[NUMERO]", t)
        # 5) barrido final: lo que la verificación encontraría se tapa acá, así la historia se puede usar igual
        for _ in range(3):
            t, n = _barrer(t, ident, p_nombre)
            tapados += n
            if not n:
                break
        salida.append(t)

    if salida and ref:
        if ident.referencia_es_ingreso:
            aviso = f"[Día 0 = fecha de ingreso registrada en la historia. Año del día 0: {ref.year}]"
        else:
            aviso = (f"[Día 0 = la fecha más antigua de la historia, que puede ser anterior a esta internación. "
                     f"Año del día 0: {ref.year}. Los días de la internación se cuentan desde su propio ingreso.]")
        salida[0] = aviso + "\n" + salida[0]

    restos, detalle = verificar(salida, ident, p_nombre)
    return Resultado(salida, ident, restos, detalle, tapados)


def _es_fecha(s: str) -> bool:
    m = _FECHA_NUM.fullmatch(s) or _FECHA_ISO.fullmatch(s)
    return bool(m and _parse_fecha(m, "num" if m.re is _FECHA_NUM else "iso"))


def _dia_mes(m: re.Match) -> tuple[int, int]:
    for k in "123":
        if m.group("d" + k):
            return int(m.group("d" + k)), int(m.group("m" + k))
    return 0, 0


def _barrer(t: str, ident: Identidad, p_nombre: re.Pattern | None = None) -> tuple[str, int]:
    """Tapa nombres o números del paciente que hayan quedado con alguna forma rara (espacios, tildes, cortes)."""
    n = 0
    plano = sin_tildes(t).lower()
    if len(plano) == len(t):  # mismas posiciones en las dos versiones
        tramos = []
        for tok in ident.nombres:
            tramos += [m.span() for m in re.finditer(rf"(?<![a-zñ]){re.escape(tok)}(?![a-zñ])", plano)]
        for ini, fin in sorted(set(tramos), reverse=True):
            t = t[:ini] + "[PACIENTE]" + t[fin:]
            n += 1
    for d in ident.documentos | ident.historias:
        t, k = _suelto(d).subn("[DOCUMENTO]", t)
        n += k
    for r, marca in ((_CEDULA, "[DOCUMENTO]"), (_EMAIL, "[EMAIL]"), (_CELULAR, "[TELEFONO]"), (_DOC_LETRAS, "[DOCUMENTO]")):
        t, k = r.subn(marca, t)
        n += k
    if p_nombre is not None and len(plano := sin_tildes(t)) == len(t):
        for m in reversed(list(p_nombre.finditer(plano))):
            if m.group(2).strip() != "[PACIENTE]":
                t = t[:m.start(2)] + "[PACIENTE]" + t[m.end(2):]
                n += 1
    return t, n


def _suelto(d: str) -> re.Pattern:
    """El número entero, aunque tenga puntos o espacios en el medio. Dentro de otro más largo no es ese número."""
    return re.compile(r"(?<!\d)" + r"\D{0,2}".join(d) + r"(?!\d)")


def verificar(paginas: list[str], ident: Identidad, p_nombre: re.Pattern | None = None) -> tuple[int, list[str]]:
    """Busca identificadores que hayan quedado. Devuelve cantidad y detalle sin el dato."""
    detalle = []
    for i, t in enumerate(paginas, start=1):
        if p_nombre is not None:
            for m in p_nombre.finditer(sin_tildes(t)):
                if m.group(2).strip() != "[PACIENTE]":
                    detalle.append(f"campo de nombre con texto extra en página {i}")
        plano = sin_tildes(t).lower()
        for tok in ident.nombres:
            if re.search(rf"(?<![a-zñ]){re.escape(tok)}(?![a-zñ])", plano):
                detalle.append(f"nombre en página {i}")
        for d in ident.documentos | ident.historias:
            if _suelto(d).search(t):
                detalle.append(f"número identificador en página {i}")
        if (_CEDULA.search(t) or _EMAIL.search(t) or _CELULAR.search(t) or _DOC_LETRAS.search(t)
                or any(not _es_fecha(m.group(0)) for m in _NUMERO_LARGO.finditer(t))):
            detalle.append(f"patrón de documento/contacto en página {i}")
    return len(detalle), detalle
