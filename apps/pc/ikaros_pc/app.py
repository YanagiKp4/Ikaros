"""La ventana, el icono junto al reloj y el hilo que escucha."""
import ctypes
import json
import logging
import queue
import sys
import threading
import webbrowser
from collections.abc import Callable
from ctypes import wintypes
from datetime import date
from pathlib import Path

import webview

from . import config, models
from .commands import OpenApp, parse
from .ears import Ears, find_microphones, listen
from .pilot import MAX_STEPS_A_DAY, Job, Pilot, pilot_job
from .rules import Action
from .voice import Voice
from .wake import learnable, plain
from .windows import Computer

logger = logging.getLogger("ikaros")
TRAINING_TIMES = 4
# El servidor gratuito puede tardar en despertar.
ANSWER_SECONDS = 120
# Sin respuesta, una pregunta del piloto cuenta como "no".
PERMISSION_SECONDS = 120
PILOT_OFFER = (
    "¿Activo el modo piloto? Muevo el mouse y escribo por ti.\n"
    "La inteligencia artificial recibe los textos de la ventana que use.\n"
    "Pregunto antes de enviar, comprar o borrar. No uso bancos ni contraseñas.\n"
    "Para detenerme, mueve el mouse."
)
START_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
START_PAGE = Path(__file__).with_name("inicio.html")
ICON = Path(__file__).parents[1] / "ikaros.ico"


