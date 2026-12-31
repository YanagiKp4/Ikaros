import { useEffect, useRef, useState, type FormEvent } from "react";

import { apiDelete, apiGet, apiPost, apiUpload } from "../../api/client";
import { ApiError } from "../../api/errors";
import type { AssistantMessage } from "../../api/models";
import { errorText } from "../../api/useApiList";
import DeleteButton from "../../components/DeleteButton";
import { formatSize, MAX_FILE_BYTES } from "../../lib/files";
import VoiceOrb from "./VoiceOrb";

const examples = [
  "Recuérdame pagar la luz cada día 5 a las 9",
  "Anota que la clave del wifi es girasol22",
  "¿Qué tengo pendiente?",
  "¿Cuál es la clave del wifi?",
];

export function sendError(cause: unknown): string {
  if (cause instanceof ApiError) {
    if (cause.status === 429) {
      return "Se acabó el uso gratuito del asistente. Se recupera unas 24 horas después de gastarlo.";
    }
    if (cause.status === 503) {
      return "El asistente todavía no está activado en el servidor.";
    }
    if (cause.status === 504) {
      return "El asistente no respondió. Envíalo otra vez en un momento.";
    }
  }
  return errorText(cause, "No se pudo enviar el mensaje.");
}

// Si falla el asistente, y no la subida, el archivo ya está en Archivos.
function wasFileSaved(cause: unknown): boolean {
  return cause instanceof ApiError && [429, 503, 504].includes(cause.status);
}

function fileError(cause: unknown): string {
  if (wasFileSaved(cause)) {
    return `${sendError(cause)} El archivo quedó guardado en Archivos.`;
  }
  if (cause instanceof ApiError && cause.status === 507) {
    return "El archivo no cabe en el espacio que queda. Borra alguno en Archivos.";
  }
  return errorText(cause, "No se pudo enviar el archivo.");
}

