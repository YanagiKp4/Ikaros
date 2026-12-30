"""Pedidos que se resuelven en la PC, sin preguntar al asistente ni gastar su cuota."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from .wake import plain


@dataclass(frozen=True)
class OpenApp:
    name: str


@dataclass(frozen=True)
class FindFile:
    words: str
    folder: bool = False


@dataclass(frozen=True)
class Volume:
    """Un cambio, un nivel exacto o silencio."""

    change: int = 0
    level: int | None = None
    muted: bool | None = None


Command = OpenApp | FindFile | Volume

NUMBERS = {
    "cero": 0, "cinco": 5, "diez": 10, "quince": 15, "veinte": 20, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
    "noventa": 90, "cien": 100, "maximo": 100, "minimo": 5, "la mitad": 50,
}
_NUMBER = rf"(\d{{1,3}}|{'|'.join(NUMBERS)})"
_THE = r"(?:(?:el|la|los|las|un|una|mi|mis|al)\s+)*"
_KIND = r"(archivo|documento|carpeta|pdf|excel|word|foto|imagen|video)s?"
_NAMED = r"(?:\s+(?:que se llama|llamad[oa]|con nombre|de|del|sobre))*"

# "Quiero que abras", "me puedes abrir por favor": se reducen a "abre".
_POLITE = re.compile(
    r"(?:(?:por favor|porfa|porfavor|ahora|entonces|a ver|bueno|ya|"
    r"(?:yo )?(?:quiero|quisiera|necesito|deseo|me gustaria)(?: que)?(?: me)?|"
    r"(?:me |te )?(?:puedes|podrias|podras|pido|ayudas|ayudame)(?: que| a)?(?: me)?|"
    r"(?:vas|ve) a|me)\s+)+"
)
_ENDING = re.compile(r"(?:\s+(?:por favor|porfa|porfavor|ahora|ahorita|ya|gracias))+$")
_VERBS = {
    "abras": "abre", "abran": "abre", "abra": "abre", "abri": "abre",
    "inicies": "inicia", "iniciar": "inicia", "ejecutes": "ejecuta",
    "ejecutar": "ejecuta", "lances": "lanza", "lanzar": "lanza",
    "busques": "busca", "buscar": "busca", "encuentres": "encuentra",
    "encontrar": "encuentra", "subas": "sube", "subir": "sube", "aumentes": "aumenta",
    "aumentar": "aumenta", "bajes": "baja", "bajar": "baja", "reduzcas": "reduce",
    "reducir": "reduce", "pongas": "pon", "poner": "pon", "ponme": "pon",
    "silencies": "silencia", "silenciar": "silencia", "quites": "quita",
    "quitar": "quita", "actives": "activa", "activar": "activa",
    "devuelvas": "devuelve", "devolver": "devuelve",
}

_LEVEL = re.compile(rf"\bvolumen\b.*?\b(?:a|al|en)\s+(?:el\s+)?{_NUMBER}\b")
_FIND = re.compile(
    rf"(?:busca(?:me|r)?|encuentra|abre(?:me)?|abrir|donde esta)\s+{_THE}{_KIND}"
    rf"{_NAMED}\s+{_THE}(.+)"
)
# El transcriptor confunde "abre" con "habré".
_OPEN = re.compile(
    rf"(?:h?a[bv]r(?:e|es|eme|ir|i)|inicia|ejecuta|lanza)\s+{_THE}"
    r"(?:(?:programa|aplicacion|app|pagina)\s+(?:de\s+)?)?(.+)"
)


_MUTE = re.compile(rf"silencia.*|mutea.*|quita {_THE}(?:sonido|volumen)")
_UNMUTE = re.compile(rf"(?:activa|pon|devuelve) {_THE}sonido|quita {_THE}silencio")


def _parse_volume(text: str) -> Volume | None:
    if level := _LEVEL.search(text):
        said = level[1]
        return Volume(level=min(int(said) if said.isdecimal() else NUMBERS[said], 100))
    if re.search(r"\b(sube|subir|subele|aumenta|mas)\b", text):
        return Volume(change=10)
    if re.search(r"\b(baja|bajar|bajale|reduce|menos)\b", text):
        return Volume(change=-10)
    return None


def _direct(text: str) -> str:
    """El pedido sin rodeos, con el verbo como orden."""
    text = _ENDING.sub("", _POLITE.sub("", text, count=1) if _POLITE.match(text) else text)
    verb, _, rest = text.partition(" ")
    return f"{_VERBS.get(verb, verb)} {rest}".strip()


def _parse_one(text: str) -> Command | None:
    text = _direct(text)
    if _MUTE.fullmatch(text):
        return Volume(muted=True)
    if _UNMUTE.fullmatch(text):
        return Volume(muted=False)
    if "volumen" in text:
        return _parse_volume(text)
    if found := _FIND.fullmatch(text):
        return FindFile(found[2], folder=found[1] == "carpeta")
    if opened := _OPEN.fullmatch(text):
        return OpenApp(opened[1])
    return None


def parse(text: str) -> list[Command]:
    """Los pedidos para la PC. Vacío si es para el asistente."""
    clean = re.sub(r"[^\w\s]", " ", plain(text))
    clean = re.sub(r"\s+", " ", clean).strip()
    parts = clean.split(" y ")
    if len(parts) > 1:
        several = [_parse_one(part) for part in parts]
        # Si una parte es para el asistente, la frase entera es para él.
        return several if all(several) else []
    one = _parse_one(clean)
    return [one] if one else []


def _letters(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", plain(name))


def closest(said: str, names: list[str]) -> str | None:
    """El nombre más parecido a lo que se oyó: "potifi" es Spotify."""
    wanted = _letters(said)
    if not wanted:
        return None

    def score(name: str) -> float:
        whole = _letters(name)
        if wanted == whole:
            return 2
        words = [_letters(word) for word in re.split(r"[\s\-_.]+", name)]
        if wanted in words or (len(wanted) > 3 and whole.startswith(wanted)):
            # Entre "Word" y "Word Viewer", el más corto.
            return 1.5 - len(whole) / 1000
        # Un parecido casual en nombres cortos abriría otro programa.
        if len(wanted) < 4:
            return 0
        return max(
            SequenceMatcher(None, wanted, option).ratio()
            for option in [whole, *words] if option
        )

    best = max(filter(_letters, names), key=score, default=None)
    return best if best is not None and score(best) >= 0.72 else None
