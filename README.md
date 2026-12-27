# Compras en pesos constantes

**Un tablero que muestra qué proveedores aumentaron sus precios por encima de la inflación, y cuánto.**

![Tablero de aumentos reales por proveedor](docs/tablero.png)

## Qué hace

Toma las órdenes de compra, las pasa a pesos de un mismo mes con el IPC del INDEC y compara el precio de cada artículo contra el del año anterior.

El tablero muestra:

- el aumento real de precios de cada proveedor;
- cuánto se pagó de más, en pesos, por los aumentos que superaron a la inflación;
- el detalle por artículo, con el aumento del gasto al lado del aumento del precio;
- el gasto mensual en pesos de cada momento y en pesos constantes.

## Para qué sirve

Es para Compras y Control de Gestión. Ayuda a decidir con qué proveedor conviene renegociar primero y a llegar a esa charla con números.

## Qué problema resuelve

Con inflación, casi todos los precios suben, y mirar el gasto en pesos confunde:

| Con los datos de ejemplo | Aumento del gasto | Aumento nominal del precio | Aumento **real** del precio |
|---|--:|--:|--:|
| Envases Demo | +246,3 % | +33,8 % | **0,0 %** |
| Eléctrica Demo | +5,2 % | +51,1 % | **+14,0 %** |

Por el gasto, el problema parece Envases Demo. En realidad se le compró más, y sus precios siguieron a la inflación. El que aumentó de verdad es Eléctrica Demo, que casi no se nota en el gasto *(medido sobre datos sintéticos)*.

> **Compras 100 % sintéticas, índices reales.** Los proveedores, CUIT y compras son inventados, y el aumento de cada uno se sembró a propósito: el proyecto demuestra que el método lo detecta, no cuánto pasa en una empresa real. El IPC y el dólar son datos oficiales, bajados el 27/12/2026.

## Cómo se instala y se usa

