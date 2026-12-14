# REPORTE DEL PROYECTO — Sparky

## 1. Resumen de creación

Se construyó la aplicación web de chat y gestión de tareas **Sparky** sobre Flask,
conectada a **Gemini por REST** (`generativelanguage.googleapis.com`) para
conversación inteligente y a **Supabase por REST** (`/rest/v1/tareas`) usando
`requests` para persistir tareas reales separadas por usuario mediante
`session_id`.

Decisiones de diseño:

- **Backend directo:** `GET /` entrega la interfaz y `POST /chat` recibe
  `{"mensaje": "...", "session_id": "...", "historial": [...]}` y devuelve
  `{"respuesta": "..."}`.
- **Personalidad limpia (`Sparky`):** El prompt de sistema identifica al asistente
  únicamente como **Sparky**, en español cálido, conciso y sin inventar datos.
- **Separación por usuario (`session_id`):** Cada navegador genera y guarda un
  `session_id` único en `localStorage` (`sparky_session_id`) y lo envía en cada
  `POST /chat`. Todas las consultas, inserciones, actualizaciones y eliminaciones
  en Supabase filtran estrictamente por `session_id`.
- **Gestión real de tareas en Supabase:**
  - **📅 Ver Tareas:** Consulta `GET /rest/v1/tareas` por `session_id` ordenado
    por `creada_en.asc,id.asc` y devuelve la lista numerada (`⬜` / `✅`).
  - **⚡ Nueva Tarea:** Solicita descripción y hora al usuario y, en el
    siguiente mensaje (o de forma directa con `nueva tarea: ...`), inserta en
    `POST /rest/v1/tareas`.
  - **Completar / Borrar:** `completar tarea N` (`PATCH`) y `borrar tarea N`
    (`DELETE`) operan sobre el registro real en Supabase validando índice y
    `session_id`.
  - **☰ Menu:** Muestra una guía clara de todas las funciones de Sparky.
- **Interfaz corregida:** Mensaje inicial `"Hola, soy Sparky ⚡ En qué te ayudo hoy?"`
  y burbujas (`.msg.user` / `.burbuja`) maquetadas con Flexbox (`flex-wrap: wrap`)
  para que el texto nunca se monte sobre la hora ni el doble check (`✓✓`), tanto
  en mensajes cortos como largos.
- **Safe Area:** `viewport-fit=cover` y `env(safe-area-inset-top/bottom)` para
  respetar barra de estado y navegación móvil.

## 2. Arquitectura y carpetas

```
sparky-web/
├── app.py                      # Servidor Flask + Gemini REST + Supabase REST
├── templates/
│   └── index.html              # Interfaz de chat, session_id y acciones rápidas
├── requirements.txt            # Flask, gunicorn y requests
├── .env                        # Claves locales (NO se versiona)
├── .env.example                # Plantilla de variables de entorno
├── .gitignore                  # Excluye .env, __pycache__, logs
├── .github/workflows/build.yml # Validación automática en GitHub Actions
├── render.yaml                 # Configuración lista para despliegue en Render
├── vercel.json                 # Configuración lista para despliegue en Vercel
├── sparky.log                  # Log del servidor local (no se versiona)
├── REPORTE_PROYECTO.md         # Este documento
└── ESTADO.md                   # Estado del proyecto y siguiente paso
```

Módulos principales de `app.py`:

| Bloque | Función |
| --- | --- |
| `cargar_env()` | Lee `.env` sin dependencias externas. |
| `headers_supabase()` | Construye cabeceras REST (`apikey` y `Bearer` si aplica). |
| `obtener_tareas()` / `crear_tarea()` | Consulta e inserta tareas en Supabase. |
| `actualizar_tarea_completada()` / `eliminar_tarea()` | Completa o borra tareas filtrando por `id` y `session_id`. |
| `manejar_comando_tareas()` | Resuelve `Ver Tareas`, `Nueva Tarea`, `completar tarea N`, `borrar tarea N` y `Menu`. |
| `preguntar_a_sparky()` | Llama a Gemini REST con historial normalizado. |
| `GET /` y `POST /chat` | Sirve el frontend y procesa mensajes/comandos. |

## 3. Códigos y librerías utilizadas

- **Python 3 + Flask 3.x**: servidor web y plantillas Jinja.
- **requests**: llamadas HTTP a **Gemini REST** y a **Supabase REST**
  (`/rest/v1/tareas`).
- **gunicorn**: servidor de producción para despliegue.
- **HTML/CSS/JS vanilla**: `localStorage` para `session_id`, Flexbox en
  `.burbuja` / `.msg.user`, acciones rápidas conectadas a `POST /chat`.
- **GitHub Actions** (`.github/workflows/build.yml`): instala dependencias,
  comprueba la sintaxis de `app.py` y verifica que `GET /` responda 200.

## 4. Guía de uso y compilación

### Ejecutar en local (Termux)

```bash
cd ~/sparky-web
pip install -r requirements.txt
cp .env.example .env      # completa GEMINI_API_KEY, SUPABASE_URL y SUPABASE_KEY
python app.py
```

Abrir `http://localhost:5000`.

### Desplegar en la nube

```bash
gunicorn -w 2 -b 0.0.0.0:$PORT app:app
```

Configurar `GEMINI_API_KEY`, `GEMINI_MODEL`, `SUPABASE_URL` y `SUPABASE_KEY`
como variables de entorno del servicio.

> Nota sobre APK/AAB: este proyecto es una aplicación web Flask (no una app
> Android), por lo que la validación automática en la nube se realiza mediante
> `.github/workflows/build.yml`.
