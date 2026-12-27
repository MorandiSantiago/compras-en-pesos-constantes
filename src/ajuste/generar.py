"""Compras sintéticas. La variación real esperada sale de lo sembrado, no de calculo.py."""
import csv
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from .indices import cargar, dolar_del_dia, sumar_meses

BASE = "2026-11"
MESES = [sumar_meses(BASE, -n) for n in range(23, -1, -1)]
ACTUAL, ANTERIOR = MESES[-3:], MESES[-15:-12]

# proveedor -> artículos: (código, descripción, precio en pesos de nov. 2026, cantidad habitual, caso)
# El caso es la variación real sembrada en %, o:
#   dolar: precio fijo en dólares | nuevo: solo se compra desde sep. 2026 | discontinuado: hasta dic. 2025
PROVEEDORES = [
    ("Aceros Demo", 1, [("ACE-01", "Chapa laminada 2 mm (kg)", 1850, 900, "0.5"),
                        ("ACE-02", "Perfil UPN 80", 42000, 40, "0.5")]),
    ("Rodamientos Demo", 1, [("ROD-01", "Rodamiento 6204", 5200, 300, "9"),
                             ("ROD-02", "Correa trapezoidal B-52", 16500, 90, "9")]),
    # Se le compra el doble, y más del artículo caro: el gasto sube, los precios no.
    ("Envases Demo", 2, [("ENV-01", "Caja de cartón 40x30x30", 2150, 1200, "0"),
                         ("ENV-02", "Pallet descartable", 11800, 250, "0")]),
    ("Lubricantes Demo", 1, [("LUB-01", "Aceite hidráulico ISO 68 (20 l)", 73000, 30, "dolar"),
                             ("LUB-02", "Grasa de litio (kg)", 12500, 80, "dolar")]),
    ("Ferretería Demo", 1, [("FER-01", "Bulón M12 x 50 (caja)", 18400, 60, "-6"),
                            ("FER-02", "Disco de corte 230 mm", 4300, 200, "-6")]),
    ("Eléctrica Demo", 1, [("ELE-01", "Contactor 25 A", 38500, 40, "14"),
                           ("ELE-02", "Cable 2,5 mm² (rollo)", 61000, 35, "14")]),
    # Un artículo sube y el otro baja: el promedio del proveedor esconde el primero.
    ("Etiquetas Demo", 1, [("ETI-01", "Etiqueta autoadhesiva (rollo)", 9800, 150, "12"),
                           ("ETI-02", "Ribbon de impresión", 14500, 130, "-8")]),
    ("Seguridad Demo", 1, [("SEG-01", "Guante de nitrilo (par)", 1900, 700, "-1"),
                           ("SEG-02", "Casco de seguridad", 14200, 50, "nuevo"),
                           ("SEG-03", "Antiparras", 6900, 80, "discontinuado")]),
]


def _cuit(numero: int) -> str:
    """CUIT inventado, con prefijo 30-00 y dígito verificador correcto."""
    while True:
        base = f"3000{numero:06d}"
        resto = 11 - sum(int(d) * p for d, p in zip(base, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
        if resto != 10:
            return base + str(0 if resto == 11 else resto)
        numero += 1


def _nivel(caso: str, mes: str, rnd: random.Random) -> Decimal:
    """Precio real relativo al actual: fijo dentro de cada período comparado, gradual y con ruido afuera."""
    real = Decimal(caso) / 100 if caso not in ("nuevo", "discontinuado") else Decimal(0)
    inicial = 1 / (1 + real)
    if mes in ACTUAL:
        return Decimal(1)
    if mes in ANTERIOR:
        return inicial
    avance = max(0, MESES.index(mes) - MESES.index(ANTERIOR[-1])) / Decimal(10)
    return (inicial + (1 - inicial) * avance) * (1 + Decimal(rnd.randint(-15, 15)) / 1000)


def _dia_habil(mes: str, rnd: random.Random) -> date:
    dias = [date.fromisoformat(f"{mes}-{d:02d}") for d in range(1, 29)]
    return rnd.choice([d for d in dias if d.weekday() < 5])


def generar(carpeta: Path, semilla: int = 4) -> None:
    ipc, dolar = cargar(carpeta)
    dolar_base = dolar_del_dia(dolar, date(2026, 11, 30))[1]
    rnd = random.Random(semilla)
    compras, proveedores, esperado = [], [], []
    for n, (nombre, crecimiento, articulos) in enumerate(PROVEEDORES, 1):
        cuit = _cuit(n * 100)
        proveedores.append((cuit, nombre))
        for k, (codigo, descripcion, precio, cantidad, caso) in enumerate(articulos):
            esperado.append((cuit, codigo, caso))
            for mes in MESES:
                if caso == "nuevo" and mes < ACTUAL[0] or caso == "discontinuado" and mes > "2025-12":
                    continue
                if mes not in ACTUAL + ANTERIOR and rnd.random() < 0.15:
                    continue
                for _ in range(rnd.choice((1, 1, 2))):
                    dia = _dia_habil(mes, rnd)
                    if caso == "dolar":
                        p = Decimal(precio) * dolar_del_dia(dolar, dia)[1] / dolar_base
                    else:
                        p = Decimal(precio) * _nivel(caso, mes, rnd) * ipc[mes].valor / ipc[BASE].valor
                    q = cantidad * rnd.randint(70, 130) // 100
                    if crecimiento > 1 and mes > ANTERIOR[-1]:
                        q *= crecimiento + k  # el artículo caro crece más
                    compras.append((dia.isoformat(), cuit, codigo, descripcion, q, p.quantize(Decimal("0.01"))))
    compras.sort()
    _escribir(carpeta / "compras.csv",
              ["id_linea", "fecha_oc", "cuit_proveedor", "articulo", "descripcion", "cantidad", "precio_unitario"],
              [(f"L{i:04d}", *c) for i, c in enumerate(compras, 1)])
    _escribir(carpeta / "proveedores.csv", ["cuit_proveedor", "proveedor"], proveedores)
    _escribir(carpeta / "esperado.csv", ["cuit_proveedor", "articulo", "caso"], esperado)


def _escribir(ruta: Path, encabezado: list[str], filas) -> None:
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(encabezado)
        w.writerows(filas)
