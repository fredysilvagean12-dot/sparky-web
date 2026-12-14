"""Sparky: asistente de chat y tareas con Flask, Gemini REST y Supabase."""

import os
import re
import threading
import unicodedata

import requests
from flask import Flask, jsonify, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def cargar_env(ruta=None):
    """Carga pares CLAVE=valor desde .env sin dependencias adicionales."""
    ruta = ruta or os.path.join(BASE_DIR, ".env")
    if not os.path.exists(ruta):
        return
    with open(ruta, encoding="utf-8") as archivo:
        for linea in archivo:
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, valor = linea.split("=", 1)
            os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


cargar_env()

app = Flask(__name__)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_URL = os.environ.get("GEMINI_API_URL") or (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()

PERSONALIDAD = (
    "Eres Sparky, un asistente personal amigable y práctico. "
    "Te llamas únicamente Sparky. "
    "Hablas en español claro y cálido, con un tono cercano, optimista y útil. "
    "Usas emojis con moderación. Das respuestas completas pero concisas, "
    "ordenadas en frases cortas o listas cuando ayudan a leer mejor. "
    "También puedes ayudar al usuario a gestionar sus tareas personales "
    "(ver tareas, crear nueva tarea, completar tarea o borrar tarea). "
    "Si el mensaje es ambiguo, haces una pregunta breve para aclarar. "
    "Nunca inventas datos: si no sabes algo, lo dices y propones cómo averiguarlo."
)

MAX_TURNOS_HISTORIAL = 20
PROMPT_NUEVA_TAREA = (
    "⚡ ¡Perfecto! Escríbeme la **descripción y hora** de tu nueva tarea "
    "(por ejemplo: `Comprar leche a las 5:00 pm`).\n\n"
    "Si prefieres cancelar, escribe `cancelar`."
)
MARCA_PROMPT_NUEVA_TAREA = "descripción y hora de tu nueva tarea"

GUIA_MENU = (
    "☰ **Esto es lo que puedo hacer por ti como Sparky:**\n\n"
    "💬 **Chat inteligente:** Pregúntame cualquier duda, pide ideas, resúmenes o consejos.\n"
    "📅 **Ver Tareas:** Muestra tu lista numerada de tareas guardadas (`ver tareas`).\n"
    "⚡ **Nueva Tarea:** Toca el botón o escribe `nueva tarea` y luego dime la descripción y hora.\n"
    "✅ **Completar tarea:** Escribe `completar tarea 1` (usando el número de tu lista).\n"
    "🗑️ **Borrar tarea:** Escribe `borrar tarea 1` para eliminar una tarea.\n\n"
    "🔒 Tus tareas se guardan de forma privada y separadas para tu navegador."
)

_BLOQUEO_ESTADO = threading.Lock()
_SESIONES_NUEVA_TAREA = set()

_RE_COMPLETAR = re.compile(
    r"^(?:completar|terminar|marcar|hecho)\s+(?:la\s+)?(?:tarea\s*)?#?(\d+)$"
)
_RE_BORRAR = re.compile(
    r"^(?:borrar|eliminar|quitar)\s+(?:la\s+)?(?:tarea\s*)?#?(\d+)$"
)
_RE_NUEVA_DIRECTA = re.compile(
    r"^(?:nueva|agregar|crear)\s+tarea\s*[:\-]?\s+(.+)$",
    re.IGNORECASE,
)


def normalizar_texto(texto):
    """Minúsculas sin tildes ni signos finales para detectar comandos."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(sin_tildes.strip(" ?!.,").split())


def headers_supabase(extra=None):
    """Construye cabeceras REST para Supabase (soporta sb_secret_ y JWT)."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError(
            "Falta configurar SUPABASE_URL o SUPABASE_KEY en el archivo .env."
        )
    cabeceras = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    if SUPABASE_KEY.startswith("eyJ"):
        cabeceras["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if extra:
        cabeceras.update(extra)
    return cabeceras


def url_tareas():
    return f"{SUPABASE_URL}/rest/v1/tareas"


def obtener_tareas(session_id):
    """Consulta las tareas de un session_id en Supabase ordenadas por creación."""
    respuesta = requests.get(
        url_tareas(),
        headers=headers_supabase(),
        params={
            "session_id": f"eq.{session_id}",
            "select": "id,session_id,descripcion,completada,creada_en",
            "order": "creada_en.asc,id.asc",
        },
        timeout=15,
    )
    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Supabase GET respondió {respuesta.status_code}: {respuesta.text[:300]}"
        )
    return respuesta.json()


def crear_tarea(session_id, descripcion):
    """Inserta una nueva tarea en Supabase para el session_id indicado."""
    respuesta = requests.post(
        url_tareas(),
        headers=headers_supabase({"Prefer": "return=representation"}),
        json={
            "session_id": session_id,
            "descripcion": descripcion,
            "completada": False,
        },
        timeout=15,
    )
    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Supabase POST respondió {respuesta.status_code}: {respuesta.text[:300]}"
        )
    datos = respuesta.json()
    return datos[0] if isinstance(datos, list) and datos else {"descripcion": descripcion}


