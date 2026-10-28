export type ApiMethod = "GET" | "POST" | "PUT" | "DELETE";

export type ApiRequestOptions = {
  method?: ApiMethod;
  authenticated?: boolean;
  body?: unknown;
  headers?: HeadersInit;
  signal?: AbortSignal;
};

export type SafeValidationDetail = {
  field: string | null;
  message: string;
  type: string | null;
};

export type ApiErrorKind =
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "validation"
  | "bad_gateway"
  | "server"
  | "client"
  | "network";
