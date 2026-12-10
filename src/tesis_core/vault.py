"""Ubicación del Vault y de la carpeta privada.

Vault (se puede compartir con la IA):      ~/TesisVault      o $TESIS_VAULT
Privado (NUNCA se comparte con la IA):     ~/TesisPrivado    o $TESIS_PRIVADO
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path


@dataclass(frozen=True)
class Rutas:
    vault: Path
    privado: Path

    @property
    def db(self) -> Path:
        return self.vault / "tesis.sqlite"

    @property
    def diccionario(self) -> Path:
        return self.vault / "diccionario.yaml"

    @property
    def exportes(self) -> Path:
        return self.vault / "exportes"

    @property
    def originales(self) -> Path:
        return self.privado / "originales"

    @property
    def claves(self) -> Path:
        return self.privado / "claves.csv"

    @property
    def anonimizacion(self) -> Path:
        return self.privado / "anonimizacion.yaml"


def rutas(vault: str | Path | None = None, privado: str | Path | None = None) -> Rutas:
    v = Path(vault or os.environ.get("TESIS_VAULT") or Path.home() / "TesisVault").expanduser()
    p = Path(privado or os.environ.get("TESIS_PRIVADO") or Path.home() / "TesisPrivado").expanduser()
    return Rutas(v.resolve(), p.resolve())


def _plantilla(nombre: str) -> str:
    return resources.files("tesis_core.plantillas").joinpath(nombre).read_text(encoding="utf-8")


def inicializar(r: Rutas) -> list[str]:
    """Crea las carpetas y copia las plantillas que falten. No pisa nada existente."""
    if r.privado == r.vault or r.privado.is_relative_to(r.vault):
        raise ValueError("La carpeta privada no puede estar dentro del Vault.")
    creados: list[str] = []
    for carpeta in (r.vault, r.exportes, r.exportes / "resumenes", r.privado, r.originales):
        if not carpeta.exists():
            carpeta.mkdir(parents=True)
            creados.append(str(carpeta))
    for destino, plantilla in (
        (r.diccionario, "diccionario.yaml"),
        (r.vault / "INSTRUCCIONES.md", "INSTRUCCIONES.md"),
        (r.anonimizacion, "anonimizacion.yaml"),
    ):
        if not destino.exists():
            destino.write_text(_plantilla(plantilla), encoding="utf-8")
            creados.append(str(destino))
    from . import db

    db.conectar(r).close()
    return creados

