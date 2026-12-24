# IKAROS - Estado Del Proyecto Pausado

> Documento historico de la pausa de octubre de 2026. El 2026-12-23 se aplicaron en
> la base las migraciones de `supabase/migrations`; el estado vigente esta en el
> README.

Fecha de guardado: 2026-10-14

## LEER ANTES DE CONTINUAR

IKAROS queda temporalmente pausado.

No debe ejecutarse ninguna migracion automaticamente. Antes de retomar el
desarrollo se debe revisar el estado actual del repositorio, comprobar los
cambios locales y contrastar este documento con los archivos reales.

El ultimo trabajo se concentro en preparar un baseline local de Supabase para
probar de forma real el worker de recordatorios. Existe un borrador SQL fuera
de `supabase/migrations/`, pero todavia no esta aprobado ni debe ejecutarse.

Esta auditoria fue de solo lectura, excepto por la creacion de este documento.
No se ejecutaron pruebas, SQL, Docker, Supabase ni servicios remotos durante el
guardado del estado.

## 1. Resumen General De IKAROS

IKAROS es una aplicacion en desarrollo para autenticacion, perfiles, tareas y
recordatorios. La implementacion actual contiene:

- Un backend HTTP con FastAPI.
- Autenticacion y sesiones gestionadas por Supabase Auth.
- Persistencia de datos mediante Supabase Database y PostgREST.
- CRUD protegido para perfiles, tareas y recordatorios.
- Un worker independiente para procesar recordatorios vencidos.
- Un frontend React con TypeScript y Vite.
- Una suite de pruebas Python con pytest y un fake local de Supabase.

El README describe actualmente IKAROS principalmente como backend, pero el
repositorio tambien contiene un frontend React parcialmente integrado.

No estan implementados los modulos de calendario real, notas, asistente IA,
memoria, rutinas/recurrencia, notificaciones avanzadas, WhatsApp, Android ni
iOS.

## 2. Arquitectura Y Tecnologias Utilizadas

### Backend

Flujo principal:

```text
FastAPI
  -> Routers
  -> Services
  -> Supabase Auth / PostgREST
```

Componentes observados:

- `apps/backend/app/main.py`: crea la aplicacion FastAPI, registra routers y
  configura CORS para `http://localhost:5173`.
- `apps/backend/app/routers/`: endpoints de health, auth, perfiles, tareas y
  recordatorios.
- `apps/backend/app/services/`: logica de acceso a Auth, perfiles, tareas y
  recordatorios.
- `apps/backend/app/schemas/`: modelos Pydantic y enums de entrada/salida.
- `apps/backend/app/core/security.py`: valida Bearer tokens con Supabase Auth
  y crea clientes autenticados.
- `apps/backend/app/db/supabase.py`: crea clientes publicos y autenticados.
- `apps/backend/app/workers/`: procesador y bucle independiente de
  recordatorios.

### Frontend

- React 19.
- TypeScript 5.9 declarado en `package.json`.
- Vite 7 declarado en `package.json`.
- `@supabase/supabase-js` para Auth y consultas directas seleccionadas.
- Cliente HTTP propio para llamar al backend con el token de Supabase.
- Vite en `localhost:5173`.
- TypeScript en modo estricto.

### Base de datos

- Supabase Auth para usuarios y sesiones.
- Supabase Database para `public.users`, `public.profiles`, `public.tasks` y
  `public.reminders`.
- RLS documentado para las tablas publicas.
- PostgREST para las operaciones del backend, frontend y worker.
- Supabase local inicializado en `supabase/config.toml`, pero sin esquema local
  reconstruido al pausar.

### Contenedores

`docker-compose.yml` existe, pero esta vacio. No hay una configuracion Docker
de la aplicacion que pueda considerarse implementada.

## 3. Funcionalidades Terminadas

Lo siguiente esta implementado en el codigo inspeccionado. Su funcionamiento
contra servicios reales no fue revalidado durante esta auditoria.

### Backend y autenticacion

- `GET /health` devuelve estado, servicio y version.
- `GET /health/database` es solamente un endpoint de liveness; devuelve
  `database: not_checked` y no consulta la base de datos.
