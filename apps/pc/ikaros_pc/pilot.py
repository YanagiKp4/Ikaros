"""Modo piloto: mira la ventana, pregunta el siguiente paso, lo comprueba y lo hace."""
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from .commands import OpenApp, parse
from .rules import Action, Ask, Refuse, Window, for_model, host, judge, off_limits
from .searches import Search, parse_search, tidy
from .wake import plain

MAX_STEPS = 15
# Cada paso gasta cuota del asistente: deja bastante para el resto del día.
MAX_STEPS_A_DAY = 80
STOPPED = "Me detuve."
TAKEN_OVER = "Me detuve porque se movió el mouse."

_ASKS_PILOT = re.compile(
    r"(?:quiero que |por favor )?(?:activa |activar |usa |con |en )?(?:el )?"
    r"(?:modo )?piloto\b[\s,:]*(?:y )?(.*)", re.S,
)
# Dónde: algo que está en la pantalla.
_PLACE = re.compile(
    r"\b(youtube|google|spotify|netflix|facebook|instagram|tiktok|wikipedia|whatsapp|"
    r"telegram|chrome|edge|navegador|buscador|pagina|pantalla|ventana|pestana|"
    r"word|excel|powerpoint|bloc de notas|paint|calculadora|explorador|video|cancion|"
    r"musica|playlist)\b"
)
# Qué: algo que se hace con el mouse o el teclado.
_MOVE = re.compile(
    r"\b(pon|ponga|pongas|poner|ponme|ponle|busca|busque|busques|buscar|buscame|"
    r"escrib\w*|reproduc\w*|reproduzca\w*|toca|toques|tocar|cierra|cierres|cerrar|"
    r"baja|bajes|bajar|sube|subas|subir|entra|entres|entrar|selecciona\w*|elige|elijas|"
    r"pausa|pauses|pausar|manda|mandes|mandar|envia|envies|enviar|dile|dale|haz|hagas|"
    r"abre|abras|abrir)\b"
)
_CLICK = re.compile(r"\b(?:haz|hagas|hacer|dale|da|des)(?: un)? clic\b")
_QUESTION = re.compile(
    r"(?:que|cual|cuales|quien|como|cuando|donde|cuanto|cuantos|por que|para que|"
    r"sabes|tengo|hay)\b"
)
_ABOUT_SAVED = re.compile(
    r"\b(notas?|tareas?|recordatorios?|recuerd\w*|recordar\w*|avis\w*|anot\w*|guarda\w*|"
    r"correos?|gmail|calendario|agenda\w*)\b"
)


@dataclass
class Job:
    request: str
    # El programa que se abre primero, sin gastar un paso del asistente.
    opens: OpenApp | None = None
    # Una búsqueda que se abre ya hecha.
    search: Search | None = None


def pilot_job(text: str) -> Job | None:
    """El trabajo para el piloto, o nada si no hace falta manejar la pantalla."""
    said, clean = tidy(text)
    if asked := _ASKS_PILOT.match(clean):
        # Con sus tildes: así se busca y así lo lee la inteligencia artificial.
        request = said[asked.start(1):] or text
        return Job(request, search=parse_search(request))
    if _ABOUT_SAVED.search(clean.replace("bloc de notas", "")):
        return None
    if not _QUESTION.match(clean) and (search := parse_search(text)):
        return Job(text, search=search)
    first, _, rest = clean.partition(" y ")
    commands = parse(first)
    if rest and len(commands) == 1 and isinstance(commands[0], OpenApp):
        return Job(text, commands[0])
    if commands or _QUESTION.match(clean):
        return None
    wanted = _CLICK.search(clean) or _PLACE.search(clean) and _MOVE.search(clean)
    return Job(text) if wanted else None


