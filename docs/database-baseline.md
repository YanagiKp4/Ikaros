# IKAROS Database Baseline

Este documento describe unicamente el contrato conceptual de persistencia de
IKAROS. No contiene nombres internos de objetos, URLs, referencias de proyecto,
policies detalladas, funciones, triggers, grants ni conteos de datos.

## Alcance

La aplicacion utiliza Supabase Auth para identidad y una base PostgreSQL para
persistir identidad publica, perfiles, tareas y recordatorios.

## Integridad

La identidad autenticada se sincroniza con el registro publico correspondiente.
Los recursos de usuario mantienen relaciones de ownership y eliminacion en
cascada segun el diseno aprobado.

## Seguridad

El acceso de usuarios autenticados esta limitado a sus propios recursos
mediante RLS. Las operaciones internas del worker se ejecutan mediante una
configuracion separada y no deben usar credenciales de usuario.

## Recordatorios

El modelo soporta estados de entrega, reintentos, resultados de entrega,
claims y leases. Los campos internos del worker no forman parte del contrato
publico de la API.

## Estado local

El esquema local todavia requiere revision y reconstruccion controlada. Ningun
borrador SQL debe ejecutarse automaticamente.

## Limitaciones

La concurrencia, fencing, leases, RLS y privilegios todavia deben verificarse
contra PostgreSQL real. Los tests unitarios actuales utilizan un fake local.

## Fuente del esquema

El esquema vigente se versiona en `supabase/migrations`.
