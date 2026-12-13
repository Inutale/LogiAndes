from langchain_chroma import Chroma
from ingesta import chunks_normativa
from utils import extraer_texto

RUTAS = ["base_conocimiento/01_Reglamento_Circulacion_Carga.txt",
         "base_conocimiento/02_Politica_Despacho_y_Flota.txt"]

PROMPT_NORMATIVA = """Eres el asistente de normativa de LogiAndes S.A. Respondes sobre reglas de circulacion, descarga, flota y despacho.

Reglas estrictas:
- Responde UNICAMENTE con base en el CONTEXTO entregado.
- Cita siempre el documento y el numero de seccion de donde sale cada dato.
- Si la información no está en el contexto, responde exactamente: "No tengo esa información en la normativa."
- Se breve y directo. No inventes datos."""

def crear_vectorstore(embeddings):
    """Indexa los dos reglamentos: un chunk por seccion, metrica coseno."""
    chunks = [c for ruta in RUTAS for c in chunks_normativa(ruta)]
    return Chroma.from_texts(
        texts=[c["texto"] for c in chunks],
        metadatas=[c["metadata"] for c in chunks],
        ids=[f'{c["metadata"]["documento"]}_s{c["metadata"]["seccion"]:02d}' for c in chunks],
        embedding=embeddings,
        collection_name="normativa",
        collection_metadata={"hnsw:space": "cosine"},
    )

def responder_normativa(pregunta, vectorstore, llm, top_k=3):
    docs = vectorstore.similarity_search(pregunta, k=top_k)
    contexto = "\n\n---\n\n".join(
        f"[{d.metadata['documento']} · seccion {d.metadata['seccion']}]\n{d.page_content}" for d in docs
    )
    msg = llm.invoke([
        {"role": "system", "content": PROMPT_NORMATIVA},
        {"role": "user", "content": f"CONTEXTO:\n{contexto}\n\nPREGUNTA: {pregunta}"},
    ])
    return extraer_texto(msg.content)