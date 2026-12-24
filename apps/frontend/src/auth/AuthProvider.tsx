import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Session, User } from "@supabase/supabase-js";

import {
  getSupabaseClient,
  openedFromRecoveryLink,
  SUPABASE_CONFIG_ERROR,
} from "../lib/supabase";

type AuthContextValue = {
  configured: boolean;
  user: User | null;
  session: Session | null;
  loading: boolean;
  error: string | null;
  recovering: boolean;
  finishRecovery: () => void;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function safeAuthError(error: unknown): string {
  if (error instanceof Error && error.message === SUPABASE_CONFIG_ERROR) {
    return SUPABASE_CONFIG_ERROR;
  }

  return "No se pudo inicializar la autenticación de Supabase.";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [configured, setConfigured] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [recovering, setRecovering] = useState(openedFromRecoveryLink);
  const mountedRef = useRef(false);
  const clientRef = useRef<ReturnType<typeof getSupabaseClient> | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    let sessionInitialized = false;

    let supabaseClient: ReturnType<typeof getSupabaseClient>;
    try {
      supabaseClient = getSupabaseClient();
      clientRef.current = supabaseClient;
      setConfigured(true);
    } catch (initializationError) {
      if (mountedRef.current) {
        setConfigured(false);
        setError(safeAuthError(initializationError));
        setLoading(false);
      }

      return () => {
        mountedRef.current = false;
      };
    }

    const {
      data: { subscription },
    } = supabaseClient.auth.onAuthStateChange((event, nextSession) => {
      if (!mountedRef.current) {
        return;
      }

      sessionInitialized = true;
      if (event === "PASSWORD_RECOVERY") {
        setRecovering(true);
      } else if (event === "SIGNED_OUT") {
        setRecovering(false);
      }
      setSession(nextSession);
      setUser(nextSession?.user ?? null);
      setLoading(false);
      setError(null);
    });

    supabaseClient.auth
      .getSession()
      .then(({ data, error: sessionError }) => {
        if (!mountedRef.current || sessionInitialized) {
          return;
        }

        if (sessionError) {
          setError(safeAuthError(sessionError));
          setLoading(false);
          return;
        }

        setSession(data.session);
        setUser(data.session?.user ?? null);
        setLoading(false);
      })
      .catch((sessionError: unknown) => {
        if (!mountedRef.current || sessionInitialized) {
          return;
        }

        setError(safeAuthError(sessionError));
        setLoading(false);
      });

    return () => {
      mountedRef.current = false;
      subscription.unsubscribe();
      clientRef.current = null;
    };
  }, []);

  async function signOut() {
    const supabaseClient = clientRef.current;

    if (!supabaseClient) {
      if (mountedRef.current) {
        setError(SUPABASE_CONFIG_ERROR);
      }
      return;
    }

    const { error: signOutError } = await supabaseClient.auth.signOut();

    if (!mountedRef.current) {
      return;
    }

    if (signOutError) {
      setError(safeAuthError(signOutError));
      return;
    }

    setSession(null);
    setUser(null);
    setError(null);
  }

  const value: AuthContextValue = {
    configured,
    user,
    session,
    loading,
    error,
    recovering,
    finishRecovery: () => setRecovering(false),
    signOut,
  };

  return (
    <AuthContext.Provider value={value}>
      {error && <p className="app-alert" role="alert">{error}</p>}
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth debe utilizarse dentro de AuthProvider.");
  }

  return context;
}
