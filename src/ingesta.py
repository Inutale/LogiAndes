"""Parseo de la base de conocimiento (por sección) y de las fichas (por lugar)."""
import re
from pathlib import Path

def chunks_normativa(ruta: str) -> list[dict]:
    """Un chunk por sección numerada ('1. OBJETIVO', '2. ...'). Metadata: documento y sección."""
    texto = Path(ruta).read_text(encoding="utf-8")
    partes = re.split(r"(?m)^(?=\d{1,2}\. [A-ZÁÉÍÓÚÑ])", texto)
    doc = Path(ruta).stem
    out = []
    for p in partes[1:]:
        p = p.strip()
        m = re.match(r"(\d{1,2})\. (.+)", p)
        out.append({"texto": p, "metadata": {"documento": doc, "seccion": int(m.group(1)), "titulo": m.group(2).strip()}})
    return out

def leer_fichas(ruta: str) -> list[dict]:
    """Un chunk por ficha. Lat/lon van a la metadata, NO al texto a embeber."""
    fichas = []
    for bloque in Path(ruta).read_text(encoding="utf-8").split("---\n")[1:]:
        campos = dict(l.split(": ", 1) for l in bloque.replace("\r", "").strip().splitlines() if ": " in l)
        if "LATITUD" not in campos:
            continue
        lat, lon = float(campos.pop("LATITUD")), float(campos.pop("LONGITUD"))
        texto = "\n".join(f"{k}: {v}" for k, v in campos.items())
        fichas.append({"texto": texto, "metadata": {"id": campos.get("ID"), "nombre": campos.get("Nombre"), "lat": lat, "lon": lon}})
    return fichas
