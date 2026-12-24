import { useCallback, useEffect, useRef, useState } from "react";

import { apiGet } from "./client";
import { ApiError } from "./errors";

export function errorText(cause: unknown, fallback: string): string {
  return cause instanceof ApiError ? cause.message : fallback;
}

// Carga una lista de la API y descarta las respuestas que ya no interesan.
export function useApiList<T>(path: string) {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef<AbortController | null>(null);

  const reload = useCallback(async () => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;

    try {
      const result = await apiGet<T[]>(path, { signal: controller.signal });
      if (!controller.signal.aborted) {
        setItems(result ?? []);
        setError(null);
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(errorText(cause, "No se pudieron cargar los datos."));
      }
    }
  }, [path]);

  useEffect(() => {
    void reload();
    return () => requestRef.current?.abort();
  }, [reload]);

  return { items, error, reload };
}
