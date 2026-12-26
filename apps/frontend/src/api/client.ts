import { getSupabaseClient } from "../lib/supabase";
import {
  ApiError,
  apiErrorFromStatus,
  networkApiError,
} from "./errors";
import type { ApiMethod, ApiRequestOptions } from "./types";

const apiBaseUrl = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

async function getCurrentAccessToken(): Promise<string> {
  try {
    const { data, error } = await getSupabaseClient().auth.getSession();

    if (error || !data.session?.access_token) {
      throw new ApiError(401);
    }

    return data.session.access_token;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }

    throw new ApiError(401);
  }
}

async function readJsonBody(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type") || "";

  if (!contentType.toLowerCase().includes("application/json")) {
    return null;
  }

  try {
    return await response.json();
  } catch {
    return null;
  }
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T | undefined> {
  const {
    method = "GET",
    authenticated = true,
    body,
    headers: requestHeaders,
    signal,
  } = options;
  const headers = new Headers(requestHeaders);

  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  if (authenticated) {
    const accessToken = await getCurrentAccessToken();
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "omit",
      signal,
    });
  } catch {
    throw networkApiError();
  }

  if (!response.ok) {
    const payload = await readJsonBody(response);
    throw apiErrorFromStatus(response.status, payload);
  }

  if (response.status === 204) {
    return undefined;
  }

  const contentType = response.headers.get("content-type") || "";
  if (!contentType.toLowerCase().includes("application/json")) {
    return undefined;
  }

  try {
    return (await response.json()) as T;
  } catch {
    return undefined;
  }
}

// fetch no informa del avance de una subida; XMLHttpRequest sí.
export async function apiUpload<T>(
  path: string,
  file: File,
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
): Promise<T> {
  const accessToken = await getCurrentAccessToken();

  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(networkApiError());
      return;
    }

    const request = new XMLHttpRequest();
    request.responseType = "json";
    request.open("POST", `${apiBaseUrl}${path}`);
    request.setRequestHeader("Authorization", `Bearer ${accessToken}`);
    request.setRequestHeader(
      "Content-Type",
      file.type || "application/octet-stream",
    );
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(event.loaded / event.total);
      }
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        resolve(request.response as T);
      } else {
        reject(apiErrorFromStatus(request.status));
      }
    };
    request.onerror = () => reject(networkApiError());
    request.onabort = () => reject(networkApiError());
    signal.addEventListener("abort", () => request.abort(), { once: true });
    request.send(file);
  });
}

export function apiGet<T>(
  path: string,
  options: Omit<ApiRequestOptions, "method" | "body"> = {},
): Promise<T | undefined> {
  return apiRequest<T>(path, { ...options, method: "GET" });
}

export function apiPost<T>(
  path: string,
  body?: unknown,
  options: Omit<ApiRequestOptions, "method" | "body"> = {},
): Promise<T | undefined> {
  return apiRequest<T>(path, { ...options, method: "POST", body });
}

export function apiPut<T>(
  path: string,
  body?: unknown,
  options: Omit<ApiRequestOptions, "method" | "body"> = {},
): Promise<T | undefined> {
  return apiRequest<T>(path, { ...options, method: "PUT", body });
}

export function apiDelete<T>(
  path: string,
  options: Omit<ApiRequestOptions, "method" | "body"> = {},
): Promise<T | undefined> {
  return apiRequest<T>(path, { ...options, method: "DELETE" });
}
