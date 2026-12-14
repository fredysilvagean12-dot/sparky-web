# REPORTE DEL PROYECTO — Sparky IA 24/7

## 1. Resumen de creación

Se construyó una aplicación web de chat llamada **Sparky IA 24/7** sobre Flask,
conectada al mismo motor de IA que ya usaba el proyecto `mi-ia-avatar`: **Gemini
por REST** (`generativelanguage.googleapis.com`), reutilizando `GEMINI_API_KEY` y
`GEMINI_MODEL` desde un archivo `.env` local (nunca versionado).

Decisiones de diseño:

- **Backend mínimo y directo:** `GET /` entrega la interfaz y `POST /chat` recibe
  `{"mensaje": "..."}` y devuelve `{"respuesta": "..."}`.
- **Personalidad propia:** Sparky responde en español cálido, con tono amigable,
  conciso y sin inventar datos.
- **Memoria de conversación:** el navegador envía un historial corto; el servidor
  lo normaliza al formato que exige Gemini (turnos alternados `user`/`model` que
  empiezan por `user`), fusionando turnos consecutivos y limitándolo a 20.
- **Interfaz tipo app de mensajería clásica:** encabezado azul pizarra
  (`#486888`) con flecha atrás, avatar circular oscuro con robot de ojos
  celestes, título “Sparky” en blanco, lupa y menú de tres puntos; fondo del
  chat en degradado crema/arena (`#ede9df` → `#dcd7c9`) con píldora “Today”;
  burbujas verdes pálidas (`#e2ffc7`) para el usuario con hora y doble check, y
  blancas para Sparky con mini avatar de robot y hora; tres botones rápidos
  blancos con borde gris (`border-radius: 10px`); barra inferior clara
  (`#f7f7f7`) con clip, campo “Mensaje”, emoji y enviar (`➤`) en azul pizarra;
  indicador de “escribiendo…”, textarea autoajustable y diseño responsivo.
- **Safe Area:** se usa `viewport-fit=cover` y `env(safe-area-inset-top/bottom)`
  para que el contenido nunca invada la barra de estado ni la navegación.
- **Robustez:** mensajes vacíos o JSON inválido devuelven 400; fallos del motor
  devuelven 502 con un mensaje claro, y el detalle queda en los logs del servidor.

## 2. Arquitectura y carpetas

```
sparky-web/
├── app.py                      # Servidor Flask + conexión con Gemini REST
├── templates/
│   └── index.html              # Interfaz de chat (HTML + CSS + JS en un archivo)
├── requirements.txt            # Flask, gunicorn y requests
├── .env                        # Claves locales (NO se versiona)
├── .env.example                # Plantilla de variables de entorno
├── .gitignore                  # Excluye .env, __pycache__, logs
├── .github/workflows/build.yml  # Validación automática en GitHub Actions
├── sparky.log                  # Log del servidor local (no se versiona)
├── REPORTE_PROYECTO.md         # Este documento
└── ESTADO.md                   # Estado del proyecto y siguiente paso
```

Módulos de `app.py`:

| Bloque | Función |
| --- | --- |
| `cargar_env()` | Lee `.env` sin dependencias externas. |
| `normalizar_historial()` | Adapta el historial del navegador a Gemini. |
| `preguntar_a_sparky()` | Llama al motor Gemini y extrae la respuesta. |
| `GET /` | Sirve `templates/index.html`. |
| `POST /chat` | Valida el mensaje y devuelve la respuesta de Sparky. |

## 3. Códigos y librerías utilizadas

- **Python 3 + Flask 3.1**: servidor web y plantillas Jinja.
- **requests**: llamada HTTP al endpoint
  `https://generativelanguage.googleapis.com/v1beta/models/<modelo>:generateContent`
  con cabecera `x-goog-api-key`.
- **Gemini REST**: `systemInstruction` con la personalidad de Sparky,
  `contents` con el historial normalizado y `generationConfig`
  (`temperature: 0.8`, `maxOutputTokens: 1024`).
- **gunicorn**: servidor de producción para la nube.
- **HTML/CSS/JS vanilla**: burbujas, animaciones, acciones rápidas, envío con
  `fetch('/chat')`, Enter para enviar y Shift+Enter para salto de línea.
- **GitHub Actions** (`.github/workflows/build.yml`): instala dependencias,
  comprueba la sintaxis y verifica que `GET /` responda 200.

Fragmento clave del endpoint:

```python
@app.post("/chat")
def chat():
    datos = request.get_json(silent=True) or {}
    mensaje = " ".join(str(datos.get("mensaje", "")).split())[:4000]
    if not mensaje:
        return jsonify({"error": "Escribe un mensaje para Sparky."}), 400
    respuesta = preguntar_a_sparky(mensaje, datos.get("historial"))
    return jsonify({"respuesta": respuesta})
```

## 4. Guía de uso y compilación

### Ejecutar en local (Termux)

```bash
cd ~/sparky-web
pip install -r requirements.txt
cp .env.example .env      # coloca tu GEMINI_API_KEY
python app.py
```

Abrir `http://localhost:5000`.

### Probar el endpoint

```bash
curl -X POST http://localhost:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"mensaje": "Hola Sparky"}'
```

### Desplegar en la nube

```bash
gunicorn -w 2 -b 0.0.0.0:$PORT app:app
```

El APK y el AAB **no aplican** a este proyecto: es una aplicación web Flask, no
una app Android. La validación equivalente se ejecuta en GitHub Actions
(`.github/workflows/build.yml`).

### Repositorio

Aún no hay remoto de GitHub configurado en esta carpeta (repo local inicializado
con Git). Al crear el repositorio remoto:

```bash
git remote add origin <URL_DEL_REPO>
git push -u origin main
```