Hace falta Windows y [Power BI Desktop](https://www.microsoft.com/en-us/download/details.aspx?id=58494), que es gratuito. No hay que programar.

1. **Descargar:** en esta página, **Code > Download ZIP**.
2. **Extraer el ZIP antes de abrir nada:** clic derecho sobre el archivo > **Extraer todo**, en una carpeta de ruta corta, por ejemplo `C:\compras`.
3. **Abrir** `Compras.pbip`, en la carpeta `powerbi` de lo extraído. Al principio aparece en blanco: es normal, todavía no cargó los datos.
4. **Indicar dónde están los datos:** en el Explorador de archivos, entrar a la carpeta `data\sample` de lo extraído, hacer clic en la barra de direcciones y copiar la ruta. En Power BI, en la pestaña **Inicio**, abrir la flechita de **Transformar datos** (el ícono de una tabla con un lápiz, a la izquierda de **Actualizar**) y elegir **Editar parámetros**. Pegar la ruta en `CarpetaDatos`.
5. **Inicio > Actualizar.** El aumento real de Eléctrica Demo tiene que dar +14,0 %. Después, **guardar**, para que la próxima vez abra con los datos cargados.

Qué muestra cada gráfico y qué valores tienen que dar: [guía del tablero](docs/guia-tablero.md).

### Con datos propios

Necesita Python 3.12 o posterior, para bajar los índices al día.

1. Exportar del ERP `compras.csv` y `proveedores.csv`, con las mismas columnas que los de `data/sample/`: fechas `AAAA-MM-DD`, punto decimal, coma como separador, importes en pesos y sin IVA. Hacen falta al menos 15 meses de compras.
2. Guardarlos en `data/privado/`, que está excluida de git.
3. Bajar el IPC y el dólar a esa misma carpeta:

   ```
   pip install -e .
   python -m ajuste descargar --salida data/privado
   ```
4. En Power BI, apuntar `CarpetaDatos` a esa carpeta y actualizar.

### Desde un asistente de IA (opcional)

El proyecto incluye un servidor MCP para preguntarle a Claude, por ejemplo, "¿a cuánto equivalen hoy $ 500.000 de marzo de 2025?" y que conteste con el dato oficial, su fuente y su fecha. Cómo instalarlo: [guía del servidor MCP](docs/guia-mcp.md).

---

# Detalle técnico

## 1. Proceso actual

```mermaid
flowchart LR
    A[Exportar compras del ERP] --> B[Buscar el IPC en la web]
    B --> C[Pegar índices en una planilla]
    C --> D[Comparar el gasto total]
    D -. mezcla precio, cantidad y artículos .-> E[Conclusión equivocada]
```

## 2. Reglas

| Tema | Regla |
|---|---|
| Fecha | La de la orden de compra, que es cuando se acordó el precio |
| Inflación | IPC nacional, nivel general. Todo queda en pesos del último mes con dato |
| IPC que todavía no está en la API | Se completa con la inflación que informa el BCRA y queda marcado como **provisorio** |
| Dólar | Mayorista de referencia (A 3500) del día o del último día hábil anterior |
| Aumento de un proveedor | Últimos 3 meses contra los mismos 3 del año anterior, artículo por artículo y con las cantidades actuales |
| Clasificación | Por encima o por debajo del IPC, con un margen de 2 % |

Las reglas completas, con ejemplos, están en [docs/reglas-ajuste.md](docs/reglas-ajuste.md). El margen de 2 % es un criterio del autor, no un estándar.

## 3. Arquitectura

```mermaid
flowchart LR
    ST[API Series de Tiempo<br/>IPC del INDEC] --> DB[(SQLite<br/>copia local)]
    BC[API del BCRA<br/>inflación y dólar] --> DB
    DB --> X[ipc.csv y dolar.csv]
    C[compras.csv<br/>proveedores.csv] --> PBI[Power BI<br/>modelo y DAX]
    X --> PBI
    C --> PY[Control en Python<br/>con Decimal]
    X --> PY
    PBI --> T[Tablero]
    PBI --> I{¿Iguales?}
    PY --> I
    DB --> M[Servidor MCP] <--> A[Asistente de IA]
```

- **`src/ajuste/fuentes.py`**: descarga. Se puede repetir sin duplicar, reintenta ante fallas y, si una API no responde o devuelve datos inválidos, conserva la copia anterior y avisa.
- **`src/ajuste/indices.py` y `calculo.py`**: IPC provisorio, dólar por fecha y aumento real.
- **`src/ajuste/servidor.py`**: servidor MCP. El asistente entiende la pregunta y redacta; la cuenta la hace el código.
- **`powerbi/`**: modelo e informe en formato PBIP (texto: el DAX se lee en GitHub).
- **`scripts/comparar.ps1`**: compara el modelo abierto en Power BI con el control en Python. Necesita ADOMD.NET, el cliente gratuito de Microsoft.

```
pip install -e ".[mcp]"
python -m ajuste calcular --salida resultados
python -m unittest discover -s tests
```

## 4. Datos

| Dato | Fuente | Acceso |
|---|---|---|
| IPC nacional | INDEC, por la [API de Series de Tiempo](https://www.datos.gob.ar/apis) (`148.3_INIVELNAL_DICI_M_26`) | Público, sin registro |
| Inflación mensual y dólar A 3500 | [API del BCRA](https://www.bcra.gob.ar/apis-banco-central/), Estadísticas Monetarias v4.0, variables 27 y 5 | Pública, sin registro |
| Compras | Sintéticas: 442 líneas, 8 proveedores y 17 artículos, de diciembre de 2024 a noviembre de 2026 | `python -m ajuste generar`, con semilla fija |

## 5. Resultados y cómo se midieron

Todos son **medidos**. Los de compras, sobre los datos sintéticos del repositorio.

| Qué | Resultado | Cómo |
|---|---|---|
| Aumentos sembrados | 13 de 13 artículos recuperados | El valor esperado sale de lo sembrado, no del cálculo. Dentro de los períodos comparados los precios no llevan ruido |
| Artículos con precio fijo en dólares | 2 de 2 con precio constante en USD | En pesos constantes bajaron 19,4 %: el dólar subió menos que el IPC |
| Power BI contra Python | 442 líneas, 15 artículos y 8 proveedores iguales | `scripts/comparar.ps1` |
| Actualización del modelo | 5,2 s | 1 corrida, i7-13620H y 16 GB de RAM |
| IPC contra la inflación del BCRA | 114 de 118 meses iguales al redondear | Las 4 diferencias son de enero, febrero, abril y mayo de 2017, fuera del período analizado |
| IPC provisorio de noviembre de 2026 | +31,9 % interanual y +28,2 % acumulado | El [INDEC](https://www.indec.gob.ar/uploads/informesdeprensa/ipc_12_26B18011914A.pdf) publicó 31,9 % y 28,3 %: la décima viene del redondeo |
| Asistente con el servidor MCP | 5 de 5 preguntas correctas | Claude Code con el modelo Haiku 5.5, una corrida, contra el valor calculado aparte. Sin el servidor y sin acceso a internet: 0 exactas; en 2 no dio un valor, en 2 lo estimó con una inflación supuesta y en 1 lo aproximó de memoria |
| Servidor MCP contra el cálculo del tablero | 111 de 111 líneas iguales, en pesos constantes y en dólares | Una de cada cuatro compras, en los tests |
| Tiempo de respuesta del servidor MCP | 4,4 ms con copia local (50 consultas); 1,6 s sin copia (5 consultas) | Medianas, sin contar lo que tarda el asistente |
| Error de la regla provisoria | 0,05 % como máximo con un mes y 0,09 % con dos | Aplicada a los meses con IPC oficial, desde junio de 2017 |

**Pendiente:** el tiempo que lleva hacer este ajuste a mano no se midió.

## 6. Limitaciones

- El IPC mide precios al consumidor, no costos industriales. Un aumento por encima del IPC es un motivo para preguntar, no una prueba de abuso.
- La coincidencia entre Power BI y Python prueba que las reglas están **bien implementadas en los dos**, no que sean las adecuadas para cada empresa.
- No considera condiciones de pago: el mismo precio a 60 días es más barato, en términos reales, que al contado.
- Los artículos sin compras en los dos períodos no se comparan. El tablero los muestra como "Sin comparación".
- El promedio de un proveedor puede tapar a un artículo: Etiquetas Demo da +0,1 %, pero uno de sus dos artículos subió 12 %. Por eso está el detalle.
- Todas las compras tienen que estar en pesos.
- Power BI no baja los índices: hay que correr `descargar` cada mes.
- El servidor MCP solo cubre el dólar mayorista oficial y el IPC nacional. La respuesta la redacta un modelo de IA: conviene revisar la fuente y los avisos.
- Los tests automáticos no llaman a las API ni abren Power BI.

## 7. Próximos pasos

- Sumar el índice de precios mayoristas (IPIM) como segunda referencia.

## 8. Licencia

Código y compras sintéticas bajo licencia [MIT](LICENSE). El IPC es del INDEC y el tipo de cambio, del BCRA. Este proyecto no tiene relación con esos organismos. Power BI Desktop es un producto de Microsoft, con su propia licencia.
