"""El programa de Windows, sin micrófono ni modelos."""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).parents[1] / "apps" / "pc"))

from ikaros_pc import config, windows  # noqa: E402
from ikaros_pc.commands import FindFile, OpenApp, Volume, closest, parse  # noqa: E402
from ikaros_pc.ears import BLOCK, Ears  # noqa: E402
from ikaros_pc.voice import phrases, speakable  # noqa: E402
from ikaros_pc.wake import learnable, split_wake  # noqa: E402


@pytest.mark.parametrize("heard, request_", [
    ("Ikaros, abre Chrome.", "abre chrome"),
    ("Y caros, ¿qué tengo mañana?", "qué tengo mañana"),
    ("Oye Ícaros, sube el volumen", "sube el volumen"),
    ("Ikaros.", ""),
])
def test_wake_word_is_found(heard, request_):
    found = split_wake(heard, set())
    assert found is not None
    assert found.lower().strip(" .¿?") == request_


@pytest.mark.parametrize("heard", [
    "Los zapatos están caros este mes",
    "Mañana voy al banco",
    "Le conté a mi hermano que Ikaros habla",
    "",
])
def test_other_conversations_are_ignored(heard):
    assert split_wake(heard, set()) is None


def test_learned_name_is_accepted():
    name = learnable("Y carajos.")
    assert name
    assert split_wake("Y carajos, abre Chrome", {name}) is not None


@pytest.mark.parametrize("text, expected", [
    ("Abre Chrome", [OpenApp("chrome")]),
    ("Pon el volumen a 30", [Volume(level=30)]),
    ("Busca el archivo presupuesto", [FindFile("presupuesto", False)]),
    ("Quiero que abras Google Chrome.", [OpenApp("google chrome")]),
    ("¿Me puedes abrir Spotify, por favor?", [OpenApp("spotify")]),
    ("Necesito que me abras el Word", [OpenApp("word")]),
    ("Por favor, ¿podrías subir el volumen?", [Volume(change=10)]),
    ("Quiero que bajes el volumen y abras YouTube",
     [Volume(change=-10), OpenApp("youtube")]),
    ("Quisiera que busques el archivo presupuesto", [FindFile("presupuesto", False)]),
    ("Quiero que pongas el volumen a 40", [Volume(level=40)]),
    ("Quiero que me recuerdes pagar la luz mañana", None),
    ("¿Puedes ver mis correos?", None),
    ("Necesito una nota que diga comprar pan", None),
    ("¿Qué tengo mañana?", None),
    ("Busca en mi correo si hay trabajo", None),
    ("Recuérdame abrir la tienda a las 9", None),
])
def test_only_pc_requests_stay_in_the_pc(text, expected):
    assert (parse(text) or None) == expected


def test_closest_program_tolerates_mishearing():
    assert closest("potifi", ["Spotify", "Excel"]) == "Spotify"
    assert closest("lavadora", ["Spotify", "Excel"]) is None


def test_opens_edge_when_heard_in_spanish(monkeypatch):
    opened = []
    monkeypatch.setattr(windows, "start_menu", lambda: {"Microsoft Edge": "MSEdge"})
    monkeypatch.setattr(windows.subprocess, "Popen", opened.append)

    answer = windows.Computer().run(parse("Quiero que abras eje."))

    assert answer == "Abriendo Microsoft Edge."
    assert opened == [["explorer.exe", "shell:AppsFolder\\MSEdge"]]


class FakeVad:
    """Una frase por cada llamada a "say"."""

    def __init__(self):
        self.segments = []
        self.total = 0

    def reset(self):
        self.total = 0

    def empty(self):
        return not self.segments

    def pop(self):
        self.segments.pop(0)

    @property
    def front(self):
        return self.segments[0]

    def accept_waveform(self, block):
        start = self.total
        self.total += len(block)
        self.segments.append(
            type("Segment", (), {"start": start, "samples": block})
        )

    def is_speech_detected(self):
        return False


@pytest.fixture
def ears():
    heard, events, now = [], [], [0.0]
    result = Ears(
        FakeVad(), lambda _: heard.pop(0), events.append,
        lambda: events.append("wake"), lambda: events.append("silence"),
        clock=lambda: now[0],
    )

    def say(text):
        heard.append(text)
        result.feed(np.zeros(BLOCK, dtype=np.float32))
        heard.clear()

    return result, say, events, now


def test_what_is_not_for_ikaros_is_dropped(ears):
    _, say, events, _ = ears
    say("Mi clave del banco es 1234")
    assert events == []


def test_waits_for_the_rest_of_a_sentence(ears):
    _, say, events, _ = ears
    say("Ikaros, quiero que en el buscador de YouTube pongas...")
    assert events == ["wake"]
    say("rock en español")
    assert events[-1] == "Quiero que en el buscador de YouTube pongas rock en español"


def test_opening_a_site_waits_for_what_follows(ears):
    _, say, events, now = ears
    say("Ikaros, abre YouTube.")
    say("Y pon rock.")
    assert events[-1] == "Abre YouTube Y pon rock."
    say("Ikaros, abre YouTube.")
    now[0] += 2
    say("")
    assert events[-1] == "Abre YouTube."


def test_half_a_sentence_is_still_answered(ears):
    _, say, events, now = ears
    say("Ikaros, busca")
    now[0] = 5
    say("")
    assert events == ["wake", "Busca"]


def test_name_then_request(ears):
    _, say, events, _ = ears
    say("Ikaros")
    say("qué tengo mañana")
    say("esto ya no es para él")
    assert events == ["wake", "qué tengo mañana"]


def test_silence_after_the_name_stops_listening(ears):
    _, say, events, now = ears
    say("Ikaros")
    now[0] = 60
    say("")
    say("hablando con otra persona")
    assert events == ["wake", "silence"]


def test_closed_ears_hear_nothing(ears):
    result, say, events, _ = ears
    result.close()
    say("Ikaros, abre Chrome")
    assert events == []


@pytest.mark.parametrize("text, address", [
    ("https://ikaros.ejemplo.dev/notas?x=1", "https://ikaros.ejemplo.dev"),
    (" ikaros.ejemplo.dev ", "https://ikaros.ejemplo.dev"),
    ("http://localhost:5173", "http://localhost:5173"),
    ("http://ikaros.ejemplo.dev", None),
    ("https://alguien@ejemplo.dev", None),
    ("javascript:alert(1)", None),
    ("hola", None),
])
def test_address(text, address):
    assert config.clean_address(text) == address


def test_settings_survive_a_damaged_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FOLDER", tmp_path)
    monkeypatch.setattr(config, "FILE", tmp_path / "ajustes.json")
    settings = config.Settings(address="https://a.dev", learned=["caros"], trained=True)
    config.save(settings)
    assert config.load() == settings
    config.FILE.write_text("{", encoding="utf-8")
    assert config.load() == config.Settings()


def test_find_files_by_name(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "presupuesto.js").touch()
    (tmp_path / "Casa").mkdir()
    (tmp_path / "Casa" / "Presupuesto de baño.xlsx").touch()
    names = [p.name for p in windows.find_files("presupuesto bano", False, [tmp_path])]
    assert names == ["Presupuesto de baño.xlsx"]
    assert [p.name for p in windows.find_files("casa", True, [tmp_path])] == ["Casa"]


def test_voice_reads_hours_and_skips_symbols():
    assert speakable("A las 16:30 paga S/ 50") == "A las 16 y 30 paga 50 soles"
    assert phrases("Hola. ¿Todo bien?\n* \nListo") == ["Hola.", "¿Todo bien?", "Listo"]
