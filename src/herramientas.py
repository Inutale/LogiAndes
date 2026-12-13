import datetime
import re

from langchain_core.tools import tool
from pydantic import BaseModel, Field

import config as cfg
from ingesta import leer_fichas
from grafo import cargar_grafo, nodo_mas_cercano, matriz_distancias
from rutas import fuerza_bruta, heuristica
from utils import normalizar

RUTA_FICHAS = "datos_mapa/fichas_mercados_quito.txt"
MAX_FUERZA_BRUTA = 6
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
CAPACIDAD_MAXIMA = max(v["capacidad"] for v in cfg.FLOTA.values())

class Parada(BaseModel):
    """Una parada de despacho: un mercado con su ubicacion y las cajas que pidio."""
    mercado: str = Field(description="Nombre del mercado, por ejemplo 'San Roque'")
    lat: float | None = Field(default=None, description="Latitud del mercado (la entrega el buscador de mercados)")
    lon: float | None = Field(default=None, description="Longitud del mercado (la entrega el buscador de mercados)")
    cajas: int | None = Field(default=None, description="Cajas pedidas, solo si el usuario dio una cantidad concreta. Si no la dio ('lo de siempre', 'algo'), dejar vacio; NUNCA inventarla")
    urgente: bool = Field(default=False, description="True si el pedido esta marcado como urgente")


_CACHE = {}
ULTIMO_PLAN = {}   # lo usara el mapa (folium) para dibujar los viajes


def _grafo():
    """Carga el grafo una sola vez (tarda unos 3 s)."""
    if "G" not in _CACHE:
        _CACHE["G"] = cargar_grafo()
        fichas = {f["metadata"]["nombre"]: f["metadata"] for f in leer_fichas(RUTA_FICHAS)}
        _CACHE["planta"] = fichas[cfg.PLANTA]
    return _CACHE["G"], _CACHE["planta"]


def _fichas():
    if "fichas" not in _CACHE:
        _CACHE["fichas"] = [f["metadata"] for f in leer_fichas(RUTA_FICHAS)]
    return _CACHE["fichas"]


def _ficha_de(parada):
    """Reconoce el mercado contra las fichas: primero por coordenadas, luego por el nombre contenido.
    Asi 'Mercado Central' y 'Central' son el mismo lugar y la zona (A/B/C) se asigna bien."""
    lat, lon = parada.get("lat"), parada.get("lon")
    if lat is not None and lon is not None:
        for f in _fichas():
            if abs(f["lat"] - lat) < 1e-4 and abs(f["lon"] - lon) < 1e-4:
                return f
    nombre = normalizar(parada["mercado"])
    candidatos = [f for f in _fichas() if re.search(rf"\b{re.escape(normalizar(f['nombre']))}\b", nombre)]
    return max(candidatos, key=lambda f: len(f["nombre"])) if candidatos else None


def _parse_hora(texto):
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(texto))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _parse_fecha(texto):
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(str(texto).strip(), formato).date()
        except ValueError:
            pass
    return None


def _validar(paradas, capacidad, hora_salida, camion, fecha):
    """Sistema de control: devuelve la lista de problemas (vacia si todo esta bien)."""
    errores = []
    if not paradas:
        errores.append("No hay paradas: indica al menos un mercado con sus cajas.")
    for p in paradas:
        nombre = p.get("mercado") or "(mercado sin nombre)"
        if not p.get("mercado"):
            errores.append("Hay una parada sin nombre de mercado.")
        if p.get("lat") is None or p.get("lon") is None:
            errores.append(f"Falta la ubicacion (lat/lon) de {nombre}.")
        cajas = p.get("cajas")
        if cajas is None:
            errores.append(f"Falta la cantidad de cajas de {nombre}: pregunta al usuario cuantas lleva.")
        elif not isinstance(cajas, (int, float)) or cajas <= 0:
            errores.append(f"Las cajas de {nombre} deben ser mayores que 0 (recibido: {cajas}).")
        elif cajas > CAPACIDAD_MAXIMA:
            errores.append(f"El pedido de {nombre} ({cajas} cajas) supera el camion mas grande de la flota ({CAPACIDAD_MAXIMA}).")
        elif cajas > capacidad:
            errores.append(f"El pedido de {nombre} ({cajas} cajas) supera la capacidad del camion indicado ({capacidad}).")
    if _parse_hora(hora_salida) is None:
        errores.append(f"Hora de salida no valida: '{hora_salida}' (usa HH:MM, por ejemplo 05:15).")
    if camion and camion not in cfg.FLOTA:
        errores.append(f"Camion desconocido: '{camion}'. Flota: {', '.join(cfg.FLOTA)}.")
    elif camion and cfg.FLOTA[camion]["capacidad"] != capacidad:
        errores.append(f"{camion} lleva {cfg.FLOTA[camion]['capacidad']} cajas, pero se indico capacidad {capacidad}.")
    if fecha and _parse_fecha(fecha) is None:
        errores.append(f"Fecha no valida: '{fecha}' (usa AAAA-MM-DD o DD/MM/AAAA).")
    return errores


