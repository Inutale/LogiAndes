import re
import unicodedata


def extraer_texto(content):
    """Gemini a veces devuelve el content como lista de bloques; devuelve solo el texto."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content).strip()
    return str(content)


def normalizar(texto):
    """Minusculas, sin tildes y con espacios simples: para comparar nombres."""
    t = unicodedata.normalize("NFD", str(texto).lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()
