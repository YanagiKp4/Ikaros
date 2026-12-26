import { useCallback, useEffect, useState } from "react";

import { apiGet } from "../../api/client";
import type { StorageUsage } from "../../api/models";

// Es un dato de apoyo: si no se puede leer, la página funciona igual sin él.
export function useStorageUsage() {
  const [usage, setUsage] = useState<StorageUsage | null>(null);

  const reload = useCallback(async () => {
    try {
      setUsage((await apiGet<StorageUsage>("/files/usage")) ?? null);
    } catch {
      setUsage(null);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { usage, reload };
}
