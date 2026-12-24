# IKAROS Database Migrations

> Desde el 2026-12-23 Supabase guarda el historial de migraciones aplicadas y sus
> versiones coinciden con los archivos de `supabase/migrations`. El registro manual
> descrito abajo ya no es necesario.

## Estado

IKAROS no tiene actualmente una herramienta de migraciones configurada. El
archivo `docs/database-baseline.md` es descriptivo y no debe ejecutarse como
SQL ni utilizarse para reconstruir las tablas actuales.

La carpeta `supabase/migrations/` queda reservada para archivos SQL
versionados. Preparar un archivo en esa carpeta no significa que haya sido
aplicado en Supabase.

La aplicación manual desde Supabase SQL Editor requiere seguir este documento y
mantener un registro versionable. SQL Editor no debe considerarse un historial
automático de migraciones del repositorio.

## Convención De Archivos

Cada migración debe tener un timestamp UTC y un nombre descriptivo:

```text
YYYYMMDDHHMMSS_descripcion_en_singular.sql
```

Ejemplo conceptual:

```text
20261013120000_add_reminder_claim_fields.sql
```

El identificador completo del archivo es su nombre sin la extensión `.sql`.
Debe ser único, estable y no debe reutilizarse aunque la migración falle.
Cada archivo debe representar un cambio coherente y pequeño.

No se debe editar ni renombrar una migración que ya haya sido aplicada. Una
corrección requiere un archivo nuevo con un identificador nuevo.

## Identificación Del Proyecto Y Entorno

Antes de abrir SQL Editor:

1. Abrir el Dashboard de Supabase con la cuenta autorizada.
2. Confirmar visualmente el nombre del proyecto y su referencia del proyecto.
3. Confirmar que el proyecto corresponde al entorno esperado, por ejemplo
   desarrollo, staging o producción.
4. Confirmar la organización y la rama o instancia, si el proyecto las utiliza.
5. Comparar esos datos con el registro de despliegue de la migración.

Nunca se deben copiar claves, tokens, valores de `.env` ni credenciales a este
repositorio, a la documentación o a la conversación. La identificación del
proyecto debe hacerse visualmente dentro del Dashboard autorizado.

## Registro Manual Versionable

El registro versionable propuesto es `docs/migration-log.md`. Ese archivo no se
crea ni se actualiza automáticamente en esta fase y deberá aprobarse como
parte del procedimiento operativo.

Cada entrada debe utilizar este formato:

```markdown
## 20261013120000_add_reminder_claim_fields

- File: `supabase/migrations/20261013120000_add_reminder_claim_fields.sql`
- SHA-256: `<hash del archivo SQL exacto>`
- Project: `<referencia verificada en Dashboard>`
- Environment: `<development|staging|production>`
- Commit: `<commit que contiene el archivo>`
- Applied at UTC: `<fecha y hora UTC>`
- Responsible: `<persona o proceso autorizado>`
- Execution result: `pending|applied|failed|uncertain`
- Schema verification: `pending|passed|failed`
- PostgREST verification: `pending|passed|failed`
- Evidence: `<referencia sin secretos>`
- Notes: `<observaciones y errores relevantes>`
```

El checksum debe calcularse sobre el archivo SQL exacto. En PowerShell se puede
calcular localmente con:

```powershell
Get-FileHash -Algorithm SHA256 .\supabase\migrations\<migration-file>.sql
```

El registro no puede indicar `applied` hasta que hayan terminado correctamente
la ejecución, la verificación del esquema y la verificación de PostgREST.

Si cambia el checksum de una migración registrada, el procedimiento debe
detenerse. No se debe sobrescribir silenciosamente la entrada ni asumir que el
cambio es equivalente. Debe revisarse si la migración fue aplicada y preparar
una migración correctiva nueva cuando corresponda.

## Revisión Antes De Aplicar

Antes de ejecutar una migración se debe:

1. Revisar el archivo SQL exacto y su checksum.
2. Confirmar que su identificador no figura como aplicado en el registro manual.
3. Comparar el esquema real con `docs/database-baseline.md`.
4. Comprobar si el cambio ya existe mediante consultas de solo lectura.
5. Revisar foreign keys, índices, constraints, triggers y políticas RLS
   relacionadas.
6. Revisar el impacto sobre datos existentes.
7. Probar el cambio en un entorno controlado.
8. Confirmar que el código dependiente todavía no se ha desplegado.
9. Verificar el proyecto y entorno correctos en el Dashboard.

Las migraciones deben ser incrementales. No deben recrear tablas actuales ni
asumir una base de datos vacía.

## Flujo Manual En SQL Editor

El flujo aprobado debe ser, en este orden:

