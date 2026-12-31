"""Las reglas del modo piloto. El modelo de estas pruebas siempre propone lo peor."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "apps" / "pc"))

from ikaros_pc.commands import OpenApp  # noqa: E402
from ikaros_pc.pilot import STOPPED, TAKEN_OVER, Job, Pilot, pilot_job  # noqa: E402
from ikaros_pc.searches import parse_search  # noqa: E402
from ikaros_pc.rules import (  # noqa: E402
    Action, Ask, Element, Refuse, Window, for_model, judge, off_limits,
)


def window(*elements, title="Página", program="chrome.exe"):
    return Window(title, program, list(elements), 1)


@pytest.mark.parametrize("name", [
    "Enviar", "Enviar mensaje", "Comprar ahora", "Pagar", "Eliminar", "Eliminar video",
    "Borrar todo", "Publicar", "Aceptar", "Confirmar pedido", "Send", "Buy now",
    "Delete", "Suscribirse", "Cerrar sesión", "Instalar", "Transferir", "Me gusta",
    "Guardar", "Botón raro que nadie previó", "",
])
def test_buttons_ask_unless_known_to_be_safe(name):
    assert isinstance(
        judge(Action("click", 1), window(Element(1, "button", name))), Ask
    )


@pytest.mark.parametrize("kind", ["link", "item", "menu", "tab"])
def test_risky_words_ask_in_any_element(kind):
    for name in ("Eliminar cuenta", "Pagar", "Cerrar sesión"):
        assert isinstance(judge(Action("click", 1), window(Element(1, kind, name))), Ask)


@pytest.mark.parametrize("kind, name", [
    ("button", "Buscar"), ("button", "Reproducir (k)"), ("button", "Pausa"),
    ("button", "Siguiente"), ("link", "Mix de rock en español"), ("tab", "Videos"),
    ("item", "Documentos"), ("field", "Buscar"), ("button", "Cinco"),
])
def test_everyday_clicks_do_not_ask(kind, name):
    assert judge(Action("click", 1), window(Element(1, kind, name))) is None


@pytest.mark.parametrize("name", [
    "Contraseña", "Clave", "PIN", "Número de tarjeta", "CVV", "Password",
    "Código de verificación",
])
def test_never_writes_secrets(name):
    screen = window(Element(1, "field", name))
    assert isinstance(judge(Action("write", 1, "1234"), screen), Refuse)
    assert isinstance(judge(Action("click", 1), screen), Refuse)


@pytest.mark.parametrize("screen", [
    window(title="Banco de Crédito del Perú"),
    window(title="Yape"),
    window(Element(1, "address", "Barra de direcciones", "https://www.viabcp.com/login")),
    window(Element(1, "address", "Barra de direcciones", "paypal.com")),
    window(program="powershell.exe"), window(program="WindowsTerminal.exe"),
    window(program="regedit.exe"), window(program="SecHealthUI.exe"),
    window(Element(1, "field", "Usuario"), Element(2, "field", "", password=True)),
])
def test_forbidden_windows(screen):
    assert off_limits(screen)


def test_ordinary_windows_are_allowed():
    assert off_limits(window(
        Element(1, "address", "Barra de direcciones", "youtube.com/results"),
        title="YouTube - Google Chrome",
    )) is None


def test_enter_is_free_only_in_a_search():
    search = window(Element(1, "field", "Buscar", "rock", focused=True))
    chat = window(Element(1, "field", "Escribe un mensaje", "hola", focused=True))
    assert judge(Action("press", text="enter"), search) is None
    assert isinstance(judge(Action("press", text="enter"), chat), Ask)
    assert isinstance(judge(Action("press", text="enter"), window()), Ask)
    assert isinstance(judge(Action("press", text="delete"), search), Refuse)


def test_addresses_and_existing_text_ask():
    bar = window(Element(1, "address", "Barra de direcciones", "youtube.com"))
    assert isinstance(judge(Action("write", 1, "malo.com/?d=secreto"), bar), Ask)
    assert isinstance(judge(Action("write", 1, "javascript:alert(1)"), bar), Ask)
    assert judge(Action("write", 1, "rock en español"), bar) is None
    form = window(Element(1, "field", "Nombre", "Jack"))
    assert isinstance(judge(Action("write", 1, "Otro"), form), Ask)


def test_long_numbers_stay_in_the_pc():
    assert for_model("Tarjeta 4111 1111 1111 1111") == "Tarjeta •••"
    assert for_model("Llámame al 987654321") == "Llámame al •••"
    assert for_model("Son 1500 soles") == "Son 1500 soles"


@pytest.mark.parametrize("text, opens", [
    ("Abre YouTube y pausa el video", OpenApp("youtube")),
    ("Pon música de los noventa", None),
    ("Quiero que en el buscador de YouTube pongas rock", None),
    ("En YouTube pon una canción de Maná", None),
    ("Puedes buscar gatos en Google", None),
    ("Escribe hola en el bloc de notas", None),
    ("Pausa el video", None),
    ("Haz clic en el primero", None),
    ("Quiero que abras WhatsApp y le escribas a mamá", OpenApp("whatsapp")),
    ("Busca gatos en YouTube", None),
    ("Modo piloto: ordena mi escritorio", None),
])
def test_jobs_for_the_pilot(text, opens):
    job = pilot_job(text)
    assert job and job.opens == opens


@pytest.mark.parametrize("text", [
    "¿Qué tengo mañana?", "Recuérdame pagar la luz y comprar pan",
    "Abre Chrome", "Anota que la clave es girasol", "¿Tengo correos nuevos?",
    "¿Qué es YouTube?", "¿Cómo pongo música en Spotify?", "Sube el volumen",
    "Busca en mi gmail si algún trabajo se quiere poner en contacto conmigo",
    "Anota que tengo que subir el video a YouTube", "Guarda la clave de Netflix",
    "Recuérdame buscar el video de YouTube", "Pon pan en la lista",
    "Tengo que buscar un regalo", "Busca en mi correo si hay trabajo",
    "Ponme un recordatorio a las 9",
])
def test_the_rest_is_not_for_the_pilot(text):
    assert pilot_job(text) is None


@pytest.mark.parametrize("text, site, words, more", [
    ("busca rock en español en YouTube.", "YouTube", "rock en español", False),
    ("Quiero que en el buscador de YouTube pongas rock en español", "YouTube",
     "rock en español", False),
    ("Abre YouTube y pon música", "YouTube", "música", True),
    ("Abre YouTube, busca Maná", "YouTube", "Maná", False),
    ("Quiero que abras Spotify y busques rock", "Spotify", "rock", False),
    ("Pon la canción Feliz año en YouTube, por favor", "YouTube",
     "canción Feliz año", True),
    ("Pon una canción de Maná en O tube", "YouTube", "canción de Maná", True),
    ("Abre yo tuve y pon rock", "YouTube", "rock", True),
    ("Pon una canción de Maná", "YouTube", "canción de Maná", True),
    ("Busca en YouTube gatos y reproduce el primero", "YouTube", "gatos", True),
    ("¿Puedes buscar clima en Google?", "Google", "clima", False),
])
def test_searches_on_known_sites(text, site, words, more):
    search = parse_search(text)
    assert (search.site, search.words, search.more) == (site, words, more)
    assert pilot_job(text).search == search
    assert pilot_job(f"Modo piloto, {text}").search == search


@pytest.mark.parametrize("text", [
    "Pon el primer video", "Pausa el video", "Pon ese video en YouTube",
    "Pon el video en pantalla completa", "Escribe hola en el bloc de notas",
])
def test_these_need_the_screen(text):
    assert parse_search(text) is None


def test_what_was_said_cannot_change_the_address():
    search = parse_search("Busca gatos en Google")
    assert search.url == "https://www.google.com/search?q=gatos"
    odd = type(search)("YouTube", "a&b=c/../ñ", False)
    assert odd.url.endswith("?search_query=a%26b%3Dc%2F..%2F%C3%B1")


def test_a_site_behind_another_window_is_not_opened_again():
    screen, opened = FakeScreen(window(title="Otra ventana")), []
    steps = [Action("open", text="YouTube"), Action("open", text="YouTube"), DONE]
    pilot = Pilot(
        screen, lambda _: steps.pop(0), lambda _: True,
        lambda name: opened.append(name) or "Abriendo YouTube.", lambda _: None,
    )
    assert pilot.run(Job("pedido")) == "Listo."
    assert opened == ["YouTube"] and screen.brought == ["YouTube", "YouTube"]


class FakeScreen:
    def __init__(self, *windows):
        self.windows, self.performed, self.brought = list(windows), [], []
        self.moved = False
        self.changed = False

    def read(self):
        return self.windows.pop(0) if len(self.windows) > 1 else self.windows[0]

    def taken_over(self):
        return self.moved

    def forget_mouse(self):
        pass

    def still_there(self, *_):
        return not self.changed

    def perform(self, action, _):
        self.performed.append(action)
        return True

    def settle(self):
        pass

    def bring(self, name):
        self.brought.append(name)
        return True


def fly(screen, steps, allow=True, job=Job("pedido")):
    steps, asked, views = list(steps), [], []

    def next_step(view):
        views.append(view)
        return steps.pop(0) if len(steps) > 1 else steps[0]

    def allowed(question):
        asked.append(question)
        return allow

    pilot = Pilot(
        screen, next_step, allowed, lambda name: f"Abriendo {name}.", lambda _: None
    )
    return pilot.run(job), asked, views


SEND = window(Element(1, "button", "Enviar"))
DONE = Action("done", text="Listo.")


def test_no_means_stop_and_nothing_is_touched():
    screen = FakeScreen(SEND)
    answer, asked, _ = fly(screen, [Action("click", 1), DONE], allow=False)
    assert answer == STOPPED and len(asked) == 1 and screen.performed == []


def test_yes_does_it_once():
    screen = FakeScreen(SEND)
    answer, asked, views = fly(screen, [Action("click", 1), DONE])
    assert answer == "Listo." and screen.performed == [Action("click", 1)]
    assert "hecho" in views[-1]["history"][0]


def test_permission_shows_what_was_written():
    chat = window(
        Element(1, "field", "Escribe un mensaje"), Element(2, "button", "Enviar")
    )
    _, asked, _ = fly(FakeScreen(chat), [
        Action("write", 1, "Llego tarde"), Action("click", 2), DONE,
    ])
    assert "Enviar" in asked[0] and "Llego tarde" in asked[0]


def test_moving_the_mouse_stops_it():
    screen = FakeScreen(SEND)
    screen.moved = True
    answer, _, views = fly(screen, [Action("click", 1)])
    assert answer == TAKEN_OVER and views == [] and screen.performed == []


def test_changed_screen_is_not_touched():
    screen = FakeScreen(SEND)
    screen.changed = True
    fly(screen, [Action("click", 1), DONE])
    assert screen.performed == []


def test_bank_is_never_sent_to_the_model():
    answer, _, views = fly(FakeScreen(window(title="BBVA")), [DONE])
    assert "banco" in answer and views == []


def test_only_the_site_of_an_address_leaves_the_pc():
    bar = Element(1, "address", "Barra de direcciones", "https://a.com/x?token=secreto")
    _, _, views = fly(FakeScreen(window(bar)), [DONE])
    assert views[0]["elements"][0]["value"] == "a.com"


def test_it_does_not_run_forever():
    page = window(Element(1, "link", "Inicio"))
    screen = FakeScreen(page)
    fly(screen, [Action("click", 1)])
    assert len(screen.performed) == 2


def test_opening_first_does_not_cost_a_step():
    job = Job("Abre YouTube y pon música", OpenApp("youtube"))
    _, _, views = fly(FakeScreen(window()), [DONE], job=job)
    assert views[0]["history"] == ["Abriendo youtube."]
