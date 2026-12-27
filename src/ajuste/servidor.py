"""Servidor MCP: dólar oficial, IPC y ajuste de importes, con las mismas reglas que el tablero.

La salida estándar es el canal del protocolo: acá no se usa print().
"""
import threading
import time
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Annotated, Callable, Literal, NamedTuple

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import fuentes
from .indices import MAX_DIAS_ATRAS, Indice, armar_ipc, dolar_del_dia

VIGENCIA = timedelta(hours=12)  # con una copia más vieja, se intenta actualizar
PAUSA_TRAS_FALLA = 600  # segundos sin volver a intentar si las API no responden
FUENTE_IPC = "INDEC, IPC nacional nivel general (API de Series de Tiempo)"
FUENTE_PROVISORIO = "; meses provisorios: inflación mensual del BCRA"
FUENTE_DOLAR = "BCRA, tipo de cambio mayorista de referencia (Com. A 3500)"

Monto = Annotated[Decimal, Field(gt=0, le=Decimal("1e15"), description="Importe, mayor que cero")]
Mes = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Mes, como AAAA-MM")]
MesHasta = Annotated[str | None, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                       description="Mes, como AAAA-MM. Si se omite, el último con IPC")]
Fecha = Annotated[date | None, Field(description="Fecha, como AAAA-MM-DD. Si se omite, hoy")]


class Respuesta(BaseModel):
    fuente: str
    actualizado: str = Field(description="Cuándo se bajaron los datos")
    avisos: list[str] = Field(description="Aclaraciones que hay que transmitir junto con el resultado")


class Cotizacion(Respuesta):
    pesos_por_dolar: Decimal
    fecha_pedida: date
    fecha_del_dato: date


class Conversion(Cotizacion):
    monto: Decimal
    moneda: str
    resultado: Decimal
    moneda_resultado: str


class VariacionIpc(Respuesta):
    desde: str
    hasta: str
    variacion_pct: Decimal
    provisorio: bool


class Ajuste(VariacionIpc):
    monto: Decimal
    monto_ajustado: Decimal = Field(description="El monto, en pesos del mes `hasta`")


class Foto(NamedTuple):
    ipc: dict[str, Indice]
    dolar: dict[date, Decimal]
    actualizado: str
    avisos: list[str]


class Datos:
    """Copia local de los índices. Se renueva sola y, si las API fallan, sigue con lo que tiene."""

    def __init__(self, base: Path, cliente: Callable[[], httpx.Client], ahora: Callable[[], datetime] = datetime.now):
        self.base, self.cliente, self.ahora = base, cliente, ahora
        self._traba = threading.Lock()
        self._falla: float | None = None

    def leer(self) -> Foto:
        with self._traba:
            con = fuentes.abrir(self.base)
            try:
                momentos = self._momentos(con)
                if self._vieja(momentos) and (self._falla is None or time.monotonic() - self._falla > PAUSA_TRAS_FALLA):
                    with self.cliente() as c:
                        informe = fuentes.descargar(con, c, intentos=1)
                    self._falla = time.monotonic() if any("error" in r for r in informe.values()) else None
                    momentos = self._momentos(con)
                if len(momentos) < len(fuentes.SERIES):
                    raise ToolError("No hay copia local de los índices y las API del INDEC o del BCRA no responden. "
                                    "Probá de nuevo en unos minutos.")
                avisos = []
                if self._vieja(momentos):
                    avisos.append(f"No se pudieron actualizar los índices: se usa la copia local del {min(momentos.values())}.")
                ipc = armar_ipc(fuentes.leer_serie(con, "ipc"), fuentes.leer_serie(con, "inflacion"))
                dolar = {date.fromisoformat(f): v for f, v in fuentes.leer_serie(con, "dolar").items()}
                return Foto(ipc, dolar, min(momentos.values()), avisos)
            finally:
                con.close()

    @staticmethod
    def _momentos(con) -> dict[str, str]:
        return dict(con.execute("SELECT serie, momento FROM descargas"))

    def _vieja(self, momentos: dict[str, str]) -> bool:
        return len(momentos) < len(fuentes.SERIES) or \
            self.ahora() - datetime.fromisoformat(min(momentos.values())) > VIGENCIA


def _redondear(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), ROUND_HALF_UP)


