-- Rol de solo lectura para el respaldo y la vigilancia que corren en GitHub Actions.
-- Se crea sin acceso: la contrasena se genera a mano (docs/respaldo.md) y no va a Git.
create role ikaros_backup with nologin bypassrls;
grant pg_read_all_data to ikaros_backup;
alter role ikaros_backup set default_transaction_read_only = on;