- `POST /register` registra usuarios mediante Supabase Auth.
- `POST /login` inicia sesion mediante Supabase Auth.
- `GET /verify-token` valida un Bearer token y devuelve un payload publico.
- Las rutas protegidas requieren autenticacion Bearer.
- El cliente autenticado de PostgREST se configura con el token recibido.
- Los errores de autenticacion se convierten a respuestas HTTP controladas.

### Perfiles

Existen endpoints protegidos para:

- Listar perfiles propios.
- Obtener un perfil por id.
- Crear un perfil.
- Actualizar un perfil.
- Eliminar un perfil.

### Tareas

Existen endpoints protegidos para:

- Listar tareas propias.
- Obtener una tarea por id.
- Crear tareas.
- Actualizar tareas.
- Eliminar tareas.

Los schemas validan:

- Estado `pending` o `completed`.
- Prioridad `low`, `medium` o `high`.
- Titulo entre 3 y 100 caracteres.
- Descripcion de hasta 500 caracteres.
- Rechazo de campos extra y de cambios de propietario.

### Recordatorios

Existen endpoints protegidos para:

- Listar recordatorios propios.
- Obtener un recordatorio por id.
- Crear un recordatorio con `task_id`.
- Crear un recordatorio anidado bajo `/tasks/{task_id}/reminders`.
- Actualizar recordatorios pendientes.
- Cancelar mediante el schema de actualizacion.
- Eliminar recordatorios.

El servicio valida que la tarea pertenezca al usuario antes de insertar un
recordatorio. Las respuestas publicas no exponen los campos internos del
worker.

### Frontend

- Inicializacion de React con `StrictMode`.
- Inicializacion de Supabase Auth y escucha de cambios de sesion.
- Registro, login y cierre de sesion.
- Mensajes de error de autenticacion saneados.
- Consulta manual del health check del backend.
- Verificacion manual del token contra FastAPI.
- Verificacion manual de la columna `claim_token` mediante Supabase.
- Dashboard con resumen de tareas y recordatorios proximos.
- Carga paralela de tareas y recordatorios.
- Cancelacion de solicitudes mediante `AbortController`.
- Manejo de errores HTTP y de red en el cliente frontend.
- Layout basico responsive para pantallas pequenas.

## 4. Funcionalidades En Desarrollo

### Baseline local de Supabase

La reconstruccion local no esta terminada. Se recopilaron inventarios CSV de
Production en `docs/supabase-audit/` y se preparo un borrador SQL para revision.

El archivo:

```text
docs/supabase-audit/drafts/initial_public_schema.draft.sql
```

es solamente un borrador no ejecutable. No es una migracion y no debe moverse
a `supabase/migrations/` sin revision y aprobacion.

### Frontend

Las vistas de Calendario, Notas, Asistente IA y Configuracion aparecen en la
navegacion, pero renderizan placeholders. No existe CRUD frontend completo para
tareas, recordatorios o perfiles; el Dashboard solo consume lecturas.

### Entrega real de recordatorios

El worker usa `SimulatedDelivery` como adaptador por defecto. No hay un
adaptador real de email, push, WhatsApp o in-app delivery conectado.

### Validacion contra PostgreSQL real

Los tests actuales usan un fake secuencial. Falta validar claims, fencing,
leases, RLS y concurrencia con PostgreSQL/Supabase local real.

## 5. Pruebas Realizadas Y Resultados Conocidos

### Lo que existe

La suite contiene pruebas para:

- Auth, registro, login y validacion de tokens.
- Health y comportamiento CORS.
- Configuracion y validacion de variables.
- Schemas Pydantic.
- Servicios y routers de tareas.
- Servicios y routers de recordatorios.
- Worker de recordatorios.
- Fencing mediante `claim_token`.
- Leases y renovacion condicional.
- Recuperacion de leases expirados.
- Outcomes `confirmed`, `failed` y `unknown`.
- Reintentos, backoff, jitter y limite de tres retries.
- Reconciliacion sin redelivery de outcomes ya conocidos.
- Proteccion contra claims obsoletos.

### Resultado verificable en esta pausa

- No se ejecutaron pruebas en esta auditoria final.
- No se debe afirmar que la suite esta pasando actualmente.
- No se verifico el frontend con `npm run build` en esta pausa.
- No se verifico el worker contra Supabase local real.
- Los tests de worker prueban la logica contra `tests/fakes/supabase.py`, no la
  atomicidad o concurrencia de PostgreSQL.

## 6. Estado Actual Del Backend

