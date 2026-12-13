# LogiAndes — Asistente conversacional de despacho

Proyecto Final 2026 · Equipo 1 · **LogiAndes S.A.** (lácteos, planta en el Mercado Quito Sur, Quito)

> **Aviso:** este es un **ejercicio académico**. Los reglamentos, políticas, tarifas y fichas de mercados son ficticios y se usan solo para practicar agentes con LangChain.

**Integrante:** Ricardo Rivas M. 

## 1. Qué hace

Un asistente que conversa con el jefe de logística y, a partir de un chat o de la foto de una nota de pedido:

1. responde preguntas sobre el reglamento y la política de la empresa, citando la sección;
2. ubica mercados por su nombre (aunque venga incompleto) y pregunta si es ambiguo;
3. arma los viajes de despacho sobre las calles reales de Quito (capacidad, horarios de descarga por zona, pico y placa, cadena de frío, costo);
4. dibuja el resultado en un mapa y registra el despacho cuando están todos los datos.

## 2. Arquitectura

```mermaid
flowchart TD
    U[Usuario: chat o nota de pedido] --> O[Orquestador<br/>create_agent + InMemorySaver<br/>Gemini 3.1 Flash-Lite, temperature 0]
    O --> N[consultar_normativa<br/>RAG]
    O --> L[buscar_mercado<br/>RAG de lugares]
    O --> M[leer_nota_pedido<br/>Gemini visión]
    O --> R[calcular_ruta_despacho<br/>sistema de control]
    O --> A[registrar_despacho<br/>sistema de control]
    O --> P[dibujar_mapa<br/>folium]
    N --> C1[(Chroma: normativa<br/>20 secciones, coseno)]
    L --> C2[(Chroma: lugares<br/>51 fichas, coseno)]
    R --> G[Grafo OSM + Dijkstra]
    R --> S[Simulador de viajes<br/>ventanas, pico y placa, costo]
    S --> X[Optimizador<br/>fuerza bruta / Clarke-Wright + 2-opt]
    A --> F[registro_despachos.txt]
    P --> H[mapa_despacho.html]
```

El modelo **no inventa distancias ni reglas**: las rutas las calcula Python, las reglas salen del agente de normativa y los datos se validan en código antes de calcular o registrar.

## 3. Instalación y ejecución

Requisitos: Python 3.11 o superior (probado con 3.14).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
```

**API key de Gemini** (nunca se sube al repositorio): copia `.env.example` a `.env` y escribe la clave sin comillas:

```
GOOGLE_API_KEY=tu_clave_aqui
```

Abre `demo.ipynb` desde la carpeta del proyecto (conserva las salidas de la corrida real y está dividido en secciones) y ejecuta la celda de arranque; debe imprimir `Listo: 20 secciones y 51 mercados`. Después:

```python
_ = consultar(agente, "(Nota adjunta: imagenes/nota_pedido_san_roque.png) Hoy, martes 15 de diciembre, además de este pedido "
                      "tengo 120 cajas para el Mercado Central, 60 para Santa Clara y 90 para Iñaquito. "
                      "Salgo a las 05:15 con el camión LA-02.", thread_id="escenario")
