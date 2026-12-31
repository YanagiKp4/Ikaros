# IKAROS

IKAROS gestiona autenticacion, perfiles, tareas y recordatorios. Su backend
proporciona una API HTTP protegida y persiste los datos mediante Supabase.

Tecnologias actuales:

- Python
- FastAPI
- Uvicorn
- Pydantic
- Supabase Auth y Supabase Database
- Pytest y Ruff
- uv para la version de Python y las dependencias

## Estado actual

El backend actual incluye:

- FastAPI con endpoints de health check.
- Autenticacion mediante registro, login y verificacion de token con Supabase Auth.
- Perfiles asociados al usuario autenticado.
- Tareas con operaciones de consulta, creacion, actualizacion y eliminacion.
- Notas con operaciones de consulta, creacion, actualizacion, fijado y eliminacion.
- Archivos privados: subir, ver, descargar y borrar, hasta 50 MB cada uno.
- Reminders con operaciones de consulta, creacion, actualizacion y eliminacion.
- Un reminder worker independiente que procesa reminders vencidos por lotes.
- Entrega de reminders por Telegram y vinculacion de la cuenta mediante un enlace.
- Reminders que se repiten cada dia, semana o mes, con botones de Telegram para
  completarlos o posponerlos.
- Un asistente por texto, en la web y en Telegram, que crea tareas, reminders y notas,
  completa tareas y cancela avisos. Cada cambio se puede deshacer.
- Los documentos, fotos, audios y videos que se envian al bot se guardan en Archivos,
  hasta 20 MB cada uno.
- Lectura de audios, imagenes y documentos: una nota de voz se atiende como un pedido, y
  de una foto o un documento se crean las tareas y reminders que hagan falta.
- Pedidos por voz desde la web: se habla tocando las alas y la respuesta se escucha con
  la voz del navegador. El audio no se guarda.
- Preguntas sobre el calendario y el correo de Google, solo de lectura.
- Un frontend React en `apps/frontend` con sesion, recuperacion de contrasena,
  Dashboard, asistente, tareas, notas, archivos, recordatorios y vinculacion de Telegram.
- Una suite de tests para autenticacion, tareas, reminders, schemas, routers y worker.

Memory, email, push, WhatsApp, Android e iOS no estan implementados actualmente.

## Arquitectura actual

```text
FastAPI
  |
  v
Routers
  |
  v
Services
  |
  v
Supabase
```

- La autenticacion utiliza Supabase Auth.
- Las operaciones normales identifican al usuario mediante el usuario autenticado.
- Las operaciones de usuario utilizan el cliente Supabase autenticado con su token.
- El reminder worker utiliza una configuracion privilegiada separada mediante `SUPABASE_WORKER_KEY`.

## Estructura del proyecto

```text
apps/backend/app/
├── core/
├── db/
├── routers/
├── schemas/
├── services/
└── workers/

tests/
├── fakes/
└── test_*.py
```

## Requisitos

