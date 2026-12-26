export const MAX_FILE_BYTES = 50_000_000;

export function formatSize(bytes: number): string {
  const [value, unit] =
    bytes < 1000
      ? [bytes, "B"]
      : bytes < 1_000_000
        ? [bytes / 1000, "KB"]
        : [bytes / 1_000_000, "MB"];

  return `${new Intl.NumberFormat("es-ES", {
    maximumFractionDigits: value < 10 ? 1 : 0,
  }).format(value)} ${unit}`;
}

export type PreviewKind = "image" | "audio" | "video" | "pdf";

// Solo lo que un navegador sabe mostrar; lo demás se descarga.
export function previewKind(mimeType: string): PreviewKind | null {
  if (mimeType === "application/pdf") {
    return "pdf";
  }

  const kind = mimeType.split("/")[0];
  return kind === "image" || kind === "audio" || kind === "video" ? kind : null;
}
