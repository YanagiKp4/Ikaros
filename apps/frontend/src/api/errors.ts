import type {
  ApiErrorKind,
  SafeValidationDetail,
} from "./types";

function errorKindForStatus(status: number): ApiErrorKind {
  switch (status) {
    case 401:
      return "unauthorized";
    case 403:
      return "forbidden";
    case 404:
      return "not_found";
    case 409:
      return "conflict";
    case 422:
      return "validation";
    case 502:
      return "bad_gateway";
    default:
      return status >= 500 ? "server" : "client";
  }
}

function messageForKind(kind: ApiErrorKind): string {
  switch (kind) {
    case "unauthorized":
      return "La sesión podría haber expirado. Inicia sesión nuevamente.";
    case "forbidden":
      return "No tienes permisos para realizar esta operación.";
    case "not_found":
      return "El recurso solicitado no existe.";
    case "conflict":
      return "La operación entra en conflicto con datos existentes.";
    case "validation":
      return "Los datos enviados no son válidos.";
    case "bad_gateway":
      return "El servicio de datos no está disponible.";
    case "server":
      return "El servidor no pudo completar la operación.";
    case "network":
      return "No se pudo conectar con el backend.";
    case "client":
    default:
      return "No se pudo completar la operación.";
  }
}

function safeValidationDetails(payload: unknown): SafeValidationDetail[] {
  if (!payload || typeof payload !== "object" || !("detail" in payload)) {
    return [];
  }

  const detail = payload.detail;
  if (!Array.isArray(detail)) {
    return [];
  }

  return detail.flatMap((item): SafeValidationDetail[] => {
    if (!item || typeof item !== "object") {
      return [];
    }

    const record = item as Record<string, unknown>;
    const location = Array.isArray(record.loc) ? record.loc : [];
    const field = location.length > 0 ? String(location.at(-1)) : null;
    const message = typeof record.msg === "string" ? record.msg : null;
    const type = typeof record.type === "string" ? record.type : null;

    return message ? [{ field, message, type }] : [];
  });
}

export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly details: SafeValidationDetail[];

  constructor(
    status: number,
    payload: unknown = null,
    kind: ApiErrorKind = errorKindForStatus(status),
  ) {
    super(messageForKind(kind));
    this.name = "ApiError";
    this.status = status;
    this.kind = kind;
    this.details = safeValidationDetails(payload);
  }
}

export function apiErrorFromStatus(
  status: number,
  payload: unknown = null,
): ApiError {
  return new ApiError(status, payload);
}

export function networkApiError(): ApiError {
  return new ApiError(0, null, "network");
}
