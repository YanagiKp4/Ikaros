import { useState, type FormEvent } from "react";

import { apiPost, apiPut } from "../../api/client";
import type { Note } from "../../api/models";
import { errorText } from "../../api/useApiList";
import { confirmLeaving, useUnsavedChanges } from "../../lib/unsaved";

type NoteFormProps = {
  note?: Note;
  onSaved: () => void;
  onCancel: () => void;
};

export default function NoteForm({ note, onSaved, onCancel }: NoteFormProps) {
  const [title, setTitle] = useState(note?.title ?? "");
  const [content, setContent] = useState(note?.content ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useUnsavedChanges(
    title !== (note?.title ?? "") || content !== (note?.content ?? ""),
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const body = { title: title.trim(), content: content.trimEnd() };
    if (!body.title && !body.content) {
      setError("Escribe un título o un texto.");
      return;
    }

    setBusy(true);
    setError(null);

    try {
      if (note) {
        await apiPut(`/notes/${note.id}`, body);
      } else {
        await apiPost("/notes", body);
      }
      onSaved();
    } catch (cause) {
      setError(errorText(cause, "No se pudo guardar la nota."));
      setBusy(false);
    }
  }

  return (
    <form
      className="form form-panel"
      aria-label={note ? "Editar nota" : "Nueva nota"}
      onSubmit={handleSubmit}
    >
      <label>
        Título (opcional)
        <input
          maxLength={100}
          disabled={busy}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
      </label>
      <label>
        Nota
        <textarea
          autoFocus
          className="note-editor"
          maxLength={20000}
          disabled={busy}
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
      </label>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="button-primary" disabled={busy}>
          {busy ? "Guardando..." : note ? "Guardar cambios" : "Guardar nota"}
        </button>
        <button
          type="button"
          className="button-quiet"
          disabled={busy}
          onClick={() => {
            if (confirmLeaving()) {
              onCancel();
            }
          }}
        >
          Cancelar
        </button>
      </div>
    </form>
  );
}
