# Respaldo y vigilancia

## Qué hace

- **Respaldo** (`.github/workflows/backup.yml`): cada día a las 03:23 de Lima copia las
  cuentas y los datos, los restaura en una base vacía para comprobar que sirven, los
  cifra y guarda el archivo 90 días en GitHub.
- **Archivos**: el mismo respaldo copia y cifra uno por uno los archivos de la sección
  Archivos, en `ikaros-archivos`. Cada archivo se descarga de Supabase una sola vez,
  para no gastar el límite mensual gratuito; los demás se toman de la copia anterior.
  Solo se guarda una copia nueva si hay archivos nuevos o si la última tiene 30 días.
- **Vigilancia** (`.github/workflows/watch.yml`): cada 30 minutos comprueba la API, la
  base, el envío de recordatorios y que haya un respaldo de los últimos 2 días. No
  comprueba la página web de Cloudflare.
- **Avisos**: si algo falla, se abre un issue asignado al dueño del repositorio y GitHub
  le envía un correo. Cuando se arregla, el issue se cierra solo.

El repositorio es público, así que cualquiera con cuenta de GitHub puede descargar las
copias cifradas y ver cuántos archivos hay y cuánto pesan. Sin la clave privada no se
puede leer su contenido ni sus nombres. Un archivo borrado en Ikaros sigue, cifrado, en
las copias anteriores hasta que vencen. La clave pública está en
`scripts/backup/public-key.txt`; la privada la guarda Jack y **no debe ir a Git ni a
ningún chat**. Si se pierde, los respaldos no se pueden abrir.

GitHub conecta con el rol `ikaros_backup`, que solo puede leer. Para copiar los archivos,
lee una clave de la tabla `private.backup_token` y se la muestra a la API, que le da un
enlace temporal para cada uno. No hace falta crear ningún secreto más.

## Activación

Requiere que la migración `add_backup_role` ya esté aplicada y que Jack tenga la clave
privada `clave-respaldo-ikaros.txt`, con una segunda copia fuera de su PC. Esa clave se
creó el 2026-12-24. Para cambiarla, instala
[age](https://github.com/FiloSottile/age) 1.3 o posterior, crea otra con
`age-keygen -pq -o clave-nueva.txt` y reemplaza `scripts/backup/public-key.txt`. La
clave vieja sigue haciendo falta para abrir los respaldos anteriores.

1. Abre el [SQL Editor de Supabase](https://supabase.com/dashboard/project/uimyangvflybpoexeikb/sql/new),
   pega esto y pulsa **Run**. Crea una contraseña al azar y la muestra una sola vez:

   ```sql
   create function pg_temp.nueva_clave() returns text language plpgsql as $$
   declare
       clave text := encode(extensions.gen_random_bytes(24), 'hex');
   begin
       execute format('alter role ikaros_backup with login password %L', clave);
       return clave;
   end;
   $$;
   select pg_temp.nueva_clave();
   ```

2. Copia el resultado, sin comillas.
3. Abre [New repository secret](https://github.com/YanagiKp4/Ikaros/settings/secrets/actions/new).
   En **Name** escribe `IKAROS_BACKUP_PASSWORD`, en **Secret** pega la contraseña y pulsa
   **Add secret**.
4. En [Respaldo](https://github.com/YanagiKp4/Ikaros/actions/workflows/backup.yml) pulsa
   **Run workflow** y espera a que quede en verde.
5. En [Vigilancia](https://github.com/YanagiKp4/Ikaros/actions/workflows/watch.yml) pulsa
   **Run workflow**, marca **Enviar un aviso de prueba** y comprueba que llega el correo.

Para cambiar la contraseña, repite los pasos 1 a 3 y actualiza el secreto.

## Si GitHub detiene las tareas

GitHub desactiva las tareas programadas de un repositorio público tras 60 días sin
actividad. Si pasa, los respaldos y los avisos se detienen. Para reactivarlos, abre cada
una en la pestaña **Actions** y pulsa **Enable workflow**.

## Restaurar

Se restaura siempre en un proyecto nuevo de Supabase, nunca encima del actual.

1. En [Respaldo](https://github.com/YanagiKp4/Ikaros/actions/workflows/backup.yml) abre la
   ejecución elegida, descarga `ikaros-respaldo` y descomprímelo.
2. Descifra el archivo con la clave privada:

   ```powershell
   age -d -i clave-respaldo-ikaros.txt -o respaldo.sql respaldo.sql.age
   ```

3. Crea el proyecto nuevo y copia su conexión **Session pooler** desde **Connect**.
4. Desde la raíz del repositorio, crea las tablas y carga los datos:

   ```bash
   supabase db push --db-url "<conexion>"
   scripts/backup/restore.sh "<conexion>" < respaldo.sql
   ```

5. Restaura los archivos. En **Respaldo**, abre la ejecución más reciente que tenga
   `ikaros-archivos` y que no sea posterior a la elegida, descárgalo y descomprímelo.
   La clave secreta está en **Settings → API Keys** del proyecto nuevo:

   ```bash
   export SUPABASE_URL="https://<proyecto>.supabase.co"
   export SUPABASE_SECRET_KEY="<clave secreta>"
   scripts/backup/restore-files.sh ikaros-archivos clave-respaldo-ikaros.txt "<conexion>"
   ```

6. Cambia las direcciones y claves de Supabase en Render y Cloudflare, revisa Auth
   (registro cerrado, Site URL y Redirect URLs) y repite la activación.
7. Borra `respaldo.sql`: contiene los datos sin cifrar.

Las cuentas conservan su contraseña, pero hay que iniciar sesión de nuevo.
