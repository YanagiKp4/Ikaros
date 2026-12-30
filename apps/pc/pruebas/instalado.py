"""Abre el programa ya instalado y comprueba que llega a la web. Usa los modelos bajados."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from pruebas.pagina import serve  # noqa: E402

notes = serve(8123)
folder = Path(os.environ["LOCALAPPDATA"])
program = subprocess.Popen([
    folder / "Programs" / "Ikaros" / "python" / "pythonw.exe",
    folder / "Programs" / "Ikaros" / "ikaros.py",
])
limit = time.monotonic() + 120
while time.monotonic() < limit and not any(note[0] == "state" for note in notes):
    time.sleep(0.5)
time.sleep(5)
from PIL import ImageGrab  # noqa: E402

ImageGrab.grab().save("build/instalado.png")
alive = program.poll() is None
print("Sigue abierto:", alive, "Notas:", notes)
print((folder / "Ikaros" / "errores.log").read_text(encoding="utf-8", errors="replace"))
sys.exit(not (alive and any(note[0] == "state" for note in notes)))