def crear(base: Path, cliente: Callable[[], httpx.Client] | None = None,
          ahora: Callable[[], datetime] = datetime.now) -> MCPServer:
    datos = Datos(base, cliente or (lambda: httpx.Client(timeout=8, follow_redirects=True)), ahora)
    servidor = MCPServer(
        "indices-argentina",
        version="0.2.0",
        instructions="Dólar oficial e IPC de la Argentina, y ajuste de importes por inflación. "
                     "Usar estas herramientas en lugar de calcular o recordar valores. "
                     "Al responder, decir la fuente, el mes o la fecha del dato y todos los avisos.",
    )
    solo_lectura = ToolAnnotations(read_only_hint=True, open_world_hint=True)

    def buscar_dolar(fecha: date | None) -> tuple[Foto, dict]:
        hoy = ahora().date()
        pedida = fecha or hoy
        if pedida > hoy:
            raise ToolError(f"{pedida} es una fecha futura: no hay cotización.")
        foto = datos.leer()
        dato = dolar_del_dia(foto.dolar, pedida)
        if dato is None:
            raise ToolError(f"No hay cotización para {pedida} ni para los {MAX_DIAS_ATRAS} días anteriores. "
                            f"Hay datos del {min(foto.dolar)} al {max(foto.dolar)}.")
        avisos = list(foto.avisos)
        if dato[0] != pedida:
            avisos.append(f"El {pedida} no tiene cotización: se usa la anterior, del {dato[0]}.")
        avisos.append("Es el dólar mayorista oficial: no es el minorista, el MEP ni el blue.")
        return foto, dict(pesos_por_dolar=dato[1], fecha_pedida=pedida, fecha_del_dato=dato[0],
                          fuente=FUENTE_DOLAR, actualizado=foto.actualizado, avisos=avisos)

    def buscar_ipc(desde: str, hasta: str | None) -> tuple[Decimal, dict]:
        foto = datos.leer()
        ultimo = max(foto.ipc)
        meses = {"desde": desde, "hasta": hasta or ultimo}
        for mes in meses.values():
            if mes not in foto.ipc:
                raise ToolError(f"No hay IPC para {mes}. Hay datos de {min(foto.ipc)} a {ultimo}.")
        coeficiente = foto.ipc[meses["hasta"]].valor / foto.ipc[desde].valor
        avisos = list(foto.avisos)
        if hasta is None:
            avisos.append(f"El último mes con IPC es {ultimo}: el resultado está en pesos de ese mes, no de hoy.")
        provisorios = sorted({m for m in meses.values() if foto.ipc[m].marca == "PROVISORIO"})
        if provisorios:
            avisos.append(f"El IPC de {' y '.join(provisorios)} es provisorio: se calculó con la inflación mensual "
                          "redondeada que informa el BCRA, y puede variar menos de 0,1 %.")
        return coeficiente, dict(**meses, variacion_pct=_redondear((coeficiente - 1) * 100),
                                 provisorio=bool(provisorios), actualizado=foto.actualizado, avisos=avisos,
                                 fuente=FUENTE_IPC + (FUENTE_PROVISORIO if provisorios else ""))

    @servidor.tool(annotations=solo_lectura)
    def cotizacion(fecha: Fecha = None) -> Cotizacion:
        """Dólar mayorista oficial (BCRA, A 3500) de una fecha. En feriados y fines de semana, el último día hábil anterior."""
        return Cotizacion(**buscar_dolar(fecha)[1])

    @servidor.tool(annotations=solo_lectura)
    def convertir(monto: Monto, moneda: Annotated[Literal["ARS", "USD"], Field(description="Moneda del monto")],
                  fecha: Fecha = None) -> Conversion:
        """Pasa pesos a dólares, o dólares a pesos, al dólar mayorista oficial de una fecha."""
        _, d = buscar_dolar(fecha)
        tc = d["pesos_por_dolar"]
        a_dolares = moneda == "ARS"
        return Conversion(**d, monto=monto, moneda=moneda, moneda_resultado="USD" if a_dolares else "ARS",
                          resultado=_redondear(monto / tc if a_dolares else monto * tc))

    @servidor.tool(annotations=solo_lectura)
    def variacion_ipc(desde: Mes, hasta: MesHasta = None) -> VariacionIpc:
        """Inflación acumulada (IPC nacional del INDEC) entre dos meses.

        Compara el índice de `hasta` con el de `desde`, así que no incluye la inflación del propio mes `desde`.
        Para la inflación de un mes solo, `desde` es el mes anterior. Para la de un año, `desde` es diciembre del año previo.
        """
        return VariacionIpc(**buscar_ipc(desde, hasta)[1])

    @servidor.tool(annotations=solo_lectura)
    def ajustar_por_inflacion(monto: Monto, desde: Mes, hasta: MesHasta = None) -> Ajuste:
        """Pasa un importe en pesos de un mes a pesos de otro mes, con el IPC nacional del INDEC.

        `desde` es el mes del importe original. Sirve también hacia atrás, si `hasta` es anterior.
        """
        coeficiente, d = buscar_ipc(desde, hasta)
        return Ajuste(**d, monto=monto, monto_ajustado=_redondear(monto * coeficiente))

    return servidor