El backend esta organizado y contiene las rutas principales de la aplicacion.
Las operaciones normales usan `SUPABASE_PUBLIC_KEY` y clientes autenticados con
el token del usuario. El worker crea un cliente separado con
`SUPABASE_WORKER_KEY`.

La configuracion valida en importacion:

- URL y clave publica obligatorias.
- Intervalo positivo del worker.
- Batch size positivo.
- Maximo de retries no negativo.
- Delays de retry positivos y ordenados.
- Jitter entre 0 y 1.

El backend no contiene un ORM ni una capa de migraciones propia. El archivo
`apps/backend/app/db/database.py` esta vacio; el acceso utilizado es directo
mediante el cliente Supabase.

## 7. Estado Actual Del Frontend

El frontend tiene una aplicacion funcional a nivel de interfaz base:

- Sesion inicial cargada desde Supabase.
- Registro y login por email/password.
- Cierre de sesion.
- Dashboard de solo lectura.
- Navegacion visual entre modulos.
- Placeholders para modulos aun no implementados.
- Cliente API autenticado contra FastAPI.

La configuracion frontend espera los nombres `VITE_API_BASE_URL`,
`VITE_SUPABASE_URL` y `VITE_SUPABASE_PUBLIC_KEY`. Los valores reales no fueron
leidos ni se registran aqui.

Riesgos observados:

- `App.tsx` usa por defecto `http://127.0.0.1:8000` para algunas consultas,
  mientras `api/client.ts` usa `http://localhost:8000`. La configuracion
  explicita debe ser coherente al retomar.
- El frontend hace una consulta directa a `reminders.claim_token` para
  verificacion tecnica, aunque el schema local aun no esta reconstruido.
- No hay pruebas frontend observadas en el repositorio.

## 8. Estado De Supabase Y Migraciones

### Inventario

Los archivos de `docs/supabase-audit/` contienen inventarios de:

- Columnas.
- Constraints.
- Policies RLS.
- Funciones.
- Triggers.
- Indices.
- Grants de roles de usuario.
- Grants de roles del sistema.
- Privilegios de routines.

Se aprobo como autoritativa la FK:

```text
public.users.id -> auth.users.id ON DELETE CASCADE
```

`auth.users` es administrada por Supabase Auth y no debe crearse manualmente.

### Borrador

El borrador inicial contiene las tablas publicas, constraints, funciones,
triggers, indices no implicitos, grants y policies respaldados por el inventario.
No incluye `claim_token` ni `lease_expires_at` en la creacion inicial.

### Migraciones existentes

Deben conservarse intactas y aplicarse, si se aprueba el baseline, despues de
crear `public.reminders`:

```text
supabase/migrations/20261013204935_add_reminder_claim_token.sql
supabase/migrations/20261013220958_add_reminder_lease_expires_at.sql
```

La primera agrega `claim_token uuid`. La segunda agrega
`lease_expires_at timestamptz NULL`.

### Configuracion local

`supabase/config.toml` documenta:

- `project_id = "IKAROS"`.
- API local en el puerto 54321.
- PostgreSQL local en el puerto 54322.
- Studio en el puerto 54323.
- Seed habilitado con `./seed.sql`.
- Auth habilitado.
- PostgreSQL major version declarada como 17.

No existe `supabase/seed.sql`. En la ultima comprobacion registrada no habia
contenedores Supabase activos y la CLI `supabase` no estaba disponible en
`PATH`. No se repitio esa comprobacion durante esta pausa porque no se deben
iniciar ni operar servicios.

### Estado de ejecucion

- No se ha completado la reconstruccion del esquema local.
- No se ha ejecutado el borrador SQL.
- No se ha creado un seed.
- No se ha conectado este trabajo a Production ni a otro entorno remoto.
- No se debe asumir que las migraciones existentes estan aplicadas en local.

## 9. Estado Del Worker De Recordatorios

El worker se inicia como modulo independiente y ejecuta ciclos en este orden:

1. Recupera leases expirados.
2. Reconcilia outcomes confirmados o fallidos.
3. Procesa retries elegibles.
4. Procesa recordatorios pendientes y vencidos.

La implementacion actual contiene:

