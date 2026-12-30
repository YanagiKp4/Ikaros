"""Crea la carpeta dist/Ikaros con el programa listo para Windows."""
from pathlib import Path

import PyInstaller.__main__

from ikaros_pc.app import draw_icon

ICON = Path("build/ikaros.ico")
ICON.parent.mkdir(exist_ok=True)
draw_icon(True).resize((256, 256)).save(ICON)
PyInstaller.__main__.run([
    "ikaros.py", "--name=Ikaros", "--windowed", "--noconfirm", f"--icon={ICON}",
    "--add-data=ikaros_pc/inicio.html:ikaros_pc", "--collect-all=sherpa_onnx",
])
