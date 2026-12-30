/** Lo que el programa de Windows le ofrece a esta página. */
type PcProgram = {
  web_ready: () => Promise<void>;
  answered: (text: string) => Promise<void>;
  stepped: (step: PilotStep | string) => Promise<void>;
  permit: (allowed: boolean) => Promise<void>;
  stop_pilot: () => Promise<void>;
  touch: () => Promise<void>;
  switch_microphone: () => Promise<void>;
  open_browser: () => Promise<void>;
};

/** Lo que el piloto ve en la ventana activa. Lo valida la API. */
type PilotView = Record<string, unknown>;

export type PilotStep = { action: string; number: number | null; text: string };

declare global {
  interface Window {
    pywebview?: { api?: Partial<PcProgram> };
    ikarosState?: (
      state: "idle" | "listening" | "thinking" | "speaking" | "off" | "deaf",
    ) => void;
    ikarosLevel?: (level: number) => void;
    ikarosExchange?: (question: string, answer: string) => void;
    ikarosPilot?: (step: string | null) => void;
    ikarosPermission?: (question: string | null) => void;
    ikarosStep?: (view: PilotView) => void;
    ikarosRequest?: (question: string) => void;
  }
}

/** El programa abre la web con "?pc". */
export const insidePcProgram = new URLSearchParams(window.location.search).has("pc");

export const PC_INSTALLER =
  "https://github.com/YanagiKp4/Ikaros/releases/latest/download/Instalar-Ikaros.exe";

/** Aparece un momento después de cargar la página. */
export function pcProgram(): PcProgram | null {
  const api = window.pywebview?.api;
  return api?.web_ready ? (api as PcProgram) : null;
}
