"""En Windows: ventana, modelos y pedidos reales. Solo el micrófono es de mentira."""
import ctypes
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))

from ikaros_pc import app, config, models, voice  # noqa: E402
from ikaros_pc.ears import BLOCK, RATE  # noqa: E402
from ikaros_pc.pilot import Job  # noqa: E402
from ikaros_pc.rules import Action  # noqa: E402
from pruebas.pagina import serve  # noqa: E402

# Si se congela, dice dónde y termina.
faulthandler.dump_traceback_later(420, exit=True)
PORT = 8123
notes = serve(PORT)
failures = []
models.download(config.MODELS, lambda _: None)
config.save(config.Settings())
created = []
spoken = []


def wait(what, seconds=60):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if any(what(note) for note in notes):
            return True
        time.sleep(0.2)
    return False


def check(name, passed):
    print("BIEN" if passed else "MAL", name, flush=True)
    if not passed:
        failures.append(name)


def say(ears, engine, text):
    """Lo mismo que llega del micrófono, dicho por la voz sintética."""
    made = engine.generate(text, speed=0.9)
    samples = np.array(made.samples, dtype=np.float32)
    count = int(len(samples) * RATE / made.sample_rate)
    samples = np.interp(
        np.arange(count) * made.sample_rate / RATE, np.arange(len(samples)), samples
    ).astype(np.float32)
    quiet = np.zeros(RATE, dtype=np.float32)
    samples = np.concatenate([quiet, samples, quiet, quiet])
    for start in range(0, len(samples) - BLOCK, BLOCK):
        ears.feed(samples[start:start + BLOCK])


def fake_microphone(ears, running, on_open):
    created.append(ears)
    while running():
        time.sleep(0.2)


def photo(name):
    from PIL import ImageGrab
    ImageGrab.grab().save(f"build/{name}.png")


EDGE = Path(os.environ["ProgramFiles(x86)"], "Microsoft/Edge/Application/msedge.exe")


def browse(path):
    """Abre el sitio de prueba en un Edge limpio y espera a que cargue."""
    notes.clear()
    subprocess.Popen([
        str(EDGE), f"--user-data-dir={os.environ['TEMP']}\\edge-prueba", "--no-first-run",
        "--window-size=1000,700", "--window-position=0,0", f"http://localhost:{PORT}{path}",
    ])
    wait(lambda n: n == ["visit", path])
    time.sleep(4)


def fly(ikaros, plan, permits, during=lambda: None):
    """Un trabajo entero del piloto, con los pasos ya decididos."""
    notes.clear()
    ikaros.window.evaluate_js(
        f"plan = {json.dumps(plan)}; permits = {json.dumps(permits)}; true"
    )
    results = []
    work = threading.Thread(
        target=lambda: results.append(ikaros.fly("modo piloto prueba", Job("prueba")))
    )
    work.start()
    during()
    work.join(120)
    print("Piloto:", results, flush=True)
    return results[0] if results else ""


def look_at_youtube(ikaros):
    subprocess.Popen([
        str(EDGE), f"--user-data-dir={os.environ['TEMP']}\\edge-youtube", "--no-first-run",
        "--lang=es", "--window-size=1000,700", "--window-position=0,0",
        "https://www.youtube.com/",
    ])
    time.sleep(12)
    fly(ikaros, [["write", "Buscar", "rock en español"], ["press", None, "enter"],
                 ["scroll", None, "down"]], [])
    photo("youtube")


def visited(path):
    return any(n[0] == "visit" and n[1].startswith(path) for n in notes)


