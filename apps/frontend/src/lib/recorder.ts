const MAX_SECONDS = 60;
// Sin voz al empezar, se deja de escuchar.
const WAIT_SECONDS = 8;
// Una pausa más larga que esto termina el pedido.
const PAUSE_SECONDS = 1.6;
const CHECK_MS = 50;
const QUIET_LEVEL = 0.012;
// La voz suena al menos esto por encima del ruido de fondo.
const VOICE_OVER_NOISE = 3;

export type Recording = {
  // Nada si no se oyó ninguna voz.
  audio: Promise<File | null>;
  level: () => number;
  finish: () => void;
  cancel: () => void;
};

export function canRecord(): boolean {
  return "MediaRecorder" in window && "mediaDevices" in navigator;
}

// Hay que llamarla desde un toque: si no, iPhone deja apagado el medidor de volumen.
export async function record(): Promise<Recording> {
  const context = new AudioContext();
  void context.resume();
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (cause) {
    void context.close();
    throw cause;
  }

  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  const recorder = new MediaRecorder(stream, { audioBitsPerSecond: 32_000 });
  const chunks: Blob[] = [];
  const started = performance.now();
  let level = 0;
  // El ruido de fondo sube despacio y baja enseguida, así la voz no cuenta como ruido.
  let noise = QUIET_LEVEL / VOICE_OVER_NOISE;
  let lastVoice: number | null = null;
  let measured = false;
  let cancelled = false;

  function finish() {
    if (recorder.state !== "inactive") {
      recorder.stop();
    }
  }

  const timer = window.setInterval(() => {
    const now = performance.now();
    if (now - started > MAX_SECONDS * 1000) {
      finish();
    }
    // Sin medidor no se sabe cuándo calló: termina con otro toque.
    if (context.state !== "running") {
      return;
    }
    measured = true;
    analyser.getFloatTimeDomainData(samples);
    level = Math.sqrt(
      samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length,
    );
    noise = Math.max(
      QUIET_LEVEL / VOICE_OVER_NOISE,
      Math.min(level, noise * 1.02),
    );
    if (level > noise * VOICE_OVER_NOISE) {
      lastVoice = now;
    }
    const silence = now - (lastVoice ?? started);
    if (silence > (lastVoice ? PAUSE_SECONDS : WAIT_SECONDS) * 1000) {
      finish();
    }
  }, CHECK_MS);

  const audio = new Promise<File | null>((resolve) => {
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.onstop = () => {
      window.clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      void context.close();
      const heard = lastVoice !== null || !measured;
      resolve(
        cancelled || !heard
          ? null
          : new File(chunks, "voz", { type: recorder.mimeType }),
      );
    };
  });
  recorder.start();

  return {
    audio,
    level: () => level,
    finish,
    cancel: () => {
      cancelled = true;
      finish();
    },
  };
}
