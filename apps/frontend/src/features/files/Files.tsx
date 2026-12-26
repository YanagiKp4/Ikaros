import { useState } from "react";

import { apiDelete, apiGet } from "../../api/client";
import type { StorageUsage, StoredFile } from "../../api/models";
import { errorText, useApiList } from "../../api/useApiList";
import DeleteButton from "../../components/DeleteButton";
import { formatDate } from "../../lib/dates";
import { formatSize, previewKind } from "../../lib/files";
import FilePreview from "./FilePreview";
import FileUpload from "./FileUpload";
import { useStorageUsage } from "./useStorageUsage";

function describeUsage({ used, total }: StorageUsage): string {
  return used >= total
    ? `No queda espacio: usas los ${formatSize(total)}. Borra algún archivo para subir otros.`
    : `Usas ${formatSize(used)} de ${formatSize(total)}.`;
}

const unreadLabels: Record<StoredFile["text_status"], string | null> = {
  pending: "Pendiente de leer.",
  ready: null,
  empty: "No tiene texto ni voz que leer.",
  failed: "No se pudo leer su contenido.",
  unsupported: "Ikaros no puede leer este archivo.",
};

export default function Files() {
  const { items: files, error: loadError, reload } = useApiList<StoredFile>("/files");
  const { usage, reload: reloadUsage } = useStorageUsage();
  const [preview, setPreview] = useState<{ id: string; url: string } | null>(null);
  const [text, setText] = useState<{ id: string; content: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorText(cause, fallback));
    }
    setBusy(false);
  }

  async function refresh() {
    await Promise.all([reload(), reloadUsage()]);
  }

  async function getLink(file: StoredFile, download: boolean): Promise<string> {
    const link = await apiGet<{ url: string }>(
      `/files/${file.id}/link?download=${download}`,
    );
    if (!link) {
      throw new Error("La API no devolvió el enlace");
    }
    return link.url;
  }

  function view(file: StoredFile) {
    if (previewKind(file.mime_type) !== "pdf") {
      void run(async () => {
        setPreview({ id: file.id, url: await getLink(file, false) });
      }, "No se pudo abrir el archivo.");
      return;
    }

    // La pestaña se abre antes de pedir el enlace, o el navegador la bloquearía.
    const tab = window.open("", "_blank");
    void run(async () => {
      try {
        const url = await getLink(file, false);
        if (tab) {
          tab.opener = null;
          tab.location.replace(url);
        } else {
          window.location.assign(url);
        }
      } catch (cause) {
        tab?.close();
        throw cause;
      }
    }, "No se pudo abrir el archivo.");
  }

  function viewText(file: StoredFile) {
    void run(async () => {
      const result = await apiGet<{ content: string }>(`/files/${file.id}/text`);
      setText({ id: file.id, content: result?.content ?? "" });
    }, "No se pudo abrir el texto.");
  }

  function download(file: StoredFile) {
    void run(async () => {
      window.location.assign(await getLink(file, true));
    }, "No se pudo descargar el archivo.");
  }

  function remove(file: StoredFile) {
    void run(async () => {
      try {
        await apiDelete(`/files/${file.id}`);
      } finally {
        await refresh();
      }
    }, "No se pudo borrar el archivo.");
  }

  function renderFile(file: StoredFile) {
    const previewUrl = preview?.id === file.id ? preview.url : null;
    const content = text?.id === file.id ? text.content : null;

    return (
      <li key={file.id} className="row note-row">
        <div className="row-text">
          <strong>{file.name}</strong>
          {file.caption && <p className="muted file-caption">{file.caption}</p>}
          <p className="muted file-summary">
            {file.summary ?? unreadLabels[file.text_status]}
          </p>
          <small>
            <time dateTime={file.created_at}>{formatDate(file.created_at)}</time>,{" "}
            {formatSize(file.size)}
            {file.source === "telegram" && ", desde Telegram"}
          </small>
        </div>
        <div className="row-actions">
          {previewKind(file.mime_type) && (
            <button
              type="button"
              className="button-quiet"
              disabled={busy}
              aria-expanded={
                previewKind(file.mime_type) === "pdf"
                  ? undefined
                  : previewUrl !== null
              }
              onClick={() => (previewUrl ? setPreview(null) : view(file))}
            >
              {previewUrl ? "Ocultar" : "Ver"}
            </button>
          )}
          {file.text_status === "ready" && (
            <button
              type="button"
              className="button-quiet"
              disabled={busy}
              aria-expanded={content !== null}
              onClick={() => (content === null ? viewText(file) : setText(null))}
            >
              {content === null ? "Ver texto" : "Ocultar texto"}
            </button>
          )}
          <button
            type="button"
            className="button-quiet"
            disabled={busy}
            onClick={() => download(file)}
          >
            Descargar
          </button>
          <DeleteButton
            question="¿Borrar el archivo?"
            disabled={busy}
            onConfirm={() => remove(file)}
          />
        </div>
        {previewUrl && <FilePreview file={file} url={previewUrl} />}
        {content !== null && (
          <p className="file-text">{content || "No tiene texto escrito."}</p>
        )}
      </li>
    );
  }

  return (
    <section className="page" aria-labelledby="files-title">
      <header className="page-header">
        <div>
          <h1 id="files-title">Archivos</h1>
          {usage && <p className="muted">{describeUsage(usage)}</p>}
        </div>
      </header>

      <FileUpload onUploaded={refresh} />
      {(error ?? loadError) && (
        <p className="notice notice-error" role="alert">{error ?? loadError}</p>
      )}

      {files === null ? (
        !loadError && <p className="muted">Cargando archivos...</p>
      ) : files.length === 0 ? (
        <p className="empty">Todavía no tienes archivos guardados.</p>
      ) : (
        <ul className="rows">{files.map(renderFile)}</ul>
      )}
    </section>
  );
}
