"""Pasa las compras a pesos constantes y mide el aumento real de cada proveedor."""
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .indices import Indice, dolar_del_dia, sumar_meses

CENTAVO = Decimal("0.01")
MARGEN = Decimal("0.02")
CERO = Decimal(0)


@dataclass(frozen=True)
class Compra:
    id_linea: str
    fecha: date
    cuit: str
    articulo: str
    cantidad: Decimal
    precio: Decimal

    @property
    def importe(self) -> Decimal:
        return _centavos(self.cantidad * self.precio)

    @property
    def mes(self) -> str:
        return f"{self.fecha:%Y-%m}"


@dataclass(frozen=True)
class Ajustada:
    compra: Compra
    marca: str  # OFICIAL, PROVISORIO o SIN_INDICE
    periodo: str  # ACTUAL, ANTERIOR u OTRO
    constante: Decimal | None
    usd: Decimal | None


@dataclass(frozen=True)
class Variacion:
    """Lo pagado ahora contra las mismas cantidades a los precios del año anterior."""
    actual: Decimal
    esperado: Decimal
    actual_nominal: Decimal
    esperado_nominal: Decimal

    @property
    def real(self) -> Decimal | None:
        return self.actual / self.esperado - 1 if self.esperado else None

    @property
    def nominal(self) -> Decimal | None:
        return self.actual_nominal / self.esperado_nominal - 1 if self.esperado_nominal else None

    @property
    def sobrecosto(self) -> Decimal:
        return self.actual - self.esperado

    @property
    def clase(self) -> str:
        if self.real is None:
            return "SIN_COMPARACION"
        return "POR_ENCIMA" if self.real > MARGEN else "POR_DEBAJO" if self.real < -MARGEN else "EN_LINEA"


def _centavos(x: Decimal) -> Decimal:
    return x.quantize(CENTAVO, ROUND_HALF_UP)


def cargar_compras(carpeta: Path) -> tuple[list[Compra], dict[str, str]]:
    with open(carpeta / "proveedores.csv", encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))
    proveedores = {r["cuit_proveedor"]: r["proveedor"] for r in filas}
    if len(proveedores) != len(filas):
        raise ValueError("Hay proveedores repetidos en proveedores.csv")
    compras, vistos = [], set()
    with open(carpeta / "compras.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            c = Compra(r["id_linea"], date.fromisoformat(r["fecha_oc"]), r["cuit_proveedor"], r["articulo"],
                       Decimal(r["cantidad"]), Decimal(r["precio_unitario"]))
            if c.id_linea in vistos:
                raise ValueError(f"Línea repetida: {c.id_linea}")
            if c.cuit not in proveedores:
                raise ValueError(f"{c.id_linea}: el proveedor no está en proveedores.csv")
            if c.cantidad <= 0 or c.precio <= 0:
                raise ValueError(f"{c.id_linea}: cantidad y precio tienen que ser mayores que cero")
            vistos.add(c.id_linea)
            compras.append(c)
    return compras, proveedores


def ajustar(compras: list[Compra], ipc: dict[str, Indice], dolar: dict[date, Decimal]) -> list[Ajustada]:
    base = max(ipc)
    actual = {sumar_meses(base, -n) for n in range(3)}
    anterior = {sumar_meses(m, -12) for m in actual}
    res = []
    for c in compras:
        i = ipc.get(c.mes)
        tc = dolar_del_dia(dolar, c.fecha)
        res.append(Ajustada(
            c,
            i.marca if i else "SIN_INDICE",
            "ACTUAL" if c.mes in actual else "ANTERIOR" if c.mes in anterior else "OTRO",
            _centavos(c.importe * ipc[base].valor / i.valor) if i else None,
            _centavos(c.importe / tc[1]) if tc else None,
        ))
    return res


def comparar(ajustadas: list[Ajustada]) -> tuple[dict[tuple[str, str], Variacion], list[tuple[str, str]]]:
    """Variación por (proveedor, artículo) y artículos que faltan en alguno de los dos períodos."""
    suma = defaultdict(lambda: [CERO, CERO, CERO])  # cantidad, constante, nominal
    for a in ajustadas:
        if a.periodo != "OTRO" and a.constante is not None:
            s = suma[a.compra.cuit, a.compra.articulo, a.periodo]
            s[0] += a.compra.cantidad
            s[1] += a.constante
            s[2] += a.compra.importe
    res, sin_par = {}, []
    for clave in sorted({k[:2] for k in suma}):
        if (*clave, "ACTUAL") not in suma or (*clave, "ANTERIOR") not in suma:
            sin_par.append(clave)
            continue
        q1, c1, n1 = suma[*clave, "ACTUAL"]
        q0, c0, n0 = suma[*clave, "ANTERIOR"]
        res[clave] = Variacion(c1, q1 * c0 / q0, n1, q1 * n0 / q0)
    return res, sin_par


def juntar(variaciones) -> Variacion:
    v = list(variaciones)
    return Variacion(*(sum((getattr(x, c) for x in v), CERO)
                       for c in ("actual", "esperado", "actual_nominal", "esperado_nominal")))


def por_proveedor(articulos: dict[tuple[str, str], Variacion]) -> dict[str, Variacion]:
    return {cuit: juntar(v for (c, _), v in articulos.items() if c == cuit)
            for cuit in sorted({c for c, _ in articulos})}
