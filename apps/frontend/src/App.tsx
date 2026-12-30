import { useEffect, useRef, useState } from "react";

import { useAuth } from "./auth/AuthProvider";
import Brand from "./components/Brand";
import Assistant from "./features/assistant/Assistant";
import AuthScreen from "./features/auth/AuthScreen";
import ResetPassword from "./features/auth/ResetPassword";
import Dashboard from "./features/dashboard/Dashboard";
import Files from "./features/files/Files";
import Notes from "./features/notes/Notes";
import PcView from "./features/pc/PcView";
import Reminders from "./features/reminders/Reminders";
import ConnectionCheck from "./features/settings/ConnectionCheck";
import GoogleSettings from "./features/settings/GoogleSettings";
import PcSettings from "./features/settings/PcSettings";
import TelegramSettings from "./features/settings/TelegramSettings";
import VoiceSettings from "./features/settings/VoiceSettings";
import Tasks from "./features/tasks/Tasks";
import { returnedFromGoogle } from "./lib/google";
import { insidePcProgram } from "./lib/pc";
import { confirmLeaving } from "./lib/unsaved";

type AppView =
  | "dashboard"
  | "tasks"
  | "reminders"
  | "notes"
  | "files"
  | "assistant"
  | "settings";

const navigationItems: { id: AppView; label: string }[] = [
  { id: "dashboard", label: "Inicio" },
  { id: "assistant", label: "Asistente" },
  { id: "tasks", label: "Tareas" },
  { id: "reminders", label: "Recordatorios" },
  { id: "notes", label: "Notas" },
  { id: "files", label: "Archivos" },
  { id: "settings", label: "Configuración" },
];

function App() {
  const { loading: authLoading, session, user, recovering, signOut } = useAuth();
  const [activeView, setActiveView] = useState<AppView>(
    returnedFromGoogle ? "settings" : "dashboard",
  );
  const [signingOut, setSigningOut] = useState(false);
  const mountedRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!authLoading && !session) {
      setActiveView("dashboard");
    }
  }, [authLoading, session]);

  function navigate(view: AppView) {
    if (confirmLeaving()) {
      setActiveView(view);
    }
  }

  async function handleSignOut() {
    if (!confirmLeaving()) {
      return;
    }

    setSigningOut(true);

    try {
      await signOut();
    } finally {
      if (mountedRef.current) {
        setSigningOut(false);
      }
    }
  }

  function renderModuleView() {
    if (activeView === "dashboard") {
      return <Dashboard onNavigate={(view) => setActiveView(view)} />;
    }

    if (activeView === "assistant") {
      return <Assistant />;
    }

    if (activeView === "tasks") {
      return <Tasks />;
    }

    if (activeView === "reminders") {
      return <Reminders />;
    }

    if (activeView === "notes") {
      return <Notes />;
    }

    if (activeView === "files") {
      return <Files />;
    }

    return (
      <section className="page" aria-labelledby="settings-title">
        <header className="page-header">
          <h1 id="settings-title">Configuración</h1>
        </header>
        <VoiceSettings />
        <PcSettings />
        <TelegramSettings />
        <GoogleSettings />
        <ConnectionCheck />
      </section>
    );
  }

  if (authLoading) {
    return (
      <main className="app-loading" aria-live="polite">
        <Brand />
        <p className="muted">Abriendo tu sesión...</p>
      </main>
    );
  }

  if (!session) {
    return <AuthScreen />;
  }

  if (recovering) {
    return <ResetPassword />;
  }

  if (insidePcProgram) {
    return <PcView onSignOut={() => void handleSignOut()} />;
  }

  return (
    <div className="app-shell">
      <header className="app-bar">
        <Brand />
        <nav className="app-nav" aria-label="Navegación principal">
          {navigationItems.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-current={activeView === item.id ? "page" : undefined}
              onClick={() => navigate(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <button
          type="button"
          className="button-quiet"
          title={user?.email}
          onClick={handleSignOut}
          disabled={signingOut}
        >
          {signingOut ? "Cerrando sesión..." : "Cerrar sesión"}
        </button>
      </header>
      <main className="app-content">{renderModuleView()}</main>
    </div>
  );
}

export default App;
