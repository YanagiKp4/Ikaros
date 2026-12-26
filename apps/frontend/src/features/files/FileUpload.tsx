import { useEffect, useRef, useState } from "react";

import { apiUpload } from "../../api/client";
import { ApiError } from "../../api/errors";
import { errorText } from "../../api/useApiList";
import { formatSize, MAX_FILE_BYTES } from "../../lib/files";
import { useUnsavedChanges } from "../../lib/unsaved";

type FileUploadProps = { onUploaded: () => Promise<void> };

type Progress = { name: string; position: number; count: number; fraction: number };

function rejection(file: File): string | null {
  if (file.size === 0) {
    return "está vacío o es una carpeta.";
  }
  if (file.size > MAX_FILE_BYTES) {
    return `supera el máximo de ${formatSize(MAX_FILE_BYTES)}.`;
  }
  return null;
}

function uploadError(cause: unknown): string {
  if (cause instanceof ApiError && cause.status === 507) {
    return "no cabe en el espacio que queda. Borra algún archivo.";
  }
  return `no se pudo subir. ${errorText(cause, "")}`;
}

export default function FileUpload({ onUploaded }: FileUploadProps) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [over, setOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const uploadRef = useRef<AbortController | null>(null);

  useUnsavedChanges(progress !== null);
  useEffect(() => () => uploadRef.current?.abort(), []);

  async function upload(files: File[]) {
    if (files.length === 0 || progress) {
      return;
    }

    const controller = new AbortController();
    uploadRef.current = controller;
    const failed: string[] = [];
    setErrors([]);

    // De uno en uno, para que el espacio libre se compruebe antes de cada archivo.
    for (const [index, file] of files.entries()) {
      const step = { name: file.name, position: index + 1, count: files.length };
      setProgress({ ...step, fraction: 0 });

      const reason = rejection(file);
      if (reason) {
        failed.push(`«${file.name}» ${reason}`);
        continue;
      }

      try {
        await apiUpload(
          `/files?name=${encodeURIComponent(file.name)}`,
          file,
          (fraction) => setProgress({ ...step, fraction }),
          controller.signal,
        );
      } catch (cause) {
        if (controller.signal.aborted) {
          break;
        }
        failed.push(`«${file.name}» ${uploadError(cause)}`);
      }
    }

    setErrors(failed);
    setProgress(null);
    await onUploaded();
  }

  return (
    <div
      className={over ? "file-drop is-over" : "file-drop"}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setOver(false);
        }
      }}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        void upload([...event.dataTransfer.files]);
      }}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        hidden
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          event.target.value = "";
          void upload(files);
        }}
      />
      {progress ? (
        <>
          <p role="status">
            Subiendo «{progress.name}»
            {progress.count > 1 && ` (${progress.position} de ${progress.count})`}
          </p>
          <progress aria-label="Avance de la subida" value={progress.fraction} />
          <button type="button" onClick={() => uploadRef.current?.abort()}>
            Cancelar
          </button>
        </>
      ) : (
        <>
          <button
            type="button"
            className="button-primary"
            onClick={() => inputRef.current?.click()}
          >
            Subir archivos
          </button>
          <p className="muted">
            También puedes arrastrarlos aquí o enviarlos al bot de Telegram. Hasta{" "}
            {formatSize(MAX_FILE_BYTES)} cada uno, o 20 MB por Telegram.
          </p>
        </>
      )}
      {errors.length > 0 && (
        <ul className="notice notice-error" role="alert">
          {errors.map((error) => (
            <li key={error}>{error}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