class Ikaros:
    def __init__(self, settings: config.Settings):
        self.settings = settings
        self.computer = Computer()
        self.window: webview.Window | None = None
        self.icon = None
        self.ears: Ears | None = None
        self.voice: Voice | None = None
        self._running = True
        self._quitting = False
        self._state = "idle"
        self._deadline: threading.Timer | None = None
        self._pilot: Pilot | None = None
        self._steps: queue.Queue = queue.Queue()
        self._permissions: queue.Queue = queue.Queue()
        self._training: list[str] | None = None
        self._transcribe: Callable | None = None

    # Lo que ve la ventana

    def tell_page(self, function: str, *values):
        if self.window is None or self._quitting:
            return None
        arguments = ", ".join(json.dumps(value) for value in values)
        try:
            return self.window.evaluate_js(
                f"window.{function} ? (window.{function}({arguments}), true) : false"
            )
        except Exception:
            # La página está cambiando o la ventana se cerró.
            logger.warning("The page did not answer %s", function)
            return None

    def set_state(self, state: str):
        self._state = state
        self.tell_page("ikarosState", state if self.settings.microphone else "off")

    def show(self):
        if self.window:
            self.window.show()
            self.window.restore()

    # Primeros pasos

    def next_step(self):
        if not self.settings.address:
            self.tell_page("show", "address")
        elif models.missing(config.MODELS):
            self.tell_page("show", "download")
        elif self.ears is None:
            self.tell_page("show", "loading")
            threading.Thread(target=self._start_listening, daemon=True).start()

    def download(self):
        last = 0.0

        def report(done: float):
            nonlocal last
            if done - last >= 0.01 or done == 1:
                last = done
                self.tell_page("progress", done)

        try:
            models.download(config.MODELS, report)
        except OSError:
            logger.exception("Download failed")
            self.tell_page(
                "problem", "No se pudo terminar la descarga. Revisa tu internet y tu "
                "espacio en disco, y prueba otra vez.",
            )
            return
        self.next_step()

    def _start_listening(self):
        try:
            self._transcribe = models.load_hearing(config.MODELS)
            self.voice = Voice(models.load_speech(config.MODELS))
            detector = models.load_voice_detector(config.MODELS)
        except Exception:
            logger.exception("The models did not load")
            self.tell_page("problem", "No pude preparar la voz. Reinicia Ikaros.")
            return
        self.ears = Ears(
            detector, self._transcribe, self._on_request, self._on_wake,
            lambda: self.set_state("idle"), set(self.settings.learned),
        )
        if self.settings.trained:
            self.open_web()
        else:
            self._training = []
            self.tell_page("show", "training")
            self.tell_page("train", 0, TRAINING_TIMES, None)
            self.ears.expect_name(self._on_name)
        threading.Thread(target=self._send_level, daemon=True).start()
        self._listen_forever()

    def _listen_forever(self):
        warned = False

        def on_open():
            nonlocal warned
            if warned:
                warned = False
                self.tell_page("problem", "")
                self.set_state("idle")

        while self._running:
            if not self.settings.microphone:
                threading.Event().wait(0.3)
                continue
            try:
                if warned:
                    find_microphones()
                listen(
                    self.ears, lambda: self._running and self.settings.microphone,
                    on_open,
                )
            except Exception:
                # Sin micrófono, o se desconectó: se prueba otra vez.
                if not warned:
                    logger.exception("The microphone failed")
                    self.tell_page("ikarosState", "deaf")
                    self.tell_page("problem", "No encontré un micrófono. Conéctalo.")
                warned = True
                threading.Event().wait(5)

    def _on_name(self, text: str):
        name = learnable(text)
        if name:
            self._training.append(name)
        done = len(self._training)
        self.tell_page("train", done, TRAINING_TIMES, None if name else "")
        if done >= TRAINING_TIMES:
            self.finish_training()

    def finish_training(self):
        self.ears.expect_name(None)
        self.settings.learned = sorted({*self.settings.learned, *(self._training or [])})
        self.settings.trained = True
        self._training = None
        self.ears.learned = set(self.settings.learned)
        config.save(self.settings)
        self.open_web()

    def open_web(self):
        self.window.load_url(f"{self.settings.address}/?pc")

    # Conversación

    def _on_wake(self):
        self.show()
        self.set_state("listening")

    def _on_request(self, text: str):
        self.ears.close()
        self.set_state("thinking")
        # Transcribir no debe esperar a que se responda.
        threading.Thread(target=self._attend, args=(text,), daemon=True).start()

    def _attend(self, text: str):
        try:
            commands = parse(text)
            answer = self.computer.run(commands) if commands else None
        except Exception:
            logger.exception("A command for the PC failed")
            answer = "No pude hacerlo. Prueba otra vez."
        if answer is None and not commands and (job := pilot_job(text)):
            answer = self._work(text, job)
        if answer is not None:
            self.tell_page("ikarosExchange", text, answer)
            self.answer(answer)
            return
        self.show()
        self._deadline = threading.Timer(
            ANSWER_SECONDS, self.answered, ("No tuve respuesta. Prueba otra vez.",)
        )
        self._deadline.daemon = True
        self._deadline.start()
        if not self.tell_page("ikarosRequest", text):
            self.answered("Primero inicia sesión en la ventana de Ikaros.")

    # Modo piloto

    def _work(self, text: str, job: Job) -> str:
        if job.search:
            try:
                answer = self.computer.search(job.search)
                if not job.search.more:
                    from .screen import Screen

                    Screen().bring(job.search.site)
                    return answer
            except Exception:
                logger.exception("The search failed")
                return "No pude abrir la búsqueda. Prueba otra vez."
        return self.fly(text, job)

    def fly(self, text: str, job: Job) -> str:
        """Hace el trabajo en la pantalla y devuelve qué decir."""
        self.show()
        if not self.tell_page("ikarosExchange", text, ""):
            return "Primero inicia sesión en la ventana de Ikaros."
        if not self.settings.pilot:
            if not self.ask_permission(PILOT_OFFER):
                return "Está bien, no lo activé."
            self.switch_pilot()
        try:
            from .screen import Screen

            self._stand_aside()
            self._pilot = Pilot(
                Screen(self._make_room), self._next_step, self.ask_permission,
                lambda name: self.computer.run([OpenApp(plain(name))]),
                lambda step: self.tell_page("ikarosPilot", step),
            )
            return self._pilot.run(job)
        except Exception:
            logger.exception("The pilot failed")
            return "No pude terminarlo. Quedó hasta donde se ve en la pantalla."
        finally:
            self._pilot = None
            self._keep_on_top(False)
            self.tell_page("ikarosPilot", None)

    def _next_step(self, view: dict) -> Action | str:
        today = date.today().isoformat()
        if self.settings.pilot_day != today:
            self.settings.pilot_day, self.settings.pilot_steps = today, 0
        if self.settings.pilot_steps >= MAX_STEPS_A_DAY:
            return "Por hoy ya usé el modo piloto lo máximo, para no gastar tu cuota."
        self.settings.pilot_steps += 1
        config.save(self.settings)
        return self._wait_page("ikarosStep", view, self._steps, ANSWER_SECONDS) or (
            "No tuve respuesta. Prueba otra vez."
        )

    def ask_permission(self, question: str) -> bool:
        self.show()
        allowed = self._wait_page(
            "ikarosPermission", question, self._permissions, PERMISSION_SECONDS
        )
        self.tell_page("ikarosPermission", None)
        return allowed is True

    def _wait_page(self, function: str, value, answers: queue.Queue, seconds: float):
        while not answers.empty():
            # Una respuesta tardía no vale para la pregunta siguiente.
            answers.get_nowait()
        if not self.tell_page(function, value):
            return None
        for _ in range(int(seconds * 5)):
            if self._quitting or self._pilot and self._pilot.stop.is_set():
                return None
            try:
                return answers.get(timeout=0.2)
            except queue.Empty:
                continue
        return None

    def stop_pilot(self):
        if self._pilot:
            self._pilot.stop.set()

    def switch_pilot(self):
        self.settings.pilot = not self.settings.pilot
        config.save(self.settings)
        if not self.settings.pilot:
            self.stop_pilot()
        if self.icon:
            self.icon.update_menu()

    def _stand_aside(self):
        """Pequeña y siempre a la vista, para poder detenerlo."""
        self._keep_on_top(True)
        self._corner = "right"
        self._go_to_corner()

    def _keep_on_top(self, on_top: bool):
        # window.on_top de pywebview, desde otro hilo, congela el programa entero.
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(self.window.native.Handle.ToInt64()),
            wintypes.HWND(-1 if on_top else -2), 0, 0, 0, 0,
            0x13,  # Sin moverla, cambiar su tamaño ni activarla.
        )

    def _go_to_corner(self):
        area = webview.screens[0]
        left = area.width - self.window.width - 16 if self._corner == "right" else 16
        self.window.move(area.x + left, area.y + area.height - self.window.height - 64)

    def _make_room(self):
        """Se pasa al otro lado, porque tapa lo que hay que tocar."""
        self._corner = "left" if self._corner == "right" else "right"
        self._go_to_corner()

    def answered(self, text: str):
        """La respuesta del asistente. Solo vale la primera, y si se esperaba una."""
        deadline, self._deadline = self._deadline, None
        if deadline:
            deadline.cancel()
            self.answer(text)

    def answer(self, text: str):
        """Lo dice y vuelve a escuchar."""
        try:
            if text and self.voice:
                self.set_state("speaking")
                self.voice.say(text)
        except Exception:
            logger.exception("The voice failed")
        finally:
            self.ears.open()
            self.set_state("idle")

    def _send_level(self):
        while self._running:
            threading.Event().wait(0.08)
            if self._state == "listening" and self.ears:
                self.tell_page("ikarosLevel", self.ears.level)

    # Icono junto al reloj

    def switch_microphone(self):
        self.settings.microphone = not self.settings.microphone
        config.save(self.settings)
        if self.ears:
            self.ears.close()
            self.ears.open()
        self.set_state("idle")
        if self.icon:
            self.icon.icon = draw_icon(self.settings.microphone)
            self.icon.update_menu()

    def train_again(self):
        self.settings.learned = []
        self.settings.trained = False
        config.save(self.settings)
        if self.ears:
            self.show()
            self.ears.learned = set()
            self._training = []
            self.window.load_url(START_PAGE.as_uri())

    def quit(self):
        self._running = False
        self.stop_pilot()
        self._quitting = True
        if self.voice:
            self.voice.stop()
        if self.icon:
            self.icon.stop()
        self.window.destroy()

    def on_closing(self) -> bool:
        """La X esconde la ventana; Ikaros sigue junto al reloj."""
        if self._quitting:
            return True
        self.window.hide()
        return False


