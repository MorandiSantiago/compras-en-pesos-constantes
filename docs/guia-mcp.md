# Preguntarle a Claude por la inflación y el dólar, con datos oficiales

Esta guía es para sumar el IPC del INDEC y el dólar del BCRA a Claude, sin saber programar. Es opcional: **el tablero de Power BI funciona sin esto.**

## Qué es

Un programa chico que corre en tu computadora y le da a Claude cuatro herramientas para buscar datos oficiales y hacer la cuenta. A este tipo de programa se lo llama **servidor MCP**: es la forma estándar de conectar un asistente de IA con datos externos.

Se le pregunta en palabras comunes:

> **Vos:** ¿A cuántos pesos equivalen hoy 500.000 pesos de marzo de 2025?
>
> **Claude:** Equivalen a $ 776.800,58 en pesos de noviembre de 2026, el último mes con IPC. El dato de noviembre es provisorio. Fuente: INDEC, IPC nacional.

## Qué problema resuelve y por qué se hizo

- **A mano es lento y fácil de errar:** hay que buscar el índice de cada mes, copiarlo y dividir en el orden correcto.
- **Un asistente solo no alcanza:** no tiene los datos recientes y puede contestar con una estimación. En la prueba de este proyecto, sin estas herramientas ni internet, no dio ninguna respuesta exacta en 5 preguntas; con ellas, acertó las 5 *(medido, una sola corrida)*.

Acá Claude entiende la pregunta y redacta la respuesta, pero **el dato es oficial y la cuenta la hace el programa**.

## Para qué sirve

| Situación | Qué preguntar |
|---|---|
| Un proveedor aumentó y querés saber si es razonable | Me cobraba $ 38.500 en octubre de 2025 y $ 57.000 en octubre de 2026. ¿Aumentó más que la inflación? |
| Actualizar un presupuesto o un contrato viejo | ¿A cuánto equivalen hoy $ 500.000 de marzo de 2025? |
| Completar un informe | ¿Cuánta inflación hubo en 2025? |
| Pasar una factura a dólares | ¿Cuántos dólares oficiales eran $ 2.400.000 el 15 de septiembre de 2026? |

## Qué hace falta

- **Windows 10 u 11** y conexión a internet.
- **Claude Code**, el programa de Claude que se usa desde una ventana de comandos. Se instala siguiendo la [guía oficial](https://code.claude.com/docs/es/setup) y pide una cuenta con acceso: conviene revisar ahí qué planes lo incluyen.
- **Python 3.12 o posterior**, que es gratuito. Se instala en el paso 1.

Este programa es gratuito y no pide registrarse en el INDEC ni en el BCRA.

## Instalación, paso a paso

### 1. Instalar Python

1. Entrar a [python.org/downloads](https://www.python.org/downloads/) y descargar la versión para Windows.
2. Abrir el archivo descargado y seguir los pasos. Si aparece la casilla **Add python.exe to PATH**, marcarla.

### 2. Descargar este proyecto

1. En la [página del proyecto](https://github.com/MorandiSantiago/compras-en-pesos-constantes), botón verde **Code > Download ZIP**.
2. Clic derecho sobre el archivo descargado > **Extraer todo**. Elegir una carpeta que no se vaya a mover ni borrar, por ejemplo `C:\compras`: el programa va a funcionar desde ahí.

### 3. Abrir una ventana de comandos en esa carpeta

1. En el Explorador de archivos, entrar a la carpeta extraída hasta ver el archivo `pyproject.toml` (puede haber dos carpetas con el mismo nombre, una dentro de la otra).
2. Hacer clic en la barra de direcciones, arriba, donde figura la ruta. Borrar lo que dice, escribir `powershell` y apretar **Enter**.

Se abre una ventana con texto. Ahí se pegan los comandos que siguen: se copia uno, se pega con clic derecho y se aprieta **Enter**. Hay que esperar a que termine cada uno antes de pegar el siguiente.

### 4. Pegar estos tres comandos, de a uno

**Primero**, crear un espacio aparte para el programa, dentro de la misma carpeta. No muestra ningún mensaje:

```
py -m venv .venv
```

**Segundo**, instalar el programa. Puede tardar un par de minutos y muestra `Successfully installed` cerca del final. Si después aparece un aviso (`notice`) sobre una versión nueva de pip, se ignora:

```
.\.venv\Scripts\python.exe -m pip install -e ".[mcp]"
```

**Tercero**, avisarle a Claude Code que existe. Contesta `Added stdio MCP server indices-argentina`:

```
claude mcp add --scope user indices-argentina -- "$PWD\.venv\Scripts\python.exe" -m ajuste mcp
```

### 5. Comprobar que funciona

1. En la misma ventana, escribir `claude` y apretar **Enter**. Si pregunta si se confía en la carpeta, aceptar.
2. Escribir `/mcp`. Tiene que aparecer `indices-argentina` como conectado (*connected*). Salir con **Esc**.
3. Preguntar: **¿Cuánta inflación hubo entre octubre de 2025 y octubre de 2026?** Tiene que contestar **33,13 %**.

La primera vez, Claude pide permiso para usar cada herramienta: hay que aceptar. Desde ahora funciona en cualquier carpeta, sin repetir la instalación.

## Si algo falla

| Qué aparece | Qué hacer |
|---|---|
| `py` no se reconoce como nombre de un cmdlet | Python no quedó instalado. Repetir el paso 1, cerrar la ventana y volver al paso 3 |
| `claude` no se reconoce como nombre de un cmdlet | Falta instalar Claude Code, o hay que cerrar la ventana y abrir otra |
| `does not appear to be a Python project` | La ventana no está en la carpeta que tiene `pyproject.toml`. Volver al paso 3 |
| `requires a different Python` | La versión de Python es anterior a la 3.12. Instalar una más nueva, borrar la carpeta `.venv` y repetir el paso 4 |
| `already exists` | Ya estaba agregado. Quitarlo como se explica abajo y repetir el tercer comando |
| En `/mcp` figura como fallido (*failed*) | La carpeta se movió o se borró. Quitarlo y repetir los pasos 3 y 4 desde la ubicación nueva |

## Cómo desinstalarlo

En una ventana de comandos, y después borrar la carpeta del proyecto:

```
claude mcp remove --scope user indices-argentina
```

## Qué tener en cuenta

- **Dólar:** solo el mayorista oficial (Com. A 3500). No es el minorista, el MEP ni el blue.
- **Inflación:** el IPC nacional del INDEC, desde diciembre de 2016. "Hoy" es el último mes publicado, no el día de la consulta.
- **Es un asistente de IA:** antes de usar un número en algo importante, revisar la fuente y los avisos que acompañan la respuesta.
- **Privacidad:** los importes no se mandan al INDEC ni al BCRA. Claude sí recibe todo lo que se escribe en la conversación.

---

## Detalle técnico

| Herramienta | Qué hace |
|---|---|
| `cotizacion` | Dólar mayorista oficial de una fecha |
| `convertir` | Pesos a dólares, o al revés, en una fecha |
| `variacion_ipc` | Inflación acumulada entre dos meses |
| `ajustar_por_inflacion` | Pasa un importe de pesos de un mes a pesos de otro |

Todas son de solo lectura y devuelven la fuente, cuándo se bajaron los datos y los avisos: IPC provisorio, feriado sin cotización o copia desactualizada.

Los datos salen de una copia local, `data/indices.sqlite`. Si tiene más de 12 horas, el servidor intenta actualizarla. Si las API no responden, contesta con la copia, avisa de cuándo es y no vuelve a intentar por 10 minutos.
