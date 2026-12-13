"""Interfaz de chat (ipywidgets) para el orquestador de LogiAndes.

No cambia la logica del proyecto: solo llama a orquestador.consultar() y muestra el resultado.
Uso en el notebook:
    from interfaz import abrir_chat
    abrir_chat(agente)
"""
import contextlib
import html
import io
import json
import re
import uuid
import warnings
import webbrowser
from pathlib import Path

import ipywidgets as widgets
from IPython.display import display

from orquestador import consultar, _es_transitorio
from utils import extraer_texto

ARCHIVO_MAPA = "mapa_despacho.html"
CARPETA_NOTAS = "imagenes"
SIN_NOTA = "(sin nota adjunta)"
BIENVENIDA = ("Hola, soy el asistente de despacho de LogiAndes. Pregúntame por el reglamento, "
              "ubica mercados o pídeme una ruta. También puedes adjuntar una nota de pedido.")


# ---------------------------------------------------------------- utilidades de texto

def _a_html(texto):
    """Texto del modelo (con **negritas**, `codigo` y viñetas) -> HTML seguro para una burbuja."""
    seguro = html.escape(texto)
    seguro = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", seguro)
    seguro = re.sub(r"`([^`]+)`", r"<code>\1</code>", seguro)
    lineas = []
    for linea in seguro.split("\n"):
        sangria = "&nbsp;" * (len(linea) - len(linea.lstrip()))
        if re.match(r"\s*[*\-] ", linea):                      # viñeta markdown -> •
            linea = "• " + re.sub(r"^\s*[*\-] ", "", linea)
        lineas.append(sangria + linea.lstrip())
    return "<br>".join(lineas)


def _ocultar_claves(texto):
    """Por seguridad, tapa cualquier cosa que parezca una API key antes de mostrar un error."""
    return re.sub(r"(AIza[\w\-]{20,}|AQ\.[\w\-]{20,})", "***", texto)


def _mensaje_error(error):
    """Mensaje claro (sin traceback) para un error que no se pudo recuperar."""
    detalle = _ocultar_claves(f"{type(error).__name__}: {error}")[:300]
    if _es_transitorio(error):
        return ("Gemini no está disponible en este momento (sobrecarga o límite de uso). "
                "Espera unos segundos y vuelve a enviar tu mensaje. Detalle: " + detalle)
    return ("No pude completar la consulta. Revisa que la celda de arranque se haya ejecutado "
            "y que la API key esté en el .env. Detalle: " + detalle)


def _herramientas_del_turno(mensajes):
    """Lista de (nombre, argumentos) de las tools que usó el agente SOLO en el ultimo turno."""
    ultimo_humano = max(i for i, m in enumerate(mensajes) if m.type == "human")
    usadas = []
    for m in mensajes[ultimo_humano + 1:]:
        for llamada in (getattr(m, "tool_calls", None) or []):
            usadas.append((llamada["name"], llamada["args"]))
    return usadas


# ---------------------------------------------------------------- piezas de HTML

def _burbuja(rol, cuerpo, extra=""):
    """Una burbuja: usuario a la derecha, asistente a la izquierda, sistema al centro."""
    estilos = {
        "usuario": ("flex-end", "#1d4ed8", "#ffffff"),
        "asistente": ("flex-start", "#e2e8f0", "#0f172a"),
        "sistema": ("center", "#fef3c7", "#78350f"),
    }
    alineacion, fondo, color = estilos[rol]
    return (f"<div style='display:flex;justify-content:{alineacion};margin:6px 0'>"
            f"<div style='max-width:80%;padding:8px 12px;border-radius:14px;background:{fondo};color:{color};"
            f"font-size:14px;line-height:1.45;word-wrap:break-word'>{cuerpo}{extra}</div></div>")


