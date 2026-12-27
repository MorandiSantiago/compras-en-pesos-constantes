"""Descarga del IPC (Series de Tiempo) y de la inflación y el dólar (BCRA) a una copia local en SQLite."""
import json
import sqlite3
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import httpx

URL_IPC = "https://apis.datos.gob.ar/series/api/series/"
ID_IPC = "148.3_INIVELNAL_DICI_M_26"  # IPC nacional, nivel general, base diciembre 2016
URL_BCRA = "https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias"
INFLACION, DOLAR = 27, 5  # inflación mensual y tipo de cambio mayorista de referencia (A 3500)
DESDE = "2017-01-01"
POR_PAGINA = 1000


class FuenteCaida(Exception):
    """La API no respondió o respondió algo que no se puede usar."""


def abrir(ruta: Path) -> sqlite3.Connection:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    # Los valores van como texto: SQLite no tiene decimales exactos.
    con.executescript("""
        CREATE TABLE IF NOT EXISTS valores (
            serie TEXT NOT NULL, fecha TEXT NOT NULL, valor TEXT NOT NULL, PRIMARY KEY (serie, fecha));
        CREATE TABLE IF NOT EXISTS descargas (serie TEXT PRIMARY KEY, momento TEXT NOT NULL);
    """)
    return con


def _pedir(cliente: httpx.Client, url: str, parametros: dict, espera: float, intentos: int) -> dict:
    for intento in range(intentos):
        try:
            r = cliente.get(url, params=parametros)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return json.loads(r.text, parse_float=Decimal, parse_int=Decimal)
            error = f"HTTP {r.status_code}"
        except httpx.TransportError as e:
            error = type(e).__name__
        except (httpx.HTTPStatusError, ValueError) as e:
            raise FuenteCaida(str(e).splitlines()[0]) from e
        if intento < intentos - 1:
            time.sleep(espera * 2**intento)
    raise FuenteCaida(error)


def _ipc(cliente: httpx.Client, espera: float, intentos: int) -> list[tuple[str, Decimal]]:
    d = _pedir(cliente, URL_IPC, {"ids": ID_IPC, "limit": POR_PAGINA, "format": "json"}, espera, intentos)
    return [(f, v) for f, v in d["data"] if v is not None]


def _bcra(cliente: httpx.Client, variable: int, espera: float, intentos: int) -> list[tuple[str, Decimal]]:
    filas: list[tuple[str, Decimal]] = []
    while True:
        d = _pedir(cliente, f"{URL_BCRA}/{variable}",
                   {"desde": DESDE, "limit": POR_PAGINA, "offset": len(filas)}, espera, intentos)
        pagina = [(x["fecha"], x["valor"]) for r in d["results"] for x in r["detalle"]]
        filas += pagina
        if not pagina or len(filas) >= d["metadata"]["resultset"]["count"]:
            return filas


SERIES = {
    "ipc": _ipc,
    "inflacion": lambda c, e, n: _bcra(c, INFLACION, e, n),
    "dolar": lambda c, e, n: _bcra(c, DOLAR, e, n),
}


def _validar(serie: str, filas: list[tuple[str, Decimal]]) -> dict[str, Decimal]:
    valores: dict[str, Decimal] = {}
    for fecha, valor in filas:
        date.fromisoformat(fecha)
        clave = fecha if serie == "dolar" else fecha[:7]
        valor = Decimal(valor)
        if serie != "inflacion" and valor <= 0:
            raise ValueError(f"valor no positivo en {fecha}")
        if valores.get(clave, valor) != valor:
            raise ValueError(f"dos valores distintos para {clave}")
        valores[clave] = valor
    if not valores:
        raise ValueError("respuesta sin datos")
    return valores


def descargar(con: sqlite3.Connection, cliente: httpx.Client, espera: float = 1, intentos: int = 3) -> dict[str, dict]:
    """Actualiza cada serie por separado: si una falla, su copia local queda como estaba."""
    informe = {}
    for serie, leer in SERIES.items():
        try:
            nuevos = _validar(serie, leer(cliente, espera, intentos))
        except (FuenteCaida, KeyError, TypeError, ValueError, ArithmeticError) as e:
            ultima = con.execute("SELECT momento FROM descargas WHERE serie = ?", (serie,)).fetchone()
            informe[serie] = {"error": f"{type(e).__name__}: {e}", "copia": ultima and ultima[0]}
            continue
        previos = leer_serie(con, serie)
        cambios = [(serie, f, str(v)) for f, v in nuevos.items() if previos.get(f) != v]
        with con:
            con.executemany("INSERT INTO valores VALUES (?, ?, ?) "
                            "ON CONFLICT (serie, fecha) DO UPDATE SET valor = excluded.valor", cambios)
            con.execute("INSERT OR REPLACE INTO descargas VALUES (?, ?)",
                        (serie, datetime.now().isoformat(timespec="seconds")))
        informe[serie] = {"nuevos": sum(f not in previos for _, f, _ in cambios),
                          "corregidos": sum(f in previos for _, f, _ in cambios),
                          "ultimo": max(nuevos)}
    return informe


def leer_serie(con: sqlite3.Connection, serie: str) -> dict[str, Decimal]:
    return {f: Decimal(v) for f, v in
            con.execute("SELECT fecha, valor FROM valores WHERE serie = ? ORDER BY fecha", (serie,))}
