# Consultar el IPC y el dólar desde un asistente de IA

Un **servidor MCP** le da a un asistente, como Claude, herramientas para buscar datos y hacer cuentas. Este le permite usar el IPC y el dólar oficiales en lugar de responder de memoria.

## Instalación

Hace falta Python 3.12 o posterior y un cliente MCP. Está probado con Claude Code, que necesita una cuenta de Claude; el servidor es gratuito.

En una consola de PowerShell, dentro de la carpeta del proyecto:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[mcp]"
claude mcp add --scope user indices-argentina -- "$PWD\.venv\Scripts\python.exe" -m ajuste mcp
```

Para comprobarlo, abrir Claude Code y escribir `/mcp`: tiene que figurar `indices-argentina` conectado. Para sacarlo: `claude mcp remove --scope user indices-argentina`.

## Qué se le puede preguntar

- ¿A cuánto equivalen hoy $ 500.000 de marzo de 2025?
- Un proveedor pasó de $ 38.500 a $ 57.000 en un año. ¿Aumentó más que la inflación?
- ¿Cuánta inflación hubo en 2025?
- ¿Cuántos dólares oficiales eran $ 2.400.000 el 15 de septiembre?

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `cotizacion` | Dólar mayorista oficial de una fecha |
| `convertir` | Pesos a dólares, o al revés, en una fecha |
| `variacion_ipc` | Inflación acumulada entre dos meses |
| `ajustar_por_inflacion` | Pasa un importe de pesos de un mes a pesos de otro |

Todas son de solo lectura. Cada respuesta incluye la fuente, cuándo se bajaron los datos y los avisos que correspondan: IPC provisorio, feriado sin cotización o copia desactualizada.

## Cómo consigue los datos

Usa la copia local `data/indices.sqlite`. Si tiene más de 12 horas, intenta actualizarla. Si las API no responden, contesta con la copia, avisa de cuándo es y no vuelve a intentar por 10 minutos.

## Privacidad

El servidor corre en la computadora y solo pide series completas al INDEC y al BCRA: los importes no se mandan a esas API. El asistente, en cambio, sí recibe lo que se escribe en la conversación.