def _plegable_herramientas(usadas):
    """Seccion plegable (<details>) con el nombre y los argumentos de cada tool usada."""
    if not usadas:
        return ""
    items = ""
    for nombre, args in usadas:
        texto = html.escape(json.dumps(args, ensure_ascii=False, default=str)[:400])
        items += (f"<li><b>{html.escape(nombre)}</b> "
                  f"<code style='word-break:break-all;background:rgba(0,0,0,.08);padding:0 3px'>{texto}</code></li>")
    return (f"<details style='margin-top:8px;font-size:12px'>"
            f"<summary style='cursor:pointer'>🔧 Herramientas usadas ({len(usadas)})</summary>"
            f"<ul style='margin:4px 0 0 16px;padding:0'>{items}</ul></details>")


# ---------------------------------------------------------------- el chat

class ChatLogiAndes:
    """Chat con historial en burbujas, nota adjunta, mapa y reinicio de conversacion."""

    def __init__(self, agente, carpeta_notas=CARPETA_NOTAS, archivo_mapa=ARCHIVO_MAPA):
        self.agente = agente
        self.archivo_mapa = Path(archivo_mapa)
        self.carpeta_notas = Path(carpeta_notas)
        self.ocupado = False
        self.thread_id = self._nuevo_hilo()
        self.historial = []          # cada elemento: {"rol": ..., "html": ...}

        # --- widgets
        self.titulo = widgets.HTML()
        self.pantalla = widgets.HTML(layout=widgets.Layout(width="100%"))
        self.estado = widgets.HTML()
        self.entrada = widgets.Text(placeholder="Escribe tu mensaje y pulsa Enter…", continuous_update=False,
                                    layout=widgets.Layout(flex="1 1 auto", width="auto"))
        self.btn_enviar = widgets.Button(description="Enviar", button_style="primary", icon="paper-plane")
        self.nota = widgets.Dropdown(options=self._opciones_notas(), description="Nota:",
                                     layout=widgets.Layout(width="360px"))
        self.btn_nueva = widgets.Button(description="Nueva conversación", icon="refresh")
        self.btn_mapa = widgets.Button(description="Abrir mapa", icon="map", button_style="success")

        self.btn_enviar.on_click(self._al_enviar)
        self.btn_nueva.on_click(self._al_reiniciar)
        self.btn_mapa.on_click(self._al_abrir_mapa)
        self._conectar_enter()

        self.caja = widgets.VBox([
            self.titulo,
            self.pantalla,
            self.estado,
            widgets.HBox([self.entrada, self.btn_enviar]),
            widgets.HBox([self.nota, self.btn_nueva, self.btn_mapa]),
        ], layout=widgets.Layout(width="780px"))

        self._reiniciar_pantalla()

    # --- configuracion

    @staticmethod
    def _nuevo_hilo():
        return "chat-" + uuid.uuid4().hex[:8]

    def _opciones_notas(self):
        """Desplegable: 'sin nota' + cada imagen PNG de la carpeta de notas."""
        archivos = sorted(self.carpeta_notas.glob("*.png"))
        return [(SIN_NOTA, None)] + [(a.name, a.as_posix()) for a in archivos]

    def _conectar_enter(self):
        """Enter envia el mensaje. on_submit esta marcado como obsoleto, asi que hay un plan B."""
        if hasattr(self.entrada, "on_submit"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.entrada.on_submit(self._al_enviar)
        else:                                      # versiones sin on_submit: value cambia al pulsar Enter
            self.entrada.observe(lambda cambio: self._al_enviar(None), names="value")

    # --- pantalla

    def mostrar(self):
        display(self.caja)

    def _dibujar(self):
        """Pinta todo el historial. column-reverse hace que el scroll se quede abajo, en el ultimo mensaje."""
        mensajes = "".join(m["html"] for m in self.historial)
        self.pantalla.value = (
            "<div style='height:460px;overflow-y:auto;display:flex;flex-direction:column-reverse;"
            "border:1px solid #94a3b8;border-radius:10px;padding:6px 10px'>"
            f"<div style='margin-bottom:auto'>{mensajes}</div></div>")

    def _agregar(self, rol, cuerpo_html, extra=""):
        self.historial.append({"rol": rol, "html": _burbuja(rol, cuerpo_html, extra)})
        self._dibujar()

    def _reiniciar_pantalla(self):
        self.historial = []
        self.titulo.value = (f"<b>🚚 LogiAndes S.A.</b> — asistente de despacho "
                             f"<span style='color:#64748b;font-size:12px'>(conversación {self.thread_id} · "
                             f"ejercicio académico)</span>")
        self._agregar("asistente", _a_html(BIENVENIDA))
        self._actualizar_boton_mapa()

    def _actualizar_boton_mapa(self):
        """El boton del mapa solo se ve si el archivo ya existe."""
        self.btn_mapa.layout.display = None if self.archivo_mapa.exists() else "none"

    def _bloquear(self, bloqueado):
        """Mientras el agente responde no se puede enviar, adjuntar ni reiniciar."""
        self.ocupado = bloqueado
        for control in (self.entrada, self.btn_enviar, self.nota, self.btn_nueva):
            control.disabled = bloqueado
        self.estado.value = "<i>✍️ Escribiendo…</i>" if bloqueado else ""

    # --- acciones

    def _al_enviar(self, _):
        if self.ocupado:
            return
        texto = self.entrada.value.strip()
        if not texto:
            return
        ruta_nota = self.nota.value
        mensaje = f"(Nota adjunta: {ruta_nota}) {texto}" if ruta_nota else texto

        # la burbuja del usuario muestra lo que escribio y, aparte, la nota adjunta
        adjunto = f"<div style='font-size:12px;opacity:.85'>📎 {html.escape(Path(ruta_nota).name)}</div>" if ruta_nota else ""
        self._agregar("usuario", _a_html(texto), adjunto)
        self.entrada.value = ""
        self.nota.value = None
        self._bloquear(True)
        try:
            self._responder(mensaje)
        finally:                                   # pase lo que pase, el chat vuelve a quedar libre
            self._bloquear(False)
            self._actualizar_boton_mapa()

    def _responder(self, mensaje):
        """Llama a consultar() sin imprimir nada en la celda y muestra la respuesta (o un error claro)."""
        salida = io.StringIO()
        try:
            with contextlib.redirect_stdout(salida):   # consultar() imprime los reintentos: los capturamos
                resultado = consultar(self.agente, mensaje, thread_id=self.thread_id, verbose=False, imprimir=False)
        except Exception as e:                         # error no recuperable: mensaje en el chat, sin traceback
            self._agregar("sistema", "⚠️ " + html.escape(_mensaje_error(e)))
            return
        if "[REINTENTO" in salida.getvalue():
            self._agregar("sistema", "Gemini tardó en responder; el asistente reintentó y continuó solo.")
        mensajes = resultado["messages"]
        respuesta = extraer_texto(mensajes[-1].content) or "(El asistente no devolvió texto.)"
        self._agregar("asistente", _a_html(respuesta), _plegable_herramientas(_herramientas_del_turno(mensajes)))

    def _al_reiniciar(self, _):
        if self.ocupado:
            return
        self.thread_id = self._nuevo_hilo()          # hilo nuevo = el agente olvida la conversacion anterior
        self.entrada.value = ""
        self.nota.value = None
        self._reiniciar_pantalla()

    def _al_abrir_mapa(self, _):
        if not self.archivo_mapa.exists():
            self._actualizar_boton_mapa()
            return
        if not webbrowser.open(self.archivo_mapa.resolve().as_uri()):
            self._agregar("sistema", f"No pude abrir el navegador. Abre {html.escape(str(self.archivo_mapa))} a mano.")


def abrir_chat(agente, carpeta_notas=CARPETA_NOTAS, archivo_mapa=ARCHIVO_MAPA):
    """Muestra el chat en el notebook. Debe ejecutarse desde la carpeta del proyecto (la de demo.ipynb)."""
    ChatLogiAndes(agente, carpeta_notas, archivo_mapa).mostrar()
