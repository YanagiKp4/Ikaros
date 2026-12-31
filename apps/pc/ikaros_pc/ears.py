"""Escucha el micrófono y decide qué frases son para Ikaros.

Todo ocurre en la memoria de la PC. Lo que no empieza con su nombre se descarta: no se
guarda, no se registra y no se envía.
"""
import queue
import re
import time
from collections.abc import Callable

import numpy as np

from .wake import split_wake

RATE = 16000
BLOCK = 512
# Para saber si lo llamaron basta con el inicio de la frase.
WAKE_SAMPLES = int(RATE * 2.5)
WAIT_SECONDS = 8
# Lo que se espera el resto de una frase que quedó a medias.
REST_SECONDS = 4
# Una frase no termina en estas palabras: quien habla está pensando lo que sigue.
_UNFINISHED = re.compile(
    r"(?:…|\.\.\.|,|\b(?:de|del|en|el|la|los|las|un|una|a|al|y|o|que|por|para|con|mi|mis|"
    r"pon|ponga|pongas|poner|busca|busques|buscar|escribe|escribas|escribir|abre|abras|"
    r"abrir|reproduce|reproduzcas)\.?)\s*$",
    re.IGNORECASE,
)
# "Abre YouTube" suele seguir con "y pon...": se espera un momento.
MORE_SECONDS = 1.5
_MAY_FOLLOW = re.compile(
    r"\babr\w+ (?:el |la )?(?:you ?tube|yo tu[bv]e|o tube|yutube?|spotify|google|netflix|tiktok|wikipedia|"
    r"whatsapp)\W*$", re.IGNORECASE,
)
# El detector de voz corta la "I" de "Ikaros": se recupera un poco de audio anterior.
LEAD_SAMPLES = int(RATE * 0.4)
MEMORY_SAMPLES = RATE * 25


class Ears:
    def __init__(
        self,
        vad,
        transcribe: Callable[[np.ndarray], str],
        on_request: Callable[[str], None],
        on_wake: Callable[[], None],
        on_silence: Callable[[], None],
        learned: set[str] = frozenset(),
        clock: Callable[[], float] = time.monotonic,
    ):
        self._vad = vad
        self._transcribe = transcribe
        self._on_request = on_request
        self._on_wake = on_wake
        self._on_silence = on_silence
        self.learned = set(learned)
        self._clock = clock
        self._waiting_until: float | None = None
        self._partial = ""
        self._on_name: Callable[[str], None] | None = None
        self._closed = False
        self._recent = np.zeros(0, dtype=np.float32)
        # Cuántas muestras oyó el detector desde que se abrió.
        self._heard = 0
        self.level = 0.0

    def expect_request(self):
        """La próxima frase es un pedido, aunque no diga "Ikaros"."""
        self._waiting_until = self._clock() + WAIT_SECONDS

    def expect_name(self, on_name: Callable[[str], None] | None):
        """Mientras aprende, cada frase es la persona diciendo "Ikaros"."""
        self._on_name = on_name

    @property
    def waiting(self) -> bool:
        return self._waiting_until is not None

    def close(self):
        """Mientras Ikaros habla o piensa, no debe oírse a sí mismo."""
        self._closed = True
        self._waiting_until = None
        self._partial = ""
        self.level = 0.0

    def open(self):
        self._vad.reset()
        while not self._vad.empty():
            self._vad.pop()
        self._recent = self._recent[:0]
        self._heard = 0
        self._closed = False

    def feed(self, block: np.ndarray):
        if self._closed:
            return
        self.level = float(np.sqrt(np.mean(block ** 2)))
        self._recent = np.concatenate([self._recent, block])[-MEMORY_SAMPLES:]
        self._heard += len(block)
        self._vad.accept_waveform(block)
        while not self._closed and not self._vad.empty():
            segment = self._vad.front
            start = segment.start - (self._heard - len(self._recent))
            end = start + len(segment.samples)
            samples = self._recent[max(start - LEAD_SAMPLES, 0):end]
            self._vad.pop()
            self._hear(samples)
        if (
            self._waiting_until is not None
            and self._clock() > self._waiting_until
            and not self._vad.is_speech_detected()
        ):
            self._waiting_until = None
            if self._partial:
                partial, self._partial = self._partial, ""
                self._on_request(partial)
            else:
                self._on_silence()

    def _hear(self, samples: np.ndarray):
        if self._on_name:
            self._on_name(self._transcribe(samples[:WAKE_SAMPLES]))
            return
        if self.waiting:
            text = self._transcribe(samples).strip()
            if text:
                self._waiting_until = None
                called = split_wake(text, self.learned)
                if called == "" and not self._partial:
                    self.expect_request()
                else:
                    self._receive(called or text)
            return

        text = self._transcribe(samples[:WAKE_SAMPLES])
        if split_wake(text, self.learned) is None:
            return
        if len(samples) > WAKE_SAMPLES:
            text = self._transcribe(samples)
        request = split_wake(text, self.learned)
        if request:
            self._receive(request)
        else:
            self.expect_request()
            self._on_wake()

    def _receive(self, text: str):
        """Lo entrega, o espera el resto si la persona hizo una pausa a media frase."""
        if self._partial:
            text = f"{self._partial.rstrip(' .,…')} {text}"
            self._partial = ""
        elif (cut := _UNFINISHED.search(text)) or _MAY_FOLLOW.search(text):
            self._partial = text
            self._waiting_until = self._clock() + (REST_SECONDS if cut else MORE_SECONDS)
            self._on_wake()
            return
        self._on_request(text)


def find_microphones():
    """Vuelve a mirar qué está conectado: la lista se hace una sola vez al empezar."""
    import sounddevice

    sounddevice._terminate()
    sounddevice._initialize()


def listen(ears: Ears, running: Callable[[], bool], on_open: Callable[[], None]):
    """Pasa el micrófono a los oídos hasta que se apague."""
    import sounddevice

    blocks: queue.Queue = queue.Queue(maxsize=400)

    def receive(data, _frames, _time, _status):
        try:
            blocks.put_nowait(data[:, 0].copy())
        except queue.Full:
            # Si la PC no alcanza, se pierde audio en vez de acumular atraso.
            pass

    with sounddevice.InputStream(
        samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32", callback=receive
    ):
        on_open()
        while running():
            try:
                ears.feed(blocks.get(timeout=0.5))
            except queue.Empty:
                continue
