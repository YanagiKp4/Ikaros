import { useEffect, useState } from "react";

import {
  onVoicesChange,
  savedVoice,
  saveVoice,
  spanishVoices,
  speak,
  stopSpeaking,
} from "../../lib/speech";

export default function VoiceSettings() {
  const [voices, setVoices] = useState(spanishVoices);
  const [chosen, setChosen] = useState(savedVoice);

  useEffect(() => {
    setVoices(spanishVoices());
    const forget = onVoicesChange(() => setVoices(spanishVoices()));
    return () => {
      forget();
      stopSpeaking();
    };
  }, []);

  function choose(uri: string) {
    saveVoice(uri);
    setChosen(uri);
  }

  const current = voices.some((voice) => voice.voiceURI === chosen)
    ? chosen
    : voices[0]?.voiceURI;

  return (
    <section className="settings-group" aria-labelledby="voice-title">
      <div>
        <h2 id="voice-title">Voz</h2>
        <p className="muted">Cómo te responde Ikaros en este equipo.</p>
      </div>
      <div className="settings-body">
        {voices.length === 0 ? (
          <p>
            Este navegador no tiene voces en español. Prueba con Edge o Chrome, o
            instala una en los ajustes de voz de tu equipo.
          </p>
        ) : (
          <>
            <select
              aria-label="Voz de Ikaros"
              value={current}
              onChange={(event) => choose(event.target.value)}
            >
              {voices.map((voice) => (
                <option key={voice.voiceURI} value={voice.voiceURI}>
                  {voice.name} ({voice.lang})
                </option>
              ))}
            </select>
            <div className="actions">
              <button
                type="button"
                onClick={() => void speak("Hola, soy Ikaros. ¿En qué te ayudo?")}
              >
                Escuchar
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
