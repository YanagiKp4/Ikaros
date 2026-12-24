import { useState, type FormEvent } from "react";

import { apiPost, apiPut } from "../../api/client";
import type { Task, TaskPriority } from "../../api/models";
import { errorText } from "../../api/useApiList";
import { fromLocalInput, toLocalInput } from "../../lib/dates";

type TaskFormProps = {
  task?: Task;
  onSaved: () => void;
  onCancel: () => void;
};

export default function TaskForm({ task, onSaved, onCancel }: TaskFormProps) {
  const [title, setTitle] = useState(task?.title ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [dueDate, setDueDate] = useState(toLocalInput(task?.due_date ?? null));
  const [priority, setPriority] = useState<TaskPriority>(
    task?.priority ?? "medium",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const cleanTitle = title.trim();
    if (cleanTitle.length < 3) {
      setError("El título debe tener al menos 3 letras.");
      return;
    }

    setBusy(true);
    setError(null);

    const body = {
      title: cleanTitle,
      description: description.trim() || null,
      due_date: dueDate ? fromLocalInput(dueDate) : null,
      priority,
    };

    try {
      if (task) {
        await apiPut(`/tasks/${task.id}`, body);
      } else {
        await apiPost("/tasks", body);
      }
      onSaved();
    } catch (cause) {
      setError(errorText(cause, "No se pudo guardar la tarea."));
      setBusy(false);
    }
  }

  return (
    <form
      className="form form-panel"
      aria-label={task ? "Editar tarea" : "Nueva tarea"}
      onSubmit={handleSubmit}
    >
      <label>
        Título
        <input
          required
          autoFocus
          maxLength={100}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
      </label>
      <label>
        Detalles (opcional)
        <textarea
          rows={2}
          maxLength={500}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </label>
      <div className="form-row">
        <label>
          Vence (opcional)
          <input
            type="datetime-local"
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
          />
        </label>
        <label>
          Prioridad
          <select
            value={priority}
            onChange={(event) => setPriority(event.target.value as TaskPriority)}
          >
            <option value="high">Alta</option>
            <option value="medium">Media</option>
            <option value="low">Baja</option>
          </select>
        </label>
      </div>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="button-primary" disabled={busy}>
          {busy ? "Guardando..." : task ? "Guardar cambios" : "Crear tarea"}
        </button>
        <button type="button" className="button-quiet" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
