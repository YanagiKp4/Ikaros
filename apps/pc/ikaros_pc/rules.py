"""Qué puede hacer el modo piloto solo, qué debe preguntar y qué no hace nunca.

Lo decide el programa y no el modelo: el modelo lee páginas que escribe cualquiera.
Lo que no está en la lista segura se pregunta.
"""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .wake import plain


@dataclass
class Element:
    number: int
    # button, check, choice, field, address, link, item, tab, menu, document, text
    kind: str
    name: str
    value: str = ""
    focused: bool = False
    password: bool = False
    handle: object = field(default=None, repr=False, compare=False)


@dataclass
class Window:
    title: str
    program: str
    elements: list[Element]
    handle: object = field(default=None, repr=False, compare=False)

    @property
    def address(self) -> str:
        return next((e.value for e in self.elements if e.kind == "address"), "")

    def element(self, number) -> Element | None:
        return next((e for e in self.elements if e.number == number), None)

    @property
    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.focused), None)


@dataclass(frozen=True)
class Action:
    """Lo que propone el modelo."""

    name: str
    number: int | None = None
    text: str = ""


@dataclass(frozen=True)
class Ask:
    question: str


@dataclass(frozen=True)
class Refuse:
    reason: str


# Con ellos se podría ejecutar cualquier cosa, apagar protecciones o ver claves.
_PROGRAMS = {
    "powershell", "powershell_ise", "pwsh", "cmd", "windowsterminal", "openconsole",
    "conhost", "wt", "regedit", "taskmgr", "mmc", "sechealthui", "msiexec", "wscript",
    "cscript", "mshta", "python", "pythonw", "keepass", "keepassxc", "1password",
    "bitwarden", "lastpass", "consent", "credentialuibroker",
}
_BANK_HOSTS = (
    "bcp", "viabcp", "interbank", "bbva", "scotiabank", "banbif", "pichincha", "bn",
    "banconacion", "mibanco", "falabella", "ripley", "yape", "plin", "paypal", "wise",
    "binance", "coinbase", "stripe", "culqi", "niubiz", "izipay", "mercadopago",
    "westernunion", "remitly", "revolut", "n26", "santander", "caixabank", "bancolombia",
)
_BANK_TITLE = re.compile(
    r"\b(banco|bank|banca|bcp|interbank|bbva|scotiabank|yape|plin|paypal|binance|"
    r"mercado pago|bitwarden|keepass|1password|lastpass)\b"
)
_PASSWORD = re.compile(
    r"\b(contrasenas?|password|passcode|clave|pin|cvv|cvc|codigo de seguridad|"
    r"numero de (?:la )?tarjeta|card number|codigo de verificacion|token)\b"
)
# Cambian algo fuera de la pantalla, o no se pueden deshacer.
_RISKY = re.compile(
    r"\b(envi\w*|manda\w*|send\w*|compra\w*|buy\w*|paga\w*|pay|pago|checkout|pedido|"
    r"order\w*|elimin\w*|borra\w*|delete\w*|remove\w*|quitar|vacia\w*|descart\w*|"
    r"discard|publica\w*|post|publish|compart\w*|share|suscrib\w*|subscribe|unirse|join|"
    r"acepta\w*|accept|confirm\w*|autoriz\w*|authorize|permit\w*|allow|instala\w*|"
    r"install|descarga\w*|download|transfer\w*|reserva\w*|book|contrata\w*|firma\w*|"
    r"sign|cerrar sesion|log ?out|sign out|iniciar sesion|log ?in|registra\w*|bloquea\w*|"
    r"block|reporta\w*|denunci\w*|llama\w*|call|responde\w*|reply|reenvia\w*|forward|"
    r"guarda\w*|save|reemplaza\w*|replace|restablec\w*|reset|formate\w*|desactiv\w*|"
    r"activa\w*|disable|enable|apaga\w*|reinicia\w*|me gusta|like|seguir|follow)\b"
)
_SAFE_BUTTON = re.compile(
    r"(buscar?|search|reproduc\w*|play|pausar?|pause|siguiente|next|anterior|previous|"
    r"atras|back|adelante|recargar|actualizar esta pagina|refresh|reload|"
    r"volver a cargar|nueva pestana|new tab|inicio|home|menu|mas|more|mostrar\w*|show|"
    r"ver|expandir|contraer|minimizar|maximizar|restaurar|pantalla completa|full screen|"
    r"silenciar|mute|activar sonido|unmute|subtitulos|omitir|skip|borrar busqueda|"
    r"clear search query|cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|mas|menos|"
    r"igual a|multiplicar por|dividir por|\d)\b"
)
_SEARCH = re.compile(r"\b(busc\w*|busqueda|search|encontrar|find)\b")
_MOVES = {"click", "write", "press", "scroll", "open"}
# Enter puede enviar un mensaje; Espacio puede apretar un botón.
SAFE_KEYS = {"escape", "tab", "up", "down", "left", "right", "pageup", "pagedown"}
KEYS = SAFE_KEYS | {"enter"}
MAX_TEXT = 1000


