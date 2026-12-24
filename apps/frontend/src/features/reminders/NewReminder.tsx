import { useState, type FormEvent } from "react";

import { apiPost } from "../../api/client";
import { ApiError } from "../../api/errors";
import { fromLocalInput, toLocalInput } from "../../lib/dates";
import RepeatSelect, { repeatFields, type RepeatValue } from "./RepeatSelect";

type NewReminderProps = { onCreated: () => void };

export default function NewReminder({ onCreated }: NewReminderProps) {
  const [title, setTitle] = useState("");
  const [remindAt, setRemindAt] = useState("");
  const [repeat, setRepeat] = useState<RepeatValue>("");
  const [channel, setChannel] = useState("telegram");
  const [taskId, setTaskId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    setError(null);

    try {
      // Si el recordatorio falla, el siguiente intento reutiliza la tarea.
      let id = taskId;
      if (!id) {
        const task = await apiPost<{ id: string }>("/tasks", { title });
        if (!task) {
          throw new Error("La API no devolvió la tarea creada.");
        }
        id = task.id;
        setTaskId(id);
      }
      await apiPost(`/tasks/${id}/reminders`, {
        remind_at: fromLocalInput(remindAt),
        channel,
        ...repeatFields(repeat),
      });
      setTaskId(null);
      setTitle("");
      setRemindAt("");
      setRepeat("");
      setMessage("Recordatorio creado.");
      onCreated();
    } catch (cause) {
      if (cause instanceof ApiError && cause.kind === "conflict") {
        setError("Primero vincula tu cuenta de Telegram en Configuración.");
      } else {
        setError(
          cause instanceof ApiError
            ? cause.message
            : "No se pudo crear el recordatorio.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="stack" aria-labelledby="new-reminder-title">
      <h2 id="new-reminder-title">Nuevo recordatorio</h2>
      <form className="form" onSubmit={handleSubmit}>
        <label>
          Qué debo recordarte
          <input
            required
            minLength={3}
            maxLength={100}
            value={title}
            onChange={(event) => {
              setTitle(event.target.value);
              setTaskId(null);
            }}
          />
        </label>
        <label>
          Cuándo
          <input
            required
            type="datetime-local"
            min={toLocalInput(new Date())}
            value={remindAt}
            onChange={(event) => setRemindAt(event.target.value)}
          />
        </label>
        <label>
          Repetir
          <RepeatSelect value={repeat} onChange={setRepeat} />
        </label>
        <label>
          Dónde
          <select
            value={channel}
            onChange={(event) => setChannel(event.target.value)}
          >
            <option value="telegram">Telegram</option>
            <option value="in_app">En la aplicación</option>
          </select>
        </label>
        <button type="submit" className="button-primary" disabled={busy}>
          {busy ? "Creando..." : "Crear recordatorio"}
        </button>
      </form>
      {message && <p className="notice" role="status">{message}</p>}
      {error && <p className="notice notice-error" role="alert">{error}</p>}
    </section>
  );
}
