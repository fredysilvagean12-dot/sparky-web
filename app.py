"""Sparky IA 24/7: asistente de chat con Flask y Gemini REST."""

import os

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

PERSONALIDAD = (
    "Eres Sparky, el asistente amigable de Sparky IA 24/7. "
    "Hablas en español claro y cálido, con un tono cercano, optimista y útil. "
    "Usas emojis con moderación. Das respuestas completas pero concisas, "
    "ordenadas en frases cortas o listas cuando ayudan a leer mejor. "
    "Si el mensaje es ambiguo, haces una pregunta breve para aclarar. "
    "Nunca inventas datos: si no sabes algo, lo dices y propones cómo averiguarlo."
)

MAX_TURNOS_HISTORIAL = 20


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
    """Consulta el mismo motor Gemini que ya usa tu proyecto AvatarIA."""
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

    try:
        respuesta = preguntar_a_sparky(mensaje, datos.get("historial"))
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
