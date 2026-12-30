import { useEffect, useRef, useState } from "react";

import { apiDelete, apiGet } from "../../api/client";
import { ApiError } from "../../api/errors";
import {
  finishGoogle,
  openGoogle,
  takeGoogleReturn,
  type GoogleStatus,
} from "../../lib/google";

const ERRORS: Record<number, string> = {
  400: "Google no aceptó el permiso. Pulsa Conectar Google otra vez.",
  409: "Faltó un permiso. Conecta otra vez y marca las casillas de Calendar y Gmail.",
  424: "Falta activar Google Calendar API o Gmail API en tu proyecto de Google.",
  503: "Falta GOOGLE_CLIENT_ID o GOOGLE_CLIENT_SECRET en el servidor.",
  504: "Google no respondió. Inténtalo otra vez.",
};

function describe(cause: unknown): string {
  if (cause instanceof ApiError) {
    return ERRORS[cause.status] ?? cause.message;
  }
  return "No se pudo completar la operación.";
}

export default function GoogleSettings() {
  const sectionRef = useRef<HTMLElement>(null);
  const [status, setStatus] = useState<GoogleStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  }

  async function loadStatus() {
    setStatus((await apiGet<GoogleStatus>("/google")) ?? null);
  }

  async function unlink() {
    await apiDelete("/google");
    await loadStatus();
  }

  useEffect(() => {
    const returned = takeGoogleReturn();
    if (returned) {
      // En el celular, esta parte queda más abajo de lo que se ve.
      sectionRef.current?.scrollIntoView({ block: "center" });
    }

    void run(async () => {
      let problem: unknown = null;
      if (returned?.code) {
        try {
          await finishGoogle(returned.code);
        } catch (cause) {
          problem = cause;
        }
      }
      await loadStatus();
      if (problem) {
        throw problem;
      }
      if (returned && !returned.code) {
        setError("No se conectó: cancelaste el permiso en Google.");
      }
    });
  }, []);

  return (
    <section
      ref={sectionRef}
      className="settings-group"
      aria-labelledby="google-title"
    >
      <div>
        <h2 id="google-title">Google</h2>
        <p className="muted">
          Para preguntarle a Ikaros por tu calendario y tus correos.
        </p>
      </div>
      <div className="settings-body">
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        {!status && !error && <p className="muted">Consultando...</p>}
        {status?.linked && (
          <>
            <p>
              Conectado con {status.email}. Ikaros solo puede leer: no envía, no
              borra y no cambia nada.
            </p>
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => void run(unlink)}>
                Desconectar
              </button>
            </div>
          </>
        )}
        {status && !status.linked && (
          <>
            <p>
              Ikaros solo podrá leer: no envía, no borra y no cambia nada. Lo que lea
              para responderte pasa por la inteligencia artificial de Cloudflare.
            </p>
            <div className="actions">
              <button
                type="button"
                className="button-primary"
                disabled={busy}
                onClick={() => void run(openGoogle)}
              >
                Conectar Google
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
