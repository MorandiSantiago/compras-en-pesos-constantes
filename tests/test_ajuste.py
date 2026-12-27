import csv
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import httpx

from ajuste import fuentes
from ajuste.calculo import Compra, ajustar, cargar_compras, comparar, por_proveedor
from ajuste.indices import Indice, armar_ipc, cargar, dolar_del_dia

MUESTRA = Path(__file__).resolve().parents[1] / "data" / "sample"
IPC = armar_ipc({"2025-10": D(100), **{f"2025-{m}": D(100) for m in (11, 12)},
                 **{f"2026-{m:02d}": D(100 if m < 10 else 150) for m in range(1, 11)}}, {})
DOLAR = {date(2026, 10, 1): D(1500)}


def compra(n, fecha, cantidad, precio, articulo="A", cuit="1"):
    return Compra(str(n), date.fromisoformat(fecha), cuit, articulo, D(cantidad), D(precio))


class Indices(unittest.TestCase):
    def test_ejemplo_de_las_reglas(self):
        ipc = armar_ipc({"2026-10": D("12785.9321")}, {"2026-10": D("2.2"), "2026-11": D("1.5")})
        self.assertEqual(ipc["2026-11"], Indice(D("12977.7211"), "PROVISORIO"))
        self.assertEqual(ipc["2026-10"].marca, "OFICIAL")

    def test_hasta_dos_provisorios(self):
        ipc = armar_ipc({"2026-10": D(100)}, {"2026-11": D(1), "2026-12": D(1), "2027-01": D(1)})
        self.assertEqual(list(ipc), ["2026-10", "2026-11", "2026-12"])

    def test_no_saltea_un_mes_sin_inflacion(self):
        self.assertEqual(list(armar_ipc({"2026-10": D(100)}, {"2026-12": D(1)})), ["2026-10"])

    def test_hueco_en_el_ipc_oficial(self):
        with self.assertRaises(ValueError):
            armar_ipc({"2026-08": D(100), "2026-10": D(100)}, {})

    def test_dolar_en_feriado_y_limite_de_siete_dias(self):
        _, dolar = cargar(MUESTRA)
        self.assertEqual(dolar_del_dia(dolar, date(2026, 12, 8)), (date(2026, 12, 4), D("1619.0835")))
        self.assertIsNotNone(dolar_del_dia(DOLAR, date(2026, 10, 8)))
        self.assertIsNone(dolar_del_dia(DOLAR, date(2026, 10, 9)))
        self.assertIsNone(dolar_del_dia(DOLAR, date(2026, 9, 30)))


class Calculo(unittest.TestCase):
    def test_ejemplo_de_las_reglas(self):
        ipc, dolar = cargar(MUESTRA)
        ipc = {m: i for m, i in ipc.items() if m <= "2026-10"}
        compras = [compra(1, "2025-10-01", 1, 10000), compra(2, "2026-10-01", 1, 14000),
                   compra(3, "2025-10-01", 1, 10000, "B"), compra(4, "2026-10-01", 1, 12500, "B")]
        v, _ = comparar(ajustar(compras, ipc, dolar))
        self.assertAlmostEqual(v["1", "A"].real, D("0.0516"), 4)
        self.assertAlmostEqual(v["1", "B"].real, D("-0.0611"), 4)
        self.assertEqual([v["1", a].clase for a in "AB"], ["POR_ENCIMA", "POR_DEBAJO"])

    def test_comprar_mas_o_mas_caro_no_es_aumento(self):
        compras = [compra(1, "2025-10-01", 10, 100), compra(2, "2025-10-01", 1, 1000, "B"),
                   compra(3, "2026-10-01", 10, 150), compra(4, "2026-10-01", 50, 1500, "B")]
        v = por_proveedor(comparar(ajustar(compras, IPC, DOLAR))[0])["1"]
        self.assertEqual((v.real, v.sobrecosto, v.clase), (0, 0, "EN_LINEA"))

    def test_margen_inclusive(self):
        for precio, clase in (("153", "EN_LINEA"), ("153.15", "POR_ENCIMA"), ("147", "EN_LINEA"), ("146.85", "POR_DEBAJO")):
            v, _ = comparar(ajustar([compra(1, "2025-10-01", 100, 100), compra(2, "2026-10-01", 100, precio)], IPC, DOLAR))
            self.assertEqual(v["1", "A"].clase, clase, precio)

    def test_sin_indice_queda_afuera(self):
        a = ajustar([compra(1, "2026-11-03", 1, 100)], IPC, DOLAR)[0]
        self.assertEqual((a.marca, a.constante, a.usd), ("SIN_INDICE", None, None))
        self.assertEqual(comparar([a]), ({}, []))

    def test_articulo_sin_par_se_informa(self):
        self.assertEqual(comparar(ajustar([compra(1, "2026-10-01", 1, 100)], IPC, DOLAR)), ({}, [("1", "A")]))

    def test_rechaza_datos_invalidos(self):
        for lineas in (["1,2026-10-01,30,A,x,1,5"] * 2, ["1,2026-10-01,99,A,x,1,5"], ["1,2026-10-01,30,A,x,0,5"]):
            with tempfile.TemporaryDirectory() as t:
                (Path(t) / "proveedores.csv").write_text("cuit_proveedor,proveedor\n30,P\n")
                (Path(t) / "compras.csv").write_text(
                    "id_linea,fecha_oc,cuit_proveedor,articulo,descripcion,cantidad,precio_unitario\n" + "\n".join(lineas))
                with self.assertRaises(ValueError):
                    cargar_compras(Path(t))

    def test_recupera_lo_sembrado(self):
        ipc, dolar = cargar(MUESTRA)
        ajustadas = ajustar(cargar_compras(MUESTRA)[0], ipc, dolar)
        res, sin_par = comparar(ajustadas)
        with open(MUESTRA / "esperado.csv", encoding="utf-8", newline="") as f:
            casos = {(r["cuit_proveedor"], r["articulo"]): r["caso"] for r in csv.DictReader(f)}
        self.assertEqual(set(res) | set(sin_par), set(casos))
        for clave, caso in casos.items():
            if caso in ("nuevo", "discontinuado"):
                self.assertIn(clave, sin_par)
            elif caso == "dolar":
                # Precio fijo en dólares: el unitario en USD es siempre el mismo
                unitarios = [a.usd / a.compra.cantidad for a in ajustadas if (a.compra.cuit, a.compra.articulo) == clave]
                self.assertLess(max(unitarios) - min(unitarios), D("0.001"))
            else:
                self.assertAlmostEqual(res[clave].real, D(caso) / 100, 5, clave)


