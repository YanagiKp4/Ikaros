"""En Windows: ventana, modelos y pedidos reales. Solo el micrófono es de mentira."""
import ctypes
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))

from ikaros_pc import app, config, models, voice  # noqa: E402
from ikaros_pc.ears import BLOCK, RATE  # noqa: E402
from pruebas.pagina import serve  # noqa: E402

PORT = 8123
notes = serve(PORT)
failures = []


def loaded(when):
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetModuleHandleW.restype = ctypes.c_void_p
    path = ctypes.create_unicode_buffer(500)
    handle = kernel.GetModuleHandleW("onnxruntime.dll")
    if handle:
        kernel.GetModuleFileNameW(ctypes.c_void_p(handle), path, 500)
    print("onnxruntime", when, path.value or "sin cargar", flush=True)


loaded("al empezar")
models.engine()
loaded("al cargar el motor")
models.download(config.MODELS, lambda _: None)
config.save(config.Settings(address=f"http://localhost:{PORT}", trained=True))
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


def fake_microphone(ears, running):
    created.append(ears)
    while running():
        time.sleep(0.2)


def scenario(ikaros):
    try:
        check("la página recibió el programa", wait(lambda n: n[0] == "api", 120))
        while not created:
            time.sleep(0.2)
        ears, engine = created[0], ikaros.voice._engine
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
        say(ears, engine, "Oye Ikaros, abre Edge.")
        check("abre un programa", wait(
            lambda n: n[0] == "exchange" and "Microsoft Edge" in n[2]
        ))
        time.sleep(5)
        running = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
        check("Edge está abierto", "msedge.exe" in running)
        check("no se registró lo oído", "banco" not in
              (config.FOLDER / "errores.log").read_text(encoding="utf-8", errors="replace"))
        check("no expone más de lo previsto", next(n for n in notes if n[0] == "api")[1] == [
            "answered", "download", "open_browser", "ready", "save_address",
            "skip_training", "switch_microphone", "touch", "web_ready",
        ])
        from PIL import ImageGrab
        ImageGrab.grab().save("build/pantalla.png")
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
    loaded("con la ventana abierta")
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
