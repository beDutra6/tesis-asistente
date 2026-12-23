"""Cargar en paralelo tiene que dar exactamente la misma base que cargar de a una. Datos inventados."""
import csv

import pytest
from ficticias import escribir_pdf as pdf

from tesis_core import db, paralelo
from tesis_core import servicio as s
from tesis_core.ingesta import ingestar
from tesis_core.vault import inicializar, rutas

L = "BCDFGLMNPR"


def _enc(i):
    return [f"Nombre: {L[i]}ARNEDO {L[-1 - i]}OLIVERI, Persona{L[i].lower()}    C.I.: 3.4{i:02d}.7{i:02d}-1    Tel: 099 123 4{i:02d}"]


def _larga(i, n=12):
    return [[f"Fecha de ingreso: 0{1 + i}/02/2023", f"{L[i]}ARNEDO evoluciona, caso {i} hoja {p} con texto propio",
             "Médico: tratante de guardia"] for p in range(n)]


def _todo(r):
    con = db.conectar(r)
    out = [[tuple(f) for f in con.execute(q)] for q in (
        "SELECT * FROM paginas ORDER BY paciente, pagina", "SELECT id, paginas, estado, anonimizacion, nota FROM pacientes ORDER BY id",
        "SELECT paciente, clave, valor, pagina FROM datos ORDER BY 1, 2")]
    con.close()
    with r.claves.open(encoding="utf-8", newline="") as f:
        # la huella no: cada PDF inventado lleva adentro la hora en que se creó
        out.append(sorted(tuple((k, v) for k, v in x.items() if k != "huella") for x in csv.DictReader(f)))
    return out


def _vida(tmp_path, nombre):
    """Primera carga, datos extraídos, y después archivos movidos, repetidos, nuevos y más largos."""
    r = rutas(tmp_path / nombre / "v", tmp_path / nombre / "p")
    inicializar(r)
    o, etapas = r.originales, []
    for i in range(5):
        pdf(o / f"h{i}.pdf", _enc(i), _larga(i))
    pdf(o / "mezcla" / "a.pdf", _enc(5), _larga(5))
    pdf(o / "mezcla" / "b.pdf", _enc(6), _larga(6))
    ingestar(r, progreso=lambda *_: None)
    etapas.append(_todo(r))
    s.guardar(r, "2", {"generales.edad": {"valor": 60, "pagina": "2"}})
    (o / "h1.pdf").rename(o / "otro nombre.pdf")
    pdf(o / "copia" / "z.pdf", _enc(2), _larga(2))
    pdf(o / "h3.pdf", _enc(3), _larga(3, 15))
    pdf(o / "informe.pdf", _enc(0), [["DESCRIPCION OPERATORIA", "TQT percutanea guiada por FBC"]])
    pdf(o / "nueva.pdf", _enc(7), _larga(7))
    for _ in range(2):
        ingestar(r, progreso=lambda *_: None)
        etapas.append(_todo(r))
    return etapas


def test_da_lo_mismo_que_de_a_una(tmp_path, monkeypatch):
    monkeypatch.setenv("TESIS_PROCESOS", "1")
    una = _vida(tmp_path, "una")
    usados = []
    original = paralelo.Equipo.cerrar
    monkeypatch.setattr(paralelo.Equipo, "cerrar", lambda self: (usados.append(self.pool is not None), original(self)))
    monkeypatch.setenv("TESIS_PROCESOS", "3")
    varias = _vida(tmp_path, "varias")
    assert usados == [True, True, False]                     # la última no tenía nada nuevo: no abre procesos
    assert varias == una
    assert len(una[-1][1]) == 8 and ("002", "generales.edad", 60, "2") in una[-1][2]


@pytest.mark.parametrize("falla", ["al abrir", "al trabajar"])
def test_si_fallan_los_procesos_se_hace_de_a_una(tmp_path, monkeypatch, falla):
    monkeypatch.setenv("TESIS_PROCESOS", "1")
    una = _vida(tmp_path, "una")

    class Rota:
        def __init__(self, *a, **k):
            if falla == "al abrir":
                raise OSError("sin procesos")

        def submit(self, *a):
            from concurrent.futures import Future
            f = Future()
            f.set_exception(RuntimeError("se cerró"))
            return f

        def shutdown(self, **k):
            pass
    monkeypatch.setenv("TESIS_PROCESOS", "3")
    monkeypatch.setattr(paralelo, "ProcessPoolExecutor", Rota)
    assert _vida(tmp_path, "rota") == una


def test_un_pdf_roto_avisa_igual_en_paralelo(tmp_path, monkeypatch):
    errores = []
    for n in ("1", "3"):
        monkeypatch.setenv("TESIS_PROCESOS", n)
        r = rutas(tmp_path / n / "v", tmp_path / n / "p")
        inicializar(r)
        for i in range(4):
            pdf(r.originales / f"h{i}.pdf", _enc(i), _larga(i))
        (r.originales / "rota.pdf").write_bytes(b"esto no es un pdf")
        with pytest.raises(Exception) as e:
            ingestar(r, progreso=lambda *_: None)
        errores.append(type(e.value))
    assert errores[0] is errores[1]


def test_si_se_corta_en_paralelo_sigue(tmp_path, monkeypatch):
    monkeypatch.setenv("TESIS_PROCESOS", "3")
    r = rutas(tmp_path / "v", tmp_path / "p")
    inicializar(r)
    for i in range(6):
        pdf(r.originales / f"h{i}.pdf", _enc(i), _larga(i))

    def cortar(m):
        if m.startswith("[2 de"):
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        ingestar(r, progreso=cortar)
    assert len(_todo(r)[1]) == 2
    res = ingestar(r, progreso=lambda *_: None)
    assert [x["resultado"] for x in res if "resultado" in x] == ["ya ingresado"] * 2 and len(_todo(r)[1]) == 6
