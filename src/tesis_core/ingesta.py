"""Ingesta: PDF -> texto por página -> anonimización -> SQLite.

Motores de extracción:
  rapido  (por defecto) pypdfium2: texto digital, muy rápido. Ideal para los PDF de Geo Salud.
  docling              Docling: mejor con tablas y PDFs escaneados (OCR), bastante más lento.

Cómo se arman los pacientes a partir de la carpeta de originales:
  - Cada subcarpeta es un paciente: se unen todos sus PDF en una sola historia.
  - Los PDF sueltos con el mismo nombre base son un paciente: "Historia.pdf" + "Historia (DO).pdf"
    (lo que va entre paréntesis al final del nombre indica una parte, como la descripción operatoria).
    Un paréntesis solo con números, como "(1)", NO es una parte: es el duplicado que pone el navegador al
    descargar otro archivo con el mismo nombre, o sea otro paciente.
  - Antes de unir, se compara el nombre y el documento detectados en cada PDF. Si no coinciden, no se unen:
    cada PDF entra como un paciente aparte, marcado con anonimización "revisar".
  - Primero va el archivo principal (sin paréntesis, o el más grande) y después las partes.
  - Las referencias no se ingresan: la subcarpeta "referencias" y los archivos cuyo nombre empieza con
    "registro" (por ejemplo, un registro de complicaciones hecho a mano para comparar).
"""
from __future__ import annotations

import csv
import hashlib
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import db
from .anonimizar import VERSION_ANONIMIZACION, Config, Identidad, anonimizar, detectar
from .paralelo import Equipo
from .tiempos import anotar
from .vault import Rutas


