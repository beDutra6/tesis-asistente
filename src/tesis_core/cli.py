"""CLI `tesis`. Uso: tesis <comando> [opciones].  `tesis --help` para ver todo."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import servicio as s
from .ingesta import importar, ingestar
from .vault import inicializar, rutas


def _json_entrada(arg: str) -> dict:
    """JSON en línea, '-' para leer de stdin, o ruta a un archivo .json."""
    if arg == "-":
        return json.loads(sys.stdin.read())
    if arg.lstrip().startswith("{"):
        return json.loads(arg)
    return json.loads(Path(arg).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tesis", description="Asistente de monografía: Vault local de historias clínicas.")
    ap.add_argument("--vault", help="Carpeta del Vault (por defecto ~/TesisVault o $TESIS_VAULT)")
    ap.add_argument("--privado", help="Carpeta privada (por defecto ~/TesisPrivado o $TESIS_PRIVADO)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Crea el Vault y la carpeta privada")
    p = sub.add_parser("ingestar", help="Procesa y anonimiza los PDF (por defecto los de la carpeta privada/originales)")
    p.add_argument("carpeta", nargs="?")
    p.add_argument("--motor", choices=["rapido", "docling"], default="rapido")
    p.add_argument("--rehacer", action="store_true", help="Vuelve a procesar pacientes ya ingresados")
    p = sub.add_parser("importar", help="Copia los PDF de una carpeta (o un PDF) a originales e ingresa los nuevos")
    p.add_argument("origen")
    p.add_argument("--motor", choices=["rapido", "docling"], default="rapido")
    p = sub.add_parser("paraclinicas", help="Suma los valores del Excel de paraclínicas a cada paciente")
    p.add_argument("archivo", nargs="?", help="Excel a traer (por defecto, el que esté en originales)")
    p.add_argument("--sin-momento", choices=["ingreso", "tqt", "ingreso_primero", "tqt_primero"],
                   help="De cuándo son los valores que la planilla no aclara")
    p = sub.add_parser("pacientes", help="Lista pacientes y su estado")
    p.add_argument("--estado", choices=["pendiente", "en_proceso", "completo"])
    p = sub.add_parser("mapa", help="Índice de páginas de un paciente")
    p.add_argument("paciente")
    p = sub.add_parser("leer", help="Lee páginas de un paciente")
    p.add_argument("paciente")
    p.add_argument("desde", type=int)
    p.add_argument("hasta", type=int, nargs="?")
    p = sub.add_parser("buscar", help="Busca texto en las historias")
    p.add_argument("consulta")
    p.add_argument("--paciente")
    p.add_argument("--limite", type=int, default=20)
    p = sub.add_parser("diccionario", help="Muestra variables y reglas")
    p.add_argument("--bloque")
    p = sub.add_parser("guardar", help="Guarda variables: JSON en línea, archivo o '-' (stdin)")
    p.add_argument("paciente")
    p.add_argument("json")
    p = sub.add_parser("ver", help="Muestra lo cargado de un paciente")
    p.add_argument("paciente")
    p = sub.add_parser("marcar", help="Cambia el estado de un paciente")
    p.add_argument("paciente")
    p.add_argument("estado", choices=["pendiente", "en_proceso", "completo"])
    p.add_argument("--nota")
    p = sub.add_parser("calcular", help="Calcula APACHE II, SAPS 3, SOFA, SOFA 2, PaFi e IMC")
    p.add_argument("paciente", nargs="?")
    sub.add_parser("tiempos", help="Cuánto llevó cargar y extraer cada paciente")
    p = sub.add_parser("no-consta", help="Datos en no_consta que la historia menciona")
    p.add_argument("paciente", nargs="?")
    sub.add_parser("reporte", help="Reporte de calidad de todos los pacientes")
    p = sub.add_parser("consultar", help="Consulta SQL de solo lectura (vista 'datos')")
    p.add_argument("sql")
    sub.add_parser("exportar", help="Genera dataset.xlsx, dataset.json y resúmenes por paciente")
    p = sub.add_parser("visor", help="Abre la pantalla de pacientes (editable) hasta Ctrl+C")
    p.add_argument("--estatico", action="store_true", help="Solo generar exportes/visor.html, de solo lectura")
    p.add_argument("--no-abrir", action="store_true", help="No abrir el navegador")

    a = ap.parse_args(argv)
    r = rutas(a.vault, a.privado)
    try:
        if a.cmd == "init":
            creados = inicializar(r)
            print(f"Vault:   {r.vault}\nPrivado: {r.privado}")
            print("Creado:\n  " + "\n  ".join(creados) if creados else "Ya existía todo.")
            print(f"\nCopiá los PDF a {r.originales} y corré: tesis ingestar")
        elif a.cmd == "ingestar":
            inicializar(r)
            from .duplicados import posibles, unir_vacios
            res = ingestar(r, Path(a.carpeta) if a.carpeta else None, a.motor, a.rehacer)
            for x in unir_vacios(r):
                print(f"Paciente {x['se_quito_el_repetido']}: repetido, se juntó con el {x['queda']}")
            for x in posibles(r):
                print("A revisar: " + json.dumps(x, ensure_ascii=False))
            revisar = [x["paciente"] for x in res if x.get("anonimizacion") in ("con_aviso", "sin_texto")]
            print(f"\n{len(res)} pacientes. Con aviso o sin texto: {', '.join(revisar) if revisar else 'ninguno'}")
        elif a.cmd == "importar":
            inicializar(r)
            res = importar(r, Path(a.origen), a.motor)
            print(f"\n{res['archivos_copiados']} archivos copiados, "
                  f"{res['referencias_sin_ingresar']} referencias sin ingresar.")
            for x in res["pacientes"]:
                print(f"Paciente {x['paciente']}: {x.get('paginas')} páginas, anonimización {x.get('anonimizacion')}"
                      + (" (ya estaba ingresado)" if x.get("resultado") else ""))
        elif a.cmd == "paraclinicas":
            from . import paraclinicas as pc
            inicializar(r)
            if a.archivo:
                pc.traer(r, Path(a.archivo))
            print(json.dumps(pc.cargar(r, a.sin_momento), ensure_ascii=False, indent=2))
        elif a.cmd == "pacientes":
            for x in s.pacientes(r, a.estado):
                print(f"Paciente {x['id']}  {x['estado']:<11} {x['paginas']:>4} págs  "
                      f"{x['variables']:>3} variables  anonimización {x['anonimizacion']}")
        elif a.cmd == "mapa":
            print(s.mapa(r, a.paciente))
        elif a.cmd == "leer":
            print(s.leer(r, a.paciente, a.desde, a.hasta))
        elif a.cmd == "buscar":
            print(s.buscar(r, a.consulta, a.paciente, a.limite))
        elif a.cmd == "diccionario":
            print(s.diccionario(r, a.bloque))
        elif a.cmd == "guardar":
            res = s.guardar(r, a.paciente, _json_entrada(a.json))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 1 if res["errores"] else 0
        elif a.cmd == "ver":
            print(s.ver(r, a.paciente))
        elif a.cmd == "marcar":
            print(s.marcar(r, a.paciente, a.estado, a.nota))
        elif a.cmd == "calcular":
            for x in (x for x in s.calcular(r, a.paciente) if "sin_datos" not in x):
                print(f"Paciente {x['paciente']}: APACHE II {x['apache_ii']} · SAPS 3 {x['saps_3']} · SOFA {x['sofa']} · SOFA 2 {x['sofa_2']} · "
                      f"PaFi {x['pafi']} · IMC {x['imc']}")
        elif a.cmd == "tiempos":
            from .tiempos import resumen
            print(resumen(r))
        elif a.cmd == "no-consta":
            from .revision import revisar as revisar_nc
            print(json.dumps(revisar_nc(r, a.paciente), ensure_ascii=False, indent=2))
        elif a.cmd == "reporte":
            print(s.reporte(r))
        elif a.cmd == "consultar":
            print(s.consultar(r, a.sql))
        elif a.cmd == "exportar":
            arch = s.exportar(r)
            print(f"Generados {len(arch)} archivos en {r.exportes}")
        elif a.cmd == "visor":
            from . import visor
            if a.estatico:
                ruta = visor.generar(r)
                print(f"Pantalla generada (solo lectura): {ruta}")
                if not a.no_abrir:
                    visor.abrir(ruta)
            else:
                srv = visor.Servidor(r)
                print(f"Pantalla de pacientes: {srv.url}\nCtrl+C para cerrar.")
                if not a.no_abrir:
                    visor.abrir_url(srv.url)
                try:
                    srv.httpd.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    srv.httpd.server_close()
    except (s.ErrorTesis, FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
