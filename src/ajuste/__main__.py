"""Uso: python -m ajuste descargar | generar | calcular | mcp"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import httpx

from . import fuentes, indices
from .calculo import ajustar, cargar_compras, comparar, juntar, por_proveedor
from .generar import generar

RAIZ = Path(__file__).resolve().parents[2]


def _pct(x) -> str:
    return "sin datos" if x is None else f"{round(100 * x, 1) + 0:+.1f} %"  # + 0 evita "-0.0"


def _gasto(ajustadas):
    """Variación del gasto nominal: mezcla precio, cantidad y artículos. Solo para contrastar."""
    actual, anterior = (sum(x.compra.importe for x in ajustadas if x.periodo == p) for p in ("ACTUAL", "ANTERIOR"))
    return actual / anterior - 1 if anterior else None


def _descargar(a) -> int:
    con = fuentes.abrir(a.base)
    with httpx.Client(timeout=30, follow_redirects=True) as cliente:
        informe = fuentes.descargar(con, cliente)
    for serie, r in informe.items():
        if "error" in r:
            copia = f"se usa la copia local del {r['copia']}" if r["copia"] else "y no hay copia local"
            print(f"AVISO {serie}: {r['error']}; {copia}")
        else:
            print(f"{serie}: último dato {r['ultimo']}, {r['nuevos']} nuevos, {r['corregidos']} corregidos")
    if any("error" in r and not r["copia"] for r in informe.values()):
        return 1
    ipc = indices.armar_ipc(fuentes.leer_serie(con, "ipc"), fuentes.leer_serie(con, "inflacion"))
    print(f"Mes base: {max(ipc)} ({ipc[max(ipc)].marca})")
    if a.salida:
        indices.guardar(a.salida, ipc, fuentes.leer_serie(con, "dolar"))
        print(f"ipc.csv y dolar.csv en {a.salida}")
    return 0


def _calcular(a) -> int:
    ipc, dolar = indices.cargar(a.datos)
    compras, proveedores = cargar_compras(a.datos)
    ajustadas = ajustar(compras, ipc, dolar)
    articulos, sin_par = comparar(ajustadas)
    resumen = por_proveedor(articulos)
    gasto = {c: _gasto([x for x in ajustadas if x.compra.cuit == c]) for c in resumen}
    print(f"Líneas: {len(compras)} | mes base: {max(ipc)} ({ipc[max(ipc)].marca})")
    print("IPC usado: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(x.marca for x in ajustadas).items())))
    print(f"Líneas sin dólar: {sum(x.usd is None for x in ajustadas)}")
    print(f"{'Proveedor':<20}{'Gasto':>10}{'Nominal':>10}{'Real':>10}  {'Clasificación':<16}{'Sobrecosto real':>18}")
    for cuit, v in sorted(resumen.items(), key=lambda x: -x[1].real):
        print(f"{proveedores[cuit]:<20}{_pct(gasto[cuit]):>10}{_pct(v.nominal):>10}{_pct(v.real):>10}  {v.clase:<16}{v.sobrecosto:>18,.2f}")
    t = juntar(articulos.values())
    print(f"{'Total':<20}{_pct(_gasto(ajustadas)):>10}{_pct(t.nominal):>10}{_pct(t.real):>10}  {'':<16}{t.sobrecosto:>18,.2f}")
    print("Sin comparación: " + (", ".join(f"{proveedores[c]} {art}" for c, art in sin_par) or "ninguno"))
    if a.salida:
        a.salida.mkdir(parents=True, exist_ok=True)
        with open(a.salida / "lineas.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["id_linea", "marca", "periodo", "importe", "importe_constante", "importe_usd"])
            w.writerows([x.compra.id_linea, x.marca, x.periodo, x.compra.importe, x.constante, x.usd]
                        for x in ajustadas)
        with open(a.salida / "articulos.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["cuit_proveedor", "articulo", "nominal", "real", "sobrecosto"])
            w.writerows([c, art, f"{v.nominal:.8f}", f"{v.real:.8f}", f"{v.sobrecosto:.4f}"]
                        for (c, art), v in articulos.items())
        with open(a.salida / "proveedores.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["cuit_proveedor", "nominal", "real", "clase", "sobrecosto", "gasto"])
            w.writerows([c, f"{v.nominal:.8f}", f"{v.real:.8f}", v.clase, f"{v.sobrecosto:.4f}", f"{gasto[c]:.8f}"]
                        for c, v in resumen.items())
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="ajuste")
    sub = p.add_subparsers(dest="accion", required=True)
    d = sub.add_parser("descargar", help="actualiza la copia local del IPC y del dólar")
    d.add_argument("--base", type=Path, default=RAIZ / "data" / "indices.sqlite")
    d.add_argument("--salida", type=Path, help="carpeta donde dejar ipc.csv y dolar.csv")
    g = sub.add_parser("generar", help="regenera las compras sintéticas")
    c = sub.add_parser("calcular", help="aumento real de cada proveedor")
    c.add_argument("--salida", type=Path, help="carpeta para los CSV con el resultado")
    m = sub.add_parser("mcp", help="servidor MCP para usar desde un asistente de IA")
    m.add_argument("--base", type=Path, default=RAIZ / "data" / "indices.sqlite")
    for s in (g, c):
        s.add_argument("--datos", type=Path, default=RAIZ / "data" / "sample")
    a = p.parse_args()
    if a.accion == "mcp":
        from .servidor import crear  # solo acá: el paquete mcp es opcional
        crear(a.base).run()
        return 0
    if a.accion == "generar":
        generar(a.datos)
        print(f"Compras sintéticas en {a.datos}")
        return 0
    return _descargar(a) if a.accion == "descargar" else _calcular(a)


if __name__ == "__main__":
    sys.exit(main())