- Claim condicional de reminders `pending`.
- `claim_token` UUID por intento de ownership.
- Lease de cinco minutos.
- Renovacion de lease cada 60 segundos.
- Fencing mediante `status` y `claim_token` en updates.
- Recuperacion de leases expirados con rotacion de token.
- Persistencia de `delivery_outcome` y `delivery_result_at`.
- Clasificacion `retryable` y `permanent`.
- `delivery_error_code`.
- Backoff exponencial con base de 30 segundos y maximo de 300 segundos.
- Jitter configurable, por defecto 20 por ciento.
- Maximo de tres retries por defecto.
- Outcomes `confirmed`, `failed` y `unknown`.
- Un resultado `unknown` permanece en `processing` para evitar redelivery
  automatico cuando no se conoce el resultado externo.
- Idempotency key basada en el id del reminder.

Riesgos pendientes:

- Los fakes no prueban concurrencia real ni aislamiento de PostgreSQL.
- No se ha comprobado que la clave del worker tenga los privilegios efectivos
  esperados.
- No existe adaptador real de entrega.
- No se ha probado la renovacion del lease con una entrega real larga.
- No hay indices inventariados especificamente para `claim_token` o
  `lease_expires_at`.
- La disponibilidad real de las columnas depende de aplicar correctamente las
  migraciones y refrescar PostgREST.

## 10. Errores Y Bloqueos Pendientes

### Bloqueos del baseline local

1. Revisar y aprobar estaticamente el borrador SQL.
2. Confirmar la extension que proporciona `gen_random_uuid()` sin inventarla en
   el baseline.
3. Confirmar la disponibilidad local de `auth.users` antes de crear la FK y el
   trigger de sincronizacion.
4. Confirmar los roles estandar de Supabase antes de aplicar grants.
5. Decidir un procedimiento seguro para crear usuarios de prueba sin insertar
   directamente en una estructura interna no confirmada de Auth.
6. Preparar un `seed.sql` solo despues de resolver Auth y de obtener aprobacion.
7. No copiar el borrador a `supabase/migrations/` hasta su aprobacion.

### Riesgos tecnicos observados

- `/health/database` no comprueba la base real.
- El worker usa una entrega simulada.
- La concurrencia real no esta cubierta por tests contra PostgreSQL.
- El rol real de `SUPABASE_WORKER_KEY` no esta demostrado por el codigo.
- Las policies y grants estan documentados por inventario, pero su efectividad
  local no ha sido verificada.
- La documentacion `docs/database-baseline.md` no refleja todavia la FK
  aprobada ni todos los campos internos observados en los CSV.
- `docs/migrations.md` describe un proceso manual y no existe aun una
  herramienta de migraciones automatica aprobada.
- `docker-compose.yml` esta vacio.
- La configuracion de URLs por defecto del frontend no es uniforme.

## 11. Archivos Nuevos, Modificados Y Sin Seguimiento En Git

Este estado refleja el resultado de `git status --short --untracked-files=all`
observado durante la auditoria. No se atribuyen todos esos cambios a esta tarea.

### Modificados respecto al ultimo commit

```text
apps/backend/app/main.py
apps/backend/app/services/reminder_service.py
apps/backend/app/workers/reminder_processor.py
apps/backend/app/workers/reminder_worker.py
```

Resumen observado de cambios: CORS en FastAPI, exclusion de campos internos en
respuestas publicas de reminders, leases y fencing en el worker, recuperacion
de leases, soporte `gt` en el fake y pruebas adicionales del worker.

### Nuevos o sin seguimiento

```text
apps/frontend/.gitignore
apps/frontend/index.html
apps/frontend/package-lock.json
apps/frontend/package.json
apps/frontend/src/App.tsx
apps/frontend/src/api/client.ts
apps/frontend/src/api/errors.ts
apps/frontend/src/api/types.ts
apps/frontend/src/auth/AuthProvider.tsx
apps/frontend/src/features/dashboard/Dashboard.tsx
apps/frontend/src/index.css
apps/frontend/src/lib/supabase.ts
apps/frontend/src/main.tsx
apps/frontend/src/vite-env.d.ts
apps/frontend/tsconfig.app.json
apps/frontend/tsconfig.json
apps/frontend/tsconfig.node.json
docs/ESTADO_PROYECTO_PAUSADO.md
docs/migrations.md
docs/supabase-audit/columns.csv
docs/supabase-audit/constraints_definitions.csv
docs/supabase-audit/drafts/initial_public_schema.draft.sql
docs/supabase-audit/functions.csv
docs/supabase-audit/grants_system_roles.csv
docs/supabase-audit/grants_user_roles.csv
docs/supabase-audit/identificadores_columnas.csv
docs/supabase-audit/indexes.csv
docs/supabase-audit/policies.csv
docs/supabase-audit/routine_privileges.csv
docs/supabase-audit/triggers.csv
supabase/.gitignore
supabase/config.toml
supabase/migrations/.gitkeep
supabase/migrations/20261013204935_add_reminder_claim_token.sql
supabase/migrations/20261013220958_add_reminder_lease_expires_at.sql
tests/test_cors.py
```

