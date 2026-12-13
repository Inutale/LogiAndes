"""Agente de Accion: registra un despacho en registro_despachos.txt solo si estan los datos obligatorios."""
import datetime
from pathlib import Path

from langchain_core.tools import tool
from pydantic import BaseModel, Field

import config as cfg

RUTA_REGISTRO = "registro_despachos.txt"


class ParadaRegistro(BaseModel):
    """Un mercado del despacho, en el orden en que se visita."""
    mercado: str = Field(description="Nombre del mercado")
    cajas: int = Field(description="Cajas entregadas en ese mercado")
    viaje: int = Field(default=1, description="Numero de viaje (1, 2, ...) al que pertenece la parada")


def _fecha(texto):
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(str(texto).strip(), formato).date()
        except ValueError:
            pass
    return None


def _positivo(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


PALABRAS_NO_NOMBRE = {"conductor", "nombre", "indicame", "indica", "favor", "pregunta", "falta", "pendiente", "desconocido",
                      "ninguno", "none", "null", "tbd", "sin", "por", "dime", "cual", "quien", "puedes", "podrias"}


def _sin_tildes(texto):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _conductor_valido(conductor):
    """Un nombre de persona: 1 a 4 palabras, solo letras, sin signos ni frases del modelo ("Por favor, indicame...")."""
    c = str(conductor or "").strip()
    if not c or len(c) > 40:
        return False
    palabras = c.split()
    if len(palabras) > 4:
        return False
    for p in palabras:
        if not all(ch.isalpha() or ch in ".'-" for ch in p) or not any(ch.isalpha() for ch in p):
            return False
        if _sin_tildes(p).lower() in PALABRAS_NO_NOMBRE:
            return False
    return True


def registrar_despacho_en_archivo(fecha, camion, conductor, mercados, km_totales, duracion_min, costo_usd,
                                  ruta_registro=RUTA_REGISTRO):
    """Politica secc. 10: fecha, camion, conductor, mercados en orden, cajas por mercado, km, duracion y costo."""
    faltan = []
    f = _fecha(fecha) if fecha else None
    if not fecha:
        faltan.append("la fecha del despacho")
    elif f is None:
        faltan.append(f"una fecha valida (recibido: '{fecha}'; usa AAAA-MM-DD)")
    if not camion:
        faltan.append("el camion asignado")
    elif camion not in cfg.FLOTA:
        faltan.append(f"un camion valido (recibido: '{camion}'; flota: {', '.join(cfg.FLOTA)})")
    if not str(conductor or "").strip():
        faltan.append("el nombre del conductor")
    elif not _conductor_valido(conductor):
        faltan.append(f"el nombre real del conductor (recibido: '{conductor}' no es un nombre; pregunta al usuario)")
    if not mercados:
        faltan.append("la lista de mercados en orden de visita")
    else:
        for m in mercados:
            if not m.get("mercado") or not _positivo(m.get("cajas")):
                faltan.append(f"mercado y cajas (mayores que 0) de cada parada (problema en: {m})")
                break
    if not _positivo(km_totales):
        faltan.append("los kilometros totales")
    if not _positivo(duracion_min):
        faltan.append("la duracion estimada")
    if not _positivo(costo_usd):
        faltan.append("el costo estimado")
    if faltan:
        return "NO SE REGISTRO EL DESPACHO. Falta: " + "; ".join(faltan) + "."

    ruta = Path(ruta_registro)
    previos = sum(1 for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()) if ruta.exists() else 0
    id_despacho = f"DSP-{previos + 1:04d}"
    viajes = {}
    for m in mercados:
        viajes.setdefault(m.get("viaje", 1), []).append(f"{m['mercado']} ({m['cajas']})")
    ruta_txt = " ; ".join(f"Viaje {v}: " + " > ".join(paradas) for v, paradas in sorted(viajes.items()))
    total_cajas = sum(m["cajas"] for m in mercados)
    ahora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    linea = (f"{id_despacho} | registrado {ahora} | fecha {f.isoformat()} | camion {camion} | conductor {conductor.strip()} | "
             f"{ruta_txt} | cajas {total_cajas} | {km_totales:.2f} km | {duracion_min:.0f} min | USD {costo_usd:.2f}")
    with ruta.open("a", encoding="utf-8") as archivo:
        archivo.write(linea + "\n")

    aviso = ""
    try:                                   # salvaguarda extra: comparar con el ultimo plan calculado
        from herramientas import ULTIMO_PLAN
        if ULTIMO_PLAN:
            km_plan = sum(v["km"] for v in ULTIMO_PLAN["resultados"])
            costo_plan = sum(v["costo"] for v in ULTIMO_PLAN["resultados"])
            if abs(km_plan - km_totales) > 0.1 or abs(costo_plan - costo_usd) > 0.1:
                aviso = (f" AVISO: km/costo registrados ({km_totales:.2f} km, USD {costo_usd:.2f}) no coinciden "
                         f"con el ultimo plan calculado ({km_plan:.2f} km, USD {costo_plan:.2f}).")
    except ImportError:
        pass
    return f"DESPACHO REGISTRADO: {id_despacho} en {ruta_registro}.{aviso}"


@tool
def registrar_despacho(fecha: str, camion: str, conductor: str, mercados: list[ParadaRegistro],
                       km_totales: float, duracion_min: float, costo_usd: float) -> str:
    """Registra un despacho en registro_despachos.txt. Solo registra si estan TODOS los datos obligatorios;
    si falta alguno, no registra y dice cuales faltan. No inventes el conductor: si el usuario no lo dijo, pregunta.

    fecha: fecha del despacho (AAAA-MM-DD). camion: LA-01, LA-02 o LA-03. conductor: nombre del conductor.
    mercados: lista en orden de visita, cada una {"mercado": "San Roque", "cajas": 80, "viaje": 1}.
    km_totales, duracion_min y costo_usd: totales del plan calculado por la herramienta de rutas."""
    mercados = [m.model_dump() if hasattr(m, "model_dump") else dict(m) for m in mercados]
    return registrar_despacho_en_archivo(fecha, camion, conductor, mercados, km_totales, duracion_min, costo_usd)
