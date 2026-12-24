import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  isAuthApiError,
  isAuthError,
  type AuthError,
} from "@supabase/supabase-js";

import { useAuth } from "./auth/AuthProvider";
import {
  getSupabaseClient,
  SUPABASE_CONFIG_ERROR,
} from "./lib/supabase";
import Dashboard from "./features/dashboard/Dashboard";
import NewReminder from "./features/reminders/NewReminder";
import TelegramSettings from "./features/settings/TelegramSettings";

type HealthState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; data: unknown }
  | { status: "error"; message: string };

type TokenVerificationState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success" }
  | { status: "error"; message: string };

type AuthMode = "login" | "register";

type AuthOperation = "idle" | "loading";

type AppView =
  | "dashboard"
  | "tasks"
  | "reminders"
  | "calendar"
  | "notes"
  | "assistant"
  | "settings";

const navigationItems: Array<{ id: AppView; label: string }> = [
  { id: "dashboard", label: "Dashboard" },
  { id: "tasks", label: "Tareas" },
  { id: "reminders", label: "Recordatorios" },
  { id: "calendar", label: "Calendario" },
  { id: "notes", label: "Notas" },
  { id: "assistant", label: "Asistente IA" },
  { id: "settings", label: "Configuración" },
];

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

function App() {
  const {
    configured,
    loading: authLoading,
    session,
    error: authError,
    signOut,
  } = useAuth();
  const [health, setHealth] = useState<HealthState>({ status: "idle" });
  const [tokenVerification, setTokenVerification] =
    useState<TokenVerificationState>({ status: "idle" });
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [activeView, setActiveView] = useState<AppView>("dashboard");
  
  const [claimTokenTest, setClaimTokenTest] = useState<{
  status: "idle" | "loading" | "success" | "error";
  message?: string;
  }>({ status: "idle" });

  const [authOperation, setAuthOperation] =
    useState<AuthOperation>("idle");
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authErrorMessage, setAuthErrorMessage] = useState<string | null>(
    null,
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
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

  useEffect(() => {
    if (!session) {
      setActiveView("dashboard");
    }
  }, [session]);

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
        throw new Error(`Backend respondió con HTTP ${response.status}`);
      }

      const data = await response.json();

      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      setHealth({ status: "success", data });
    } catch (error) {
      if (!mountedRef.current || controller.signal.aborted) {
        return;
      }

      setHealth({
        status: "error",
        message:
          error instanceof Error
            ? error.message
            : "No se pudo conectar con el backend",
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
          message: "FastAPI rechazó el token de la sesión.",
        });
        return;
      }

      if (!response.ok) {
        setTokenVerification({
          status: "error",
          message: "No se pudo verificar la sesión con FastAPI.",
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
        message: "No se pudo conectar con FastAPI para verificar la sesión.",
      });
    }
  }

  function switchAuthMode(mode: AuthMode) {
    setAuthMode(mode);
    setAuthMessage(null);
    setAuthErrorMessage(null);
  }

  function safeAuthOperationError(mode: AuthMode, error: unknown): string {
    const genericMessage =
      mode === "register"
        ? "No se pudo completar el registro."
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
            ? "Supabase rechazó la operación de autenticación."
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

    if (!normalizedEmail || !password || (authMode === "register" && !normalizedFullName)) {
      setAuthErrorMessage("Completa todos los campos requeridos.");
      return;
    }

    setAuthOperation("loading");

    try {
      const supabaseClient = getSupabaseClient();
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

  async function handleSignOut() {
    setAuthMessage(null);
    setAuthErrorMessage(null);
    setAuthOperation("loading");

    try {
      await signOut();
    } finally {
      if (mountedRef.current) {
        setAuthOperation("idle");
      }
    }
  }

  function renderModuleView() {
    if (activeView === "dashboard") {
      return <Dashboard onNavigate={(view) => setActiveView(view)} />;
    }

    if (activeView === "reminders") {
      return <NewReminder />;
    }

    if (activeView === "settings") {
      return <TelegramSettings />;
    }

    const view = navigationItems.find((item) => item.id === activeView);

    return (
      <section className="module-placeholder">
        <p className="eyebrow">Vista pendiente</p>
        <h2>{view?.label}</h2>
        <p>Este módulo todavía no está implementado en el frontend.</p>
      </section>
    );
  }

  return (
    <main className="app-shell">
      {authLoading ? (
        <section className="auth-screen" aria-live="polite">
          <p className="eyebrow">IKAROS</p>
          <h1>Cargando sesión</h1>
          <p>Comprobando el estado de autenticación.</p>
        </section>
      ) : session ? (
        <>
          <header className="app-header">
            <div>
              <p className="eyebrow">IKAROS</p>
              <h1>Área de trabajo</h1>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              disabled={authOperation === "loading"}
            >
              {authOperation === "loading" ? "Cerrando sesión..." : "Cerrar sesión"}
            </button>
          </header>
          <nav className="app-nav" aria-label="Navegación principal">
            {navigationItems.map((item) => (
              <button
                key={item.id}
                type="button"
                className={activeView === item.id ? "is-active" : undefined}
                aria-current={activeView === item.id ? "page" : undefined}
                onClick={() => setActiveView(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>
          <section className="app-content">
            <section className="auth-status" aria-live="polite">
              <p>Cliente Supabase: {configured ? "Configurado" : "No configurado"}</p>
              <p>Sesión: Sesión activa</p>
              {authError && <p role="alert">{authError}</p>}
            </section>
            <section className="technical-actions" aria-live="polite">
              <button
                type="button"
                onClick={verifyTokenWithBackend}
                disabled={tokenVerification.status === "loading"}
              >
                {tokenVerification.status === "loading"
                  ? "Verificando token..."
                  : "Verificar token con FastAPI"}
              </button>
              {tokenVerification.status === "success" && (
                <p role="status">Token aceptado por FastAPI.</p>
              )}
              {tokenVerification.status === "error" && (
                <p role="alert">{tokenVerification.message}</p>
              )}
            </section>
            {renderModuleView()}
          </section>
        </>
      ) : (
        <section className="auth-screen">
          <p className="eyebrow">IKAROS</p>
          <h1>Frontend listo</h1>
          <p>React + TypeScript + Vite está funcionando.</p>
          <section className="auth-status" aria-live="polite">
            <h2>Estado de Supabase Auth</h2>
            <p>Cliente: {configured ? "Configurado" : "No configurado"}</p>
            <p>Estado inicial: Cargado</p>
            <p>Sesión: Sin sesión</p>
            {authError && <p role="alert">{authError}</p>}
          </section>
          <section>
            <h2>{authMode === "login" ? "Iniciar sesión" : "Crear cuenta"}</h2>
            <form onSubmit={submitAuth}>
              {authMode === "register" && (
                <label>
                  Nombre completo
                  <input
                    type="text"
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
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  disabled={authOperation === "loading"}
                />
              </label>
              <label>
                Contraseña
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  disabled={authOperation === "loading"}
                />
              </label>
              <button type="submit" disabled={authOperation === "loading"}>
                {authOperation === "loading"
                  ? "Procesando..."
                  : authMode === "login"
                    ? "Iniciar sesión"
                    : "Registrarse"}
              </button>
            </form>
            <button
              type="button"
              onClick={() =>
                switchAuthMode(authMode === "login" ? "register" : "login")
              }
              disabled={authOperation === "loading"}
            >
              {authMode === "login" ? "Crear una cuenta" : "Ya tengo una cuenta"}
            </button>
            {authMessage && <p role="status">{authMessage}</p>}
            {authErrorMessage && <p role="alert">{authErrorMessage}</p>}
          </section>
        </section>
      )}
      <section className="health-panel" aria-live="polite">
        <button
          type="button"
          onClick={checkBackendHealth}
          disabled={health.status === "loading"}
        >
          {health.status === "loading"
            ? "Comprobando conexión..."
            : "Comprobar backend"}
        </button>
        {health.status === "success" && (
          <pre>{JSON.stringify(health.data, null, 2)}</pre>
        )}
        {health.status === "error" && <p role="alert">{health.message}</p>}
      </section>
    </main>
  );
}

export default App;