Tambien existen archivos generados o locales observados por el buscador, como
`__pycache__`, `node_modules`, `dist`, `.env` y `.env.local`. No se incluyen
valores de entorno en este documento y no se deben versionar secretos.

### Historial reciente observado

Los commits recientes indican, en orden descendente, trabajo sobre delivery
durable y retries, hardening de health/config/worker, baseline documental,
documentacion del backend, tests, reminders, worker, auth Supabase, tareas y
perfiles.

## 12. Variables De Entorno Necesarias

Solo se registran nombres, nunca valores:

### Backend

- `SUPABASE_URL`
- `SUPABASE_PUBLIC_KEY`
- `SUPABASE_WORKER_KEY`
- `REMINDER_WORKER_INTERVAL_SECONDS`
- `REMINDER_WORKER_BATCH_SIZE`
- `REMINDER_MAX_RETRIES`
- `REMINDER_RETRY_BASE_DELAY_SECONDS`
- `REMINDER_RETRY_MAX_DELAY_SECONDS`
- `REMINDER_RETRY_JITTER_RATIO`

### Frontend

- `VITE_API_BASE_URL`
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_PUBLIC_KEY`

El backend carga `.env` desde la raiz. El frontend usa variables `VITE_*`
expuestas por Vite. Los archivos de entorno locales no fueron leidos ni deben
copiarse a documentacion o Git.

## 13. Herramientas Y Versiones Verificadas

### Herramientas verificadas durante esta auditoria

- Sistema de trabajo: Windows.
- Python: `3.13.14`.
- Node.js: `v24.21.0`.
- npm: `11.19.0`.
- Git: disponible y con historial local consultable.

### Versiones declaradas por el proyecto

Backend en `requirements.txt`:

- FastAPI `0.139.2`.
- Uvicorn `0.51.0`.
- Pydantic `2.13.4`.
- python-dotenv `1.2.2`.
- supabase `2.31.0`.
- postgrest `2.31.0`.
- supabase-auth `2.31.0`.
- httpx `0.28.1`.
- pytest y pytest-cov sin version fijada.

Frontend en `apps/frontend/package.json`:

- React `19.1.1`.
- React DOM `19.1.1`.
- `@supabase/supabase-js` `2.117.3` como rango declarado.
- TypeScript `5.9.2` como rango declarado.
- Vite `7.1.7` como rango declarado.
- `@vitejs/plugin-react` `5.0.2` como rango declarado.

Supabase local declara PostgreSQL major version 17 en `supabase/config.toml`.
La disponibilidad de la CLI Supabase y de contenedores no se comprobo de nuevo
durante esta pausa.

## 14. Ultimo Trabajo Realizado

El ultimo trabajo fue la preparacion de un borrador de baseline SQL local de
Supabase.

Se revisaron los inventarios CSV y se acepto como autoritativa la FK hacia
`auth.users`. Se creo:

```text
docs/supabase-audit/drafts/initial_public_schema.draft.sql
```

El borrador contiene las cuatro tablas publicas, constraints, funciones,
triggers, indices no implicitos, grants y RLS respaldados por los inventarios.
Excluye deliberadamente `claim_token` y `lease_expires_at` para que las dos
migraciones existentes sigan siendo las responsables de agregarlas.

El borrador quedo pendiente de revision estatica. No se ejecuto y no se
construyo un `seed.sql`.

## 15. Proximo Paso Exacto Al Retomar

El primer paso debe ser, sin ejecutar servicios ni migraciones:

1. Leer este documento completo.
2. Ejecutar una inspeccion de solo lectura de Git y confirmar que el estado no
   cambio.
3. Revisar estaticamente `docs/supabase-audit/drafts/initial_public_schema.draft.sql`
   contra todos los CSV, `docs/database-baseline.md`,
   `docs/migrations.md`, `supabase/config.toml` y las dos migraciones existentes.
4. Resolver la dependencia de `gen_random_uuid()`, la disponibilidad de
   `auth.users`, los roles y el procedimiento de seed.
5. Solo despues decidir si el borrador puede convertirse en una migracion
   aprobada.

No se debe iniciar el worker contra una base local hasta que el esquema,
`claim_token`, `lease_expires_at`, RLS y privilegios hayan sido verificados.

## 16. Comandos Futuros Pendientes De Autorizacion

Los siguientes comandos son orientativos. No fueron ejecutados durante esta
pausa y requieren autorizacion explicita y revision del estado antes de usarse.

### Backend

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn apps.backend.app.main:app --reload
python -m apps.backend.app.workers.reminder_worker
```

