"""Toda dependencia tiene que instalarse sin compilar en Mac Intel, Mac Apple Silicon y Windows.
(La Mac del médico es Intel: cryptography 49+ no traía paquete para Intel y el asistente no arrancaba.)"""
import re
import tomllib
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / "uv.lock"


def _alcanzables(paquetes):
    raiz = paquetes["tesis-asistente"][0]
    vistos, pila = {}, [(d, d.get("marker", "")) for d in raiz.get("dependencies", [])]
    while pila:
        dep, marker = pila.pop()
        for p in paquetes.get(dep["name"], []):
            if "version" in dep and p["version"] != dep["version"]:
                continue
            clave = (p["name"], p["version"], tuple(dep.get("extra", [])))
            if clave in vistos:
                continue
            vistos[clave] = (p, marker)
            hijos = list(p.get("dependencies", []))
            for extra in dep.get("extra", []):  # ej. pyjwt[crypto] -> cryptography
                hijos += p.get("optional-dependencies", {}).get(extra, [])
            pila += [(d, " and ".join(x for x in (marker, d.get("marker", "")) if x)) for d in hijos]
    return vistos.values()


def test_paquetes_listos_para_las_tres_plataformas():
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    paquetes = {}
    for p in lock["package"]:
        paquetes.setdefault(p["name"], []).append(p)
    malos = []
    for p, marker in _alcanzables(paquetes):
        if p.get("source", {}).get("editable") or p.get("source", {}).get("virtual"):
            continue
        ruedas = [w["url"].rsplit("/", 1)[1] for w in p.get("wheels", [])]
        hay = lambda patron: any(re.search(patron, w) for w in ruedas)  # noqa: E731
        plataformas = {"Mac Intel": r"none-any|macosx_[\d_]+_(x86_64|universal2)",
                       "Mac Apple Silicon": r"none-any|macosx_[\d_]+_(arm64|universal2)",
                       "Windows": r"none-any|win_amd64"}
        for nombre, patron in plataformas.items():
            solo_otra = ("win32" in marker and nombre != "Windows") or (
                "darwin" in marker and nombre == "Windows") or (
                "x86_64" in marker and "darwin" in marker and nombre == "Mac Apple Silicon")
            if not solo_otra and not hay(patron):
                malos.append(f"{p['name']} {p['version']}: sin paquete para {nombre}")
    assert not malos, malos
