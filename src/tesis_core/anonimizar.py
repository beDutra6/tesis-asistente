"""Anonimización del texto de una historia clínica.

Corre localmente, ANTES de que cualquier IA vea el texto.
Detecta nombre, documento, nº de historia, contactos y fechas; borra los identificadores
y pasa las fechas a días relativos al día 0 (ingreso).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

# Subir cuando cambia lo que se borra: los pacientes ya ingresados se vuelven a anonimizar solos.
VERSION_ANONIMIZACION = 2

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}

_FECHA_NUM = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b")
_FECHA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_FECHA_TXT = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+(?:de|del)\s+(\d{4})\b", re.I)
_CEDULA = re.compile(r"\b\d\.?\d{3}\.?\d{3}\s?[-‐–]\s?\d\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_CELULAR = re.compile(r"\b09\d[\s-]?\d{3}[\s-]?\d{3}\b")


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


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

    @property
    def estado(self) -> str:
        if self.restos or not self.identidad.nombres:
            return "revisar"
        return "ok"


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

    # Los nombres de los profesionales (firmas) NO se borran: la monografía los incluye.


    for m in _patron_etiquetas(cfg.etiquetas_familiares).finditer(plano):
        tokens = [t for t in re.findall(r"[A-Za-zÑñ']+", m.group(2)) if len(t) >= 3 and t[0].isupper()
                  and t.lower() not in comunes]
        ident.nombres.update(t.lower() for t in tokens)

    for m in _patron_etiquetas(cfg.etiquetas_documento).finditer(plano):
        digitos = re.sub(r"\D", "", m.group(2).split()[0] if m.group(2).split() else "")
        if 6 <= len(digitos) <= 9:
            ident.documentos.add(digitos)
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


def anonimizar(paginas: list[str], cfg: Config) -> Resultado:
    paginas = [unicodedata.normalize("NFC", p) for p in paginas]
    ident = detectar("\n".join(paginas), cfg)
    ref = ident.referencia

    def dia(f: date | None, original: str) -> str:
        if f is None:
            return original
        if ident.nacimiento and f == ident.nacimiento:
            return f"[edad {_edad(f, ref)} años]" if ref else "[FECHA NACIMIENTO]"
        if ref is None:
            return "[FECHA]"
        return f"[Día {(f - ref).days}]"

    p_nacimiento = _patron_etiquetas(cfg.etiquetas_nacimiento)
    p_borrar = _patron_etiquetas(cfg.etiquetas_borrar_valor + cfg.etiquetas_familiares)
    p_nombre = _patron_etiquetas(cfg.etiquetas_nombre)
    p_doc = _patron_etiquetas(cfg.etiquetas_documento + cfg.etiquetas_historia)
    r_nombres = [_regex_nombre(t) for t in sorted(ident.nombres, key=len, reverse=True)]
    r_docs = [_regex_digitos(d) for d in ident.documentos]
    r_hist = [_regex_digitos(h) for h in ident.historias]

    salida = []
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
        salida.append(t)

    if salida and ref:
        if ident.referencia_es_ingreso:
            aviso = f"[Día 0 = fecha de ingreso registrada en la historia. Año del día 0: {ref.year}]"
        else:
            aviso = (f"[Día 0 = la fecha más antigua de la historia, que puede ser anterior a esta internación. "
                     f"Año del día 0: {ref.year}. Los días de la internación se cuentan desde su propio ingreso.]")
        salida[0] = aviso + "\n" + salida[0]

    restos, detalle = verificar(salida, ident, p_nombre)
    return Resultado(salida, ident, restos, detalle)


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
        solo_dig = re.sub(r"[\s.\-‐–]", "", t)
        for d in ident.documentos | ident.historias:
            if d in solo_dig:
                detalle.append(f"número identificador en página {i}")
        if _CEDULA.search(t) or _EMAIL.search(t) or _CELULAR.search(t):
            detalle.append(f"patrón de documento/contacto en página {i}")
        # solo cuenta si es una fecha válida ("0.8/12" o "7.2/35" son valores clínicos, no fechas)
        if (any(_parse_fecha(m, "num") for m in _FECHA_NUM.finditer(t))
                or any(_parse_fecha(m, "iso") for m in _FECHA_ISO.finditer(t))
                or any(_parse_fecha(m, "txt") for m in _FECHA_TXT.finditer(t))):
            detalle.append(f"fecha sin convertir en página {i}")
    return len(detalle), detalle