1. Revisar el archivo SQL exacto y calcular su SHA-256.
2. Confirmar que la migración no figura como aplicada con otro checksum.
3. Verificar el esquema actual y detectar si el cambio ya está presente.
4. Confirmar visualmente el proyecto y entorno en el Dashboard.
5. Abrir SQL Editor dentro del proyecto confirmado.
6. Pegar o abrir una sola migración y revisar nuevamente el contenido.
7. Ejecutar una sola migración por vez.
8. Guardar el resultado de SQL Editor y cualquier error mostrado.
9. Verificar el esquema posterior mediante consultas de solo lectura.
10. Verificar que PostgREST reconoce las columnas nuevas.
11. Registrar el resultado real, el checksum y las evidencias.
12. Desplegar código dependiente solo después de completar las verificaciones.

Preparar, guardar o revisar un archivo SQL no significa que la migración esté
aplicada.

No se debe ejecutar una migración repetidamente solo porque el registro manual
no se haya actualizado. Primero se debe comparar el registro, el checksum y el
estado real de la base.

## Consultas De Verificación

Las consultas siguientes son ejemplos de solo lectura. Deben adaptarse al
cambio concreto y sus resultados reales deben inspeccionarse antes de decidir.

### Columna

```sql
SELECT
  table_schema,
  table_name,
  column_name,
  data_type,
  udt_name,
  is_nullable,
  column_default
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'reminders'
  AND column_name = '<column_name>';
```

La consulta debe confirmar explícitamente esquema, tabla, nombre, tipo,
nulabilidad y valor predeterminado.

### Constraints

```sql
SELECT
  tc.constraint_name,
  tc.constraint_type,
  kcu.column_name
FROM information_schema.table_constraints AS tc
LEFT JOIN information_schema.key_column_usage AS kcu
  ON kcu.constraint_schema = tc.constraint_schema
 AND kcu.constraint_name = tc.constraint_name
 AND kcu.table_name = tc.table_name
WHERE tc.table_schema = 'public'
  AND tc.table_name = 'reminders'
ORDER BY tc.constraint_name, kcu.ordinal_position;
```

Para revisar el contenido de checks específicos, debe consultarse también la
definición correspondiente en los catálogos de PostgreSQL y comparar el
resultado con la migración prevista.

### Índices

```sql
SELECT
  schemaname,
  tablename,
  indexname,
  indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = 'reminders'
ORDER BY indexname;
```

No se debe asumir que una columna necesita un índice sin revisar sus consultas,
cardinalidad y condiciones de uso.

## Verificación De PostgREST

Después de aplicar el cambio, debe ejecutarse una prueba de lectura controlada
contra el endpoint PostgREST del proyecto confirmado, seleccionando
explícitamente la nueva columna:

```text
GET /rest/v1/reminders?select=id,<column_name>&limit=1
```

La prueba debe realizarse con un método autenticado y autorizado, sin copiar ni
registrar claves o tokens en documentación, logs compartidos o conversaciones.

Debe comprobarse que:

- No aparece un error de columna desconocida.
- La respuesta tiene la forma esperada.
- El rol utilizado tiene permisos de lectura adecuados.
- La política RLS aplicable es la esperada.

Una respuesta vacía por RLS no demuestra que la columna sea inexistente. Debe
distinguirse entre una selección sin filas y un error de esquema o de PostgREST.

### Interpretacion De Respuestas

Los ejemplos siguientes son ficticios y no constituyen un contrato fijo de
PostgREST. El código y el cuerpo exactos dependen de PostgREST, PostgreSQL, los
permisos efectivos y la configuración de autenticación.

#### Columna desconocida

Un resultado de este tipo puede indicar que la columna no existe o que el
catálogo de PostgREST todavía no reconoce un cambio reciente:

```http
HTTP/1.1 400 Bad Request
Content-Type: application/json

{
  "code": "<codigo_de_columna_desconocida>",
  "message": "column <column_name> does not exist"
}
```

Este resultado no permite decidir por sí solo entre columna ausente y caché de
esquema desactualizada. Primero se debe consultar `information_schema.columns`
en SQL Editor y confirmar el estado real de PostgreSQL. No se debe ejecutar de
nuevo la migración únicamente porque PostgREST devuelva este error.

#### HTTP 401

Un `401 Unauthorized` suele indicar autenticación ausente, inválida o
expirada:

```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json

{
  "message": "<authentication_error>"
}
```

Un `401` no demuestra que la columna falte. Primero se debe repetir la prueba
con el mecanismo autenticado autorizado, sin copiar sus credenciales a la
documentación ni a los logs compartidos.

#### HTTP 403

Un `403 Forbidden` puede indicar falta de permisos, una policy RLS que rechaza
la operación u otra regla de acceso del rol utilizado:

```http
HTTP/1.1 403 Forbidden
Content-Type: application/json

{
  "message": "<permission_or_policy_error>"
}
```

