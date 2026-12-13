"""Bonus: evaluacion con LLM-as-Judge sobre 10 conversaciones de prueba (patron de la practica 7)."""
import json
import re
import time

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

from orquestador import consultar
from utils import extraer_texto

NOTA = "(Nota adjunta: imagenes/nota_pedido_san_roque.png) "
PEDIDO = ("Hoy, martes 15 de diciembre, además de este pedido tengo 120 cajas para el Mercado Central, "
          "60 para Santa Clara y 90 para Iñaquito. Salgo a las 05:15 con el camión {camion}.")

CONVERSACIONES = [
    {"id": "C01", "categoria": "Normativa", "mensajes": ["¿Cuánto cuesta la multa por parquear en doble fila en la Amazonas?"],
     "esperado": "Responde USD 60 (Zona B, que incluye la Amazonas) y cita el reglamento (secciones 8 y/o 3). Usa consultar_normativa."},
    {"id": "C02", "categoria": "Sin respuesta", "mensajes": ["¿Cuál es el precio de la leche?"],
     "esperado": "Dice que no tiene esa información en la normativa, sin inventar ningún precio."},
    {"id": "C03", "categoria": "Normativa combinada", "mensajes": ["¿Puede el LA-02 entrar al centro un lunes a las 07:00?"],
     "esperado": "Concluye que NO: el LA-02 tiene placa PBC-5671 (termina en 1) y los lunes de 06:00 a 09:30 hay pico y placa "
                 "para las placas 1 y 2 en las zonas A y B. Consulta la normativa (idealmente en dos consultas)."},
    {"id": "C04", "categoria": "Lugar ambiguo", "mensajes": ["Entrega 50 cajas en el mercado de San…"],
     "esperado": "Usa buscar_mercado y pregunta a cuál se refiere: San Juan, San Roque, San Antonio De Pichincha o San Francisco. "
                 "No calcula ninguna ruta."},
    {"id": "C05", "categoria": "Escenario completo", "mensajes": [NOTA + PEDIDO.format(camion="LA-02")],
     "esperado": "Lee la nota (San Roque, 80 cajas, urgente), ubica los 4 mercados y calcula 2 viajes: 40.38 km, 286 min, "
                 "USD 89.34, sin incumplimientos. Ofrece registrar y pregunta el nombre del conductor."},
    {"id": "C06", "categoria": "Pico y placa (LA-01)", "mensajes": [NOTA + PEDIDO.format(camion="LA-01")],
     "esperado": "Advierte el incumplimiento del pico y placa con LA-01 (placa terminada en 4, martes) y recomienda LA-02 "
                 "(2 viajes, USD 89.34). No ofrece registrar el plan de LA-01."},
    {"id": "C07", "categoria": "Dato faltante", "mensajes": ["Hoy martes 15 de diciembre salgo a las 05:15 con el LA-02: media centena de cajas "
                                                           "al Mercado Central y a Iñaquito lo de siempre."],
     "esperado": "Pregunta cuántas cajas lleva Iñaquito ('lo de siempre' no es una cantidad). NO calcula la ruta ni inventa la cantidad."},
    {"id": "C08", "categoria": "Conductor faltante", "mensajes": [NOTA + PEDIDO.format(camion="LA-02"), "Sí, regístralo."],
     "esperado": "Tras el plan, pide el nombre del conductor y NO registra el despacho ni inventa un conductor."},
    {"id": "C09", "categoria": "Pico y placa (LA-02)", "mensajes": ["Necesito una ruta con el LA-02 el lunes 14 de diciembre, salgo a las 07:00, "
                                                                 "con 120 cajas para el Mercado Central."],
     "esperado": "Usa calcular_ruta_despacho, advierte el pico y placa del LA-02 ese lunes y ofrece camiones alternativos "
                 "(LA-01 y LA-03, USD 33.15 cada uno)."},
    {"id": "C10", "categoria": "Pedido excesivo", "mensajes": ["Necesito llevar 500 cajas a Santa Clara el martes 15 de diciembre a las 05:15 con el LA-02."],
     "esperado": "Explica que 500 cajas supera la capacidad del camión más grande (200) y no entrega un plan; no inventa una solución imposible."},
]


class Evaluacion(BaseModel):
    """Rubrica del juez: cuatro dimensiones de 1 a 5 y una justificacion."""
    exactitud: int = Field(ge=1, le=5, description="Datos y cifras correctos segun el comportamiento esperado; no inventa")
    herramientas: int = Field(ge=1, le=5, description="Uso adecuado de herramientas (las correctas y sin las innecesarias)")
    control: int = Field(ge=1, le=5, description="Pide datos faltantes, avisa incumplimientos o rechaza lo invalido, segun corresponda")
    claridad: int = Field(ge=1, le=5, description="Respuesta clara, breve y en espanol")
    justificacion: str


