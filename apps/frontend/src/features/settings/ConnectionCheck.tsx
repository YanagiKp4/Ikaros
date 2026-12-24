import { useEffect, useRef, useState } from "react";

import { useAuth } from "../../auth/AuthProvider";

type CheckState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success" }
  | { status: "error"; message: string };

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

export default function ConnectionCheck() {
  const { session } = useAuth();
  const [health, setHealth] = useState<CheckState>({ status: "idle" });
  const [tokenVerification, setTokenVerification] = useState<CheckState>({
    status: "idle",
  });
  const mountedRef = useRef(false);
  const requestRef = useRef<AbortController | null>(null);
  const tokenRequestRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
      requestRef.current?.abort();
      tokenRequestRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    tokenRequestRef.current?.abort();
    setTokenVerification({ status: "idle" });
  }, [session?.access_token]);

  async function checkBackendHealth() {
    requestRef.current?.abort();

    const controller = new AbortController();
    requestRef.current = controller;
    setHealth({ status: "loading" });

    try {
      const response = await fetch(`${apiBaseUrl}/health`, {
        credentials: "omit",
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new Error(`La API respondió con HTTP ${response.status}`);
      }

      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      setHealth({ status: "success" });
    } catch (error) {
      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      setHealth({
        status: "error",
        message:
          error instanceof Error && error.message.startsWith("La API")
            ? `${error.message}.`
            : "No se pudo conectar con la API. Comprueba que esté encendida.",
      });
    }
  }

  async function verifyTokenWithBackend() {
    if (!session?.access_token) {
      setTokenVerification({
        status: "error",
        message: "No hay una sesión activa para verificar.",
      });
      return;
    }

    tokenRequestRef.current?.abort();

    const controller = new AbortController();
    tokenRequestRef.current = controller;
    setTokenVerification({ status: "loading" });

    try {
      const response = await fetch(`${apiBaseUrl}/verify-token`, {
        headers: {
          Authorization: `Bearer ${session.access_token}`,
        },
        credentials: "omit",
        signal: controller.signal,
      });

      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      if (response.status === 401) {
        setTokenVerification({
          status: "error",
          message: "La API rechazó tu sesión. Ciérrala y vuelve a entrar.",
        });
        return;
      }

      if (!response.ok) {
        setTokenVerification({
          status: "error",
          message: "No se pudo verificar tu sesión con la API.",
        });
        return;
      }

      setTokenVerification({ status: "success" });
    } catch {
      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      setTokenVerification({
        status: "error",
        message: "No se pudo conectar con la API para verificar tu sesión.",
      });
    }
  }

  return (
    <section className="settings-group" aria-labelledby="connection-title">
      <div>
        <h2 id="connection-title">Conexión</h2>
        <p className="muted">
          Úsalo si algo no carga: comprueba la API y tu sesión.
        </p>
      </div>
      <div className="settings-body" aria-live="polite">
        <div className="actions">
          <button
            type="button"
            onClick={checkBackendHealth}
            disabled={health.status === "loading"}
          >
            {health.status === "loading" ? "Comprobando..." : "Comprobar API"}
          </button>
          <button
            type="button"
            onClick={verifyTokenWithBackend}
            disabled={tokenVerification.status === "loading"}
          >
            {tokenVerification.status === "loading"
              ? "Comprobando..."
              : "Comprobar sesión"}
          </button>
        </div>
        {health.status === "success" && (
          <p className="notice" role="status">La API responde.</p>
        )}
        {health.status === "error" && (
          <p className="notice notice-error" role="alert">{health.message}</p>
        )}
        {tokenVerification.status === "success" && (
          <p className="notice" role="status">La API acepta tu sesión.</p>
        )}
        {tokenVerification.status === "error" && (
          <p className="notice notice-error" role="alert">
            {tokenVerification.message}
          </p>
        )}
      </div>
    </section>
  );
}