@dataclass
class Pilot:
    screen: object
    # Pide el siguiente paso. Un texto es por qué no se pudo.
    next_step: Callable[[dict], Action | str]
    # Pregunta con un botón y espera.
    allowed: Callable[[str], bool]
    open_app: Callable[[str], str]
    tell: Callable[[str], None]
    stop: threading.Event = field(default_factory=threading.Event)
    _written: str = ""
    _opened: set[str] = field(default_factory=set)

    def run(self, job: Job) -> str:
        """Lo que hay que decir al terminar."""
        history: list[str] = []
        done: list[tuple] = []
        self.tell("Mirando la pantalla")
        if job.opens:
            history.append(self._open(job.opens.name))
        elif job.search:
            # Ya se abrió: solo falta traerla adelante.
            self._opened.add(plain(job.search.site))
            self.screen.bring(job.search.site)
            history.append(
                f"Buscar “{job.search.words}” en {job.search.site}: hecho, se ven los "
                "resultados."
            )
        for _ in range(MAX_STEPS):
            if reason := self._stopped():
                return reason
            window = self.screen.read()
            if window is None:
                return "No veo ninguna ventana abierta."
            if problem := off_limits(window):
                return problem
            action = self.next_step(self._describe(job.request, window, history))
            if reason := self._stopped():
                return reason
            if isinstance(action, str):
                return action
            if action.name == "done":
                return action.text or "Listo."

            # Repetir lo mismo en la misma pantalla es estar atascado.
            attempt = (action, window.title, len(window.elements))
            if done.count(attempt) == 2:
                return "No pude avanzar más. Quedó hasta donde se ve en la pantalla."
            done.append(attempt)

            result = self._attempt(action, window)
            if result is None:
                return self._stopped() or STOPPED
            history.append(result)
        return "Era un trabajo muy largo. Quedó hasta donde se ve en la pantalla."

    def _stopped(self) -> str:
        """Por qué hay que detenerse, si hace falta."""
        if self.stop.is_set():
            return STOPPED
        return TAKEN_OVER if self.screen.taken_over() else ""

    def _attempt(self, action: Action, window: Window) -> str | None:
        """Qué pasó, para el siguiente paso. None si la persona lo detuvo."""
        what = self._name(action, window)
        verdict = judge(action, window)
        if isinstance(verdict, Refuse):
            return f"{what}: no permitido. {verdict.reason}"
        if isinstance(verdict, Ask):
            question = verdict.question
            if self._written and action.name != "write":
                question += f"\nLo que escribí: “{self._written}”"
            if not self.allowed(question):
                return None
            # Para contestar usó el mouse: eso no es quitarle el control.
            self.screen.forget_mouse()
        if self._stopped():
            return None
        self.tell(what)
        if action.name == "open":
            return self._open(action.text)
        if not self.screen.still_there(window, action):
            return f"{what}: la pantalla cambió antes de hacerlo."
        if action.name == "write":
            self._written = action.text
        if not self.screen.perform(action, window):
            return f"{what}: otra ventana lo tapa."
        self.screen.settle()
        return f"{what}: hecho."

    def _open(self, name: str) -> str:
        self.tell(f"Abrir {name}")
        if plain(name) in self._opened:
            # Quedó detrás de otra ventana: abrirlo otra vez solo suma pestañas.
            found = self.screen.bring(name)
            return f"{name} ya estaba abierto" + (
                " y ahora está adelante." if found else ", pero no encuentro su ventana."
            )
        self._opened.add(plain(name))
        answer = self.open_app(name)
        self.screen.bring(name)
        return answer

    @staticmethod
    def _name(action: Action, window: Window) -> str:
        element = window.element(action.number)
        place = f"“{for_model(element.name, 60)}”" if element else "la ventana"
        return {
            "click": f"Tocar {place}",
            "write": f"Escribir “{for_model(action.text, 60)}” en {place}",
            "press": f"Presionar {action.text}",
            "scroll": "Bajar la página" if action.text != "up" else "Subir la página",
            "open": f"Abrir {action.text}",
        }.get(action.name, action.name)

    @staticmethod
    def _describe(request: str, window: Window, history: list[str]) -> dict:
        return {
            "request": request,
            "title": for_model(window.title, 150),
            "program": window.program[:60],
            "elements": [
                {
                    "number": element.number, "kind": element.kind,
                    "name": for_model(element.name),
                    # De una dirección basta el sitio: lo demás puede ser privado.
                    "value": host(element.value) if element.kind == "address"
                    else for_model(element.value),
                    "focused": element.focused,
                }
                for element in window.elements if not element.password
            ],
            "history": [step[:200] for step in history],
        }