No todos los `403` tienen necesariamente la misma causa. Se debe revisar el
cuerpo de la respuesta, el rol utilizado, la operación concreta y las policies
aplicables. Un `403` tampoco prueba que la columna sea inexistente.

#### HTTP 200 sin filas

Una respuesta vacía indica que la consulta fue aceptada, pero no que existan
filas visibles para ese rol:

```http
HTTP/1.1 200 OK
Content-Type: application/json

[]
```

Puede no haber registros, o RLS puede impedir verlos. Este resultado no prueba
por sí solo que la columna exista con todas las propiedades esperadas ni que
el rol pueda leer otros registros.

#### HTTP 200 con datos

Una respuesta con datos confirma que esa consulta concreta fue aceptada por
PostgREST para ese rol:

```http
HTTP/1.1 200 OK
Content-Type: application/json

[
  { "id": "<id_no_real>", "<column_name>": "<valor_controlado>" }
]
```

Esto no demuestra por sí solo que funcionen las escrituras, los filtros por
token, las transiciones condicionales ni los permisos del worker. Esas
garantías requieren verificaciones y pruebas separadas.

En todos los casos, el resultado HTTP debe interpretarse junto con la consulta
de metadatos, el rol utilizado y las policies aplicables. Ningún código HTTP
aislado determina siempre la causa del problema.

## Detección De Migraciones Aplicadas

SQL Editor no proporciona por sí mismo un historial versionado del repositorio
que este proyecto pueda dar por supuesto. El estado de una migración debe
determinarse comparando tres fuentes:

1. El registro manual y su checksum.
2. El archivo SQL versionado en Git.
3. El esquema real y las verificaciones de PostgREST.

Estados posibles:

| Registro | Esquema | Decisión |
|---|---|---|
| Ausente | Cambio ausente | Pendiente, sujeto a revisión normal |
| Aplicado con checksum igual | Cambio verificado | Aplicado |
| Aplicado con checksum distinto | Cualquiera | Incierto, detenerse |
| Ausente | Cambio presente | Incierto, no ejecutar de nuevo |
| Aplicado | Cambio ausente o incorrecto | Inconsistente, detenerse |
| Pendiente | Estado no comprobado | Incierto, verificar primero |

Si el registro y la base discrepan, se debe detener la operación y revisar el
estado real. Nunca se debe ejecutar de nuevo a ciegas.

## Fallos Parciales

### Error antes de aplicar cambios

Conservar el error, marcar la entrada como `failed` y confirmar que no se creó
ningún objeto antes de considerar una corrección.

### Transacción revertida

Confirmar mediante consultas de solo lectura que todos los objetos volvieron al
estado anterior. No registrar la migración como aplicada.

### Cambios parciales

Detenerse, inspeccionar cada objeto afectado y marcar el estado como `uncertain`.
No volver a ejecutar el archivo completo a ciegas.

### Cambios aplicados pero registro pendiente

Verificar el esquema, PostgREST y el checksum del archivo. Solo después de
completar las verificaciones se puede registrar el resultado real.

### Registro actualizado sin verificaciones satisfactorias

El registro debe corregirse a `uncertain`; nunca debe mantenerse `applied` si
falló una verificación obligatoria.

Está prohibido borrar tablas, reconstruir datos o editar una migración aplicada
para ocultar un fallo. Si se necesita corregir el estado, debe prepararse una
migración nueva, revisada y explícita.

## Separación Entre Esquema Y Código

El orden obligatorio para un cambio dependiente es:

1. Revisar el esquema desplegado.
2. Preparar y revisar el archivo SQL.
3. Aplicar manualmente el cambio en el entorno correcto.
4. Verificar columnas, tipos, defaults, constraints, índices y RLS.
5. Verificar PostgREST.
6. Registrar el resultado real y sus evidencias.
7. Desplegar el código dependiente.
8. Verificar el comportamiento posterior.

El worker no debe consultar ni escribir una columna hasta que esa columna haya
sido verificada por este procedimiento.

## Aplicacion Futura De `claim_token`

Antes de crear una migración para `claim_token` todavía deben aprobarse:

- Tipo de columna.
- Nulabilidad inicial.
- Estrategia para filas existentes.
- Valor predeterminado, si corresponde.
- Necesidad de constraints o índices.
- Compatibilidad con las consultas del worker.
- Verificación de PostgREST.
- Orden de despliegue del esquema antes que el código.

No se decide aquí el tipo definitivo, no se crea el SQL y no se modifica el
worker. La columna no debe usarse en producción hasta completar el flujo de
verificación y despliegue.

## Herramienta De Ejecución

La herramienta de migraciones sigue siendo una decisión de infraestructura
pendiente. No se debe inventar ejecución automática ni asumir que SQL Editor
mantiene el historial del repositorio. La aprobación de una herramienta futura
debe definir cómo mantiene su historial, cómo calcula checksums, cómo detecta
duplicados y cómo reporta fallos.
