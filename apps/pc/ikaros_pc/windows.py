"""Lo único que Ikaros puede hacer en Windows: abrir, buscar por nombre y el volumen.

No ejecuta comandos con lo que se dijo: solo abre programas del menú Inicio, sitios de
una lista fija y archivos que ya existen.
"""
import json
import os
import subprocess
import time
import webbrowser
from pathlib import Path

from .commands import Command, FindFile, OpenApp, Volume, closest
from .searches import YOUTUBE_HEARD, Search
from .wake import plain

NO_WINDOW = 0x08000000
SITES = {
    "YouTube": "https://www.youtube.com",
    "Gmail": "https://mail.google.com",
    "Correo": "https://mail.google.com",
    "Google": "https://www.google.com",
    "Google Calendar": "https://calendar.google.com",
    "Calendario": "https://calendar.google.com",
    "Google Drive": "https://drive.google.com",
    "WhatsApp": "https://web.whatsapp.com",
    "Facebook": "https://www.facebook.com",
    "Instagram": "https://www.instagram.com",
    "TikTok": "https://www.tiktok.com",
    "Netflix": "https://www.netflix.com",
    "Spotify": "https://open.spotify.com",
}
# Windows en español les pone otro nombre que el que se suele decir, y "Edge" dicho en
# español a veces se oye "eje" o "ege".
NICKNAMES = {
    "chrome": "Google Chrome", "edge": "Microsoft Edge", "eje": "Microsoft Edge",
    "ege": "Microsoft Edge", "ej": "Microsoft Edge", "ech": "Microsoft Edge",
    "navegador": "Microsoft Edge",
    "explorador": "Explorador de archivos", "configuracion": "Configuración",
} | dict.fromkeys(YOUTUBE_HEARD, "YouTube")
SEARCH_SECONDS = 6
SKIPPED_FOLDERS = {"node_modules", "__pycache__", "appdata"}


def start_menu() -> dict[str, str]:
    """Nombre e identificador de cada programa del menú Inicio."""
    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)"
    )
    answer = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, timeout=30, creationflags=NO_WINDOW, check=True,
    )
    return {
        app["Name"]: app["AppID"]
        for app in json.loads(answer.stdout.decode("utf-8-sig"))
        if not plain(app["Name"]).startswith(("desinstalar", "uninstall"))
    }


def _personal_folders() -> list[Path]:
    home = Path.home()
    roots = [home, *(
        Path(os.environ[name]) for name in ("OneDrive", "OneDriveConsumer")
        if os.environ.get(name)
    )]
    names = (
        "Desktop", "Escritorio", "Documents", "Documentos", "Downloads", "Descargas",
        "Pictures", "Imágenes", "Music", "Música", "Videos", "Vídeos",
    )
    folders = {}
    for root in roots:
        for name in names:
            folder = root / name
            if folder.is_dir():
                folders[folder.resolve()] = None
    return list(folders)


def find_files(
    words: str, folder: bool, places: list[Path] | None = None
) -> list[Path]:
    """Los que tienen todas las palabras en el nombre, los más recientes primero."""
    wanted = plain(words).split()
    found, limit = [], time.monotonic() + SEARCH_SECONDS
    for place in places if places is not None else _personal_folders():
        for root, folders, files in os.walk(place):
            if time.monotonic() > limit:
                break
            folders[:] = [
                name for name in folders
                if not name.startswith(".") and name.lower() not in SKIPPED_FOLDERS
            ]
            found.extend(
                Path(root, name) for name in (folders if folder else files)
                if all(word in plain(name) for word in wanted)
            )

    def changed(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0

    return sorted(found, key=changed, reverse=True)


class Computer:
    def __init__(self):
        self._apps: dict[str, str] = {}

    def run(self, commands: list[Command]) -> str | None:
        """Lo que hay que decir. None si conviene preguntarle al asistente."""
        answers = [self._run_one(command) for command in commands]
        if len(answers) == 1:
            return answers[0]
        return " ".join(answer for answer in answers if answer)

    def search(self, search: Search) -> str:
        webbrowser.open(search.url)
        return f"Buscando {search.words} en {search.site}."

    def _run_one(self, command: Command) -> str | None:
        if isinstance(command, OpenApp):
            return self._open(command.name)
        if isinstance(command, FindFile):
            return self._find(command)
        return self._change_volume(command)

    def _open(self, said: str) -> str:
        wanted = NICKNAMES.get(said, said)
        name = closest(wanted, list(self._apps))
        if name is None:
            # Quizá se instaló después de la última vez.
            self._apps = start_menu()
            name = closest(wanted, list(self._apps))
        site = closest(wanted, list(SITES))
        # "YouTube" es el sitio y no "YouTube Music", si solo está ese programa.
        if site and (name is None or plain(site) == plain(wanted) != plain(name)):
            webbrowser.open(SITES[site])
            return f"Abriendo {site}."
        if name is None:
            return f"No encontré un programa que se llame {said}."
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{self._apps[name]}"])
        return f"Abriendo {name}."

    def _find(self, command: FindFile) -> str | None:
        found = find_files(command.words, command.folder)
        if not found:
            return None
        first = found[0]
        if command.folder:
            os.startfile(first)
            return f"Abrí la carpeta {first.name}."
        # Lo muestra sin abrirlo: abrir un archivo desconocido puede ejecutarlo.
        subprocess.Popen(f'explorer.exe /select,"{first}"')
        if len(found) == 1:
            return f"Encontré {first.stem}. Te lo muestro en su carpeta."
        return f"Encontré {len(found)}. Te muestro el más reciente: {first.stem}."

    def _change_volume(self, command: Volume) -> str:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        speakers = AudioUtilities.GetSpeakers()
        if speakers is None:
            return "No encontré parlantes en esta PC."
        control = speakers.EndpointVolume
        if command.muted is not None:
            control.SetMute(command.muted, None)
            return "" if command.muted else "Sonido activado."
        level = command.level
        if level is None:
            now = round(control.GetMasterVolumeLevelScalar() * 100)
            level = min(max(now + command.change, 0), 100)
        control.SetMute(False, None)
        control.SetMasterVolumeLevelScalar(level / 100, None)
        return f"Volumen al {level}."
