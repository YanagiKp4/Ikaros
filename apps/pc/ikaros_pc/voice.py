"""Lee en voz alta con una voz en español que funciona dentro de la PC."""
import queue
import re
import threading

import numpy as np


def speakable(text: str) -> str:
    """El texto como se dice: "16:30" es "16 y 30"."""
    text = re.sub(r"\b(\d{1,2}):00\b", r"\1 en punto", text)
    text = re.sub(r"\b(\d{1,2}):0(\d)\b", r"\1 y \2", text)
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b", r"\1 y \2", text)
    text = re.sub(r"S/\s*(\d[\d.,]*\d|\d)", r"\1 soles", text)
    text = re.sub(r"[«»\"*_#<>📎]", " ", text)
    return re.sub(r"[^\S\n]+", " ", text).strip()


def phrases(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;:])\s+|\n+", speakable(text))
    return [part.strip() for part in parts if re.search(r"\w", part)]


class Voice:
    def __init__(self, engine):
        self._engine = engine
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def say(self, text: str):
        """Habla y termina al acabar o al callarlo."""
        import sounddevice

        self._stop.clear()
        # Prepara la frase siguiente mientras suena la anterior.
        ready: queue.Queue = queue.Queue(maxsize=2)

        def prepare():
            for phrase in phrases(text):
                if self._stop.is_set():
                    break
                ready.put(np.array(
                    self._engine.generate(phrase, speed=1.05).samples, dtype=np.float32
                ))
            ready.put(None)

        threading.Thread(target=prepare, daemon=True).start()
        rate = self._engine.sample_rate
        size = rate // 10
        with sounddevice.OutputStream(
            samplerate=rate, channels=1, dtype="float32"
        ) as speaker:
            while (samples := ready.get()) is not None:
                for start in range(0, len(samples), size):
                    if self._stop.is_set():
                        break
                    speaker.write(samples[start:start + size].reshape(-1, 1))
            if self._stop.is_set():
                speaker.abort()
