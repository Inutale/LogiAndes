"""Observabilidad con Phoenix (bonus). Debe activarse ANTES de importar LangChain (patron de la practica 7)."""


def activar_phoenix(proyecto="logiandes-despacho"):
    """Levanta Phoenix en local, registra el tracer e instrumenta LangChain. Devuelve la sesion (con la URL)."""
    import phoenix as px
    from phoenix.otel import register
    from openinference.instrumentation.langchain import LangChainInstrumentor

    sesion = px.launch_app()
    tracer_provider = register(project_name=proyecto)
    try:
        LangChainInstrumentor().instrument(tracer_provider=tracer_provider)
    except Exception as e:                       # re-ejecutar la celda no debe romper nada
        print(f"(Instrumentacion ya activa: {e})")
    print(f"Phoenix UI: {sesion.url}  (proyecto '{proyecto}')")
    return sesion
