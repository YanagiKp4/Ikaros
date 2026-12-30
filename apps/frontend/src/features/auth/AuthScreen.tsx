import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  isAuthApiError,
  isAuthError,
  type AuthError,
} from "@supabase/supabase-js";

import Brand from "../../components/Brand";
import DayReactor from "../../components/DayReactor";
import {
  getSupabaseClient,
  openedWithExpiredLink,
  SUPABASE_CONFIG_ERROR,
} from "../../lib/supabase";

type AuthMode = "login" | "register" | "forgot";

const titles: Record<AuthMode, string> = {
  login: "Iniciar sesión",
  register: "Crear cuenta",
  forgot: "Recuperar contraseña",
};

const submitLabels: Record<AuthMode, string> = {
  login: "Iniciar sesión",
  register: "Crear cuenta",
  forgot: "Enviar enlace",
};

type AuthOperation = "idle" | "loading";

export default function AuthScreen() {
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authOperation, setAuthOperation] = useState<AuthOperation>("idle");
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authErrorMessage, setAuthErrorMessage] = useState<string | null>(
    openedWithExpiredLink ? "El enlace venció o ya se usó. Pide uno nuevo." : null,
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const mountedRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
    };
  }, []);

  function switchAuthMode(mode: AuthMode) {
    setAuthMode(mode);
    setAuthMessage(null);
    setAuthErrorMessage(null);
  }

  function safeAuthOperationError(mode: AuthMode, error: unknown): string {
    const genericMessage =
      mode === "register"
        ? "No se pudo completar el registro."
        : mode === "forgot"
          ? "No se pudo enviar el enlace."
          : "No se pudo iniciar sesión.";

    if (error instanceof Error && error.message === SUPABASE_CONFIG_ERROR) {
      return SUPABASE_CONFIG_ERROR;
    }

    if (!isAuthError(error)) {
      return genericMessage;
    }

    const authError = error as AuthError;

    if (isAuthApiError(error)) {
      switch (authError.code) {
        case "over_request_rate_limit":
        case "over_email_send_rate_limit":
          return "Se alcanzó el límite temporal de solicitudes. Inténtalo más tarde.";
        case "email_address_invalid":
          return "El formato del email no es válido.";
        case "validation_failed":
          return "Los datos enviados no son válidos.";
        case "weak_password":
          return "La contraseña no cumple las reglas de seguridad de Supabase.";
        case "signup_disabled":
          return mode === "register"
            ? "El registro no está disponible actualmente."
            : genericMessage;
        case "email_provider_disabled":
          return mode === "register"
            ? "El registro por email no está disponible actualmente."
            : genericMessage;
        case "email_not_confirmed":
          return mode === "login"
            ? "Confirma tu correo antes de iniciar sesión."
            : genericMessage;
        case "invalid_credentials":
          return mode === "login"
            ? "El email o la contraseña no son correctos."
            : genericMessage;
        case "request_timeout":
          return "No se recibió respuesta del servicio de autenticación.";
        case "unexpected_failure":
          return "El servicio de autenticación no está disponible. Inténtalo más tarde.";
        case "email_exists":
        case "user_already_exists":
          return genericMessage;
        default:
          return genericMessage;
      }
    }

    if (authError.name === "AuthRetryableFetchError") {
      return "No se pudo conectar con el servicio de autenticación.";
    }

    if (
      authError.name === "AuthWeakPasswordError"
    ) {
      return "La contraseña no cumple las reglas de seguridad de Supabase.";
    }

    if (
      authError.name === "AuthInvalidCredentialsError" ||
      authError.status === 401 ||
      authError.status === 403
    ) {
      return "Supabase rechazó la operación de autenticación.";
    }

    if (
      authError.name === "AuthUnknownError" ||
      (typeof authError.status === "number" && authError.status >= 500)
    ) {
      return "El servicio de autenticación no está disponible. Inténtalo más tarde.";
    }

    return genericMessage;
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const normalizedEmail = email.trim();
    const normalizedFullName = fullName.trim();

    setAuthMessage(null);
    setAuthErrorMessage(null);

    if (
      !normalizedEmail ||
      (authMode !== "forgot" && !password) ||
      (authMode === "register" && !normalizedFullName)
    ) {
      setAuthErrorMessage("Completa todos los campos requeridos.");
      return;
    }

    setAuthOperation("loading");

    try {
      const supabaseClient = getSupabaseClient();

      if (authMode === "forgot") {
        const { error } = await supabaseClient.auth.resetPasswordForEmail(
          normalizedEmail,
          { redirectTo: window.location.origin },
        );
        if (error) {
          throw error;
        }
        // No revela si el email tiene cuenta.
        setAuthMessage(
          "Si ese email tiene una cuenta, te llegará un enlace para crear una contraseña nueva.",
        );
        return;
      }

      const result =
        authMode === "register"
          ? await supabaseClient.auth.signUp({
              email: normalizedEmail,
              password,
              options: {
                data: {
                  full_name: normalizedFullName,
                },
              },
            })
          : await supabaseClient.auth.signInWithPassword({
              email: normalizedEmail,
              password,
            });

      if (result.error) {
        throw result.error;
      }

      if (authMode === "register" && !result.data.session) {
        setAuthMessage(
          "Registro completado. Revisa tu correo para confirmar la cuenta.",
        );
      } else if (!result.data.session) {
        setAuthErrorMessage("No se pudo crear una sesión.");
      } else {
        setAuthMessage("Sesión iniciada.");
      }
    } catch (error) {
      if (mountedRef.current) {
        setAuthErrorMessage(safeAuthOperationError(authMode, error));
      }
    } finally {
      if (mountedRef.current) {
        setAuthOperation("idle");
      }
    }
  }

  return (
    <main className="auth-screen">
      <section className="auth-intro">
        <Brand />
        <DayReactor />
        <p className="auth-tagline">Tus recordatorios, a la hora justa.</p>
      </section>
      <section className="auth-panel" aria-labelledby="auth-title">
        <h1 id="auth-title">
          {titles[authMode]}
        </h1>
        <form className="form" onSubmit={submitAuth}>
          {authMode === "register" && (
            <label>
              Nombre completo
              <input
                type="text"
                autoComplete="name"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                disabled={authOperation === "loading"}
              />
            </label>
          )}
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={authOperation === "loading"}
            />
          </label>
          {authMode !== "forgot" && (
            <label>
              Contraseña
              <input
                type="password"
                autoComplete={
                  authMode === "login" ? "current-password" : "new-password"
                }
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={authOperation === "loading"}
              />
            </label>
          )}
          <button type="submit" className="button-primary" disabled={authOperation === "loading"}>
            {authOperation === "loading"
              ? "Un momento..."
              : submitLabels[authMode]}
          </button>
        </form>
        {authMessage && <p className="notice" role="status">{authMessage}</p>}
        {authErrorMessage && (
          <p className="notice notice-error" role="alert">{authErrorMessage}</p>
        )}
        {authMode === "login" && (
          <button
            type="button"
            className="button-quiet"
            onClick={() => switchAuthMode("forgot")}
            disabled={authOperation === "loading"}
          >
            Olvidé mi contraseña
          </button>
        )}
        <button
          type="button"
          className="button-quiet"
          onClick={() =>
            switchAuthMode(authMode === "login" ? "register" : "login")
          }
          disabled={authOperation === "loading"}
        >
          {authMode === "login" ? "Crear una cuenta" : "Volver a iniciar sesión"}
        </button>
      </section>
    </main>
  );
}
