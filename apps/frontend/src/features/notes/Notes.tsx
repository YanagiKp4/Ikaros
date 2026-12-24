import { useState } from "react";

import { apiDelete, apiPut } from "../../api/client";
import type { Note } from "../../api/models";
import { errorText, useApiList } from "../../api/useApiList";
import DeleteButton from "../../components/DeleteButton";
import { formatAgendaDay } from "../../lib/dates";
import { confirmLeaving } from "../../lib/unsaved";
import NoteForm from "./NoteForm";

// Quita tildes y mayúsculas para que "cafe" encuentre "Café".
function searchable(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

function matches(note: Note, search: string): boolean {
  const text = searchable(`${note.title} ${note.content}`);
  return searchable(search)
    .split(/\s+/)
    .every((word) => text.includes(word));
}

// Sin título, la primera línea del texto hace de título.
function headline(note: Note): { title: string; preview: string } {
  const content = note.content.trim();
  if (note.title) {
    return { title: note.title, preview: content };
  }

  const [firstLine, ...rest] = content.split("\n");
  return { title: firstLine, preview: rest.join("\n").trim() };
}

export default function Notes() {
  const { items: notes, error: loadError, reload } = useApiList<Note>("/notes");
  // "new" abre el formulario vacío; un id abre la edición de esa nota.
  const [editing, setEditing] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function change(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorText(cause, "No se pudo guardar el cambio."));
    }
    await reload();
    setBusy(false);
  }

  function open(id: string) {
    if (confirmLeaving()) {
      setEditing(id);
    }
  }

  function handleSaved() {
    setEditing(null);
    void reload();
  }

  function renderNote(note: Note) {
    if (editing === note.id) {
      return (
        <li key={note.id}>
          <NoteForm
            note={note}
            onSaved={handleSaved}
            onCancel={() => setEditing(null)}
          />
        </li>
      );
    }

    const { title, preview } = headline(note);

    return (
      <li key={note.id} className="row note-row">
        <div className="row-text">
          <button
            type="button"
            className="note-open"
            disabled={busy}
            onClick={() => open(note.id)}
          >
            {title}
          </button>
          {preview && <p className="muted note-preview">{preview}</p>}
          <small>
            <time dateTime={note.updated_at}>
              {formatAgendaDay(note.updated_at)}
            </time>
          </small>
        </div>
        <div className="row-actions">
          <button
            type="button"
            className="button-quiet"
            disabled={busy}
            onClick={() => open(note.id)}
          >
            Editar
          </button>
          <button
            type="button"
            className="button-quiet"
            disabled={busy}
            onClick={() =>
              void change(() =>
                apiPut(`/notes/${note.id}`, { pinned: !note.pinned }),
              )
            }
          >
            {note.pinned ? "Dejar de fijar" : "Fijar"}
          </button>
          <DeleteButton
            question="¿Borrar la nota?"
            disabled={busy}
            onConfirm={() => void change(() => apiDelete(`/notes/${note.id}`))}
          />
        </div>
      </li>
    );
  }

  // La nota abierta se queda a la vista aunque no coincida con la búsqueda.
  const found = (notes ?? []).filter(
    (note) => note.id === editing || matches(note, search),
  );
  const pinned = found.filter((note) => note.pinned);
  const others = found.filter((note) => !note.pinned);

  return (
    <section className="page" aria-labelledby="notes-title">
      <header className="page-header">
        <h1 id="notes-title">Notas</h1>
        {editing !== "new" && (
          <button
            type="button"
            className="button-primary"
            onClick={() => open("new")}
          >
            Nueva nota
          </button>
        )}
      </header>

      {editing === "new" && (
        <NoteForm onSaved={handleSaved} onCancel={() => setEditing(null)} />
      )}
      {(error ?? loadError) && (
        <p className="notice notice-error" role="alert">{error ?? loadError}</p>
      )}

      {notes === null ? (
        !loadError && <p className="muted">Cargando notas...</p>
      ) : notes.length === 0 ? (
        editing !== "new" && (
          <p className="empty">
            Todavía no tienes notas. Guarda aquí lo que no quieras olvidar.
          </p>
        )
      ) : (
        <>
          <input
            type="search"
            aria-label="Buscar en tus notas"
            placeholder="Buscar en tus notas"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          {found.length === 0 && (
            <p className="empty" role="status">
              Ninguna nota contiene «{search.trim()}».
            </p>
          )}
          {pinned.length > 0 && (
            <section className="stack" aria-labelledby="pinned-title">
              <h2 id="pinned-title">Fijadas</h2>
              <ul className="rows">{pinned.map(renderNote)}</ul>
            </section>
          )}
          {others.length > 0 && (
            <section className="stack" aria-labelledby="others-title">
              <h2 id="others-title">{pinned.length > 0 ? "Otras" : "Recientes"}</h2>
              <ul className="rows">{others.map(renderNote)}</ul>
            </section>
          )}
        </>
      )}
    </section>
  );
}
