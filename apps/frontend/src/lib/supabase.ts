import {
  createClient,
  type SupabaseClient,
} from "@supabase/supabase-js";

export const SUPABASE_CONFIG_ERROR =
  "Supabase no está configurado. Define VITE_SUPABASE_URL y " +
  "VITE_SUPABASE_PUBLIC_KEY en el entorno del frontend.";

// Se lee al cargar la página, porque Supabase limpia la URL al iniciar.
const openingParams = new URLSearchParams(window.location.hash.slice(1));

export const openedFromRecoveryLink =
  openingParams.get("type") === "recovery" && openingParams.has("access_token");

export const openedWithExpiredLink =
  openingParams.get("error_code") === "otp_expired";

let client: SupabaseClient | null = null;

export function getSupabaseClient(): SupabaseClient {
  if (client) {
    return client;
  }

  const supabaseUrl = import.meta.env.VITE_SUPABASE_URL?.trim();
  const supabasePublicKey = import.meta.env.VITE_SUPABASE_PUBLIC_KEY?.trim();

  if (!supabaseUrl || !supabasePublicKey) {
    throw new Error(SUPABASE_CONFIG_ERROR);
  }

  client = createClient(supabaseUrl, supabasePublicKey, {
    auth: {
      // Estos son los valores predeterminados seguros para una SPA.
      autoRefreshToken: true,
      persistSession: true,
      detectSessionInUrl: true,
    },
  });

  return client;
}