class PageApi:
    """Lo que las páginas pueden pedirle al programa. Nada abre programas ni archivos."""

    def __init__(self, ikaros: Ikaros):
        # Con guion bajo, pywebview no lo muestra a la página.
        self._ikaros = ikaros

    def ready(self):
        ikaros = self._ikaros
        if ikaros._training is not None and ikaros.ears:
            ikaros.tell_page("show", "training")
            ikaros.tell_page("train", 0, TRAINING_TIMES, None)
            ikaros.ears.expect_name(ikaros._on_name)
        else:
            ikaros.next_step()

    def web_ready(self):
        self._ikaros.set_state(self._ikaros._state)

    def save_address(self, text: str) -> str | None:
        address = config.clean_address(str(text))
        if address is None:
            return "Esa dirección no es válida. Cópiala completa desde la web."
        self._ikaros.settings.address = address
        config.save(self._ikaros.settings)
        self._ikaros.next_step()
        return None

    def download(self):
        threading.Thread(target=self._ikaros.download, daemon=True).start()

    def skip_training(self):
        if self._ikaros.ears and self._ikaros._training is not None:
            self._ikaros.finish_training()

    def answered(self, text: str | None):
        threading.Thread(
            target=self._ikaros.answered, args=(str(text or ""),), daemon=True
        ).start()

    def stepped(self, step: dict | str | None):
        """El siguiente paso del piloto, o por qué no lo hay. El programa lo revisa."""
        if isinstance(step, dict):
            number = step.get("number")
            step = Action(
                str(step.get("action")), number if isinstance(number, int) else None,
                str(step.get("text") or ""),
            )
        self._ikaros._steps.put(step)

    def permit(self, allowed: bool):
        self._ikaros._permissions.put(allowed is True)

    def stop_pilot(self):
        self._ikaros.stop_pilot()

    def touch(self):
        """Tocar la esfera: habla sin decir "Ikaros", o lo calla."""
        ikaros = self._ikaros
        if ikaros._state == "speaking":
            ikaros.voice.stop()
        elif not ikaros.settings.microphone:
            ikaros.switch_microphone()
        elif ikaros._state == "idle" and ikaros.ears:
            ikaros.ears.expect_request()
            ikaros.set_state("listening")

    def switch_microphone(self):
        self._ikaros.switch_microphone()

    def open_browser(self):
        webbrowser.open(self._ikaros.settings.address)


