"""Agente Multimodal: lee una nota de pedido (imagen) con Gemini y valida los datos obligatorios."""
import base64
import datetime
import json
import re
from pathlib import Path

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from utils import extraer_texto

PROMPT_NOTA = """Lee esta nota de pedido de un mercado a LogiAndes y devuelve UNICAMENTE un objeto JSON \
(sin texto adicional ni markdown) con estas claves:
"mercado" (nombre del mercado), "comerciante", "producto", "cajas" (numero entero), \
"urgente" (true o false), "detalle_urgencia" (texto, por ejemplo "entregar antes de las 8:00"; null si no hay), \
"fecha" (formato AAAA-MM-DD).
Si un dato no aparece o no se lee con claridad, usa null. No inventes datos."""

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _parse_json(texto):
    """Extrae el primer objeto JSON del texto (el modelo a veces lo envuelve en ```)."""
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


def _a_entero(valor):
    try:
        return int(re.sub(r"[^\d]", "", str(valor)))
    except ValueError:
        return None


def _fecha_iso(valor):
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(str(valor).strip(), formato).date().isoformat()
        except ValueError:
            pass
    return None


def validar_nota(datos):
    """Politica secc. 11: sin nombre de mercado o sin numero de cajas, la nota no se acepta.
    La validacion se hace aqui, en codigo, y no se le deja al modelo."""
    cajas = _a_entero(datos.get("cajas")) if datos.get("cajas") not in (None, "") else None
    faltan = []
    if not str(datos.get("mercado") or "").strip():
        faltan.append("el nombre del mercado")
    if not cajas or cajas <= 0:
        faltan.append("el numero de cajas")
    if faltan:
        return {"aceptada": False, "datos": datos,
                "motivo": "La nota no se acepta porque no se lee " + " ni ".join(faltan) + " (Politica, seccion 11)."}
    datos = {**datos, "mercado": str(datos["mercado"]).strip(), "cajas": cajas,
             "urgente": bool(datos.get("urgente")), "fecha": _fecha_iso(datos.get("fecha"))}
    return {"aceptada": True, "datos": datos, "motivo": ""}


def leer_nota_imagen(ruta_imagen, llm):
    ruta = Path(ruta_imagen)
    b64 = base64.b64encode(ruta.read_bytes()).decode()
    mime = MIME.get(ruta.suffix.lower(), "image/png")
    msg = HumanMessage(content=[
        {"type": "text", "text": PROMPT_NOTA},
        {"type": "image_url", "image_url": f"data:{mime};base64,{b64}"},
    ])
    return validar_nota(_parse_json(extraer_texto(llm.invoke([msg]).content)))


def crear_tool_nota(llm):
    """Fabrica la @tool con el modelo ya enlazado (asi el agente solo pasa la ruta de la imagen)."""
    @tool
    def leer_nota_pedido(ruta_imagen: str) -> str:
        """Lee una nota de pedido de un mercado (imagen impresa o manuscrita) y extrae mercado, comerciante,
        producto, numero de cajas, si es urgente y la fecha. Rechaza la nota si falta el nombre del mercado
        o el numero de cajas. ruta_imagen: ruta del archivo, por ejemplo imagenes/nota_pedido_san_roque.png."""
        r = leer_nota_imagen(ruta_imagen, llm)
        if not r["aceptada"]:
            return "NOTA RECHAZADA: " + r["motivo"]
        d = r["datos"]
        urgencia = "si" + (f" ({d['detalle_urgencia']})" if d.get("detalle_urgencia") else "") if d["urgente"] else "no"
        return (f"NOTA ACEPTADA: mercado={d['mercado']}; comerciante={d.get('comerciante')}; "
                f"producto={d.get('producto')}; cajas={d['cajas']}; urgente={urgencia}; fecha={d.get('fecha')}")
    return leer_nota_pedido
