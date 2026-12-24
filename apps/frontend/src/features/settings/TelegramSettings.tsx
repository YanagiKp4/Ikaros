import { useEffect, useState } from "react";

import { apiDelete, apiGet, apiPost } from "../../api/client";
import { ApiError } from "../../api/errors";

type TelegramStatus = { linked: boolean };
type TelegramLink = { url: string };

export default function TelegramSettings() {
  const [linked, setLinked] = useState<boolean | null>(null);
  const [linkUrl, setLinkUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 503) {
        setError(
          "Falta TELEGRAM_BOT_USERNAME en el .env de la API. Agrégalo y reinicia la API.",
        );
      } else {
        setError(
          cause instanceof ApiError
            ? cause.message
            : "No se pudo completar la operación.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function loadStatus() {
    const status = await apiGet<TelegramStatus>("/telegram");
    setLinked(status?.linked ?? false);
    if (status?.linked) {
      setLinkUrl(null);
    }
  }

  async function createLink() {
    const link = await apiPost<TelegramLink>("/telegram/link");
    setLinkUrl(link?.url ?? null);
  }

  async function unlink() {
    await apiDelete("/telegram");
    await loadStatus();
  }

  useEffect(() => {
    void run(loadStatus);
  }, []);

  return (
    <section className="dashboard-section" aria-labelledby="telegram-title">
      <h2 id="telegram-title">Telegram</h2>
      {error && <p className="dashboard-error" role="alert">{error}</p>}
      {linked === true && (
        <>
          <p>Tu cuenta está vinculada. Los recordatorios llegarán a tu chat.</p>
          <div className="dashboard-actions">
            <button type="button" disabled={busy} onClick={() => void run(unlink)}>
              Desvincular
            </button>
          </div>
        </>
      )}
      {linked === false && !linkUrl && (
        <>
          <p>Vincula tu cuenta para recibir los recordatorios en Telegram.</p>
          <div className="dashboard-actions">
            <button type="button" disabled={busy} onClick={() => void run(createLink)}>
              Vincular Telegram
            </button>
          </div>
        </>
      )}
      {linked === false && linkUrl && (
        <>
          <p>
            <a href={linkUrl} target="_blank" rel="noreferrer">
              Abre el bot en Telegram
            </a>{" "}
            y pulsa Iniciar. El enlace vence en 15 minutos.
          </p>
          <div className="dashboard-actions">
            <button type="button" disabled={busy} onClick={() => void run(loadStatus)}>
              Ya pulsé Iniciar
            </button>
          </div>
        </>
      )}
    </section>
  );
}
