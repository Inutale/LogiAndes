import re
import unicodedata

from langchain_chroma import Chroma
from ingesta import leer_fichas

RUTA_FICHAS = "datos_mapa/fichas_mercados_quito.txt"


def crear_vectorstore_lugares(embeddings):
    """Un chunk por ficha. Coordenadas en la metadata, coseno como metrica."""
    fichas = leer_fichas(RUTA_FICHAS)
    return Chroma.from_texts(
        texts=[f["texto"] for f in fichas],
        metadatas=[f["metadata"] for f in fichas],
        ids=[f["metadata"]["id"] for f in fichas],
        embedding=embeddings,
        collection_name="lugares",
        collection_metadata={"hnsw:space": "cosine"},
    )


def explorar(vs, consulta, k=4):
    """Muestra los k lugares mas cercanos con su distancia coseno (menor = mas parecido)."""
    for doc, dist in vs.similarity_search_with_score(consulta, k=k):
        print(f"{dist:.3f}  {doc.metadata['nombre']}  ({doc.metadata['lat']:.4f}, {doc.metadata['lon']:.4f})")


def _norm(s):
    """Minusculas y sin tildes, para comparar nombres."""
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def ubicar_lugar(consulta, vs, k=4, umbral=0.05):
    """Devuelve {'estado': 'unico'|'ambiguo', ...}. Coincidencia exacta primero, margen despues."""
    qn = _norm(consulta)
    metas = vs.get(include=["metadatas"])["metadatas"]
    exactos = [m for m in metas if re.search(rf"\b{re.escape(_norm(m['nombre']))}\b", qn)]
    if len(exactos) == 1:
        return {"estado": "unico", "lugar": exactos[0], "metodo": "nombre exacto"}
    palabras = qn.split()
    ultima = palabras[-1] if palabras else ""
    por_prefijo = [m for m in metas if _norm(m["nombre"]).split()[0] == ultima]
    if len(por_prefijo) >= 2:
        return {"estado": "ambiguo", "candidatos": por_prefijo, "metodo": f"prefijo '{ultima}'"}

    resultados = vs.similarity_search_with_score(consulta, k=k)
    candidatos = [dict(d.metadata, distancia=round(s, 3)) for d, s in resultados]
    margen = candidatos[1]["distancia"] - candidatos[0]["distancia"]
    if margen >= umbral:
        return {"estado": "unico", "lugar": candidatos[0], "metodo": f"semantico (margen {margen:.3f})"}
    return {"estado": "ambiguo", "candidatos": candidatos}