### Pruebas

```powershell
python -m pytest -v
python -m pytest --cov=apps.backend.app --cov-report=term-missing -v
```

### Frontend

```powershell
npm install
npm run dev
npm run build
npm run preview
```

### Supabase local

Estos comandos requieren aprobacion separada porque pueden iniciar servicios o
aplicar cambios:

```powershell
supabase start
supabase status
supabase db reset
```

No se debe ejecutar `supabase db reset` ni ningun comando equivalente hasta que
el borrador haya sido aprobado, se haya creado un seed revisado y se confirme
que las migraciones existentes deben aplicarse en el entorno local.

## 17. Lista De Comprobacion Para Reanudar

- [ ] Leer `docs/ESTADO_PROYECTO_PAUSADO.md`.
- [ ] Revisar `git status --short --untracked-files=all`.
- [ ] Revisar los cambios locales antes de tocar cualquier archivo.
- [ ] Confirmar que no hay secretos que vayan a ser impresos, versionados o
      copiados.
- [ ] Confirmar el objetivo: baseline local, backend, frontend o worker.
- [ ] Revisar el borrador SQL fuera de `supabase/migrations/`.
- [ ] Comparar el borrador con todos los CSV de auditoria.
- [ ] Confirmar la FK `public.users.id -> auth.users.id ON DELETE CASCADE`.
- [ ] Confirmar `gen_random_uuid()` y su extension real.
- [ ] Confirmar el schema Auth local sin recrear `auth.users`.
- [ ] Confirmar roles, grants y privilegios efectivos del worker.
- [ ] Decidir y revisar el mecanismo para usuarios de prueba.
- [ ] Crear y revisar el seed solo con autorizacion explicita.
- [ ] Aplicar primero en un entorno local controlado, nunca directamente en
      Production.
- [ ] Verificar tablas, columnas, constraints, indices, triggers, grants y RLS.
- [ ] Verificar PostgREST y las columnas internas del worker.
- [ ] Ejecutar la suite automatizada despues de estabilizar el esquema local.
- [ ] Probar concurrencia y fencing contra PostgreSQL real, no solo contra el
      fake secuencial.
- [ ] Verificar el frontend con las URLs locales coherentes.
- [ ] Conectar un adaptador de entrega real solo despues de validar el worker.

## Prompt Para Futuras Sesiones

```text
Voy a continuar el desarrollo de IKAROS.

Antes de realizar cualquier cambio:

1. Lee docs/ESTADO_PROYECTO_PAUSADO.md completo.
2. Verifica el estado actual de Git con una inspeccion de solo lectura.
3. Contrasta el documento con los archivos reales del repositorio.
4. No leas ni imprimas .env, .env.local, claves, tokens ni credenciales.
5. No ejecutes SQL, Docker, Supabase, migraciones ni pruebas sin mi autorizacion
   explicita para esta sesion.
6. No reviertas ni sobrescribas cambios locales que no hayas realizado.
7. Explica cualquier contradiccion entre el documento y el repositorio antes de
   editar.
8. Si el objetivo vuelve a ser Supabase local, revisa primero el borrador
   docs/supabase-audit/drafts/initial_public_schema.draft.sql y las dos
   migraciones existentes, manteniendolas fuera de ejecucion hasta aprobacion.

Despues de esa verificacion, informa del estado encontrado y espera instrucciones
si existe cualquier bloqueo o ambiguedad.
```
