import osmnx as ox
import networkx as nx

RUTA_GRAFO = "datos_mapa/grafo_logiandes_drive.graphml"


def cargar_grafo(ruta=RUTA_GRAFO):
    """Carga el grafo y se queda con la mayor componente fuertemente conexa.

    El grafo es dirigido (calles de un solo sentido). Si un lugar cae en un tramo aislado,
    no habria camino de ida y vuelta a la planta; por eso descartamos los nodos desconectados.
    """
    G = ox.load_graphml(ruta)
    return ox.truncate.largest_component(G, strongly=True)


def nodo_mas_cercano(G, lat, lon):
    """Interseccion del grafo mas cercana a una coordenada (ojo: x = longitud, y = latitud)."""
    return ox.distance.nearest_nodes(G, X=lon, Y=lat)


def matriz_distancias(G, nodos):
    """Dijkstra desde cada nodo. Devuelve dist[i][j] en metros y caminos[(i, j)] como lista de nodos.

    nodos: lista de ids de nodo del grafo, en el orden de los lugares (planta incluida).
    """
    n = len(nodos)
    dist = [[0.0] * n for _ in range(n)]
    caminos = {}
    for i, origen in enumerate(nodos):
        d, rutas = nx.single_source_dijkstra(G, origen, weight="length")
        for j, destino in enumerate(nodos):
            if i != j:
                dist[i][j] = d[destino]
                caminos[(i, j)] = rutas[destino]
    return dist, caminos