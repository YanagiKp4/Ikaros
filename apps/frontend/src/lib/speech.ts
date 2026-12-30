const VOICE_KEY = "ikaros.voice";
// Los acentos de América van primero; "Natural" es como Edge llama a sus mejores voces.
const ACCENTS = ["es-pe", "es-mx", "es-us", "es-419", "es-co"];
// Chrome corta una frase que tarda más de unos 15 segundos.
const MAX_PHRASE = 180;

const synthesis: SpeechSynthesis | undefined = window.speechSynthesis;

// Sin una referencia viva, algunos navegadores no avisan que terminó.
let phrases: SpeechSynthesisUtterance[] = [];

function language(voice: SpeechSynthesisVoice): string {
  // Android escribe es_US.
  return voice.lang.toLowerCase().replace("_", "-");
}

function rank(voice: SpeechSynthesisVoice): number {
  const accent = ACCENTS.indexOf(language(voice));
  return (
    (voice.name.includes("Natural") ? 0 : 100) +
    (accent === -1 ? ACCENTS.length : accent)
  );
}

export function spanishVoices(): SpeechSynthesisVoice[] {
  return (synthesis?.getVoices() ?? [])
    .filter((voice) => /^es\b/.test(language(voice)))
    .sort((one, other) => rank(one) - rank(other));
}

// El navegador puede tardar en cargar sus voces.
export function onVoicesChange(listener: () => void): () => void {
  synthesis?.addEventListener?.("voiceschanged", listener);
  return () => synthesis?.removeEventListener?.("voiceschanged", listener);
}

export function savedVoice(): string {
  return localStorage.getItem(VOICE_KEY) ?? "";
}

export function saveVoice(uri: string) {
  localStorage.setItem(VOICE_KEY, uri);
}

function split(text: string): string[] {
  const parts: string[] = [];
  for (const sentence of text.match(/[^.!?\n]+[.!?]*(?=\s|$)|\S+/g) ?? []) {
    let rest = sentence.trim();
    while (rest.length > MAX_PHRASE) {
      const space = rest.lastIndexOf(" ", MAX_PHRASE);
      const end = space > 0 ? space : MAX_PHRASE;
      parts.push(rest.slice(0, end));
      rest = rest.slice(end).trim();
    }
    if (rest) {
      parts.push(rest);
    }
  }
  return parts;
}

// En iPhone solo se puede hablar si la primera frase sale de un toque.
export function unlockSpeech() {
  synthesis?.cancel();
  synthesis?.speak(new SpeechSynthesisUtterance(""));
}

export function stopSpeaking() {
  synthesis?.cancel();
}

// Termina al acabar de hablar o al callarlo. Es falso si no hay una voz en español.
export async function speak(text: string): Promise<boolean> {
  const voices = spanishVoices();
  const voice =
    voices.find((option) => option.voiceURI === savedVoice()) ?? voices[0];
  if (!synthesis || !voice) {
    return false;
  }

  synthesis.cancel();
  phrases = split(text).map((part) => {
    const phrase = new SpeechSynthesisUtterance(part);
    phrase.voice = voice;
    phrase.lang = voice.lang;
    return phrase;
  });
  const last = phrases.at(-1);
  if (last) {
    await new Promise<void>((resolve) => {
      for (const phrase of phrases) {
        // Callarlo da un error en cada frase que faltaba.
        phrase.onerror = () => resolve();
        synthesis.speak(phrase);
      }
      last.onend = () => resolve();
    });
  }
  return true;
}
