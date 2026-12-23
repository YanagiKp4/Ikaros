-- La API siempre usa el token del usuario: quien no inicio sesion no necesita
-- ningun acceso a estas tablas.
revoke all on public.users, public.profiles, public.tasks, public.reminders
    from anon;

-- Es una funcion de trigger. Nadie debe llamarla directamente.
revoke execute on function public.handle_new_auth_user()
    from public, anon, authenticated;
