"""Leer y anonimizar varias historias a la vez. Los procesos solo leen y devuelven texto: decidir de qué paciente es cada
archivo y escribir en la base lo sigue haciendo uno solo, en orden, así que nada se puede pisar. Si un proceso falla, esa
historia se hace de a una, con las mismas funciones."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

MINIMO = 4                  # con menos archivos no vale la pena abrir procesos


def cuantos() -> int:
    if v := os.environ.get("TESIS_PROCESOS", ""):
        return max(1, int(v)) if v.isdigit() else 1
    return max(1, min(3, (os.cpu_count() or 1) // 2))


class Equipo:
    """`pedir` adelanta un trabajo; `tomar` da su resultado o, si no se pidió o falló, lo hace en el momento."""

    def __init__(self, trabajos: int, preparar=None, *args):
        self.preparar, self.args = preparar, args          # lo que cada proceso tiene que cargar antes de empezar
        self.n = cuantos() if trabajos >= MINIMO else 1
        self.pool = None
        self.pedidos: dict = {}

    def pedir(self, clave, f, *args) -> None:
        if self.n < 2 or clave in self.pedidos:
            return
        try:
            self.pool = self.pool or ProcessPoolExecutor(self.n, mp_context=get_context("spawn"),
                                                     initializer=self.preparar, initargs=self.args)
            self.pedidos[clave] = self.pool.submit(f, *args)
        except Exception:  # noqa: BLE001 - sin procesos se sigue de a una
            self.n = 1

    def tomar(self, clave, f, *args):
        pedido = self.pedidos.pop(clave, None)
        if pedido is not None:
            try:
                return pedido.result()
            except Exception:  # noqa: BLE001 - se rehace acá; si el problema es el archivo, el error sale igual que siempre
                pass
        return f(*args)

    def cerrar(self) -> None:
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