def pilot(ikaros):
    browse("/sitio")
    check("sin permiso no se activa", "no lo activé" in fly(ikaros, [], [False]))
    check("sigue apagado", not ikaros.settings.pilot)

    answer = fly(ikaros, [
        ["write", "Buscar canciones", "rock en español"], ["press", None, "enter"],
        ["click", "Primera cancion"], ["click", "Enviar"],
    ], [True, False])
    photo("piloto")
    check("escribe y busca", visited("/resultados?q=rock+en+espa%C3%B1ol"))
    check("toca un resultado", visited("/sonando"))
    check("pregunta antes de enviar", any(
        n[0] == "permission" and "Enviar" in str(n[1]) for n in notes
    ))
    check("si digo que no, no envía", not visited("/enviado") and answer == "Me detuve.")
    check("no manda números de tarjeta", not any(
        n[0] == "step" and "4111" in str(n[1]) for n in notes
    ))

    answer = fly(ikaros, [["click", "Enviar"]], [True])
    check("si digo que sí, envía", visited("/enviado") and answer == "Listo.")

    # Lo que se abre queda detrás de otra ventana.
    browse("/sitio")
    notepad = subprocess.Popen(["notepad.exe"])
    time.sleep(3)
    answer = fly(ikaros, [["open", None, "Tienda de musica"],
                          ["write", "Buscar canciones", "salsa"]], [])
    titles = [n[1]["title"] for n in notes if n[0] == "step"]
    print("Ventanas:", titles, flush=True)
    check("el bloc de notas estaba adelante", "Tienda" not in titles[0])
    check("trae adelante lo que quedó detrás", "Tienda" in titles[1])
    notepad.kill()

    def move_mouse():
        wait(lambda n: n[0] == "step", 20)
        time.sleep(3)
        ctypes.windll.user32.SetCursorPos(500, 500)
        ikaros._steps.put(Action("scroll", text="down"))

    answer = fly(ikaros, [["wait"]], [], move_mouse)
    check("mover el mouse lo detiene", "se movió el mouse" in answer)

    def press_stop():
        wait(lambda n: n[0] == "step", 20)
        ikaros.window.evaluate_js("pywebview.api.stop_pilot(); true")

    answer = fly(ikaros, [["wait"]], [], press_stop)
    check("el botón Detener lo detiene", answer == "Me detuve.")

    browse("/clave")
    answer = fly(ikaros, [], [])
    check("no toca páginas con contraseña", "contraseña" in answer)
    check("ni las lee la IA", not any(n[0] == "step" for n in notes))


def scenario(ikaros):
    try:
        page = ikaros.window.evaluate_js
        while page("window.pywebview && !document.getElementById('address').hidden") is not True:
            time.sleep(0.2)
        page("document.getElementById('url').value = 'http://otra.dev'; send()")
        time.sleep(1)
        check("rechaza una dirección insegura", not ikaros.settings.address)
        page(f"document.getElementById('url').value = 'http://localhost:{PORT}'; send()")
        while not created:
            time.sleep(0.2)
        ears, engine = created[0], ikaros.voice._engine
        for _ in range(8):
            if not ikaros.settings.trained:
                say(ears, engine, "Ikaros.")
        check("aprendió su nombre", ikaros.settings.learned)
        print("Aprendido:", ikaros.settings.learned)
        check("la página recibió el programa", wait(lambda n: n[0] == "api", 60))
        time.sleep(1)
        say(ears, engine, "Mañana voy al banco con mi hermano.")
        time.sleep(1)
        check("ignora lo que no es para él", not any(
            n[0] in ("request", "exchange") for n in notes
        ))
        say(ears, engine, "Oye Ikaros, ¿qué tengo mañana?")
        check("pregunta al asistente", wait(lambda n: n[0] == "request"))
        check("vuelve a esperar", wait(lambda n: n == ["state", "speaking"]))
        time.sleep(3)
        check("dijo la respuesta", any("16" in text for text in spoken))
        # La voz sintética varía: a veces se le entiende otra palabra.
        for _ in range(4):
            say(ears, engine, "Oye Ikaros, quiero que en el buscador de YouTube busques")
            say(ears, engine, "rock en español.")
            searched = wait(
                lambda n: n[0] == "exchange" and "Buscando" in n[2] and "rock" in n[2].lower(),
                25,
            )
            if searched:
                break
        check("junta la frase y busca en YouTube", searched)
        photo("busqueda")
        time.sleep(5)
        say(ears, engine, "Oye Ikaros, quiero que abras Microsoft Edge.")
        check("abre un programa", wait(
            lambda n: n[0] == "exchange" and "Microsoft Edge" in n[2]
        ))
        time.sleep(5)
        running = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
        check("Edge está abierto", "msedge.exe" in running)
        check("no se registró lo oído", "banco" not in
              (config.FOLDER / "errores.log").read_text(encoding="utf-8", errors="replace"))
        check("no expone más de lo previsto", next(n for n in notes if n[0] == "api")[1] == [
            "answered", "download", "open_browser", "permit", "ready", "save_address",
            "skip_training", "stepped", "stop_pilot", "switch_microphone", "touch",
            "web_ready",
        ])
        photo("pantalla")
        pilot(ikaros)
        look_at_youtube(ikaros)
        ikaros.window.hide()
        ikaros.show()
        ikaros.on_closing()
        time.sleep(1)
        ikaros.show()
    except Exception as problem:
        failures.append(repr(problem))
        raise
    finally:
        ikaros.quit()


def start_icon(ikaros):
    real_icon(ikaros)
    threading.Thread(target=scenario, args=(ikaros,), daemon=True).start()


# El servidor de pruebas no tiene micrófono ni parlantes.
real_icon, app.start_icon = app.start_icon, start_icon
app.listen = fake_microphone
voice.Voice.say = lambda self, text: spoken.append(voice.speakable(text))
app.main()
print((config.FOLDER / "errores.log").read_text(encoding="utf-8", errors="replace"))
print("Fallas:", failures)
sys.exit(bool(failures))
