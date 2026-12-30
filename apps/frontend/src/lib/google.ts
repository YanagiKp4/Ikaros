import { apiPost } from "../api/client";

const RETURN_PATH = "/google";
const STATE_KEY = "google-state";

type GoogleReturn = { code: string | null };

export type GoogleStatus = { linked: boolean; email: string | null };

// Se lee y se borra de la dirección al cargar la página: Supabase también busca
// "code" y "error" en ella y los tomaría como un inicio de sesión.
function readReturn(): GoogleReturn | null {
  if (window.location.pathname !== RETURN_PATH) {
    return null;
  }

  const params = new URLSearchParams(window.location.search);
  const expectedState = sessionStorage.getItem(STATE_KEY);
  sessionStorage.removeItem(STATE_KEY);
  window.history.replaceState(null, "", "/");

  if (!expectedState || params.get("state") !== expectedState) {
    return null;
  }

  return { code: params.get("code") };
}

let pending = readReturn();

export const returnedFromGoogle = pending !== null;

const redirectUri = `${window.location.origin}${RETURN_PATH}`;

/** Lo que trajo la vuelta de Google. Solo se entrega una vez. */
export function takeGoogleReturn(): GoogleReturn | null {
  const result = pending;
  pending = null;
  return result;
}

export async function openGoogle() {
  const link = await apiPost<{ url: string; state: string }>("/google/link", {
    redirect_uri: redirectUri,
  });
  if (link) {
    sessionStorage.setItem(STATE_KEY, link.state);
    window.location.assign(link.url);
  }
}

export function finishGoogle(code: string) {
  return apiPost<GoogleStatus>("/google", { code, redirect_uri: redirectUri });
}
