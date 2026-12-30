import { useEffect, useRef, useState } from "react";

import { apiPost } from "../../api/client";
import type { AssistantMessage } from "../../api/models";
import Brand from "../../components/Brand";
import Reactor from "../../components/Reactor";
import { pcProgram } from "../../lib/pc";
import type { ReactorState } from "../../lib/reactor";
import { sendError } from "../assistant/Assistant";

type PcState = Exclude<ReactorState, "home"> | "deaf";
type Exchange = { question: string; answer: string | null };

const LABELS: Record<PcState, string> = {
  idle: "Di “Ikaros” o toca las alas",
  listening: "Te escucho",
  thinking: "Un momento...",
  speaking: "Toca para callarme",
  off: "Micrófono apagado. Toca para encenderlo",
  deaf: "No encontré un micrófono. Conéctalo y espera unos segundos",
};

async function ask(text: string): Promise<string> {
  try {
    const added = await apiPost<AssistantMessage[]>("/assistant/messages", {
      text,
      time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
    return (
      added?.find((message) => message.role === "assistant")?.content ?? "Listo."
    );
  } catch (cause) {
    return sendError(cause);
  }
}

/** La ventana del programa de Windows. El programa oye y habla; esta página pregunta. */
export default function PcView({ onSignOut }: { onSignOut: () => void }) {
  const [state, setState] = useState<PcState>("idle");
  const [exchange, setExchange] = useState<Exchange | null>(null);
  const levelRef = useRef(0);

  useEffect(() => {
    window.ikarosState = setState;
    window.ikarosLevel = (level) => {
      levelRef.current = level;
    };
    window.ikarosExchange = (question, answer) => setExchange({ question, answer });
    window.ikarosRequest = (question) => {
      setExchange({ question, answer: null });
      void ask(question).then((answer) => {
        setExchange({ question, answer });
        pcProgram()?.answered(answer);
      });
    };

    const greet = () => void pcProgram()?.web_ready();
    greet();
    window.addEventListener("pywebviewready", greet);
    return () => {
      window.removeEventListener("pywebviewready", greet);
      delete window.ikarosState;
      delete window.ikarosLevel;
      delete window.ikarosExchange;
      delete window.ikarosRequest;
    };
  }, []);

  const silent = state === "off" || state === "deaf";

  return (
    <main className="pc">
      <header>
        <Brand />
        <button
          type="button"
          className="button-quiet"
          aria-pressed={state !== "off"}
          onClick={() => void pcProgram()?.switch_microphone()}
        >
          {state === "off" ? "Encender micrófono" : "Apagar micrófono"}
        </button>
      </header>
      <div className={silent ? "voice is-off" : "voice"}>
        <button
          type="button"
          className="voice-orb"
          aria-label={LABELS[state]}
          disabled={state === "thinking" || state === "deaf"}
          onClick={() => void pcProgram()?.touch()}
        >
          <Reactor state={silent ? "off" : state} level={() => levelRef.current} />
        </button>
        <p role="status">{LABELS[state]}</p>
      </div>
      <div className="pc-exchange" aria-live="polite">
        {exchange && (
          <>
            <p className="muted">{exchange.question}</p>
            {exchange.answer && <p className="chat-text">{exchange.answer}</p>}
          </>
        )}
      </div>
      <footer>
        <button
          type="button"
          className="button-quiet"
          onClick={() => void pcProgram()?.open_browser()}
        >
          Abrir la web
        </button>
        <button type="button" className="button-quiet" onClick={onSignOut}>
          Cerrar sesión
        </button>
      </footer>
    </main>
  );
}
