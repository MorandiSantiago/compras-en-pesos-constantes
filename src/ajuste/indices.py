"""IPC mensual (oficial o provisorio) y dólar por fecha."""
import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

MAX_PROVISORIOS = 2
MAX_DIAS_ATRAS = 7


class Indice(NamedTuple):
    valor: Decimal
    marca: str  # OFICIAL o PROVISORIO


def sumar_meses(mes: str, n: int) -> str:
    total = int(mes[:4]) * 12 + int(mes[5:7]) - 1 + n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def armar_ipc(oficial: dict[str, Decimal], inflacion: dict[str, Decimal]) -> dict[str, Indice]:
    """Completa hasta dos meses después del último oficial con la inflación que informa el BCRA."""
    if not oficial:
        raise ValueError("No hay ningún mes con IPC oficial")
    meses = sorted(oficial)
    for a, b in zip(meses, meses[1:]):
        if sumar_meses(a, 1) != b:
            raise ValueError(f"Falta el IPC entre {a} y {b}")
    ipc = {m: Indice(oficial[m], "OFICIAL") for m in meses}
    mes = meses[-1]
    for _ in range(MAX_PROVISORIOS):
        siguiente = sumar_meses(mes, 1)
        if siguiente not in inflacion:
            break
        ipc[siguiente] = Indice((ipc[mes].valor * (1 + inflacion[siguiente] / 100)).quantize(Decimal("0.0001")),
                                "PROVISORIO")
        mes = siguiente
    return ipc


def dolar_del_dia(dolar: dict[date, Decimal], dia: date) -> tuple[date, Decimal] | None:
    """La cotización del día o la del último día hábil anterior, hasta 7 días atrás."""
    for n in range(MAX_DIAS_ATRAS + 1):
        previo = dia - timedelta(days=n)
        if previo in dolar:
            return previo, dolar[previo]
    return None


def guardar(carpeta: Path, ipc: dict[str, Indice], dolar: dict[str, Decimal]) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    _escribir(carpeta / "ipc.csv", ["mes", "indice", "marca"], [(m, i.valor, i.marca) for m, i in ipc.items()])
    _escribir(carpeta / "dolar.csv", ["fecha", "valor"], sorted(dolar.items()))


def _escribir(ruta: Path, encabezado: list[str], filas) -> None:
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(encabezado)
        w.writerows(filas)


def cargar(carpeta: Path) -> tuple[dict[str, Indice], dict[date, Decimal]]:
    with open(carpeta / "ipc.csv", encoding="utf-8-sig", newline="") as f:
        ipc = {r["mes"]: Indice(Decimal(r["indice"]), r["marca"]) for r in csv.DictReader(f)}
    with open(carpeta / "dolar.csv", encoding="utf-8-sig", newline="") as f:
        dolar = {date.fromisoformat(r["fecha"]): Decimal(r["valor"]) for r in csv.DictReader(f)}
    return ipc, dolar