def actualizar_tarea_completada(tarea_id, session_id, completada=True):
    """Marca una tarea como completada en Supabase verificando su session_id."""
    respuesta = requests.patch(
        url_tareas(),
        headers=headers_supabase({"Prefer": "return=representation"}),
        params={
            "id": f"eq.{tarea_id}",
            "session_id": f"eq.{session_id}",
        },
        json={"completada": completada},
        timeout=15,
    )
    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Supabase PATCH respondió {respuesta.status_code}: {respuesta.text[:300]}"
        )
    return respuesta.json()


def eliminar_tarea(tarea_id, session_id):
    """Elimina una tarea de Supabase verificando su session_id."""
    respuesta = requests.delete(
        url_tareas(),
        headers=headers_supabase({"Prefer": "return=representation"}),
        params={
            "id": f"eq.{tarea_id}",
            "session_id": f"eq.{session_id}",
        },
        timeout=15,
    )
    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Supabase DELETE respondió {respuesta.status_code}: {respuesta.text[:300]}"
        )
    return respuesta.json()


def formatear_lista_tareas(tareas):
    """Construye la lista numerada de tareas para el chat."""
    if not tareas:
        return (
            "📅 No tienes tareas guardadas todavía.\n\n"
            "Toca **⚡ Nueva Tarea** o escribe `nueva tarea` para crear la primera."
        )
    lineas = ["📅 **Tus tareas:**\n"]
    for indice, tarea in enumerate(tareas, start=1):
        icono = "✅" if tarea.get("completada") else "⬜"
        lineas.append(f"{indice}. {icono} {tarea.get('descripcion', '')}")
    lineas.append(
        "\nPuedes escribir `completar tarea 1` o `borrar tarea 1`."
    )
    return "\n".join(lineas)


def esperando_nueva_tarea(session_id, historial):
    """Comprueba si el usuario está respondiendo al prompt de nueva tarea."""
    with _BLOQUEO_ESTADO:
        en_memoria = session_id in _SESIONES_NUEVA_TAREA
    if en_memoria:
        return True
    if historial:
        ultimo = historial[-1]
        if (
            isinstance(ultimo, dict)
            and ultimo.get("rol") == "bot"
            and MARCA_PROMPT_NUEVA_TAREA in str(ultimo.get("texto", "")).lower()
        ):
            return True
    return False


def marcar_esperando_nueva_tarea(session_id, activo):
    """Activa o limpia el estado de espera de nueva tarea para una sesión."""
    with _BLOQUEO_ESTADO:
        if activo:
            _SESIONES_NUEVA_TAREA.add(session_id)
        else:
            _SESIONES_NUEVA_TAREA.discard(session_id)


def manejar_comando_tareas(mensaje, session_id, historial):
    """Procesa comandos de tareas y menú. Devuelve texto o None si va a Gemini."""
    comando = normalizar_texto(mensaje)
    estaba_esperando = esperando_nueva_tarea(session_id, historial)

    if comando in {"menu", "ayuda", "comandos", "opciones", "que puedes hacer"}:
        marcar_esperando_nueva_tarea(session_id, False)
        return GUIA_MENU

    if comando in {"cancelar", "salir"} and estaba_esperando:
        marcar_esperando_nueva_tarea(session_id, False)
        return "👍 Listo, cancelé la creación de la tarea. ¿En qué más te ayudo?"

    if comando in {
        "ver tareas",
        "ver mis tareas",
        "mis tareas",
        "tareas",
        "lista de tareas",
        "listar tareas",
    }:
        marcar_esperando_nueva_tarea(session_id, False)
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para consultar tus tareas."
        return formatear_lista_tareas(obtener_tareas(session_id))

    if comando in {"nueva tarea", "agregar tarea", "crear tarea", "anadir tarea"}:
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para guardar tu tarea."
        marcar_esperando_nueva_tarea(session_id, True)
        return PROMPT_NUEVA_TAREA

    coincidencia_completar = _RE_COMPLETAR.match(comando)
    if coincidencia_completar:
        marcar_esperando_nueva_tarea(session_id, False)
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para completar tareas."
        numero = int(coincidencia_completar.group(1))
        tareas = obtener_tareas(session_id)
        if not tareas:
            return "📅 No tienes tareas guardadas para completar."
        if numero < 1 or numero > len(tareas):
            return (
                f"⚠️ No encontré la tarea **{numero}**. "
                f"Tienes {len(tareas)} tarea(s) en tu lista; toca **📅 Ver Tareas** para ver los números."
            )
        objetivo = tareas[numero - 1]
        actualizar_tarea_completada(objetivo["id"], session_id, True)
        return f"✅ ¡Excelente! Marqué como completada la tarea {numero}: **{objetivo['descripcion']}**"

    coincidencia_borrar = _RE_BORRAR.match(comando)
    if coincidencia_borrar:
        marcar_esperando_nueva_tarea(session_id, False)
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para borrar tareas."
        numero = int(coincidencia_borrar.group(1))
        tareas = obtener_tareas(session_id)
        if not tareas:
            return "📅 No tienes tareas guardadas para borrar."
        if numero < 1 or numero > len(tareas):
            return (
                f"⚠️ No encontré la tarea **{numero}**. "
                f"Tienes {len(tareas)} tarea(s) en tu lista; toca **📅 Ver Tareas** para ver los números."
            )
        objetivo = tareas[numero - 1]
        eliminar_tarea(objetivo["id"], session_id)
        return f"🗑️ Borré la tarea {numero}: **{objetivo['descripcion']}**"

    coincidencia_directa = _RE_NUEVA_DIRECTA.match(mensaje.strip())
    if coincidencia_directa:
        marcar_esperando_nueva_tarea(session_id, False)
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para guardar tu tarea."
        descripcion = coincidencia_directa.group(1).strip()
        tarea = crear_tarea(session_id, descripcion)
        return (
            f"✅ Tarea guardada: **{tarea.get('descripcion', descripcion)}**\n\n"
            "Toca **📅 Ver Tareas** para ver tu lista."
        )

    if estaba_esperando:
        marcar_esperando_nueva_tarea(session_id, False)
        if not session_id:
            return "⚠️ No se recibió un identificador de sesión para guardar tu tarea."
        tarea = crear_tarea(session_id, mensaje)
        return (
            f"✅ Tarea guardada: **{tarea.get('descripcion', mensaje)}**\n\n"
            "Toca **📅 Ver Tareas** para ver tu lista o escribe `completar tarea 1` al terminarla."
        )

    return None


