import tempfile
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import httpx
from mcp import Client

from ajuste import fuentes
from ajuste.calculo import ajustar, cargar_compras
from ajuste.indices import cargar
from ajuste.servidor import crear

MUESTRA = Path(__file__).resolve().parents[1] / "data" / "sample"
HOY = datetime(2026, 12, 27, 12)


class Servidor(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name) / "indices.sqlite"
        self.pedidos = 0
        self.ahora = HOY

    def sembrar(self, momento=HOY):
        """La copia local, con los mismos índices que usa el tablero de ejemplo."""
        ipc, dolar = cargar(MUESTRA)
        con = fuentes.abrir(self.base)
        filas = [("ipc", m, str(i.valor)) for m, i in ipc.items() if i.marca == "OFICIAL"]
        filas += [("inflacion", "2026-11", "1.5")] + [("dolar", f.isoformat(), str(v)) for f, v in dolar.items()]
        with con:
            con.executemany("INSERT INTO valores VALUES (?, ?, ?)", filas)
            con.executemany("INSERT INTO descargas VALUES (?, ?)", [(s, momento.isoformat()) for s in fuentes.SERIES])
        con.close()

    def _caida(self, pedido):
        self.pedidos += 1
        return httpx.Response(503)

    def servidor(self):
        return crear(self.base, lambda: httpx.Client(transport=httpx.MockTransport(self._caida)), lambda: self.ahora)

    async def llamar(self, nombre, **argumentos):
        async with Client(self.servidor()) as c:
            return await c.call_tool(nombre, argumentos)

    async def bien(self, nombre, **argumentos):
        r = await self.llamar(nombre, **argumentos)
        self.assertFalse(r.is_error, r.content)
        return r.structured_content

    async def mal(self, texto, nombre, **argumentos):
        r = await self.llamar(nombre, **argumentos)
        self.assertTrue(r.is_error)
        self.assertIn(texto, r.content[0].text)

    async def test_mismos_resultados_que_la_etapa_a(self):
        self.sembrar()
        ajustadas = ajustar(cargar_compras(MUESTRA)[0], *cargar(MUESTRA))
        async with Client(self.servidor()) as c:
            for a in ajustadas[::4]:
                r = await c.call_tool("ajustar_por_inflacion", {"monto": str(a.compra.importe), "desde": a.compra.mes})
                self.assertEqual(D(r.structured_content["monto_ajustado"]), a.constante)
                r = await c.call_tool("convertir", {"monto": str(a.compra.importe), "moneda": "ARS",
                                                    "fecha": a.compra.fecha.isoformat()})
                self.assertEqual(D(r.structured_content["resultado"]), a.usd)
        self.assertEqual(self.pedidos, 0)

    async def test_ajuste_con_un_mes_provisorio(self):
        self.sembrar()
        r = await self.bien("ajustar_por_inflacion", monto=500000, desde="2025-03")
        # 500.000 x 12.977,7211 / 8.353,3158
        self.assertEqual((D(r["monto_ajustado"]), r["hasta"], r["provisorio"]), (D("776800.58"), "2026-11", True))
        self.assertIn("no de hoy", " ".join(r["avisos"]))
        self.assertIn("provisorio", " ".join(r["avisos"]))

    async def test_variacion_oficial_e_ida_y_vuelta(self):
        self.sembrar()
        r = await self.bien("variacion_ipc", desde="2025-10", hasta="2026-10")
        self.assertEqual((D(r["variacion_pct"]), r["provisorio"], r["avisos"]), (D("33.13"), False, []))
        r = await self.bien("ajustar_por_inflacion", monto=13313.32, desde="2026-10", hasta="2025-10")
        self.assertEqual(D(r["monto_ajustado"]), D("10000.00"))

    async def test_dolar_en_feriado(self):
        self.sembrar()
        r = await self.bien("cotizacion", fecha="2026-12-08")
        self.assertEqual((D(r["pesos_por_dolar"]), r["fecha_del_dato"]), (D("1619.0835"), "2026-12-04"))
        self.assertIn("2026-12-04", r["avisos"][0])

    async def test_convertir_a_pesos_hoy(self):
        self.sembrar()
        r = await self.bien("convertir", monto=100, moneda="USD")
        self.assertEqual((D(r["resultado"]), r["moneda_resultado"], r["fecha_pedida"]), (D("162992.77"), "ARS", "2026-12-27"))

    async def test_errores_que_el_asistente_puede_corregir(self):
        self.sembrar()
        await self.mal("2016-12 a 2026-11", "variacion_ipc", desde="2015-01")
        await self.mal("2026-12", "variacion_ipc", desde="2025-01", hasta="2026-12")
        await self.mal("futura", "cotizacion", fecha="2026-12-28")
        await self.mal("Hay datos del", "cotizacion", fecha="2010-01-04")
        for argumentos in ({"monto": 0, "desde": "2025-01"}, {"monto": 1, "desde": "enero"}, {"monto": 1, "desde": "2025-13"}):
            self.assertTrue((await self.llamar("ajustar_por_inflacion", **argumentos)).is_error, argumentos)

    async def test_api_caida_usa_la_copia_avisa_y_no_insiste(self):
        self.sembrar(HOY - timedelta(days=3))
        async with Client(self.servidor()) as c:
            for _ in range(3):
                r = await c.call_tool("cotizacion", {"fecha": "2026-12-24"})
                self.assertIn("copia local", r.structured_content["avisos"][0])
        self.assertEqual(self.pedidos, 3)  # una vez por serie, no por llamada

    async def test_sin_copia_y_sin_api(self):
        await self.mal("no responden", "cotizacion")

    async def test_herramientas_de_solo_lectura(self):
        self.sembrar()
        async with Client(self.servidor()) as c:
            herramientas = (await c.list_tools()).tools
        self.assertEqual({h.name for h in herramientas},
                         {"cotizacion", "convertir", "variacion_ipc", "ajustar_por_inflacion"})
        self.assertTrue(all(h.annotations.read_only_hint and h.output_schema for h in herramientas))


if __name__ == "__main__":
    unittest.main()
