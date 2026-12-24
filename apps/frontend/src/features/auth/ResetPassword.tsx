import { useState, type FormEvent } from "react";
import { isAuthError } from "@supabase/supabase-js";

import { useAuth } from "../../auth/AuthProvider";
import Brand from "../../components/Brand";
import { getSupabaseClient } from "../../lib/supabase";

function resetError(cause: unknown): string {
  if (isAuthError(cause)) {
    if (cause.code === "same_password") {
      return "La contraseña nueva debe ser distinta de la anterior.";
    }
    if (cause.code === "weak_password") {
      return "Esa contraseña es muy débil. Prueba con una más larga.";
    }
    if (cause.name === "AuthRetryableFetchError") {
      return "No se pudo conectar con el servicio de autenticación.";
    }
  }

  return "No se pudo guardar la contraseña. Pide un enlace nuevo e inténtalo otra vez.";
}

export default function ResetPassword() {
  const { finishRecovery } = useAuth();
  const [password, setPassword] = useState("");
  const [repeated, setRepeated] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (password !== repeated) {
      setError("Las contraseñas no coinciden.");
      return;
    }

    setBusy(true);
    setError(null);

    try {
      const { error: updateError } = await getSupabaseClient().auth.updateUser({
        password,
      });
      if (updateError) {
        throw updateError;
      }
      finishRecovery();
    } catch (cause) {
      setError(resetError(cause));
      setBusy(false);
    }
  }

  return (
    <main className="reset-screen">
      <Brand />
      <h1>Nueva contraseña</h1>
      <form className="form" onSubmit={handleSubmit}>
        <label>
          Contraseña nueva
          <input
            required
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <label>
          Repite la contraseña
          <input
            required
            type="password"
            autoComplete="new-password"
            value={repeated}
            onChange={(event) => setRepeated(event.target.value)}
          />
        </label>
        <button type="submit" className="button-primary" disabled={busy}>
          {busy ? "Guardando..." : "Guardar contraseña"}
        </button>
      </form>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
    </main>
  );
}
