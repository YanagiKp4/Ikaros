import { useEffect, useRef, useState } from "react";

import { apiUpload } from "../../api/client";
import Reactor from "../../components/Reactor";
import { canRecord, record, type Recording } from "../../lib/recorder";
import type { ReactorState } from "../../lib/reactor";
import { speak, stopSpeaking, unlockSpeech } from "../../lib/speech";

type VoiceOrbProps = {
  disabled: boolean;
  onRequest: (text: string) => Promise<string | null>;
  describeError: (cause: unknown) => string;
};

type OrbState = Exclude<ReactorState, "home" | "off">;

const LABELS: Record<OrbState, string> = {
  idle: "Toca para hablar",
  listening: "Te escucho. Toca al terminar",
  thinking: "Un momento...",
  speaking: "Toca para callarme",
};

function microphoneError(cause: unknown): string {
  const name = cause instanceof DOMException ? cause.name : "";
  if (name === "NotAllowedError") {
    return "Permite el micrófono en tu navegador para hablar con Ikaros.";
  }
  if (name === "NotFoundError") {
    return "No encontré ningún micrófono.";
  }
  return "No se pudo usar el micrófono. Revisa si otro programa lo está usando.";
}

export default function VoiceOrb({
  disabled,
  onRequest,
  describeError,
}: VoiceOrbProps) {
  const [state, setState] = useState<OrbState>("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const recordingRef = useRef<Recording | null>(null);
  // Mientras se habla, la pantalla puede cambiar: vale el envío más reciente.
  const onRequestRef = useRef(onRequest);
  onRequestRef.current = onRequest;
  // Se cancela al salir de la pantalla: nada debe seguir oyendo ni hablando.
  const leavingRef = useRef(new AbortController());

  useEffect(() => {
    const leaving = new AbortController();
    leavingRef.current = leaving;
    return () => {
      leaving.abort();
      recordingRef.current?.cancel();
      stopSpeaking();
    };
  }, []);

  // Devuelve lo que salió mal, o nada.
  async function converse(signal: AbortSignal): Promise<string | null> {
    let recording: Recording;
    try {
      recording = await record();
    } catch (cause) {
      return microphoneError(cause);
    }
    if (signal.aborted) {
      recording.cancel();
      return null;
    }
    recordingRef.current = recording;
    setState("listening");
    const audio = await recording.audio;
    recordingRef.current = null;
    if (signal.aborted) {
      return null;
    }
    if (!audio) {
      return "No te escuché. Toca las alas y prueba otra vez.";
    }

    setState("thinking");
    let text: string;
    try {
      const heard = await apiUpload<{ text: string }>(
        "/assistant/messages/voice", audio, () => {}, signal,
      );
      text = heard.text;
    } catch (cause) {
      return describeError(cause);
    }
    if (!text) {
      return "No entendí ninguna palabra. Prueba otra vez.";
    }

    const answer = await onRequestRef.current(text);
    if (!answer || signal.aborted) {
      return null;
    }
    setState("speaking");
    return (await speak(answer))
      ? null
      : "Este navegador no tiene una voz en español. Prueba con Edge o Chrome.";
  }

  async function handleClick() {
    if (state === "listening") {
      recordingRef.current?.finish();
      return;
    }
    if (state === "speaking") {
      stopSpeaking();
      return;
    }

    const { signal } = leavingRef.current;
    unlockSpeech();
    setProblem(null);
    setState("thinking");
    const failure = await converse(signal);
    if (!signal.aborted) {
      setProblem(failure);
      setState("idle");
    }
  }

  if (!canRecord()) {
    return null;
  }

  return (
    <div className="voice">
      <button
        type="button"
        className="voice-orb"
        aria-label={LABELS[state]}
        disabled={state === "thinking" || (state === "idle" && disabled)}
        onClick={() => void handleClick()}
      >
        <Reactor state={state} level={() => recordingRef.current?.level() ?? 0} />
      </button>
      <small role="status">{problem ?? LABELS[state]}</small>
    </div>
  );
}
