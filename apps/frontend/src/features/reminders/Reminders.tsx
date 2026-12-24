import { useState, type FormEvent } from "react";

import { apiDelete, apiPost, apiPut } from "../../api/client";
import { ApiError } from "../../api/errors";
import {
  formatChannel,
  repeatLabels,
  type Reminder,
  type Task,
} from "../../api/models";
import { errorText, useApiList } from "../../api/useApiList";
import DeleteButton from "../../components/DeleteButton";
import {
  formatAgendaDay,
  formatTime,
  fromLocalInput,
  toLocalInput,
} from "../../lib/dates";
import NewReminder from "./NewReminder";
import RepeatSelect, { repeatFields, type RepeatValue } from "./RepeatSelect";

const statusLabels: Record<Reminder["status"], string> = {
  pending: "Programado",
  processing: "Enviando",
  sent: "Enviado",
  failed: "No se pudo enviar",
  cancelled: "Cancelado",
};

function isActive(reminder: Reminder): boolean {
  return reminder.status === "pending" || reminder.status === "processing";
}

export default function Reminders() {
  const reminders = useApiList<Reminder>("/reminders");
  const tasks = useApiList<Task>("/tasks");
  const [editing, setEditing] = useState<string | null>(null);
  const [newTime, setNewTime] = useState("");
  const [newRepeat, setNewRepeat] = useState<RepeatValue>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const titles = new Map((tasks.items ?? []).map((task) => [task.id, task.title]));

  async function change(
    action: () => Promise<unknown>,
    messages: Partial<Record<ApiError["kind"], string>> = {},
  ): Promise<boolean> {
    let saved = true;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      saved = false;
      setError(
        (cause instanceof ApiError && messages[cause.kind]) ||
          errorText(cause, "No se pudo guardar el cambio."),
      );
    }
    await reminders.reload();
    setBusy(false);
    return saved;
  }

  async function saveTime(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const saved = await change(
      () =>
        apiPut(`/reminders/${id}`, {
          remind_at: fromLocalInput(newTime),
          ...repeatFields(newRepeat),
        }),
      {
        not_found: "Ese recordatorio ya no se puede cambiar.",
        conflict: "Ya tienes ese mismo recordatorio a esa hora.",
      },
    );
    if (saved) {
      setEditing(null);
    }
  }

  function renderReminder(reminder: Reminder) {
    const failed = reminder.status === "failed";

    return (
      <li key={reminder.id} className="row">
        <time className="row-time" dateTime={reminder.remind_at}>
          <span>{formatTime(reminder.remind_at)}</span>
          <small>{formatAgendaDay(reminder.remind_at)}</small>
        </time>
        <div className="row-text">
          <strong>{titles.get(reminder.task_id) ?? "Recordatorio"}</strong>
          <small className={failed ? "is-late" : undefined}>
            {statusLabels[reminder.status] ?? reminder.status}
          </small>
          <small>
            {reminder.repeat && `${repeatLabels[reminder.repeat]} · `}
            {formatChannel(reminder.channel)}
          </small>
        </div>
        {editing === reminder.id ? (
          <form
            className="row-edit"
            onSubmit={(event) => void saveTime(event, reminder.id)}
          >
            <input
              required
              autoFocus
              type="datetime-local"
              aria-label="Nueva fecha y hora"
              min={toLocalInput(new Date())}
              value={newTime}
              onChange={(event) => setNewTime(event.target.value)}
            />
            <RepeatSelect
              aria-label="Repetir"
              value={newRepeat}
              onChange={setNewRepeat}
            />
            <button type="submit" className="button-primary" disabled={busy}>
              Guardar
            </button>
            <button
              type="button"
              className="button-quiet"
              onClick={() => setEditing(null)}
            >
              Volver
            </button>
          </form>
        ) : (
          <div className="row-actions">
            {reminder.status === "pending" && (
              <button
                type="button"
                className="button-quiet"
                disabled={busy}
                onClick={() => {
                  setNewTime(toLocalInput(reminder.remind_at));
                  setNewRepeat(reminder.repeat ?? "");
                  setEditing(reminder.id);
                }}
              >
                Cambiar
              </button>
            )}
            {isActive(reminder) && (
              <button
                type="button"
                className="button-quiet"
                disabled={busy}
                onClick={() =>
                  void change(
                    () => apiPost(`/reminders/${reminder.id}/cancel`),
                    { conflict: "Ya se está enviando y no se puede cancelar." },
                  )
                }
              >
                {reminder.repeat ? "Dejar de repetir" : "Cancelar"}
              </button>
            )}
            {reminder.status !== "processing" && (
              <DeleteButton
                question="¿Borrar el recordatorio?"
                disabled={busy}
                onConfirm={() =>
                  void change(() => apiDelete(`/reminders/${reminder.id}`))
                }
              />
            )}
          </div>
        )}
      </li>
    );
  }

  const byTime = [...(reminders.items ?? [])].sort(
    (left, right) => Date.parse(left.remind_at) - Date.parse(right.remind_at),
  );
  const active = byTime.filter(isActive);
  const past = byTime.filter((reminder) => !isActive(reminder)).reverse();
  const shownError = error ?? reminders.error;

  return (
    <section className="page" aria-labelledby="reminders-title">
      <header className="page-header">
        <h1 id="reminders-title">Recordatorios</h1>
        <button
          type="button"
          className="button-quiet"
          onClick={() => {
            void reminders.reload();
            void tasks.reload();
          }}
        >
          Actualizar
        </button>
      </header>
      <div className="reminders-columns">
        <NewReminder
          onCreated={() => {
            void reminders.reload();
            void tasks.reload();
          }}
        />
        <div className="reminders-lists">
          {shownError && (
            <p className="notice notice-error" role="alert">{shownError}</p>
          )}
          {reminders.items === null ? (
            !reminders.error && <p className="muted">Cargando recordatorios...</p>
          ) : (
            <>
              <section className="stack" aria-labelledby="active-title">
                <h2 id="active-title">Programados</h2>
                {active.length === 0 ? (
                  <p className="empty">No tienes recordatorios programados.</p>
                ) : (
                  <ul className="rows">{active.map(renderReminder)}</ul>
                )}
              </section>
              {past.length > 0 && (
                <section className="stack" aria-labelledby="past-title">
                  <h2 id="past-title">Historial</h2>
                  <ul className="rows">{past.map(renderReminder)}</ul>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