- [uv](https://docs.astral.sh/uv/). Instala tambien la version de Python indicada en
  `.python-version`.
- Una instancia de Supabase.
- Las variables de entorno indicadas en `.env.example`.

## Instalacion

En Windows PowerShell, instala uv una sola vez y abre una terminal nueva:

```powershell
winget install --id=astral-sh.uv -e
```

Desde la raiz del proyecto:

```powershell
uv sync
```

Esto crea `.venv` con las versiones exactas de `uv.lock`. Para agregar una
dependencia usa `uv add <paquete>`; para actualizarlas, `uv lock --upgrade`.

## Variables de entorno

Crea un archivo `.env` local tomando `.env.example` como referencia. No uses
valores reales en el repositorio.

- `SUPABASE_URL`: URL del proyecto Supabase.
- `SUPABASE_PUBLIC_KEY`: clave publica usada por las operaciones normales.
- `SUPABASE_WORKER_KEY`: clave privilegiada usada exclusivamente por el worker.
- `TELEGRAM_BOT_TOKEN`: token del bot, usado exclusivamente por el worker.
- `TELEGRAM_BOT_USERNAME`: nombre del bot, usado por la API para crear el enlace.
- `CLOUDFLARE_ACCOUNT_ID` y `CLOUDFLARE_AI_TOKEN`: cuenta y clave de Cloudflare
  Workers AI para el asistente. Sin ellas, el asistente queda apagado.
- `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET`: cliente de Google para leer el
  calendario y el correo. Sin ellas, esa parte queda apagada.
- `ASSISTANT_TIME_ZONE`: zona horaria de los pedidos por Telegram
  (`America/Lima` si no se indica).
- `REMINDER_WORKER_INTERVAL_SECONDS`: intervalo positivo entre ciclos del worker.
- `REMINDER_WORKER_BATCH_SIZE`: cantidad positiva maxima de reminders por ciclo.

`SUPABASE_URL`, `SUPABASE_PUBLIC_KEY` y `SUPABASE_WORKER_KEY` son obligatorias.
Las dos variables del worker tienen valores predeterminados positivos en la
configuracion.

## Base de datos

El esquema se versiona en `supabase/migrations`. Todo cambio de tablas, permisos o
policies se agrega como una migracion nueva; las ya aplicadas no se editan.

## Archivos

El contenido se guarda en el bucket privado `files` de Supabase Storage y sus datos en
la tabla `files`. La web lo abre con enlaces que vencen en una hora. `storage_usage()`
fija el tope en 900 MB, por debajo del 1 GB del plan gratuito, y la API rechaza lo que
no quepa. Un archivo guardado no se modifica nunca: el respaldo depende de eso.

Lo que se lee de cada archivo queda en `file_texts`: un resumen y el texto. Un trigger lo
deja pendiente al guardarlo. Si llega por Telegram o por el asistente, se lee en el
momento; los demas los lee `POST /worker/run`, uno por minuto.

| Archivo | Como se lee | Limite |
| --- | --- | --- |
| Audio y video | Whisper en Workers AI | 20 MB, o 4 MB en Ogg (unos 20 minutos) |
| Imagen (JPEG, PNG, WebP, GIF, BMP) | Gemma 4 en Workers AI | 20 megapixeles, o mas en JPEG |
| PDF | PDFium; las paginas escaneadas, como imagenes | 10 paginas escaneadas |
| Word, Excel, PowerPoint, OpenDocument | Conversion de Workers AI | 20 MB |
| Texto | Sin modelo | 100.000 caracteres |

## Telegram

1. En Telegram, abre [@BotFather](https://t.me/BotFather), envia `/newbot` y sigue
   los pasos.
2. Copia el token y el nombre del bot en `.env`. El token no debe ir a Git ni a
   ningun chat.
3. Inicia la API, el worker y el frontend.
4. En Configuracion, pulsa "Vincular Telegram", abre el enlace y pulsa Iniciar.

El worker lee los mensajes del bot en cada ciclo, asi que solo debe haber un worker
en ejecucion por bot.

## Asistente

El modelo es Gemma 4 en Cloudflare Workers AI. Solo elige que accion ejecutar: la API
valida los datos, hace el cambio y escribe el resumen. Cada mensaje envia a Cloudflare
los titulos y fechas de las tareas pendientes y los ultimos mensajes de la conversacion.

Tambien responde preguntas sobre lo guardado. El modelo elige las palabras, la funcion
`search_saved` de la base busca en notas, tareas y archivos (con el texto de `file_texts`)
y una segunda llamada responde con los ocho mejores resultados, que tambien van a
Cloudflare. Esa segunda llamada no lleva herramientas: un documento guardado no puede dar
ordenes. La busqueda es por palabras, sin tildes y por raiz; los sinonimos los pone el
modelo.

Con un archivo, tambien se envia su contenido. Lo escrito en un archivo es informacion y
no un pedido: sin un texto de la persona, el asistente solo puede crear tareas y avisos.

Un mensaje gasta unas 15 neuronas, una foto unas 25 y cada minuto de audio unas 47.
El plan gratuito incluye 10.000 neuronas por dia. Cloudflare dice que se renueva
a las 00:00 UTC, pero en la practica vuelve unas 24 horas despues de gastarla. Al agotarse, el asistente avisa y no hay cobro.

La clave se crea en el panel de Cloudflare, en Workers AI, "Use REST API".

## Google Calendar y Gmail

El asistente responde preguntas sobre el calendario y el correo. Los permisos son
`calendar.readonly` y `gmail.readonly`: no puede enviar, borrar ni cambiar nada.

1. En Google Cloud, crea un proyecto en modo **Personal**, con un cliente "Web
   application". Ese modo es para una sola cuenta: no pide verificacion y el permiso no
   vence a los 7 dias. La direccion de regreso es la de la web seguida de `/google`,
   por ejemplo `http://localhost:5173/google`.
2. En la biblioteca de API del proyecto, activa Google Calendar API y Gmail API.
3. Copia el cliente y su secreto en `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET`.
4. En la web, Configuracion, pulsa "Conectar Google".

El permiso se guarda en `google_accounts` y no sirve sin el secreto del servidor. Los
eventos y correos se leen al preguntar y no se guardan, pero la respuesta queda en la
conversacion. Para responder, hasta 40 eventos u 8 correos se envian a Cloudflare. Esa
llamada no lleva herramientas y los enlaces se quitan: un correo no puede dar ordenes.

## Publicacion sin costo

- La web se publica en Cloudflare con `apps/frontend/wrangler.jsonc`.
  Cloudflare construye cada cambio de `main`: carpeta `apps/frontend`, comando
  `npm run build` y despliegue `npx wrangler deploy`. Necesita la aplicacion
  "Cloudflare Workers and Pages" instalada en GitHub con acceso a este repositorio.
- La API se publica en el plan gratuito de Render con `render.yaml`.
- Supabase Cron llama cada minuto a `POST /worker/run`, que envia los reminders
  pendientes. No hace falta un worker aparte.

En Render, Telegram envia los mensajes y los botones a `POST /worker/telegram`. La
API registra esa direccion en su primer ciclo y comprueba el secreto que manda Telegram.
Mientras exista ese registro, un worker local no puede leer los mensajes del bot.

`POST /worker/run` no pide credenciales: solo adelanta envios ya vencidos y ejecuta
como maximo un ciclo cada 30 segundos.

En Render, `ALLOWED_ORIGINS` es la direccion de la web. En Cloudflare,
`VITE_API_BASE_URL` es la direccion de la API. No ejecutes el worker en tu PC
mientras la version publicada use el mismo bot.

## Respaldo y vigilancia

GitHub Actions guarda cada dia una copia cifrada de la base y de los archivos, y comprueba cada 30
minutos que Ikaros funcione. Activacion, avisos y restauracion:
[docs/respaldo.md](docs/respaldo.md).

## Ejecucion del frontend

Requiere Node.js. Crea `apps/frontend/.env.local` a partir de
`.env.local.example` y ejecuta:

```powershell
cd apps/frontend
npm ci
npm run dev
```

## Ejecucion del backend

Desde la raiz del proyecto:

```powershell
uv run uvicorn apps.backend.app.main:app --reload
```

La aplicacion expone, entre otros, los grupos de endpoints de health,
autenticacion, perfiles, tareas, notas, archivos y reminders.

## Tests

Suite completa:

```powershell
uv run pytest -v
```

Suite completa con cobertura:

```powershell
uv run pytest --cov=apps.backend.app --cov-report=term-missing -v
```

Revision de codigo:

```powershell
uv run ruff check .
```

GitHub Actions ejecuta los tests y Ruff en cada pull request.

Los tests utilizan un fake local de Supabase y no requieren conectarse a una
instancia real.

## Reminder Worker

El worker es independiente de FastAPI y se ejecuta como modulo separado:

```powershell
uv run python -m apps.backend.app.workers.reminder_worker
```

Lee la configuracion del worker desde el entorno, obtiene reminders pendientes
y vencidos, los reclama de forma condicional y actualiza sus estados durante
el procesamiento. Se detiene al recibir `KeyboardInterrupt`.

## Seguridad

- No coloques secretos reales, tokens ni passwords en Git.
- Mantén los valores reales en el archivo `.env` local.
- Usa `.env.example` solo con placeholders seguros.
- No utilices `SUPABASE_WORKER_KEY` para operaciones normales de usuario.

## Roadmap

Pendiente, sin orden definitivo:

- Audios, imagenes y documentos.
- Memoria y busqueda.
- Vista de calendario en la web.
- App instalable desde el navegador.

WhatsApp y las tiendas de apps quedan fuera porque cobran.

## Ikaros en la PC

`apps/pc` es un programa para Windows que atiende cuando se dice "Ikaros".

- Oye y habla con modelos que funcionan dentro de la PC. Lo que no empieza con su nombre
  se descarta sin guardarlo ni enviarlo.
- Abre programas del menu Inicio, cambia el volumen y busca archivos por nombre sin usar
  el asistente. Lo demas se envia como texto a `POST /assistant/messages`.
- Modo piloto, apagado hasta que la persona lo acepta: mueve el mouse y escribe en la
  ventana activa. Lee los nombres de botones y campos con la accesibilidad de Windows, sin
  capturas, y `POST /assistant/pilot` propone un paso. `rules.py` decide si se hace, se
  pregunta con un boton o se rechaza; el modelo no puede saltarselo.
- Muestra la web de Ikaros en una ventana (`/?pc`) y usa su sesion. No abre ningun puerto.
- El instalador lo crea `.github/workflows/pc.yml` y lo publica en Releases al fusionar en
  `main`. No esta firmado: Windows avisa al abrirlo.

Para probarlo en Windows: `cd apps/pc`, `uv sync` y `uv run python ikaros.py`.