def extraer_paginas(pdf: Path, motor: str = "rapido") -> list[str]:
    if motor == "docling":
        return _docling(pdf)
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    try:
        paginas = []
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            paginas.append(tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n"))
        return [unicodedata.normalize("NFC", p) for p in paginas]
    finally:
        doc.close()


def _docling(pdf: Path) -> list[str]:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as e:
        raise RuntimeError("Docling no está instalado. Instalá con: pip install 'tesis-asistente[docling]'") from e
    documento = DocumentConverter().convert(str(pdf)).document
    return [unicodedata.normalize("NFC", documento.export_to_markdown(page_no=n))
            for n in sorted(documento.pages)]


CARPETA_REFERENCIAS = "referencias"
PREFIJOS_REFERENCIA = ("registro",)
_SUFIJO_PARTE = re.compile(r"\s*\((?!\s*\d+\s*\))[^()]*\)\s*$")  # "(DO)" sí; "(1)" no


def _plano(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower().strip()


def _es_pdf(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() == ".pdf"


def es_referencia(pdf: Path) -> bool:
    return _plano(pdf.stem).startswith(PREFIJOS_REFERENCIA)


def _es_parte(pdf: Path) -> bool:
    return bool(_SUFIJO_PARTE.search(pdf.stem))


def _ordenar(pdfs: list[Path]) -> list[Path]:
    """Principal primero (sin paréntesis; entre iguales, el más grande), después las partes por nombre."""
    return sorted(pdfs, key=lambda p: (_es_parte(p), -p.stat().st_size, p.name.lower()))


@dataclass
class Grupo:
    clave: str          # identifica al paciente en claves.csv
    archivos: list[Path]

    @property
    def nombres(self) -> str:
        return " + ".join(p.name for p in self.archivos)


def agrupar(carpeta: Path) -> tuple[list[Grupo], int]:
    """Arma un grupo de PDF por paciente. Devuelve (grupos, cantidad de referencias que no se ingresan)."""
    grupos: list[Grupo] = []
    referencias = 0
    sueltos: dict[str, list[Path]] = {}
    for item in sorted(carpeta.iterdir(), key=lambda p: p.name.lower()):
        if item.is_dir():
            pdfs = [p for p in item.iterdir() if _es_pdf(p)]
            if _plano(item.name) == CARPETA_REFERENCIAS:
                referencias += len(pdfs)
                continue
            propios = [p for p in pdfs if not es_referencia(p)]
            referencias += len(pdfs) - len(propios)
            if propios:
                grupos.append(Grupo(item.name + "/", _ordenar(propios)))
        elif _es_pdf(item):
            if es_referencia(item):
                referencias += 1
            else:
                base = _plano(_SUFIJO_PARTE.sub("", item.stem))
                sueltos.setdefault(base, []).append(item)
    for pdfs in sueltos.values():
        pdfs = _ordenar(pdfs)
        grupos.append(Grupo(pdfs[0].name, pdfs))
    grupos.sort(key=lambda g: g.clave.lower())
    return grupos, referencias


def _clave_separada(g: Grupo, pdf: Path) -> str:
    return f"{g.clave}#{pdf.name}"


def _palabras(nombre: str) -> set[str]:
    return set(re.findall(r"[a-zñ']{3,}", _plano(nombre)))


def _misma_persona(a: Identidad, b: Identidad) -> bool:
    """Falso solo si ambos PDF traen el dato y no coincide. Si a uno le falta (ej. una descripción operatoria
    sin encabezado), no hay con qué comparar y se acepta."""
    if a.documentos and b.documentos and not (a.documentos & b.documentos):
        # con otro número, solo si el nombre completo es el mismo (una cédula mal escrita)
        na, nb = _palabras(a.nombre_completo), _palabras(b.nombre_completo)
        return min(len(na), len(nb)) >= 3 and (na <= nb or nb <= na)
    if a.documentos & b.documentos:              # la misma cédula: el nombre puede estar escrito distinto
        return True
    na, nb = _palabras(a.nombre_completo), _palabras(b.nombre_completo)
    if na and nb and not (na & nb):
        return False
    return True


def _leer_claves(r: Rutas) -> dict[str, dict]:
    if not r.claves.exists():
        return {}
    with r.claves.open(encoding="utf-8") as f:
        return {(fila.get("grupo") or fila["archivo"]): fila for fila in csv.DictReader(f)}


def _escribir_claves(r: Rutas, claves: dict[str, dict]) -> None:
    campos = ["id", "grupo", "archivo", "nombre_detectado", "documento_detectado", "anio_referencia",
              "version_anonimizacion", "repetida", "huella"]
    with r.claves.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for fila in sorted(claves.values(), key=lambda x: x["id"]):
            w.writerow({k: fila.get(k, "") for k in campos})


def _nuevo_id(usados: set[int]) -> str:
    n = max(usados, default=0) + 1
    usados.add(n)
    return f"{n:03d}"


def _fila(pid: str, grupo: str, archivo: str, res) -> dict:
    return {"id": pid, "grupo": grupo, "archivo": archivo,
            "nombre_detectado": res.identidad.nombre_completo,
            "documento_detectado": " ".join(sorted(res.identidad.documentos)),
            "anio_referencia": res.identidad.referencia.year if res.identidad.referencia else "",
            "version_anonimizacion": VERSION_ANONIMIZACION}


AVISO_SEPARADOS = ("archivos agrupados como un mismo paciente pero con nombre o documento distintos: "
                   "se ingresaron por separado; revisar a qué paciente corresponde cada uno")
NOTA_REUNIDA = "los archivos que se habían separado son de la misma persona"
NOTA_SEPARADA = "historia separada en otros pacientes por identidades distintas"
SIN_CONFIRMAR = ("revisar", "con_aviso", "sin_texto")   # 'revisar': así las marcaba hasta la 0.5.3, y no se podían usar


def _pista(g: Grupo, *archivos: Path) -> str:
    return " ".join([g.clave.split("#")[0].rstrip("/"), *(p.stem for p in archivos or g.archivos)])


CORTO = 10          # hasta acá es un informe suelto (p. ej. la descripción operatoria), no una historia
PARECIDO = 0.5      # parte de las páginas de la más corta que también está en la otra, para ser la misma historia


def contenido(paginas) -> set[str]:
    """Las páginas ya anonimizadas, sin marcas ni signos, para comparar dos historias."""
    return {x for p in paginas if len(x := re.sub(r"\s*\[[^\]]*\]|\W+", " ", p).strip()) > 40}


def parecidas(x: set[str], y: set[str]) -> bool:
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= PARECIDO


def _huella(archivos: list[Path]) -> str:
    h = hashlib.sha1()
    for a in archivos:
        h.update(hashlib.sha1(a.read_bytes()).digest())
    return h.hexdigest()


def _leer_pdf(pdf: Path, motor: str, cfg: Config) -> tuple:
    """Las páginas de un PDF y a quién nombra. Puede correr en otro proceso: no toca la base."""
    paginas = extraer_paginas(pdf, motor)
    return paginas, detectar("\n".join(paginas), cfg)


@dataclass
class Unidad:
    """Uno o más PDF que se ingresan juntos. `repetida` en su fila: '' = es la historia del paciente; 'parte' = un informe que
    se suma al final; 'si' = otra copia de lo mismo, no se vuelve a leer."""
    clave: str
    archivos: list[Path]
    huella: str
    separada: bool = False
    paginas: list[str] | None = None
    documentos: set[str] = field(default_factory=set)
    limpias: set[str] | None = None
    identidad: object = None

    @property
    def nombres(self) -> str:
        return " + ".join(p.name for p in self.archivos)


class _Carga:
    """Une cada historia de la carpeta con su paciente. Manda el contenido (los mismos PDF, o la misma cédula y las mismas
    páginas), no el nombre del archivo ni la carpeta: cargar de nuevo actualiza al paciente, no crea otro."""

    def __init__(self, r: Rutas, con, cfg, motor: str, rehacer: bool, progreso=print, equipo=None):
        self.equipo = equipo or Equipo(0)
        self.r, self.con, self.cfg, self.motor, self.rehacer, self.progreso = r, con, cfg, motor, rehacer, progreso
        self.leidas = self.total = 0
        self.claves = _leer_claves(r)
        self.info = {f["id"]: dict(f) for f in con.execute("SELECT id, paginas, anonimizacion, nota FROM pacientes")}
        self.usados = {int(c["id"]) for c in self.claves.values()} | {int(i) for i in self.info}
        self.con_datos = {f["paciente"] for f in con.execute(
            "SELECT DISTINCT paciente FROM valores WHERE pagina IS NOT 'calculado' OR valor LIKE '%\"fijo\"%'")}
        self.a_procesar: set[str] = set()
        self.cambiaron: set[str] = set()
        self.previos = set(self.info)

    # ---------- lectura ----------
    def leer(self, u: Unidad) -> Unidad:
        if u.paginas is None:
            self.leidas += len(u.archivos)
            self.progreso(f"Leyendo archivo {self.leidas} de {self.total}")
            leidos = [self.equipo.tomar(("leer", a), _leer_pdf, a, self.motor, self.cfg) for a in u.archivos]
            u.paginas = [t for paginas, _ in leidos for t in paginas]
            u.identidad = leidos[0][1] if len(leidos) == 1 else detectar("\n".join(u.paginas), self.cfg)
            u.documentos = u.identidad.documentos
        return u

    def limpias(self, u: Unidad) -> set[str]:
        if u.limpias is None:
            u.limpias = contenido(anonimizar(self.leer(u).paginas, self.cfg).paginas)
        return u.limpias

    def sin_confirmar(self, pid: str) -> bool:
        return self.info.get(pid, {}).get("anonimizacion") in SIN_CONFIRMAR

    def adelantar(self, grupos: list[Grupo]) -> None:
        """Pide leer, en paralelo, los archivos nuevos o que cambiaron. Si alguno no se pidió, se lee cuando haga falta."""
        ya = {c.get("huella") for c in self.claves.values()} if not self.rehacer else set()
        for g in grupos:
            if len(g.archivos) > 1 and _huella(g.archivos) in ya:
                continue
            for a in g.archivos:
                if _huella([a]) not in ya:
                    self.equipo.pedir(("leer", a), _leer_pdf, a, self.motor, self.cfg)

    # ---------- qué hay en la carpeta ----------
    def unidades(self, g: Grupo) -> list[Unidad]:
        juntos = Unidad(g.clave, g.archivos, _huella(g.archivos))
        if len(g.archivos) == 1:
            if g.clave not in self.claves and (k := _clave_separada(g, g.archivos[0])) in self.claves:
                self.claves[g.clave] = self.claves.pop(k)    # se sacó de la carpeta el PDF que era de otro
            return [juntos]
        sueltas = [Unidad(_clave_separada(g, a), [a], _huella([a]), True) for a in g.archivos]
        filas = [self.claves[u.clave] for u in sueltas if u.clave in self.claves]
        fila = self.claves.get(g.clave)
        if fila and not self.rehacer and not self.cambio(juntos, fila) and not self.sin_confirmar(fila["id"]):
            return [juntos]
        if len(filas) == len(sueltas) and not self.rehacer and not any(
                self.cambio(u, f) or not f.get("repetida") and self.sin_confirmar(f["id"]) for u, f in zip(sueltas, filas)):
            return sueltas
        if any(f.get("repetida") for f in filas):
            return sueltas
        idents = [self.leer(u).identidad for u in sueltas]
        if all(_misma_persona(idents[0], i) for i in idents[1:]):
            ids = sorted({f["id"] for f in filas})
            con_datos = [i for i in ids if i in self.con_datos]
            if len(con_datos) > 1:
                return sueltas
            if ids:                                          # se habían separado, pero son de la misma persona
                queda = (con_datos or ids)[0]
                for i in ids:
                    if i != queda:
                        self.borrar(i)
                for u in sueltas:
                    self.claves.pop(u.clave, None)
                self.claves[g.clave] = {"id": queda, "archivo": "", "huella": ""}
                self.con.execute("UPDATE pacientes SET nota=? WHERE id=? AND nota IS NULL", (NOTA_REUNIDA, queda))
            juntos.paginas = [t for u in sueltas for t in u.paginas]
            juntos.documentos = set().union(*(u.documentos for u in sueltas))
            return [juntos]
        if fila and fila["id"] not in {f["id"] for f in filas}:
            # estaban unidos: el número y lo ya cargado quedan en el PDF que es de esa persona (o en el principal)
            docs, nombre = set((fila.get("documento_detectado") or "").split()), _palabras(fila.get("nombre_detectado") or "")
            hereda = next((k for k, x in enumerate(idents) if docs & x.documentos),
                          next((k for k, x in enumerate(idents) if len(nombre & _palabras(x.nombre_completo)) >= 2), 0))
            self.claves[sueltas[hereda].clave] = {**fila, "archivo": "", "huella": ""}
        self.claves.pop(g.clave, None)
        return sueltas

    @staticmethod
    def cambio(u: Unidad, fila: dict) -> bool:
        return fila.get("archivo") != u.nombres or bool(fila.get("huella")) and fila["huella"] != u.huella

    def borrar(self, pid: str) -> None:
        for tabla, col in (("paginas", "paciente"), ("paginas_fts", "paciente"), ("paraclinicas", "paciente"),
                           ("valores", "paciente"), ("pacientes", "id")):
            self.con.execute(f"DELETE FROM {tabla} WHERE {col}=?", (pid,))
        self.info.pop(pid, None)
        self.a_procesar.discard(pid)

    # ---------- a qué paciente corresponde ----------
    def asignar(self, unidades: list[Unidad]) -> None:
        presentes = {u.clave for u in unidades}
        # si la copia que se usaba ya no está en la carpeta, pasa a usarse la otra
        for u in unidades:
            f = self.claves.get(u.clave)
            if f and f.get("repetida") == "si" and not any(
                    c["id"] == f["id"] and not c.get("repetida") and k in presentes for k, c in self.claves.items()):
                self.usar(u, f["id"], presentes)
        nuevas = []
        for u in unidades:
            f = self.claves.get(u.clave)
            if f is None:
                nuevas.append(u)
            elif self.cambio(u, f):
                if f.get("repetida") == "si" and not self.mas_completa(u, f["id"]):
                    f.update(archivo=u.nombres, huella=u.huella)
                    continue
                if f.get("repetida") == "si":
                    self.usar(u, f["id"], presentes)
                self.a_procesar.add(f["id"])
                self.cambiaron.add(f["id"])
                f.update(archivo=u.nombres, huella=u.huella)
            else:
                f["huella"] = u.huella
                vieja = str(f.get("version_anonimizacion") or "") != str(VERSION_ANONIMIZACION)
                if f.get("repetida") != "si" and (self.rehacer or vieja or f["id"] not in self.info or self.sin_confirmar(f["id"])):
                    self.a_procesar.add(f["id"])
                    if (not f.get("repetida") and f["id"] not in self.con_datos and self.info.get(f["id"], {}).get("paginas", 99) <= CORTO):
                        nuevas.append(u)                     # un informe suelto que había quedado como paciente
        self.memoria: dict[str, list[Unidad]] = {}           # lo que se carga en esta corrida; se compara solo si hace falta
        cortos = []
        for u in nuevas:
            (cortos if len(self.leer(u).paginas) <= CORTO else [None]).append(u)
            if len(u.paginas) > CORTO:
                self.ubicar(u, presentes)
        for u in cortos:
            self.ubicar(u, presentes)

    def fila(self, u: Unidad, pid: str, repetida: str = "") -> None:
        self.claves[u.clave] = {"id": pid, "grupo": u.clave, "archivo": u.nombres, "huella": u.huella, "repetida": repetida,
                                "documento_detectado": " ".join(sorted(u.documentos)),
                                "version_anonimizacion": VERSION_ANONIMIZACION}

    def usar(self, u: Unidad, pid: str, presentes: set[str]) -> None:
        """u pasa a ser la historia de ese paciente. Las otras copias quedan como repetidas; las que ya no están, se olvidan."""
        for k, c in list(self.claves.items()):
            if c["id"] == pid and k != u.clave and c.get("repetida") != "parte":
                if k in presentes:
                    c["repetida"] = "si"
                else:
                    self.claves.pop(k)
        self.leer(u)
        self.fila(u, pid)
        self.a_procesar.add(pid)

    def paginas_de(self, pid: str) -> set[str]:
        return contenido(f["texto"] for f in self.con.execute("SELECT texto FROM paginas WHERE paciente=?", (pid,)))

    def mas_completa(self, u: Unidad, pid: str) -> bool:
        ya = self.paginas_de(pid).union(*self.memoria_de(pid))
        return len(self.limpias(u) - ya) > 0 and len(self.limpias(u)) > len(ya)

    def memoria_de(self, pid: str) -> list[set[str]]:
        return [self.limpias(u) for u in getattr(self, "memoria", {}).get(pid, [])]

    def ubicar(self, u: Unidad, presentes: set[str]) -> None:
        propia = self.claves.get(u.clave)                    # solo para los informes sueltos que ya eran pacientes
        otros = {k: c for k, c in self.claves.items() if k != u.clave and not (propia and c["id"] == propia["id"])}
        pid = next((c["id"] for c in otros.values() if c.get("huella") == u.huella), None)
        if pid is None:
            # misma cédula; si no se reconoce, contra los que tampoco tienen
            docs = {d.lstrip("0") for d in u.documentos}
            ids = {c["id"] for c in otros.values()
                   if (docs & {d.lstrip("0") for d in (c.get("documento_detectado") or "").split()} if docs
                       else not (c.get("documento_detectado") or "").strip())}
            ids = sorted(ids, key=lambda i: (i not in self.con_datos, not self.info.get(i, {}).get("nota"), i))
            textos = {i: [x for x in [self.paginas_de(i), *self.memoria_de(i)] if x] for i in ids}
            pid = next((i for i in ids if any(parecidas(x, self.limpias(u)) for x in textos[i])), None)
            if pid is None and docs and len(u.paginas) <= CORTO:
                largas = [i for i in ids if any(len(x) > CORTO for x in textos[i]) or self.info.get(i, {}).get("paginas", 0) > CORTO]
                if largas and all(any(parecidas(x, y) for x in textos[largas[0]] for y in textos[i]) for i in largas[1:]):
                    self.sumar(u, largas[0], propia)
                    return
        if pid is None:
            if not propia:
                pid = _nuevo_id(self.usados)
                self.fila(u, pid)
                self.a_procesar.add(pid)
                self.memoria.setdefault(pid, []).append(u)
            return
        if propia:
            self.borrar(propia["id"])
        activa = any(c["id"] == pid and not c.get("repetida") and k in presentes for k, c in otros.items())
        if activa and not self.mas_completa(u, pid):
            self.fila(u, pid, "si")
            return
        crece = self.mas_completa(u, pid)
        self.usar(u, pid, presentes)
        self.memoria.setdefault(pid, []).append(u)
        if crece:
            self.cambiaron.add(pid)

    def sumar(self, u: Unidad, pid: str, propia: dict | None) -> None:
        if propia:
            self.borrar(propia["id"])
        self.fila(u, pid, "parte")
        self.a_procesar.add(pid)
        self.cambiaron.add(pid)
        self.memoria.setdefault(pid, []).append(u)


def ingestar(r: Rutas, carpeta: Path | None = None, motor: str = "rapido", rehacer: bool = False,
             progreso=print) -> list[dict]:
    """Procesa los PDF de la carpeta (por defecto la de originales), un paciente por historia (ver arriba).
    Devuelve un resumen SIN datos personales."""
    carpeta = Path(carpeta or r.originales).expanduser()
    grupos, referencias = agrupar(carpeta)
    if not grupos:
        raise FileNotFoundError(f"No hay PDF de historias en {carpeta}")
    if referencias:
        progreso(f"{referencias} archivo(s) de referencia sin ingresar (carpeta '{CARPETA_REFERENCIAS}' "
                 f"o nombre que empieza con 'registro').")
    cfg = Config.cargar(r.anonimizacion)
    con = db.conectar(r)
    equipo = Equipo(sum(len(g.archivos) for g in grupos), Config.cargar, r.anonimizacion)
    resumen = []
    try:
        inicio = time.monotonic()
        c = _Carga(r, con, cfg, motor, rehacer, progreso, equipo)
        c.adelantar(grupos)
        c.total = sum(len(g.archivos) for g in grupos)
        unidades = [u for g in grupos for u in c.unidades(g)]
        c.asignar(unidades)
        por_id: dict[str, list[Unidad]] = {}
        for u in unidades:
            f = c.claves[u.clave]
            por_id.setdefault(f["id"], [])
            if f.get("repetida") != "si":
                por_id[f["id"]].append(u)
        nuevos = {k: f for k, f in c.claves.items() if f["id"] in c.a_procesar}
        con.commit()
        # lo que todavía no se procesó no se anota: si se corta, la próxima vez sigue desde ahí
        listas = {k: f for k, f in c.claves.items() if k not in nuevos}
        anteriores = _leer_claves(r)
        for k, f in nuevos.items():
            if k in anteriores and f["id"] in c.info:
                listas[k] = {**f, "huella": "", "archivo": ""}
        _escribir_claves(r, listas)
        reparto = (time.monotonic() - inicio) / max(1, len(c.a_procesar))

        def trabajo(us):
            us.sort(key=lambda u: c.claves[u.clave].get("repetida") == "parte")
            for u in us:
                c.leer(u)
            archivos = [a for u in us for a in u.archivos]
            pista = " ".join([*(u.clave.split("#")[0].rstrip("/") for u in us), *(a.stem for a in archivos)])
            return [t for u in us for t in u.paginas], cfg, pista

        hechos = 0
        cola = [p for p in sorted(por_id) if p in c.a_procesar]
        for pid, us in sorted(por_id.items()):
            if pid not in c.a_procesar:
                resumen.append({"paciente": pid, "resultado": "ya ingresado"})
                continue
            inicio = time.monotonic()
            for otro in cola[hechos:hechos + equipo.n + 1]:  # las que siguen se adelantan; se guardan en orden, de a una
                equipo.pedir(("tapar", otro), anonimizar, *trabajo(por_id[otro]))
            archivos = [a for u in us for a in u.archivos]
            res = equipo.tomar(("tapar", pid), anonimizar, *trabajo(us))
            db.guardar_paciente(con, pid, res.paginas, res.estado)
            for u in us:
                f = _fila(pid, u.clave, u.nombres, res)
                if len(us) > 1:                              # cada archivo con su propia cédula
                    f["documento_detectado"] = " ".join(sorted(u.documentos))
                c.claves[u.clave] = {**f, "repetida": c.claves[u.clave].get("repetida", ""), "huella": u.huella}
                u.paginas = u.limpias = None
            listas.update({k: f for k, f in c.claves.items() if f["id"] == pid})
            _escribir_claves(r, listas)
            anotar(con, pid, "carga", time.monotonic() - inicio + reparto)
            item = {"paciente": pid, "archivos": len(archivos), "paginas": len(res.paginas),
                    "anonimizacion": res.estado, "restos": res.restos,
                    "nombre_detectado": bool(res.identidad.nombres),
                    "dia0_detectado": res.identidad.referencia is not None}
            if res.tapados:
                item["datos_tapados_al_final"] = res.tapados
            if any(u.separada for u in us):
                item["aviso"] = AVISO_SEPARADOS
            elif pid in c.cambiaron and pid in c.previos:
                item["aviso"] = "cambiaron los archivos: revisar las páginas citadas en variables ya cargadas"
            resumen.append(item)
            partes = f" ({len(archivos)} archivos)" if len(archivos) > 1 else ""
            hechos += 1
            progreso(f"[{hechos} de {len(c.a_procesar)}] Paciente {pid}: {len(res.paginas)} páginas{partes}, anonimización {res.estado}"
                     + (" — cambiaron los archivos, revisar páginas citadas" if pid in c.cambiaron and pid in c.previos else ""))
    finally:
        equipo.cerrar()
        con.close()
    return resumen


def _mismo(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def importar(r: Rutas, origen: Path, motor: str = "rapido", progreso=print) -> dict:
    """Copia a la carpeta privada de originales los PDF de `origen` (un PDF o una carpeta) e ingresa los
    pacientes nuevos. Respeta la misma organización que `agrupar` (subcarpetas, partes entre paréntesis,
    referencias). Devuelve un resumen SIN datos personales: ni nombres de archivo ni rutas."""
    origen = Path(origen).expanduser()
    if not origen.exists():
        raise FileNotFoundError("No existe la carpeta o archivo indicado.")
    r_orig = r.originales.resolve()
    o = origen.resolve()
    if o == r_orig or o.is_relative_to(r_orig) or o.is_relative_to(r.vault.resolve()):
        raise ValueError("Indicá la carpeta donde están los PDF descargados, no el Vault ni la carpeta privada.")
    # Cada paciente importado queda en su propia subcarpeta, para que no se mezcle con otros por el nombre.
    if origen.is_file():
        if origen.suffix.lower() != ".pdf":
            raise ValueError("El archivo indicado no es un PDF.")
        copias = [(origen, r.originales / origen.stem.strip() / origen.name)]
    else:
        copias = []
        grupos, _ = agrupar(origen)
        for g in grupos:
            sub = g.clave.rstrip("/") if g.clave.endswith("/") else g.archivos[0].stem.strip()
            copias += [(p, r.originales / sub / p.name) for p in g.archivos]
        for item in origen.iterdir():
            pdfs = ([item] if _es_pdf(item) and es_referencia(item) else
                    [p for p in item.iterdir() if _es_pdf(p) and
                     (_plano(item.name) == CARPETA_REFERENCIAS or es_referencia(p))] if item.is_dir() else [])
            copias += [(p, r.originales / CARPETA_REFERENCIAS / p.name) for p in pdfs]
        if not copias:
            raise FileNotFoundError("No hay PDF en la carpeta indicada.")
    choques = sum(1 for a, b in copias if b.exists() and not _mismo(a, b))
    if choques:
        raise ValueError(f"{choques} archivo(s) ya existen en originales con el mismo nombre y distinto contenido. "
                         "Renombralos antes de importar.")
    nuevos = 0
    for a, b in copias:
        if not b.exists():
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(a.read_bytes())
            nuevos += 1
    if origen.is_dir():  # planilla de paraclínicas que venga en la misma carpeta
        from .paraclinicas import traer
        traer(r, origen)
    # qué grupos de originales corresponden a lo importado
    destinos = {b.resolve() for _, b in copias}
    grupos, _ = agrupar(r.originales)
    claves_importadas = set()
    for g in grupos:
        if any(p.resolve() in destinos for p in g.archivos):
            claves_importadas |= {g.clave} | {_clave_separada(g, p) for p in g.archivos}
    resumen = ingestar(r, None, motor, False, progreso)
    ids = {fila["id"] for k, fila in _leer_claves(r).items() if k in claves_importadas}
    con = db.conectar(r)
    try:
        estado = {f["id"]: f for f in con.execute("SELECT id, paginas, anonimizacion FROM pacientes")}
    finally:
        con.close()
    pacientes = []
    for item in resumen:
        if item["paciente"] not in ids:
            continue
        if "resultado" in item:  # ya estaba ingresado
            f = estado[item["paciente"]]
            item = {"paciente": item["paciente"], "resultado": "ya ingresado", "paginas": f["paginas"],
                    "anonimizacion": f["anonimizacion"]}
        pacientes.append(item)
    return {"archivos_copiados": nuevos,
            "referencias_sin_ingresar": sum(1 for _, b in copias if b.parent.name == CARPETA_REFERENCIAS),
            "pacientes": pacientes}


def estado_general(r: Rutas) -> dict:
    """Resumen para el inicio de una sesión, SIN datos personales: si está configurado, cuántas historias
    esperan ser cargadas y cómo van los pacientes. No crea nada."""
    if not (r.vault.exists() and r.originales.exists()):
        return {"configurado": False}
    grupos, referencias = agrupar(r.originales)
    claves = _leer_claves(r)
    sin_cargar = sum(1 for g in grupos if g.clave not in claves
                     and not all(_clave_separada(g, p) in claves for p in g.archivos))
    pacientes: dict[str, int] = {}
    por_estado: dict[str, list[str]] = {k: [] for k in SIN_CONFIRMAR}
    if r.db.exists():
        con = db.conectar(r)
        try:
            for f in con.execute("SELECT id, estado, anonimizacion FROM pacientes ORDER BY id"):
                pacientes[f["estado"]] = pacientes.get(f["estado"], 0) + 1
                if f["anonimizacion"] in por_estado:
                    por_estado[f["anonimizacion"]].append(f["id"])
        finally:
            con.close()
    e = {"configurado": True, "historias_sin_cargar": sin_cargar, "referencias": referencias,
         "pacientes": pacientes}
    for clave, k in (("historias_para_volver_a_cargar", "revisar"), ("pacientes_con_aviso_de_datos", "con_aviso"),
                     ("historias_sin_texto", "sin_texto")):
        if por_estado[k]:
            e[clave] = por_estado[k]
    from .duplicados import posibles
    if repetidas := posibles(r):
        e["historias_repetidas"] = repetidas
    from .paraclinicas import estado as estado_planilla
    planilla = estado_planilla(r)
    if planilla:
        e["planilla_de_paraclinicas"] = planilla
    return e


def buscar_numero(r: Rutas, texto: str) -> list[str]:
    """Busca, en la tabla privada, qué número de paciente corresponde a un nombre o archivo que dijo el usuario.
    Devuelve SOLO los números (nunca el nombre ni el archivo)."""
    palabras = [w for w in re.split(r"\W+", _plano(texto)) if len(w) > 1]
    if not palabras:
        return []
    ids = []
    for fila in _leer_claves(r).values():
        base = _plano(" ".join(str(fila.get(k, "")) for k in ("grupo", "archivo", "nombre_detectado")))
        if all(w in base for w in palabras):
            ids.append(fila["id"])
    return sorted(set(ids))


def abrir_carpeta(r: Rutas) -> None:
    """Abre la carpeta de historias en el explorador de archivos del sistema."""
    import os
    import subprocess
    import sys

    r.originales.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(r.originales)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(r.originales)], check=False)
    else:
        subprocess.run(["xdg-open", str(r.originales)], check=False)
