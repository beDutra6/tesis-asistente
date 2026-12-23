"""Base SQLite del Vault. Solo contiene texto ANONIMIZADO."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .vault import Rutas

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pacientes (
    id            TEXT PRIMARY KEY,          -- '001'
    paginas       INTEGER NOT NULL,
    estado        TEXT NOT NULL DEFAULT 'pendiente',   -- pendiente | en_proceso | completo
    anonimizacion TEXT NOT NULL DEFAULT 'sin_verificar', -- ok | con_aviso | sin_texto | sin_verificar
    nota          TEXT,
    ingresado     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paginas (
    paciente TEXT NOT NULL REFERENCES pacientes(id),
    pagina   INTEGER NOT NULL,
    texto    TEXT NOT NULL,
    PRIMARY KEY (paciente, pagina)
);
CREATE VIRTUAL TABLE IF NOT EXISTS paginas_fts USING fts5(
    texto, paciente UNINDEXED, pagina UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS valores (
    paciente    TEXT NOT NULL REFERENCES pacientes(id),
    bloque      TEXT NOT NULL,
    variable    TEXT NOT NULL,
    valor       TEXT NOT NULL,             -- JSON
    pagina      TEXT,                      -- '12' o '12,15' o 'calculado'
    nota        TEXT,
    actualizado TEXT NOT NULL,
    PRIMARY KEY (paciente, bloque, variable)
);
CREATE TABLE IF NOT EXISTS ediciones (       -- cambios hechos a mano desde la pantalla de pacientes
    paciente TEXT NOT NULL,
    clave    TEXT NOT NULL,
    antes    TEXT,                           -- JSON {valor, pagina, nota} o NULL
    despues  TEXT NOT NULL,                  -- JSON {valor, pagina, nota}
    fecha    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paraclinicas (    -- todas las filas de la planilla del médico; un paciente puede tener varias TQT
    paciente TEXT NOT NULL REFERENCES pacientes(id),
    momento  TEXT NOT NULL,                  -- ingreso | tqt
    numero   INTEGER NOT NULL,               -- nº de TQT (1, 2, ...); 0 = ingreso
    fecha    TEXT,                           -- AAAA-MM-DD
    examen   TEXT NOT NULL,
    valor    REAL NOT NULL,
    PRIMARY KEY (paciente, momento, numero, examen)
);
CREATE TABLE IF NOT EXISTS actividad (       -- para medir cuánto lleva cada paciente (tiempos.py)
    paciente TEXT NOT NULL,
    accion   TEXT NOT NULL,                  -- carga | leer | buscar | mapa | guardar | completo
    segundos REAL,                           -- solo en la carga
    fecha    TEXT NOT NULL
);
DROP VIEW IF EXISTS datos;
CREATE VIEW datos AS
    SELECT paciente, bloque, variable, bloque || '.' || variable AS clave,
           CASE WHEN json_type(valor) = 'object' THEN json_extract(valor, '$.valor')
                ELSE json_extract(valor, '$') END AS valor,
           pagina, nota
    FROM valores;
"""


def conectar(r: Rutas) -> sqlite3.Connection:
    r.vault.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(r.db)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con


def copia(r: Rutas, version: str = "", conservar: int = 7) -> None:
    """Una copia de la base por día y por versión, antes del primer cambio. Quedan las últimas en 'historial'."""
    if not r.db.exists():
        return
    hist = r.vault / "historial"
    destino = hist / f"tesis-{datetime.now():%Y%m%d}{'-v' + version if version else ''}.sqlite"
    if destino.exists():
        return
    hist.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    origen, copia_ = sqlite3.connect(r.db), sqlite3.connect(parcial)
    try:
        origen.backup(copia_)
    finally:
        copia_.close()
        origen.close()
    parcial.replace(destino)
    for vieja in sorted(hist.glob("tesis-*.sqlite"), key=lambda p: p.stat().st_mtime)[:-conservar]:
        vieja.unlink()


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def guardar_paciente(con: sqlite3.Connection, pid: str, paginas: list[str], anonimizacion: str) -> None:
    con.execute("DELETE FROM paginas WHERE paciente=?", (pid,))
    con.execute("DELETE FROM paginas_fts WHERE paciente=?", (pid,))
    con.execute(
        "INSERT INTO pacientes(id, paginas, anonimizacion, ingresado) VALUES (?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET paginas=excluded.paginas, anonimizacion=excluded.anonimizacion, "
        "ingresado=excluded.ingresado",
        (pid, len(paginas), anonimizacion, ahora()),
    )
    for i, texto in enumerate(paginas, start=1):
        con.execute("INSERT INTO paginas VALUES (?,?,?)", (pid, i, texto))
        con.execute("INSERT INTO paginas_fts(texto, paciente, pagina) VALUES (?,?,?)", (texto, pid, i))
    con.commit()


def guardar_valor(con, pid, bloque, variable, valor, pagina, nota) -> None:
    con.execute(
        "INSERT INTO valores VALUES (?,?,?,?,?,?,?) ON CONFLICT(paciente, bloque, variable) DO UPDATE SET "
        "valor=excluded.valor, pagina=excluded.pagina, nota=excluded.nota, actualizado=excluded.actualizado",
        (pid, bloque, variable, json.dumps(valor, ensure_ascii=False), pagina, nota, ahora()),
    )


def valores_de(con, pid: str) -> dict[tuple[str, str], dict]:
    filas = con.execute("SELECT * FROM valores WHERE paciente=?", (pid,)).fetchall()
    return {
        (f["bloque"], f["variable"]): {"valor": json.loads(f["valor"]), "pagina": f["pagina"], "nota": f["nota"]}
        for f in filas
    }
