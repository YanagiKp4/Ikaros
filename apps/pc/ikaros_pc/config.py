"""Lo que el programa recuerda en esta PC. La sesión la guarda la ventana web."""
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

FOLDER = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Ikaros"
FILE = FOLDER / "ajustes.json"
MODELS = FOLDER / "modelos"
WEB_DATA = FOLDER / "web"


@dataclass
class Settings:
    # La dirección de la web de Ikaros de la persona. No va en el código.
    address: str = ""
    # Cómo escribe el transcriptor su forma de decir "Ikaros".
    learned: list[str] = field(default_factory=list)
    trained: bool = False
    microphone: bool = True
    # Mover el mouse y escribir por la persona. Apagado hasta que lo acepte.
    pilot: bool = False
    # Pasos del piloto gastados en ese día.
    pilot_day: str = ""
    pilot_steps: int = 0


def load() -> Settings:
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
        return Settings(**{
            name: value for name, value in saved.items()
            if name in Settings.__dataclass_fields__
        })
    except (OSError, ValueError, AttributeError):
        return Settings()


def save(settings: Settings):
    FOLDER.mkdir(parents=True, exist_ok=True)
    partial = FILE.with_suffix(".nuevo")
    partial.write_text(json.dumps(asdict(settings)), encoding="utf-8")
    partial.replace(FILE)


def clean_address(text: str) -> str | None:
    """El origen de la web, o nada si no es una dirección segura."""
    text = text.strip()
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    local = host == "localhost" and parts.scheme == "http"
    if not host or not (parts.scheme == "https" or local) or parts.username:
        return None
    if "." not in host and not local:
        return None
    return f"{parts.scheme}://{host}{f':{port}' if port else ''}"
