import { useState } from "react";

import { apiDelete, apiPut } from "../../api/client";
import type { Task } from "../../api/models";
import { errorText, useApiList } from "../../api/useApiList";
import DeleteButton from "../../components/DeleteButton";
import { describeDueDate } from "../../lib/dates";
import TaskForm from "./TaskForm";

// Primero lo que vence antes; sin fecha, al final y de más nueva a más vieja.
function byDueDate(left: Task, right: Task): number {
  if (left.due_date && right.due_date) {
    return Date.parse(left.due_date) - Date.parse(right.due_date);
  }
  if (left.due_date || right.due_date) {
    return left.due_date ? -1 : 1;
  }
  return Date.parse(right.created_at) - Date.parse(left.created_at);
}

export default function Tasks() {
  const { items: tasks, error: loadError, reload } = useApiList<Task>("/tasks");
  // "new" abre el formulario vacío; un id abre la edición de esa tarea.
  const [editing, setEditing] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function change(id: string, action: () => Promise<unknown>) {
    setBusyId(id);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorText(cause, "No se pudo guardar el cambio."));
    }
    await reload();
    setBusyId(null);
  }

  function handleSaved() {
    setEditing(null);
    void reload();
  }

  function renderTask(task: Task) {
    if (editing === task.id) {
      return (
        <li key={task.id}>
          <TaskForm
            task={task}
            onSaved={handleSaved}
            onCancel={() => setEditing(null)}
          />
        </li>
      );
    }

    const completed = task.status === "completed";
    const due = describeDueDate(task.due_date);
    const busy = busyId !== null;

    return (
      <li key={task.id} className="row">
        <input
          type="checkbox"
          aria-label={`Completada: ${task.title}`}
          checked={completed}
          disabled={busy}
          onChange={() =>
            void change(task.id, () =>
              apiPut(`/tasks/${task.id}`, {
                status: completed ? "pending" : "completed",
              }),
            )
          }
        />
        <div className="row-text">
          <strong>{task.title}</strong>
          {task.description && <p className="muted">{task.description}</p>}
          {!completed && (
            <small className={due.late ? "is-late" : undefined}>{due.text}</small>
          )}
          {!completed && task.priority !== "medium" && (
            <small>
              {task.priority === "high" ? "Prioridad alta" : "Prioridad baja"}
            </small>
          )}
        </div>
        <div className="row-actions">
          {!completed && (
            <button
              type="button"
              className="button-quiet"
              disabled={busy}
              onClick={() => setEditing(task.id)}
            >
              Editar
            </button>
          )}
          <DeleteButton
            question="¿Borrar la tarea y sus recordatorios?"
            disabled={busy}
            onConfirm={() =>
              void change(task.id, () => apiDelete(`/tasks/${task.id}`))
            }
          />
        </div>
      </li>
    );
  }

  const pending = (tasks ?? [])
    .filter((task) => task.status === "pending")
    .sort(byDueDate);
  const completed = (tasks ?? []).filter((task) => task.status === "completed");

  return (
    <section className="page" aria-labelledby="tasks-title">
      <header className="page-header">
        <h1 id="tasks-title">Tareas</h1>
        {editing !== "new" && (
          <button
            type="button"
            className="button-primary"
            onClick={() => setEditing("new")}
          >
            Nueva tarea
          </button>
        )}
      </header>

      {editing === "new" && (
        <TaskForm onSaved={handleSaved} onCancel={() => setEditing(null)} />
      )}
      {(error ?? loadError) && (
        <p className="notice notice-error" role="alert">{error ?? loadError}</p>
      )}

      {tasks === null ? (
        !loadError && <p className="muted">Cargando tareas...</p>
      ) : (
        <>
          <section className="stack" aria-labelledby="pending-title">
            <h2 id="pending-title">Pendientes</h2>
            {pending.length === 0 ? (
              <p className="empty">No tienes tareas pendientes.</p>
            ) : (
              <ul className="rows">{pending.map(renderTask)}</ul>
            )}
          </section>
          {completed.length > 0 && (
            <section className="stack" aria-labelledby="completed-title">
              <h2 id="completed-title">Completadas</h2>
              <ul className="rows is-done">{completed.map(renderTask)}</ul>
            </section>
          )}
        </>
      )}
    </section>
  );
}