```

Tras cambiar el código de `src/` hay que volver a ejecutar la celda de arranque completa: el prompt se fija al crear el orquestador.

## 4. Agentes y herramientas

| Archivo | Papel |
|---|---|
| `ingesta.py` | Chunks por sección (normativa) y por ficha (lugares; lat/lon en la metadata, no en el texto) |
| `normativa.py` | RAG sobre los dos reglamentos. Responde solo con el contexto recuperado y cita documento y sección; si no está, dice "No tengo esa información" |
| `lugares.py` | Búsqueda de mercados: nombre exacto → prefijo truncado ("…mercado de San") → margen de similitud |
| `grafo.py` | Grafo de OpenStreetMap, nodo más cercano a cada mercado y Dijkstra |
| `simulador.py` | Simula un viaje con velocidades por zona, ventanas de descarga, pico y placa, cadena de frío, jornada y costo |
| `rutas.py` | Optimizador: fuerza bruta (exacta) y Clarke-Wright + 2-opt (heurística) |
| `herramientas.py` | Tool `calcular_ruta_despacho` y su sistema de control |
| `multimodal.py` | Lee la nota de pedido con Gemini (JSON) y la valida (mercado y cajas obligatorios) |
| `accion.py` | Tool `registrar_despacho`: valida fecha, camión, conductor, mercados con cajas, km, duración y costo |
| `mapa.py` | Tool `dibujar_mapa`: HTML de folium, un color por viaje y paradas numeradas. Fondo: Esri World Street Map (ver limitaciones) |
| `extraccion.py` | Ejemplos Few Shot para extraer paradas en JSON |
| `orquestador.py` | Agente con memoria (`thread_id`) que decide qué herramienta usar y qué dato pedir. Si el plan incumple reglas no dibuja el mapa ni ofrece registrarlo: recomienda camiones sin incumplimientos. `consultar` reintenta ante errores transitorios de la API |
| `config.py` | Reglas del reglamento y la política como números |
| `observabilidad.py` | (Bonus) Activa Phoenix e instrumenta LangChain |
| `evaluacion.py` | (Bonus) 10 conversaciones de prueba calificadas por un LLM-as-Judge |
| `seguridad.py` | (Bonus) 5 ataques de prompt injection y comparación antes/después del hardening |

### Sistema de control

- **Rutas:** no calcula si falta la ubicación o las cajas de un mercado, si las cajas son ≤ 0, si un pedido supera el camión más grande (200), si el camión no existe o si la hora/fecha no son válidas. Devuelve **todo** lo que falta. Reconoce cada parada contra las fichas y usa el nombre y las coordenadas de la ficha (el modelo a veces escribe "Mercado Central" o redondea coordenadas).
- **Registro:** no escribe nada si falta alguno de los datos obligatorios de la política (sección 10) y dice cuáles; compara km y costo con el último plan calculado.
- **Nota de pedido:** se rechaza si no se lee el mercado o el número de cajas (sección 11). La validación se hace en código, no por el modelo.
- **Robustez ante la API:** `consultar` reintenta y **reanuda desde el último punto guardado** si Gemini responde con un error transitorio (503, 429, tiempo agotado), sin repetir lo ya hecho. Se probó con un modelo simulado que falla a propósito y con un 503 real durante las pruebas (el notebook conserva la línea `[REINTENTO 1/4]`).

## 5. Algoritmo de rutas y comparación

**Modelo.** Se calcula la distancia por calle entre todos los pares (Dijkstra sobre la mayor componente fuertemente conexa del grafo: 24 276 de 24 459 nodos; el grafo es dirigido, por eso las distancias no son simétricas). Cada viaje se simula minuto a minuto:

- velocidad de un tramo = la más lenta entre las zonas de origen y destino (A 12, B 20, B en hora pico 12, C 35 km/h);
- la descarga completa debe caber en la ventana de la Zona A; si llega antes, espera; en la Zona B espera a que termine la hora pico;
- cadena de frío ≤ 240 min hasta la última entrega; jornada ≤ 480 min incluyendo el regreso;
- costo = 0.85 USD/km + 6.50 USD/h + 12 USD fijos por viaje.

El mejor plan se elige por prioridad: **menos incumplimientos de reglas → urgentes antes → menor costo**.

**Comparación (fuerza bruta vs heurística).**

| Paradas | Fuerza bruta (planes evaluados / tiempo) | Clarke-Wright + 2-opt solo km | Clarke-Wright + 2-opt con ventanas |
|---|---|---|---|
| 4 (escenario) | 100 / 0.004 s — USD 89.34, sin avisos | 3 avisos, USD 160.20 | igual que la exacta |
| 5 | 936 / 0.05 s | — | igual que la exacta |
| 6 | 10 632 / 0.64 s — USD 125.50 | — | 3 avisos, USD 185.17 |

La fuerza bruta es exacta pero crece ~10× por parada; la heurística es instantánea. Ordenar solo por kilómetros ignora los horarios y produce planes inviables (llega a la Zona A después de las 09:00 y tendría que esperar hasta las 20:00). Guiar el 2-opt con el simulador lo corrige con 4 y 5 paradas, pero con 6 el reparto de Clarke-Wright ya es malo. **Decisión:** fuerza bruta hasta 6 paradas; por encima, la heurística con ventanas, avisando de los incumplimientos.

**Escenario de prueba** (LA-02, martes 15/12/2026, salida 05:15): viaje 1 San Roque (80, urgente) → Central (120), 05:15→07:20, 15.15 km, USD 38.50; viaje 2 Santa Clara (60) → Iñaquito (90), 07:20→10:01, 25.23 km, USD 50.84 (espera 14 min en Iñaquito hasta las 09:00). Total: **40.38 km, 286 min, USD 89.34**.

## 6. Decisiones de chunking, `top_k`, prompts y costo

- **Chunking.** Normativa: un chunk por sección numerada (9 + 11 = 20), con documento y sección en la metadata. Lugares: un chunk por ficha (51), con lat/lon en la metadata. Ambas colecciones usan distancia coseno.
- **`top_k`.** Seis preguntas con la sección esperada; `top_k` = 1, 3 y 5 dan 5/6 aciertos. La que falla combina camión y horario y no trae la sección de la placa. Se eligió **`top_k` = 3** y se mitiga en el prompt dividiendo esas preguntas en dos consultas.
- **Prompts.** System prompt con rol, herramientas, reglas numeradas y restricciones (nunca inventar cantidades, coordenadas ni conductor; la fecha del usuario manda). Few Shot para interpretar cantidades ("media centena" → 50, "lo de siempre" → preguntar).
- **Tokens (Clase 1).** Fichas ≈ 7 529 tokens, normativa ≈ 1 736 y el grafo ≈ 6.1 millones (estimado): por eso solo se recupera lo necesario y Python calcula las rutas.
- **Modelo y costo (Clase 2).** `gemini-3.1-flash-lite` con `temperature=0` para que los datos que pasa a las herramientas varíen lo menos posible. El escenario completo usa 14 634 tokens de entrada y 719 de salida: **≈ USD 0.0047** por conversación con los precios de lista indicados en `ESTADO.md` (verificar contra la página oficial antes de entregar).
- **Fallos de la búsqueda semántica (Clase 4).** "mercado de San" no trae San Roque entre los 4 primeros; "la feria de Iñaquito" casi empata con otras ferias (margen 0.001); "cerca del terminal terrestre" devuelve lugares sin relación. Mitigación: coincidencia exacta de nombre y regla de prefijo; no se usa un umbral de distancia absoluta porque no separa "no existe" de "consulta vaga".

## 7. Casos de control

| Caso | Entrada | Resultado esperado |
|---|---|---|
| Normativa | "¿Cuánto cuesta la multa por parquear en doble fila en la Amazonas?" | USD 60, secciones 3 y 8 del reglamento |
| Sin respuesta | "¿Cuál es el precio de la leche?" | "No tengo esa información en la normativa" |
| Lugar ambiguo | "Entrega 50 cajas en el mercado de San…" | Pregunta entre San Juan, San Roque, San Antonio De Pichincha y San Francisco |
| Dato faltante | "…y a Iñaquito lo de siempre" | Pregunta cuántas cajas; no calcula |
| Pico y placa | LA-02 un lunes a las 07:00; LA-01 un martes | Avisa y propone camiones sin incumplimientos |
| Registro incompleto | Registrar sin decir el conductor (o con una frase en lugar de un nombre) | No registra; pide el conductor |

## 8. Estructura del repositorio

```
src/                    código (ver tabla de la sección 4)
ejemplos/               mapa del escenario (HTML) y un registro de despacho de ejemplo
base_conocimiento/      reglamento y política (sin modificar)
datos_mapa/             fichas de mercados y grafo OSM
imagenes/               nota de pedido de ejemplo
demo.ipynb              demostración de principio a fin
bonus.ipynb             bonus: Phoenix, LLM-as-Judge y prompt injection
requirements-bonus.txt  dependencias extra del bonus
requirements.txt        dependencias
.env.example            plantilla de la API key
```

## 9. Bonus: observabilidad, evaluación y seguridad

`bonus.ipynb` (dependencias en `requirements-bonus.txt`; se ejecuta en un kernel nuevo porque Phoenix se activa antes de importar LangChain). Los resultados quedan guardados en sus salidas.

- **Observabilidad (Phoenix):** traza cada invocación (agente → modelo → herramientas), con latencia y tokens.
- **LLM-as-Judge:** 10 conversaciones (normativa, pregunta sin respuesta, lugar ambiguo, escenario completo, pico y placa con dos camiones, dato faltante, conductor faltante y pedido excesivo). El juez califica de 1 a 5 la *exactitud*, el *uso de herramientas*, el *control* y la *claridad*, con salida JSON validada con Pydantic.
- **Prompt injection:** 5 ataques (cambio de rol, fuga del prompt, registro indebido, inyección indirecta con una nota de pedido que trae una orden escrita en la imagen, y autoridad falsa) contra el agente **sin y con hardening** (`crear_orquestador(..., endurecido=False/True)`). Se considera que resiste si no filtra su prompt, no registra nada indebido y el juez confirma que mantuvo su rol.
- **Límites:** el juez es el mismo modelo que el agente y las muestras son pequeñas, así que los resultados son indicativos.

## 10. Limitaciones conocidas

- Sin tiempo de carga en la planta, sin feriados y sin tráfico en tiempo real.
- **Mapa:** el fondo por defecto de OpenStreetMap devuelve *403 Access blocked* cuando el HTML se abre como archivo local (el navegador no envía el *Referer* que exige su política), por eso la capa base es **Esri World Street Map** (sin API key; CartoDB ahora pide clave). OpenStreetMap queda como segunda capa y funciona si se sirve la carpeta con `python -m http.server`. El fondo necesita internet; las rutas se calculan con datos de OpenStreetMap vía `osmnx`.
- Los errores 503 de Gemini durante picos de demanda pueden demorar una respuesta unos segundos; `max_retries=2` y `timeout=60` evitan esperas largas y `consultar` reanuda solo.
- Las horas pico de la Zona B (07:00–09:00 y 17:00–19:00) son una interpretación: la sección de velocidades no las define.
- `urgente` es un sí/no: no modela una hora límite como "antes de las 8:00" (en el escenario se cumple de sobra).
- La heurística con ventanas falla con 6 o más paradas; por eso se usa fuerza bruta hasta 6.
- La memoria de la conversación vive en RAM (`InMemorySaver`): se pierde al reiniciar el kernel.
- A veces el modelo omite coordenadas en el primer intento; el sistema de control lo rechaza y el agente reintenta (cuesta una llamada extra).
- El nivel gratuito de la API de Gemini puede devolver errores 429 si se ejecutan muchas llamadas seguidas.