export default function Assistant() {
  const [messages, setMessages] = useState<AssistantMessage[] | null>(null);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  // El mensaje que espera respuesta se muestra antes de quedar guardado.
  const [sending, setSending] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const uploadRef = useRef<AbortController | null>(null);

  useEffect(() => () => uploadRef.current?.abort(), []);

  useEffect(() => {
    const controller = new AbortController();
    apiGet<AssistantMessage[]>("/assistant/messages", {
      signal: controller.signal,
    })
      .then((result) => setMessages(result ?? []))
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(errorText(cause, "No se pudo cargar la conversación."));
        }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (messages?.length || sending) {
      endRef.current?.scrollIntoView({ block: "end" });
    }
  }, [messages?.length, sending]);

  function keepUnsent(content: string) {
    setText((draft) => draft || content);
  }

  // Devuelve la respuesta, para leerla en voz alta si el pedido fue hablado.
  async function send(value: string): Promise<string | null> {
    const content = value.trim();
    if ((!content && !file) || sending || messages === null) {
      keepUnsent(content);
      return null;
    }

    let answer: string | null = null;
    const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    setSending(file ? `📎 ${file.name}\n${content}`.trim() : content);
    // Un pedido hablado no borra lo que se estaba escribiendo.
    setText((draft) => (draft.trim() === content ? "" : draft));
    setFile(null);
    setError(null);
    try {
      const added = file
        ? await sendFile(file, content, timeZone)
        : await apiPost<AssistantMessage[]>("/assistant/messages", {
            text: content,
            time_zone: timeZone,
          });
      setMessages((current) => [...(current ?? []), ...(added ?? [])]);
      answer =
        added?.find((message) => message.role === "assistant")?.content ?? null;
    } catch (cause) {
      setError(file ? fileError(cause) : sendError(cause));
      keepUnsent(content);
      // Volver a enviarlo lo guardaría dos veces.
      setFile(wasFileSaved(cause) ? null : file);
    }
    setSending(null);
    return answer;
  }

  function sendFile(attached: File, content: string, timeZone: string) {
    const controller = new AbortController();
    uploadRef.current = controller;
    const query = new URLSearchParams({
      name: attached.name,
      text: content,
      time_zone: timeZone,
    });
    return apiUpload<AssistantMessage[]>(
      `/assistant/messages/file?${query}`,
      attached,
      () => {},
      controller.signal,
    );
  }

  function attach(attached: File | undefined) {
    if (!attached) {
      return;
    }
    if (attached.size === 0 || attached.size > MAX_FILE_BYTES) {
      setError(`El archivo está vacío o supera los ${formatSize(MAX_FILE_BYTES)}.`);
      return;
    }
    setError(null);
    setFile(attached);
  }

  async function change(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorText(cause, fallback));
    }
    setBusy(false);
  }

  async function undo(id: string) {
    const updated = await apiPost<AssistantMessage>(
      `/assistant/messages/${id}/undo`,
    );
    if (updated) {
      setMessages((current) =>
        (current ?? []).map((message) => (message.id === id ? updated : message)),
      );
    }
  }

  async function clear() {
    await apiDelete("/assistant/messages");
    setMessages([]);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void send(text);
  }

  return (
    <section className="page" aria-labelledby="assistant-title">
      <header className="page-header">
        <div>
          <h1 id="assistant-title">Asistente</h1>
          <p className="muted">
            Háblale o escríbele. Pídele tareas, recordatorios o notas, pregúntale
            por algo que guardaste o envíale un audio, una foto o un documento. También responde en
            Telegram.
          </p>
        </div>
        {messages !== null && messages.length > 0 && (
          <DeleteButton
            question="¿Borrar la conversación?"
            disabled={busy || sending !== null}
            onConfirm={() =>
              void change(clear, "No se pudo borrar la conversación.")
            }
          />
        )}
      </header>

      <div className="chat">
        {messages === null && !error && (
          <p className="muted">Cargando conversación...</p>
        )}
        {messages?.length === 0 && !sending && (
          <div className="stack">
            <p className="empty">Prueba con uno de estos pedidos:</p>
            <div className="actions">
              {examples.map((example) => (
                <button key={example} type="button" onClick={() => setText(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}
        <ul className="chat-log" role="log" aria-label="Conversación">
          {messages?.map((message) => (
            <li
              key={message.id}
              className={
                message.role === "user"
                  ? "is-mine"
                  : message.undone
                    ? "is-undone"
                    : undefined
              }
            >
              <p className="chat-text">{message.content}</p>
              {message.can_undo && (
                <button
                  type="button"
                  className="button-quiet"
                  disabled={busy || sending !== null}
                  onClick={() =>
                    void change(() => undo(message.id), "No se pudo deshacer.")
                  }
                >
                  Deshacer
                </button>
              )}
              {message.undone && <small>Deshecho</small>}
            </li>
          ))}
          {sending && (
            <>
              <li className="is-mine">
                <p className="chat-text">{sending}</p>
              </li>
              <li>
                <p className="muted">
                  {sending.startsWith("📎") ? "Leyendo el archivo..." : "Pensando..."}
                </p>
              </li>
            </>
          )}
        </ul>
        {error && (
          <p className="notice notice-error" role="alert">{error}</p>
        )}
        <form className="chat-form" onSubmit={handleSubmit}>
          <VoiceOrb
            disabled={messages === null || sending !== null}
            onRequest={send}
            describeError={sendError}
          />
          {file && (
            <div className="chat-attachment">
              <span>📎 {file.name}</span>
              <button
                type="button"
                className="button-quiet"
                onClick={() => setFile(null)}
              >
                Quitar
              </button>
            </div>
          )}
          <input
            ref={fileRef}
            type="file"
            hidden
            onChange={(event) => {
              attach(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
          <button
            type="button"
            disabled={sending !== null || messages === null}
            aria-label="Adjuntar un archivo"
            title="Adjuntar un archivo"
            onClick={() => fileRef.current?.click()}
          >
            📎
          </button>
          <textarea
            rows={1}
            maxLength={2000}
            aria-label="Tu mensaje"
            placeholder={
              file ? "Qué hago con él (opcional)" : "Escribe un pedido o una pregunta"
            }
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                void send(text);
              }
            }}
          />
          <button
            type="submit"
            className="button-primary"
            disabled={sending !== null || messages === null}
          >
            Enviar
          </button>
        </form>
        <div ref={endRef} />
      </div>
    </section>
  );
}
