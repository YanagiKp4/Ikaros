import { useEffect, useRef, useState } from "react";

import { ApiError } from "../../api/errors";
import { apiGet } from "../../api/client";

type Task = {
  id: string;
  title: string;
  status: "pending" | "completed" | string;
  due_date: string | null;
};

type Reminder = {
  id: string;
  task_id: string;
  remind_at: string;
  status: "pending" | "processing" | "sent" | "failed" | "cancelled" | string;
  channel: "in_app" | "email" | "whatsapp" | "push" | "telegram" | string;
};

type DashboardProps = {
  onNavigate: (view: "tasks" | "reminders") => void;
};

function safeLoadError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }

  return "No se pudieron cargar los datos del Dashboard.";
}

function formatDate(value: string | null): string | null {
  if (!value) {
    return null;
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Fecha no disponible";
  }

  return new Intl.DateTimeFormat("es-ES", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatChannel(channel: Reminder["channel"]): string {
  const labels: Record<string, string> = {
    in_app: "En la aplicación",
    email: "Email",
    whatsapp: "WhatsApp",
    push: "Push",
    telegram: "Telegram",
  };

  return labels[channel] ?? channel;
}

export default function Dashboard({ onNavigate }: DashboardProps) {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [reminders, setReminders] = useState<Reminder[] | null>(null);
  const [tasksError, setTasksError] = useState<string | null>(null);
  const [remindersError, setRemindersError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const mountedRef = useRef(false);
  const requestIdRef = useRef(0);
  const requestRef = useRef<AbortController | null>(null);

  async function loadDashboard() {
    requestRef.current?.abort();

    const controller = new AbortController();
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;

    requestRef.current = controller;
    setLoading(tasks === null && reminders === null);
    setRefreshing(true);
    setTasksError(null);
    setRemindersError(null);

    const [tasksResult, remindersResult] = await Promise.allSettled([
      apiGet<Task[]>("/tasks", { signal: controller.signal }),
      apiGet<Reminder[]>("/reminders", { signal: controller.signal }),
    ]);

    if (
      !mountedRef.current ||
      controller.signal.aborted ||
      requestId !== requestIdRef.current
    ) {
      return;
    }

    if (tasksResult.status === "fulfilled") {
      setTasks(tasksResult.value ?? []);
    } else {
      setTasksError(safeLoadError(tasksResult.reason));
    }

    if (remindersResult.status === "fulfilled") {
      setReminders(remindersResult.value ?? []);
    } else {
      setRemindersError(safeLoadError(remindersResult.reason));
    }

    setLoading(false);
    setRefreshing(false);
  }

  useEffect(() => {
    mountedRef.current = true;
    void loadDashboard();

    return () => {
      mountedRef.current = false;
      requestRef.current?.abort();
    };
  }, []);

  const pendingTasks = tasks?.filter((task) => task.status === "pending") ?? [];
  const completedTasks = tasks?.filter((task) => task.status === "completed") ?? [];
  const now = Date.now();
  const upcomingReminders = (reminders ?? [])
    .filter((reminder) => {
      const remindAt = new Date(reminder.remind_at).getTime();
      return reminder.status === "pending" && remindAt > now;
    })
    .sort(
      (left, right) =>
        new Date(left.remind_at).getTime() - new Date(right.remind_at).getTime(),
    );
  const taskTitles = new Map((tasks ?? []).map((task) => [task.id, task.title]));

  return (
    <section className="dashboard" aria-labelledby="dashboard-title">
      <header className="dashboard-header">
        <div>
          <p className="eyebrow">Módulo principal</p>
          <h2 id="dashboard-title">Dashboard</h2>
          <p>Resumen de tus tareas y próximos recordatorios.</p>
        </div>
        <button
          type="button"
          onClick={() => void loadDashboard()}
          disabled={loading || refreshing}
        >
          {refreshing ? "Actualizando..." : "Actualizar"}
        </button>
      </header>

      {tasksError && remindersError && (
        <p className="dashboard-error" role="alert">
          No se pudieron cargar los datos del Dashboard.
        </p>
      )}

      {loading ? (
        <p aria-live="polite">Cargando datos del Dashboard...</p>
      ) : (
        <>
          <section className="dashboard-section" aria-labelledby="task-summary-title">
            <h3 id="task-summary-title">Resumen de tareas</h3>
            {tasksError ? (
              <p className="dashboard-error" role="alert">{tasksError}</p>
            ) : (
              <div className="dashboard-summary">
                <p>
                  Pendientes: <strong>{pendingTasks.length}</strong>
                </p>
                <p>
                  Completadas: <strong>{completedTasks.length}</strong>
                </p>
              </div>
            )}
          </section>

          <section className="dashboard-section" aria-labelledby="upcoming-reminders-title">
            <h3 id="upcoming-reminders-title">Próximos recordatorios</h3>
            {remindersError ? (
              <p className="dashboard-error" role="alert">{remindersError}</p>
            ) : upcomingReminders.length === 0 ? (
              <p>No hay próximos recordatorios pendientes.</p>
            ) : (
              <ul className="dashboard-list">
                {upcomingReminders.map((reminder) => (
                  <li key={reminder.id}>
                    <strong>
                      {taskTitles.get(reminder.task_id) ?? "Recordatorio"}
                    </strong>
                    <span>{formatDate(reminder.remind_at)}</span>
                    <span>
                      {formatChannel(reminder.channel)} · {reminder.status}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="dashboard-section" aria-labelledby="pending-tasks-title">
            <h3 id="pending-tasks-title">Tareas pendientes</h3>
            {tasksError ? (
              <p className="dashboard-error" role="alert">{tasksError}</p>
            ) : pendingTasks.length === 0 ? (
              <p>No hay tareas pendientes.</p>
            ) : (
              <ul className="dashboard-list">
                {pendingTasks.map((task) => (
                  <li key={task.id}>
                    <strong>{task.title}</strong>
                    <span>
                      {formatDate(task.due_date) ?? "Sin fecha de vencimiento"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="dashboard-section" aria-labelledby="quick-access-title">
            <h3 id="quick-access-title">Accesos rápidos</h3>
            <div className="dashboard-actions">
              <button type="button" onClick={() => onNavigate("tasks")}>
                Ver tareas
              </button>
              <button type="button" onClick={() => onNavigate("reminders")}>
                Ver recordatorios
              </button>
            </div>
          </section>
        </>
      )}
    </section>
  );
}
