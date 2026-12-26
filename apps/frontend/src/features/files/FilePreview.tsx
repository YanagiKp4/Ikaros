import { useState } from "react";

import type { StoredFile } from "../../api/models";

type FilePreviewProps = { file: StoredFile; url: string };

export default function FilePreview({ file, url }: FilePreviewProps) {
  const [failed, setFailed] = useState(false);
  const kind = file.mime_type.split("/")[0];
  const onError = () => setFailed(true);

  return (
    <div className="file-preview">
      {failed ? (
        <p className="muted" role="status">
          Este navegador no puede mostrar el archivo. Descárgalo para abrirlo.
        </p>
      ) : kind === "image" ? (
        <img src={url} alt={file.caption ?? file.name} onError={onError} />
      ) : kind === "audio" ? (
        <audio src={url} controls onError={onError} />
      ) : (
        <video src={url} controls playsInline onError={onError} />
      )}
    </div>
  );
}