def _planificar(paradas, capacidad, dist_km, camion, fecha, salida_min):
    if len(paradas) <= MAX_FUERZA_BRUTA:
        return fuerza_bruta(paradas, capacidad, dist_km, camion, fecha, salida_min)
    return heuristica(paradas, capacidad, dist_km, camion, fecha, salida_min, con_ventanas=True)


def calcular_despacho(paradas, capacidad_cajas, hora_salida, camion="", fecha=""):
    """Logica de la herramienta (se puede probar sin el decorador @tool)."""
    errores = _validar(paradas, capacidad_cajas, hora_salida, camion, fecha)
    if errores:
        return "NO SE PUDO CALCULAR LA RUTA. Falta o es incorrecto:\n- " + "\n- ".join(errores)

    # Nombres exactos de las fichas (de ellos depende la zona); lo que no se reconoce se avisa.
    notas = []
    paradas = [dict(p) for p in paradas]
    for p in paradas:
        ficha = _ficha_de(p)
        if ficha:
            # La ficha es la fuente de verdad: el modelo a veces redondea las coordenadas.
            if abs(ficha["lat"] - p["lat"]) >= 1e-4 or abs(ficha["lon"] - p["lon"]) >= 1e-4:
                notas.append(f"coordenadas de {ficha['nombre']} ajustadas a las de la ficha.")
            p["mercado"], p["lat"], p["lon"] = ficha["nombre"], ficha["lat"], ficha["lon"]
        else:
            notas.append(f"'{p['mercado']}' no coincide con ninguna ficha de mercados: se trata como Zona C.")

    # Si un mercado viene repetido, se suman sus cajas.
    unidos = {}
    for p in paradas:
        u = unidos.setdefault(p["mercado"], {**p, "cajas": 0, "urgente": False})
        u["cajas"] += p["cajas"]
        u["urgente"] = u["urgente"] or bool(p.get("urgente"))
    paradas = list(unidos.values())
    if any(p["cajas"] > capacidad_cajas for p in paradas):
        return ("NO SE PUDO CALCULAR LA RUTA. Falta o es incorrecto:\n- Sumando pedidos repetidos, un mercado supera "
                f"la capacidad del camion ({capacidad_cajas} cajas).")

    G, planta = _grafo()
    lugares = [cfg.PLANTA] + [p["mercado"] for p in paradas]
    coords = [(planta["lat"], planta["lon"])] + [(p["lat"], p["lon"]) for p in paradas]
    nodos = [nodo_mas_cercano(G, la, lo) for la, lo in coords]
    D, caminos = matriz_distancias(G, nodos)
    ix = {n: i for i, n in enumerate(lugares)}
    dist_km = lambda a, b: D[ix[a]][ix[b]] / 1000

    salida = _parse_hora(hora_salida)
    f = _parse_fecha(fecha) if fecha else None
    revisa_placa = bool(camion and f)
    usado = camion or next(c for c, v in cfg.FLOTA.items() if v["capacidad"] == capacidad_cajas)
    f_sim = f or datetime.date(2000, 1, 1)        # un sabado: sin fecha o sin camion no se evalua pico y placa
    r = _planificar(paradas, capacidad_cajas, dist_km, usado, f_sim, salida)

    ULTIMO_PLAN.clear()
    ULTIMO_PLAN.update({"viajes": r["viajes"], "lugares": lugares, "nodos": nodos, "caminos": caminos,
                        "coords": dict(zip(lugares, coords)), "resultados": r["resultados"]})

    cabecera = f"PLAN DE DESPACHO - {usado}, salida {hora_salida}"
    if f:
        cabecera += f", {DIAS[f.weekday()]} {f.strftime('%d/%m/%Y')}"
    lineas = [f"{cabecera} (metodo: {r['metodo']}, {r['evaluados']} planes evaluados)"]
    km_total = min_total = costo_total = 0.0
    for i, v in enumerate(r["resultados"], 1):
        ruta = " -> ".join([cfg.PLANTA] + [f"{p['mercado']} ({p['cajas']})" for p in v["paradas"]] + [cfg.PLANTA])
        lineas.append(f"Viaje {i}: {ruta}")
        for p in v["paradas"]:
            espera = f", espera {p['espera_min']:.0f} min" if p["espera_min"] > 0 else ""
            lineas.append(f"   {p['mercado']} [Zona {p['zona']}]: llega {p['llegada']}, "
                          f"descarga {p['inicio_descarga']}-{p['fin_descarga']}{espera}")
        lineas.append(f"   {v['km']} km | {v['minutos']} min ({v['salida']}-{v['regreso']}) | USD {v['costo']:.2f}")
        km_total += v["km"]; min_total += v["minutos"]; costo_total += v["costo"]
    lineas.append(f"TOTAL: {km_total:.2f} km | {min_total:.0f} min | USD {costo_total:.2f}")
    if not revisa_placa:
        lineas.append("Nota: sin camion y fecha no se reviso el pico y placa.")
    lineas += [f"Nota: {n}" for n in notas]

    avisos = [a for v in r["resultados"] for a in v["avisos"]]
    if not avisos:
        lineas.append("Sin incumplimientos de reglas.")
    else:
        lineas.append("AVISOS (el plan incumple reglas):")
        lineas += [f"   - {a}" for a in avisos]
        if revisa_placa and any("Pico y placa" in a for a in avisos):
            mayor_pedido = max(p["cajas"] for p in paradas)
            limpios = []
            for c, datos in cfg.FLOTA.items():
                if c != usado and datos["capacidad"] >= mayor_pedido:
                    alt = _planificar(paradas, datos["capacidad"], dist_km, c, f, salida)
                    if not any(v["avisos"] for v in alt["resultados"]):
                        limpios.append(f"{c} ({len(alt['resultados'])} viaje(s), USD {sum(v['costo'] for v in alt['resultados']):.2f})")
            lineas.append("   Camiones sin incumplimientos ese dia y hora: " + (", ".join(limpios) if limpios else "ninguno"))
    return "\n".join(lineas)