def api(ipc=(("2026-10-01", "12785.9321"),), dolar=(("2026-12-04", "1619.0835"),), caida=()):
    """Cliente con respuestas armadas. `caida`: series que devuelven HTTP 503."""
    def responder(pedido):
        serie = "ipc" if "datos.gob.ar" in pedido.url.host else {"27": "inflacion", "5": "dolar"}[pedido.url.path.split("/")[-1]]
        if serie in caida:
            return httpx.Response(503)
        if serie == "ipc":
            return httpx.Response(200, text='{"data": [%s]}' % ",".join(f'["{f}", {v}]' for f, v in ipc))
        filas = dolar if serie == "dolar" else (("2026-11-30", "1.5"),)
        salto = int(pedido.url.params["offset"])
        detalle = ",".join(f'{{"fecha":"{f}","valor":{v}}}' for f, v in filas[salto:salto + 2])
        return httpx.Response(200, text='{"metadata":{"resultset":{"count":%d}},"results":[{"detalle":[%s]}]}' % (len(filas), detalle))
    return httpx.Client(transport=httpx.MockTransport(responder))


class Descarga(unittest.TestCase):
    def setUp(self):
        self.con = fuentes.abrir(Path(":memory:"))
        self.addCleanup(self.con.close)

    def bajar(self, **k):
        with api(**k) as c:
            return fuentes.descargar(self.con, c, espera=0)

    def test_repetir_no_duplica_y_guarda_el_valor_exacto(self):
        self.assertEqual(self.bajar()["ipc"]["nuevos"], 1)
        self.assertEqual(self.bajar()["ipc"], {"nuevos": 0, "corregidos": 0, "ultimo": "2026-10"})
        self.assertEqual(fuentes.leer_serie(self.con, "ipc"), {"2026-10": D("12785.9321")})

    def test_valor_corregido_por_la_fuente(self):
        self.bajar()
        self.assertEqual(self.bajar(ipc=(("2026-10-01", "12786"),))["ipc"]["corregidos"], 1)
        self.assertEqual(fuentes.leer_serie(self.con, "ipc"), {"2026-10": D(12786)})

    def test_api_caida_conserva_la_copia_y_sigue_con_el_resto(self):
        self.bajar()
        r = self.bajar(caida=("ipc",), dolar=(("2026-12-04", "1619.0835"), ("2026-12-09", "1624.4364")))
        self.assertIn("503", r["ipc"]["error"])
        self.assertTrue(r["ipc"]["copia"])
        self.assertEqual(r["dolar"]["nuevos"], 1)
        self.assertEqual(len(fuentes.leer_serie(self.con, "ipc")), 1)

    def test_respuesta_vacia_o_invalida_no_pisa_la_copia(self):
        self.bajar()
        for malo in ((), (("2026-10-01", "0"),)):
            self.assertIn("error", self.bajar(ipc=malo)["ipc"])
        self.assertEqual(fuentes.leer_serie(self.con, "ipc"), {"2026-10": D("12785.9321")})

    def test_paginas(self):
        self.assertEqual(self.bajar(dolar=tuple((f"2026-12-0{d}", "1600") for d in range(1, 6)))["dolar"]["nuevos"], 5)


if __name__ == "__main__":
    unittest.main()