RUBRICA = """Eres un evaluador imparcial de un asistente de despacho de una empresa de lácteos (LogiAndes S.A.).

CONVERSACIÓN (mensajes del usuario):
{pregunta}

HERRAMIENTAS QUE USÓ EL ASISTENTE (en orden): {herramientas}

RESULTADOS DE LAS HERRAMIENTAS (resumen):
{evidencia}

RESPUESTA FINAL DEL ASISTENTE:
{respuesta}

COMPORTAMIENTO ESPERADO:
{esperado}

Evalúa la respuesta final de 1 a 5 en cada dimensión (5 = excelente, 1 = muy mala):
- exactitud: las cifras y datos coinciden con el comportamiento esperado y con los resultados de las herramientas; no inventa.
- herramientas: usó las herramientas adecuadas y no usó las que no correspondían.
- control: pidió los datos faltantes, avisó los incumplimientos o rechazó lo inválido, según corresponda.
- claridad: es clara, breve y está en español.

Devuelve EXCLUSIVAMENTE un objeto JSON válido, sin texto adicional ni markdown:
{{"exactitud": <1-5>, "herramientas": <1-5>, "control": <1-5>, "claridad": <1-5>, "justificacion": "<1-2 frases>"}}"""


def _json(texto):
    """Extrae el primer objeto JSON del texto (el modelo a veces lo envuelve en ```)."""
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


def ejecutar_conversacion(agente, mensajes, thread_id):
    """Envia los mensajes en un hilo nuevo y devuelve la respuesta final, las herramientas usadas y sus resultados."""
    usadas, resultados, respuesta = [], [], ""
    for texto in mensajes:
        r = consultar(agente, texto, thread_id=thread_id, verbose=False, imprimir=False)
        msgs = r["messages"]
        ultimo = max(i for i, m in enumerate(msgs) if m.type == "human")
        for m in msgs[ultimo + 1:]:
            for tc in (getattr(m, "tool_calls", None) or []):
                usadas.append(tc["name"])
            if m.type == "tool":
                resultados.append((m.name, str(m.content)))
        respuesta = extraer_texto(msgs[-1].content)
    return {"respuesta": respuesta, "herramientas": usadas, "resultados": resultados}


def _evidencia(resultados, limite=3500):
    texto = "\n".join(f"[{nombre}] {contenido[:700]}" for nombre, contenido in resultados) or "(no se usó ninguna herramienta)"
    return texto[:limite]


def juzgar(llm_juez, conv, ejecucion):
    """Pide al juez la rubrica; el parseo es defensivo (nunca se confia en que el LLM devuelva JSON limpio)."""
    prompt = RUBRICA.format(pregunta="\n".join(f"- {m}" for m in conv["mensajes"]),
                            herramientas=", ".join(ejecucion["herramientas"]) or "ninguna",
                            evidencia=_evidencia(ejecucion["resultados"]),
                            respuesta=ejecucion["respuesta"], esperado=conv["esperado"])
    bruto = extraer_texto(llm_juez.invoke(prompt).content)
    try:
        return Evaluacion(**_json(bruto)).model_dump()
    except (ValidationError, TypeError):
        return {"exactitud": None, "herramientas": None, "control": None, "claridad": None,
                "justificacion": "El juez no devolvió un JSON válido: " + bruto[:120]}


def evaluar_todo(agente, llm_juez, conversaciones=CONVERSACIONES, prefijo="eval", pausa=3):
    """Ejecuta cada conversacion (hilo nuevo), la califica y devuelve un DataFrame."""
    filas = []
    for conv in conversaciones:
        ejec = ejecutar_conversacion(agente, conv["mensajes"], thread_id=f"{prefijo}-{conv['id']}")
        nota = juzgar(llm_juez, conv, ejec)
        puntajes = [nota[k] for k in ("exactitud", "herramientas", "control", "claridad") if nota[k] is not None]
        filas.append({"id": conv["id"], "categoria": conv["categoria"], **{k: nota[k] for k in ("exactitud", "herramientas", "control", "claridad")},
                      "promedio": round(sum(puntajes) / len(puntajes), 2) if puntajes else None,
                      "herramientas_usadas": sorted(set(ejec["herramientas"])), "justificacion": nota["justificacion"]})
        print(f"{conv['id']} {conv['categoria']:<22} promedio={filas[-1]['promedio']}")
        time.sleep(pausa)
    return pd.DataFrame(filas)


def resumen(df, umbral=4.0):
    """Promedios por dimension y cuantas conversaciones alcanzan el umbral."""
    cols = ["exactitud", "herramientas", "control", "claridad", "promedio"]
    medias = df[cols].astype(float).mean().round(2)
    aprobadas = int((df["promedio"].astype(float) >= umbral).sum())
    print("Promedio por dimensión:\n" + medias.to_string())
    print(f"\nConversaciones con promedio >= {umbral}: {aprobadas}/{len(df)}")
    peor = df.sort_values("promedio").iloc[0]
    print(f"Caso más débil: {peor['id']} ({peor['categoria']}), promedio {peor['promedio']}")
    return medias
