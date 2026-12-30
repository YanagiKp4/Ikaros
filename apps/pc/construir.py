"""Crea la carpeta dist/Ikaros con el programa listo para Windows.

Lleva el Python oficial, firmado, y el código a la vista. Un .exe empaquetado con
PyInstaller y sin firma hacía saltar a Microsoft Defender (Wacatac.B!ml).
"""
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from ikaros_pc.app import draw_icon

VERSION = "{}.{}.{}".format(*sys.version_info[:3])
OFFICIAL = f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip"
APP = Path("dist/Ikaros")
PYTHON = APP / "python"

shutil.rmtree(APP, ignore_errors=True)
PYTHON.mkdir(parents=True)
Path("build").mkdir(exist_ok=True)
archive, _ = urllib.request.urlretrieve(OFFICIAL)
with zipfile.ZipFile(archive) as files:
    files.extractall(PYTHON)
for name in ("python.exe", "pythonw.exe"):
    signer = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$s = Get-AuthenticodeSignature '{PYTHON / name}'; "
         "\"$($s.Status) $($s.SignerCertificate.Subject)\""],
        # Las rutas de PowerShell 7 impiden que PowerShell 5 cargue este comando.
        env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
        capture_output=True, text=True, check=True,
    ).stdout
    if not signer.startswith("Valid ") or "Python Software Foundation" not in signer:
        sys.exit(f"Firma inesperada en {name}: {signer}")

# Con este archivo, Python solo mira estas carpetas.
paths = next(PYTHON.glob("python3*._pth"))
paths.write_text(f"{paths.stem}.zip\n.\nLib\\site-packages\n..\n", encoding="utf-8")
subprocess.run(
    ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--quiet",
     "--output-file", "build/requisitos.txt"], check=True,
)
subprocess.run(
    ["uv", "pip", "install", "--require-hashes", "--target",
     str(PYTHON / "Lib" / "site-packages"), "-r", "build/requisitos.txt"], check=True,
)
shutil.copy("ikaros.py", APP)
shutil.copytree("ikaros_pc", APP / "ikaros_pc", ignore=shutil.ignore_patterns("__pycache__"))
draw_icon(True).save(APP / "ikaros.ico")