WING = (
    ((75, 39), (116, 10), (105, 33), (78.5, 46.5)),
    ((79.5, 51), (109, 39), (99, 54), (78, 58.5)),
    ((76, 63), (98, 59.5), (88, 71), (70.5, 69)),
)


def draw_icon(listening: bool):
    """El logo de la web (favicon.svg), dibujado en grande para que no se vea dentado."""
    from PIL import Image, ImageDraw

    scale = 8
    image = Image.new("RGBA", (128 * scale, 128 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def disc(radius, color):
        left, top = (64 - radius) * scale, (71 - radius) * scale
        draw.ellipse((left, top, left + 2 * radius * scale, top + 2 * radius * scale), color)

    draw.rounded_rectangle((0, 0, *image.size), 28 * scale, fill="#071827")
    light = "#6bd6ff" if listening else "#4b7d99"
    for feather in WING:
        for side in (1, -1):
            draw.polygon(
                [((64 + side * (x - 60)) * scale, (y + 21) * scale) for x, y in feather],
                fill=light,
            )
    disc(16, light)
    disc(12, "#071827")
    disc(5.5, "#e6f7ff" if listening else light)
    if not listening:
        draw.line([(24 * scale, 104 * scale), (104 * scale, 24 * scale)], "#ff9d86", 10 * scale)
    return image.resize((256, 256), Image.Resampling.LANCZOS)


def starts_with_windows() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, START_KEY) as key:
            winreg.QueryValueEx(key, "Ikaros")
            return True
    except OSError:
        return False


def set_start_with_windows(enabled: bool):
    import winreg

    command = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}" --oculto'
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, START_KEY, access=winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            winreg.SetValueEx(key, "Ikaros", 0, winreg.REG_SZ, command)
        else:
            winreg.DeleteValue(key, "Ikaros")