def normalizar_historial(historial, mensaje):
    """Adapta el historial del navegador al formato que exige Gemini.

    Gemini espera turnos alternados user/model que empiecen por user, así que
    se fusionan turnos consecutivos del mismo rol y se descarta el salto inicial.
    """
    turnos = []
    for item in list(historial or [])[-MAX_TURNOS_HISTORIAL:]:
        if not isinstance(item, dict):
            continue
        rol = item.get("rol")
        texto = str(item.get("texto", "")).strip()
        if rol not in {"usuario", "bot"} or not texto:
            continue
        rol_gemini = "user" if rol == "usuario" else "model"
        if turnos and turnos[-1][0] == rol_gemini:
            turnos[-1][1] += "\n" + texto
        else:
            turnos.append([rol_gemini, texto])

    if turnos and turnos[-1][0] == "user":
        turnos[-1][1] += "\n" + mensaje
    else:
        turnos.append(["user", mensaje])

    while turnos and turnos[0][0] == "model":
        turnos.pop(0)
    return turnos


def preguntar_a_sparky(mensaje, historial=None):
    """Consulta el motor Gemini con la personalidad de Sparky."""
    if not GEMINI_API_KEY:
        raise RuntimeError("Falta configurar GEMINI_API_KEY en el archivo .env.")

    turnos = normalizar_historial(historial, mensaje)
    carga = {
        "systemInstruction": {"parts": [{"text": PERSONALIDAD}]},
        "contents": [
            {"role": rol, "parts": [{"text": texto}]} for rol, texto in turnos
        ],
        "generationConfig": {"temperature": 0.8, "maxOutputTokens": 1024},
    }
    respuesta = requests.post(
        GEMINI_URL,
        json=carga,
        headers={"x-goog-api-key": GEMINI_API_KEY},
        timeout=30,
    )
    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Gemini respondió {respuesta.status_code}: {respuesta.text[:300]}"
        )

    datos = respuesta.json()
    try:
        partes = datos["candidates"][0]["content"]["parts"]
        texto = "".join(parte.get("text", "") for parte in partes).strip()
    except (KeyError, IndexError) as error:
        raise RuntimeError(f"Respuesta inesperada de Gemini: {datos}") from error
    if not texto:
        raise RuntimeError("Gemini devolvió una respuesta vacía.")
    return texto


@app.get("/")
def inicio():
    return render_template("index.html")


@app.post("/chat")
def chat():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        datos = {}
    mensaje = " ".join(str(datos.get("mensaje", "")).split())[:4000]
    if not mensaje:
        return jsonify({"error": "Escribe un mensaje para Sparky."}), 400

    session_id = str(datos.get("session_id", "")).strip()[:120]
    historial = datos.get("historial")

    try:
        respuesta_tarea = manejar_comando_tareas(mensaje, session_id, historial)
    except Exception as error:
        app.logger.error("Error de Supabase: %s", error)
        return (
            jsonify(
                {
                    "error": (
                        "No pude conectarme con tus tareas en Supabase. "
                        "Intenta nuevamente en unos segundos."
                    )
                }
            ),
            502,
        )

    if respuesta_tarea is not None:
        return jsonify({"respuesta": respuesta_tarea})

    try:
        respuesta = preguntar_a_sparky(mensaje, historial)
    except Exception as error:  # se registra el detalle y se informa al cliente
        app.logger.error("Error del motor Gemini: %s", error)
        return (
            jsonify(
                {
                    "error": (
                        "Sparky no pudo responder ahora. Revisa la conexión "
                        "o la clave GEMINI_API_KEY."
                    )
                }
            ),
            502,
        )
    return jsonify({"respuesta": respuesta})


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
        threaded=True,
    )