@tool
def calcular_ruta_despacho(paradas: list[Parada], capacidad_cajas: int, hora_salida: str,
                           camion: str = "", fecha: str = "") -> str:
    """Calcula los viajes de despacho de LogiAndes (CVRP) sobre las calles reales de Quito.
    Reparte los pedidos en viajes segun la capacidad del camion, ordena las visitas, respeta horarios de
    descarga por zona, pico y placa, cadena de frio y jornada, y devuelve km, minutos y costo por viaje.

    paradas: lista de {"mercado": "San Roque", "lat": -0.219, "lon": -78.521, "cajas": 80, "urgente": true}.
      Las coordenadas salen del agente de Lugares. 'urgente' es opcional.
    capacidad_cajas: capacidad del camion (200 para LA-01 y LA-02, 120 para LA-03).
    hora_salida: hora de salida de la planta en formato HH:MM, por ejemplo "05:15".
    camion: codigo del camion (LA-01, LA-02 o LA-03). Opcional, pero necesario para revisar pico y placa.
    fecha: fecha del despacho (AAAA-MM-DD). Opcional, pero necesaria para revisar pico y placa.
    Si falta algun dato obligatorio, devuelve que falta en lugar de calcular."""
    paradas = [p.model_dump() if hasattr(p, "model_dump") else dict(p) for p in paradas]
    return calcular_despacho(paradas, capacidad_cajas, hora_salida, camion, fecha)