def start_icon(ikaros: Ikaros):
    import pystray

    def do(action: Callable[[], None]):
        # pystray pasa el icono y la opción elegida.
        return lambda *_: action()

    ikaros.icon = pystray.Icon(
        "Ikaros", draw_icon(ikaros.settings.microphone), "Ikaros",
        pystray.Menu(
            pystray.MenuItem("Abrir Ikaros", do(ikaros.show), default=True),
            pystray.MenuItem(
                "Micrófono encendido", do(ikaros.switch_microphone),
                checked=lambda _: ikaros.settings.microphone,
            ),
            pystray.MenuItem(
                "Modo piloto", do(ikaros.switch_pilot),
                checked=lambda _: ikaros.settings.pilot,
            ),
            pystray.MenuItem("Enseñarle mi voz otra vez", do(ikaros.train_again)),
            pystray.MenuItem(
                "Iniciar con Windows",
                do(lambda: set_start_with_windows(not starts_with_windows())),
                checked=lambda _: starts_with_windows(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", do(ikaros.quit)),
        ),
    )
    ikaros.icon.run_detached()


class OtherIkaros:
    """El Ikaros que ya está abierto: dos oyendo a la vez responderían dos veces."""

    def __init__(self):
        import ctypes

        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name in ("CreateMutexW", "OpenMutexW", "CreateEventW"):
            getattr(self._kernel, name).restype = ctypes.c_void_p
        self._pointer = ctypes.c_void_p
        # Windows los suelta solo cuando el programa termina.
        self._show = self._kernel.CreateEventW(None, False, False, "IkarosPCAbrir")
        self._quit = self._kernel.CreateEventW(None, False, False, "IkarosPCSalir")

    def is_open(self) -> bool:
        mutex = self._kernel.OpenMutexW(0x100000, False, "IkarosPC")
        if mutex:
            self._kernel.CloseHandle(self._pointer(mutex))
        return bool(mutex)

    def show(self):
        self._kernel.SetEvent(self._pointer(self._show))

    def quit(self):
        """Lo cierra y espera, para que el instalador pueda reemplazarlo."""
        self._kernel.SetEvent(self._pointer(self._quit))
        for _ in range(100):
            if not self.is_open():
                return
            threading.Event().wait(0.1)

    def become(self, ikaros: Ikaros):
        """Desde ahora el que está abierto es este, y atiende a los demás."""
        self._kernel.CreateMutexW(None, False, "IkarosPC")

        def attend(event, action: Callable[[], None]):
            while True:
                self._kernel.WaitForSingleObject(self._pointer(event), -1)
                action()

        for pair in ((self._show, ikaros.show), (self._quit, ikaros.quit)):
            threading.Thread(target=attend, args=pair, daemon=True).start()


def main():
    other = OtherIkaros()
    if other.is_open():
        other.quit() if "--salir" in sys.argv else other.show()
        return
    if "--salir" in sys.argv:
        return
    config.FOLDER.mkdir(parents=True, exist_ok=True)
    # Nunca se registra lo que se oyó.
    logging.basicConfig(
        filename=config.FOLDER / "errores.log", filemode="w", level=logging.WARNING,
        format="%(asctime)s %(message)s",
    )
    settings = config.load()
    ikaros = Ikaros(settings)
    other.become(ikaros)
    if starts_with_windows():
        # Una versión anterior pudo dejar otra ruta.
        set_start_with_windows(True)
    ikaros.window = webview.create_window(
        "Ikaros", START_PAGE.as_uri(), js_api=PageApi(ikaros), width=420, height=640,
        min_size=(360, 480), background_color="#030c16",
        hidden="--oculto" in sys.argv and settings.trained,
    )
    ikaros.window.events.closing += ikaros.on_closing
    webview.start(
        lambda: start_icon(ikaros), private_mode=False,
        storage_path=str(config.WEB_DATA), gui="edgechromium",
        icon=str(ICON) if ICON.exists() else None,
    )
    ikaros._running = False
