"""Mapa folium del ultimo plan calculado: un color por viaje y paradas numeradas."""
import html

import folium
from langchain_core.tools import tool

import config as cfg
import herramientas

COLORES = ["blue", "red", "green", "purple", "orange", "darkred"]
RUTA_MAPA = "mapa_despacho.html"


def generar_mapa(ruta_html=RUTA_MAPA):
    """Dibuja herramientas.ULTIMO_PLAN y guarda el HTML. Devuelve un mensaje."""
    plan = herramientas.ULTIMO_PLAN
    if not plan:
        return "NO SE PUDO DIBUJAR EL MAPA: primero hay que calcular una ruta."
    G, _ = herramientas._grafo()
    coords = plan["coords"]
    ix = {nombre: i for i, nombre in enumerate(plan["lugares"])}

# OpenStreetMap bloquea (403) los mapas abiertos desde un archivo local porque no hay Referer, y CartoDB ahora pide
# API key. Esri World Street Map no pide clave. OpenStreetMap queda como segunda capa por si se sirve por http.
    mapa = folium.Map(tiles=None)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri &mdash; Source: Esri, DeLorme, NAVTEQ, USGS, TomTom, Intermap, iPC, METI, NRCAN",
        name="Calles (Esri)", show=True).add_to(mapa)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap (solo desde un servidor http)", show=False).add_to(mapa)
    folium.Marker(coords[cfg.PLANTA], tooltip="Planta LogiAndes",
                  icon=folium.Icon(color="black", icon="home")).add_to(mapa)
    puntos, numero = [coords[cfg.PLANTA]], 0

    for i, viaje in enumerate(plan["resultados"]):
        color = COLORES[i % len(COLORES)]
        capa = folium.FeatureGroup(name=f"Viaje {i + 1} ({color}): {viaje['km']} km, USD {viaje['costo']:.2f}")
        recorrido = [cfg.PLANTA] + [p["mercado"] for p in viaje["paradas"]] + [cfg.PLANTA]
        for origen, destino in zip(recorrido, recorrido[1:]):
            nodos = plan["caminos"].get((ix[origen], ix[destino]), [])
            linea = [(G.nodes[n]["y"], G.nodes[n]["x"]) for n in nodos]
            if len(linea) > 1:
                folium.PolyLine(linea, color=color, weight=5, opacity=0.7).add_to(capa)
                puntos += linea
        for parada in viaje["paradas"]:
            numero += 1
            nombre = html.escape(parada["mercado"])
            texto = (f"{numero}. {nombre} - viaje {i + 1}, {parada['cajas']} cajas, "
                     f"llega {parada['llegada']}")
            icono = folium.DivIcon(
                icon_size=(26, 26), icon_anchor=(13, 13),
                html=f"<div style='background:{color};color:white;border-radius:50%;width:26px;"
                     f"height:26px;line-height:26px;text-align:center;font-weight:bold'>{numero}</div>")
            folium.Marker(coords[parada["mercado"]], icon=icono, tooltip=texto, popup=texto).add_to(capa)
        capa.add_to(mapa)

    folium.LayerControl(collapsed=False).add_to(mapa)
    mapa.fit_bounds(puntos)
    mapa.save(ruta_html)
    return f"Mapa guardado en {ruta_html} ({len(plan['resultados'])} viaje(s), {numero} paradas)."


@tool
def dibujar_mapa() -> str:
    """Genera el mapa HTML de la ultima ruta calculada, con las paradas numeradas y un color por viaje.
    Usala despues de calcular_ruta_despacho."""
    return generar_mapa()
