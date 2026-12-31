"""Búsquedas en sitios conocidos: se abren ya hechas, sin escribir en la pantalla."""
import re
from dataclasses import dataclass
from unicodedata import normalize
from urllib.parse import quote

from .wake import plain

# "{}" es lo que se busca. El nombre es también el que aparece en el título de la ventana.
PAGES = {
    "YouTube": "https://www.youtube.com/results?search_query={}",
    "Google": "https://www.google.com/search?q={}",
    "Spotify": "https://open.spotify.com/search/{}",
    "Wikipedia": "https://es.wikipedia.org/w/index.php?search={}",
    "TikTok": "https://www.tiktok.com/search?q={}",
    "Netflix": "https://www.netflix.com/search?q={}",
}
_PLAYERS = {"YouTube", "Spotify"}
# Como los escribe el transcriptor.
YOUTUBE_HEARD = (
    "you tube", "yutub", "yutube", "yo tuve", "yo tube", "yo tu", "o tube", "youtu",
)
_HEARD = {plain(name): name for name in PAGES} | dict.fromkeys(YOUTUBE_HEARD, "YouTube")
_SITE = (
    r"(?:(?:el|la) )?(?:(?:buscador|pagina|barra) (?:de busqueda )?de )?"
    rf"(?P<site>{'|'.join(sorted(_HEARD, key=len, reverse=True))})"
)
_PLAY = r"(?:pon|ponga|pongas|poner|ponme|reproduce|reproduzca|reproduzcas|reproducir|toca|toques)"
_VERB = (
    rf"(?P<verb>{_PLAY}|busca|busque|busques|buscar|buscame|"
    r"escribe|escriba|escribas|escribir)"
)
_POLITE = (
    r"(?:(?:por favor|quiero|quisiera|necesito|puedes|podrias|que|me|ahora|y|luego|"
    r"despues) )*"
)
_GO = r"(?:h?abr\w+|abras|abra|entra|entres|entrar|ve|vayas|anda)(?: a| en)? "
_WORDS = r"(?P<words>.+)"
_SHAPES = [re.compile(shape) for shape in (
    rf"{_POLITE}(?:{_GO}|en ){_SITE} {_POLITE}{_VERB} {_WORDS}",
    rf"{_POLITE}{_VERB} (?:en|a) {_SITE} {_WORDS}",
    rf"{_POLITE}{_VERB} {_WORDS} (?:en|de) {_SITE}",
)]
# Sin decir dónde, la música y los videos se buscan en YouTube.
_MUSIC = re.compile(
    rf"{_POLITE}(?P<verb>{_PLAY}) (?P<words>(?:una? )?(?:musica|cancion|video)\b.*|"
    r"(?:el|la) (?:musica|cancion|video) .+)"
)
_ENDING = re.compile(r"(?: (?:por favor|porfa|gracias|ahora))+$")
_ARTICLE = re.compile(r"^(?:una?|el|la) (?=(?:musica|cancion|video)\b)")
# Se refiere a lo que ya está en la pantalla.
_ON_SCREEN = re.compile(
    r"^(?:(?:el|la) )?(?:primer|segund|tercer|ultim|siguiente|anterior)\w*"
    r"(?: (?:video|cancion|resultado|tema)\b|$)|"
    r"^(?:es[ea]|est[ea])\b|\b(?:pausa|volumen|pantalla)\b"
)
# "Busca rock y reproduce el primero": lo que sigue lo hace el piloto.
_THEN = re.compile(
    rf" y (?:luego |despues )?(?:me |lo |la )?(?:{_PLAY}|haz|hagas|dale|abre|abras|entra|"
    r"entres|elige|selecciona|manda|envia)(?:lo|la)?\b.*"
)


@dataclass(frozen=True)
class Search:
    site: str
    words: str
    # Falta tocar un resultado.
    more: bool

    @property
    def url(self) -> str:
        return PAGES[self.site].format(quote(self.words, safe=""))


def tidy(text: str) -> tuple[str, str]:
    """Sin signos, y lo mismo en minúsculas y sin tildes, letra por letra."""
    said = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalize("NFC", text))).strip()
    clean = plain(said)
    return (said if len(said) == len(clean) else clean), clean


def parse_search(text: str) -> Search | None:
    said, clean = tidy(text)
    clean = _ENDING.sub("", clean)
    site = "YouTube"
    for shape in _SHAPES:
        if match := shape.fullmatch(clean):
            site = _HEARD[match["site"]]
            break
    else:
        match = _MUSIC.fullmatch(clean)
        if not match:
            return None
    start, words = match.start("words"), match["words"]
    then = _THEN.search(words)
    if then:
        words = words[:then.start()]
    if article := _ARTICLE.match(words):
        start += article.end()
        words = words[article.end():]
    if not words or _ON_SCREEN.search(words):
        return None
    # "En el buscador pon...": solo quiere ver los resultados.
    play = (
        re.fullmatch(_PLAY, match["verb"]) and site in _PLAYERS
        and "buscador" not in clean
    )
    return Search(site, said[start:start + len(words)], bool(then or play))
