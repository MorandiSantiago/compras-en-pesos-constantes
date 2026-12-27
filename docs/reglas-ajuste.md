# Reglas del ajuste a pesos constantes

**Pregunta que responde el proyecto:** ¿qué proveedores aumentaron sus precios por encima de la inflación, y cuánto?

- **Unidad de medida:** la línea de compra (un artículo, un proveedor, una fecha).
- **Importes:** en pesos y sin IVA.

## Fecha de cada compra

Se usa la fecha de la **orden de compra**, que es cuando se acordó el precio. Con la fecha de factura, una entrega demorada parecería más barata de lo que fue.

## Pesos constantes

`importe constante = importe nominal × IPC del mes base / IPC del mes de la orden`

- **Índice:** IPC nacional, nivel general (INDEC, base diciembre de 2016), tomado de la API de Series de Tiempo.
- **Mes base:** el último mes con IPC, oficial o provisorio. Todo queda expresado en pesos de ese mes.
- El IPC es mensual: todas las compras de un mismo mes llevan el mismo coeficiente.

## Cuando falta el IPC de un mes

| Situación | Qué se hace | Marca |
|---|---|---|
| Está en Series de Tiempo | Se usa el índice | `OFICIAL` |
| Falta, pero el BCRA informa la inflación de ese mes | Índice del mes anterior × (1 + inflación) | `PROVISORIO` |
| Faltan más de dos meses seguidos en Series de Tiempo | Se completan solo los dos primeros | `SIN_INDICE` para el resto |
| Falta en las dos fuentes | No se estima: la compra queda fuera del cálculo y se informa | `SIN_INDICE` |

La inflación del BCRA viene redondeada a un decimal: cada mes provisorio agrega un error de hasta 0,05 puntos, aproximadamente. Cuando aparece el índice oficial, reemplaza al provisorio.

**Ejemplo (consulta del 27/12/2026):** el índice llega a octubre (12.785,9321) y el BCRA informa 1,5 % para noviembre. Índice provisorio: 12.785,9321 × 1,015 = 12.977,72. Contra noviembre de 2025 (9.841,3581) da +31,9 %, igual a la variación interanual que informa el BCRA.

## Dólares

`importe en USD = importe nominal / tipo de cambio de la fecha de la orden`

- **Tipo de cambio:** mayorista de referencia del BCRA (Comunicación A 3500, variable 5).
- **Fines de semana y feriados:** se usa el último día hábil anterior. Por ejemplo, para el 08/12/2026 corresponde el del 04/12/2026 (1.619,0835).
- Si no hay cotización en los 7 días anteriores, la compra queda sin importe en dólares y se informa.

## Aumento real de cada proveedor

1. Se comparan los **últimos 3 meses** contra los **mismos 3 meses del año anterior**. Así no influye la estacionalidad ni una compra aislada.
2. Se compara **el mismo artículo** en los dos períodos, con su precio promedio en pesos constantes, ponderado por cantidad.
3. Los artículos se juntan usando las **cantidades actuales**: comprar más unidades, o artículos más caros, no cuenta como aumento de precio.
4. Un artículo sin compras en alguno de los dos períodos no se compara, y se informa.

`variación real = Σ (cantidad actual × precio actual) / Σ (cantidad actual × precio anterior) − 1`

| Variación real | Clasificación |
|---|---|
| Más de +2 % | `POR_ENCIMA` |
| Entre −2 % y +2 %, inclusive | `EN_LINEA` |
| Menos de −2 % | `POR_DEBAJO` |

**Sobrecosto real:** lo pagado en el período actual menos lo que se habría pagado si los precios hubieran seguido al IPC, en pesos constantes.

## Ejemplo

Dos artículos comprados en octubre de 2025 y en octubre de 2026. La inflación entre esos meses fue 12.785,9321 / 9.603,8623 − 1 = 33,1 %.

| Artículo | Oct. 2025 | Oct. 2026 | Variación nominal | Variación real | Clasificación |
|---|--:|--:|--:|--:|---|
| A | $ 10.000 | $ 14.000 | +40,0 % | +5,2 % | `POR_ENCIMA` |
| B | $ 10.000 | $ 12.500 | +25,0 % | −6,1 % | `POR_DEBAJO` |

En pesos nominales los dos "aumentaron". En términos reales, B bajó.

## Límites

- El IPC mide precios al consumidor, no costos industriales. Un aumento por encima del IPC es un motivo para preguntar, no una prueba de abuso.
- No se consideran las condiciones de pago: el mismo precio a 60 días es más barato, en términos reales, que al contado.
