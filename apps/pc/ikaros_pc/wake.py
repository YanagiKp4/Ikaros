"""Reconoce si una frase transcrita empieza llamando a Ikaros."""
import re
from unicodedata import combining, normalize

GREETINGS = {"oye", "hola", "ey", "hey", "eh", "ok", "oi", "oli"}
# "Ikaros" no es una palabra del español: el transcriptor escribe algo parecido, como
# "y caros", "pícaros" o "fijaros". Se midió con seis voces sintéticas.
_NAME = re.compile(r"(od|[pfdt])?i[cj]ar+[oa][sz]")
_NAME_AFTER_GREETING = re.compile(r"i?(car+|carl)os")
# Nadie debe enseñarle estas como si fueran su nombre.
_COMMON = {"iclaro", "claro", "icarlos", "carlos", "gracias", "bueno"}
_WORD = re.compile(r"\w+")


def plain(text: str) -> str:
    """Minúsculas y sin tildes."""
    return "".join(
        letter for letter in normalize("NFD", text.lower()) if not combining(letter)
    )


def _sound(words: list[str]) -> str:
    return "".join(words).replace("y", "i").replace("k", "c").replace("q", "c")


def split_wake(text: str, learned: set[str] = frozenset()) -> str | None:
    """Lo que dijo después de "Ikaros", quizá vacío. None si no lo llamó."""
    words = list(_WORD.finditer(text))
    sounds = [plain(word.group()) for word in words]
    start = 1 if sounds and sounds[0] in GREETINGS else 0
    # Primero el nombre más largo: "y caros" y no solo "y".
    for count in (3, 2, 1):
        end = start + count
        if end > len(words):
            continue
        name = _sound(sounds[start:end])
        if (
            _NAME.fullmatch(name)
            or name in ("icaro", "caros") and count == 1
            or name in learned
            or start and _NAME_AFTER_GREETING.fullmatch(name)
        ):
            rest = text[words[end - 1].end():].lstrip(" ,.;:!?…-")
            return rest[:1].upper() + rest[1:]
    return None


def learnable(text: str) -> str | None:
    """Cómo escribió el transcriptor el nombre dicho por la persona, si sirve."""
    words = [plain(word) for word in _WORD.findall(text)]
    name = _sound(words)
    if len(words) > 3 or not 5 <= len(name) <= 12 or name in _COMMON:
        return None
    return name
