"""Descarga una sola vez lo necesario para oír y hablar en español sin internet."""
import ctypes
import hashlib
import importlib.util
import shutil
import sys
import tarfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"


@dataclass(frozen=True)
class Model:
    path: str
    size: int
    sha256: str

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[1].removesuffix(".tar.bz2")


HEARING = Model(
    "asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
    488140948,
    "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d",
)
SPEECH = Model(
    "tts-models/vits-piper-es_MX-claude-high.tar.bz2",
    67207890,
    "ec33fb689c248fe64810aab564cba97babf0f506672cfd404928d46e751a4721",
)
VOICE_DETECTOR = Model(
    "asr-models/silero_vad.onnx",
    643854,
    "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
)
MODELS = (VOICE_DETECTOR, SPEECH, HEARING)


def missing(folder: Path) -> list[Model]:
    return [model for model in MODELS if not (folder / model.name).exists()]


def download(folder: Path, report: Callable[[float], None]):
    """Baja lo que falte. Un corte a la mitad no deja un modelo dañado."""
    folder.mkdir(parents=True, exist_ok=True)
    pending = missing(folder)
    total = sum(model.size for model in pending)
    done = 0
    for model in pending:
        partial = folder / f"{model.name}.descarga"
        digest = hashlib.sha256()
        with (
            urllib.request.urlopen(f"{RELEASES}/{model.path}", timeout=60) as source,
            partial.open("wb") as target,
        ):
            while chunk := source.read(1 << 20):
                target.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                report(min(done / total, 0.99))
        if digest.hexdigest() != model.sha256:
            partial.unlink()
            raise OSError("La descarga llegó dañada")
        if model.path.endswith(".tar.bz2"):
            unpacked = folder / f"{model.name}.nuevo"
            shutil.rmtree(unpacked, ignore_errors=True)
            with tarfile.open(partial) as archive:
                archive.extractall(unpacked, filter="data")
            (unpacked / model.name).rename(folder / model.name)
            shutil.rmtree(unpacked)
            partial.unlink()
        else:
            partial.rename(folder / model.name)
    report(1.0)


def _engine():
    """Windows trae un onnxruntime.dll antiguo que se cargaría en vez del correcto."""
    if sys.platform == "win32":
        spec = importlib.util.find_spec("sherpa_onnx")
        for library in Path(spec.origin).parent.rglob("onnxruntime.dll"):
            # Ya cargado con ese nombre, Windows no busca otro.
            ctypes.WinDLL(str(library))
    import sherpa_onnx

    return sherpa_onnx


def load_hearing(folder: Path) -> Callable:
    sherpa_onnx = _engine()

    model = folder / HEARING.name
    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        tokens=str(model / "tokens.txt"),
        encoder=str(model / "encoder.int8.onnx"),
        decoder=str(model / "decoder.int8.onnx"),
        joiner=str(model / "joiner.int8.onnx"),
        num_threads=4,
        model_type="nemo_transducer",
    )

    def transcribe(samples) -> str:
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, samples)
        recognizer.decode_stream(stream)
        return stream.result.text

    return transcribe


def load_voice_detector(folder: Path):
    sherpa_onnx = _engine()

    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(folder / VOICE_DETECTOR.name)
    config.silero_vad.min_silence_duration = 0.7
    config.silero_vad.min_speech_duration = 0.25
    config.silero_vad.max_speech_duration = 20
    config.sample_rate = 16000
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)


def load_speech(folder: Path):
    sherpa_onnx = _engine()

    model = folder / SPEECH.name
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(next(model.glob("*.onnx"))),
                tokens=str(model / "tokens.txt"),
                data_dir=str(model / "espeak-ng-data"),
            ),
            num_threads=4,
        ),
    ))