def is_search(element: Element | None) -> bool:
    return element is not None and (
        element.kind == "address" or bool(_SEARCH.search(plain(element.name)))
    )


def host(address: str) -> str:
    text = address.strip()
    if not text or " " in text:
        return ""
    try:
        parts = urlsplit(text if "://" in text else f"https://{text}")
        return parts.hostname or ""
    except ValueError:
        return ""


def off_limits(window: Window) -> str | None:
    """Por qué no debe tocar ni leer esta ventana, si es el caso."""
    program = plain(window.program).removesuffix(".exe")
    if program in _PROGRAMS:
        return "Esa ventana no la manejo por seguridad."
    labels = host(window.address).split(".")
    if any(label in _BANK_HOSTS for label in labels) or _BANK_TITLE.search(
        plain(window.title)
    ):
        return "No uso páginas de bancos ni de pagos. Esa parte hazla tú."
    if any(element.password for element in window.elements):
        return "Hay un campo de contraseña. Escríbela tú y vuelve a pedírmelo."
    return None


def _short(text: str, size: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else f"{text[:size - 1]}…"


def _judge_write(action: Action, element: Element) -> Ask | Refuse | None:
    if element.kind not in ("field", "address", "document"):
        return Refuse("Ahí no se puede escribir.")
    if element.password or _PASSWORD.search(plain(element.name)):
        return Refuse("No escribo contraseñas, claves ni tarjetas.")
    if not action.text.strip() or len(action.text) > MAX_TEXT:
        return Refuse("Ese texto no se puede escribir.")
    # Una dirección puede llevar datos en el enlace o abrir algo que no es una página.
    if element.kind == "address" and re.search(r"\S[./:\\]\S|^\w+:", action.text):
        return Ask(f"¿Abro la dirección {_short(action.text, 120)}?")
    if element.value.strip() and not is_search(element):
        return Ask(
            f"¿Escribo “{_short(action.text)}” en “{_short(element.name)}”? "
            "Ese campo ya tiene texto."
        )
    return None


def judge(action: Action, window: Window) -> Ask | Refuse | None:
    """Nada si puede hacerlo ya, una pregunta para la persona o por qué no lo hace."""
    if action.name not in _MOVES:
        return Refuse("Esa acción no existe.")
    if action.name in ("scroll", "open"):
        return None

    if action.name == "press":
        if action.text not in KEYS:
            return Refuse("Esa tecla no la uso.")
        if action.text in SAFE_KEYS or is_search(window.focused):
            return None
        place = window.focused.name if window.focused else window.title
        return Ask(f"¿Presiono Enter en “{_short(place or window.title)}”?")

    element = window.element(action.number)
    if element is None:
        return Refuse("Ese elemento no está en la pantalla.")
    if element.kind == "text":
        return Refuse("Es solo texto, no se puede tocar.")
    if action.name == "write":
        return _judge_write(action, element)

    name = plain(element.name).strip()
    if element.password or _PASSWORD.search(name) and element.kind == "field":
        return Refuse("No toco campos de contraseña ni de tarjeta.")
    if element.kind in ("field", "address", "document"):
        return None
    question = Ask(f"¿Toco “{_short(element.name) or 'un botón sin nombre'}”?")
    if not name or _RISKY.search(name) and not re.match(r"borrar busqueda", name):
        return question
    if element.kind in ("link", "item", "tab", "menu"):
        return None
    return None if _SAFE_BUTTON.match(name) else question


def for_model(text: str, size: int = 100) -> str:
    """Sin números largos: tarjetas, cuentas o teléfonos no salen de la PC."""
    return _short(re.sub(r"\d(?:[ .-]?\d){8,}", "•••", text), size)
