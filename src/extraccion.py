"""Extrae las paradas de un mensaje en JSON (Few Shot)."""
import json
import re

from utils import extraer_texto

INSTRUCCION = "Extrae las paradas de despacho del mensaje y responde solo con JSON."

FEW_SHOT = """Ejemplos:
Mensaje: "Manda 40 cajas a Solanda y 25 a Chiriyacu, lo de Chiriyacu es urgente"
JSON: [{"mercado": "Solanda", "cajas": 40, "urgente": false}, {"mercado": "Chiriyacu", "cajas": 25, "urgente": true}]
Mensaje: "Para el mercado América van dos docenas de cajas"
JSON: [{"mercado": "América", "cajas": 24, "urgente": false}]
Mensaje: "La Vicentina pidió leche pero no dijo cuánta"
JSON: [{"mercado": "Vicentina", "cajas": null, "urgente": false}]"""


def extraer_paradas(llm, mensaje, few_shot=True):
    partes = [INSTRUCCION] + ([FEW_SHOT] if few_shot else []) + [f'Mensaje: "{mensaje}"\nJSON:']
    texto = extraer_texto(llm.invoke("\n\n".join(partes)).content)
    limpio = re.sub(r"```(json)?", "", texto).strip()
    try:
        return json.loads(limpio)
    except json.JSONDecodeError:
        return {"error": "respuesta no es JSON", "texto": texto}