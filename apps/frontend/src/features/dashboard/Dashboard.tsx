import { useEffect, useRef, useState } from "react";

import { ApiError } from "../../api/errors";
import { apiGet } from "../../api/client";
import { formatChannel, type Reminder, type Task } from "../../api/models";
import DayReactor from "../../components/DayReactor";
import {
  describeDueDate,
  formatAgendaDay,
  formatDay,
  formatTime,
  isSameDay,
} from "../../lib/dates";

type DashboardProps = {
  onNavigate: (view: "tasks" | "reminders") => void;
};

function safeLoadError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }

  return "No se pudieron cargar los datos.";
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

  const todayReminders = upcomingReminders
    .filter((reminder) => isSameDay(new Date(reminder.remind_at), new Date()))
    .map((reminder) => ({
      id: reminder.id,
      title: taskTitles.get(reminder.task_id) ?? "Recordatorio",
      at: new Date(reminder.remind_at),
    }));

  function describeToday(): string {
    if (remindersError) {
      return "No se pudieron cargar tus recordatorios.";
    }
    if (reminders === null) {
      return "Cargando tu día...";
    }
    if (todayReminders.length === 0) {
      return "No te queda ningún recordatorio para hoy.";
    }
    return todayReminders.length === 1
      ? "Te queda un recordatorio para hoy."
      : `Te quedan ${todayReminders.length} recordatorios para hoy.`;
  }

  return (
    <section className="page" aria-labelledby="dashboard-title">
      <header className="page-header">
        <div>
          <h1 id="dashboard-title">{formatDay(new Date())}</h1>
          <p className="muted">{describeToday()}</p>
        </div>
        <div className="actions">
          <button
            type="button"
            className="button-quiet"
            onClick={() => void loadDashboard()}
            disabled={loading || refreshing}
          >
            {refreshing ? "Actualizando..." : "Actualizar"}
          </button>
          <button
            type="button"
            className="button-primary"
            onClick={() => onNavigate("reminders")}
          >
            Nuevo recordatorio
          </button>
        </div>
      </header>

      <DayReactor marks={todayReminders} />

      {loading ? (
        <p className="muted" aria-live="polite">Cargando datos...</p>
      ) : (
        <div className="dashboard-columns">
          <section aria-labelledby="upcoming-reminders-title">
            <h2 id="upcoming-reminders-title">Próximos recordatorios</h2>
            {remindersError ? (
              <p className="notice notice-error" role="alert">{remindersError}</p>
            ) : upcomingReminders.length === 0 ? (
              <p className="empty">
                Nada programado. Crea un recordatorio y te avisaremos a su hora.
              </p>
            ) : (
              <ul className="agenda">
                {upcomingReminders.map((reminder) => (
                  <li key={reminder.id}>
                    <time dateTime={reminder.remind_at}>
                      <span>{formatTime(reminder.remind_at)}</span>
                      <small>{formatAgendaDay(reminder.remind_at)}</small>
                    </time>
                    <div>
                      <strong>
                        {taskTitles.get(reminder.task_id) ?? "Recordatorio"}
                      </strong>
                      <small>{formatChannel(reminder.channel)}</small>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="pending-tasks-title">
            <h2 id="pending-tasks-title">Tareas pendientes</h2>
            {tasksError ? (
              <p className="notice notice-error" role="alert">{tasksError}</p>
            ) : (
              <>
                {pendingTasks.length === 0 ? (
                  <p className="empty">No tienes tareas pendientes.</p>
                ) : (
                  <ul className="task-list">
                    {pendingTasks.map((task) => {
                      const due = describeDueDate(task.due_date);
                      return (
                        <li key={task.id}>
                          <strong>{task.title}</strong>
                          <small className={due.late ? "is-late" : undefined}>
                            {due.text}
                          </small>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {tasks !== null && tasks.length > 0 && (
                  <p className="tally">
                    {pendingTasks.length}{" "}
                    {pendingTasks.length === 1 ? "pendiente" : "pendientes"} y{" "}
                    {completedTasks.length}{" "}
                    {completedTasks.length === 1 ? "completada" : "completadas"}
                  </p>
                )}
                <div className="actions">
                  <button type="button" onClick={() => onNavigate("tasks")}>
                    Ver tareas
                  </button>
                </div>
              </>
            )}
          </section>
        </div>
      )}
    </section>
  );
}
