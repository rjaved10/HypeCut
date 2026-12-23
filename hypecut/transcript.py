"""Speech to text. Optional: everything else works without it."""
import importlib.util
import json
import os
import sys
from pathlib import Path

from .media import check_cancel, probe, samples


def available():
    return importlib.util.find_spec("faster_whisper") is not None


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save(path, segments):
    path = Path(path)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)


def _find_cuda():
    """Lets the speech library find NVIDIA's files when they came from pip."""
    if os.name != "nt":
        return
    for folder in (Path(sys.prefix) / "Lib" / "site-packages" / "nvidia").glob("*/bin"):
        os.add_dll_directory(str(folder))
        os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")


def transcribe(video, duration, progress, cancel, model_size="small"):
    if not probe(video)["audio"]:
        return []
    _find_cuda()
    from faster_whisper import WhisperModel

    # Handing over plain sound avoids the library's own file reader, which breaks
    # with some versions of PyAV.
    sound = samples(video, cancel)
    problem = None
    for device, kind in (("cuda", "float16"), ("cpu", "int8")):
        try:
            progress(0, "Loading the speech model (the first time downloads it)")
            model = WhisperModel(model_size, device=device, compute_type=kind)
            found, _ = model.transcribe(sound, word_timestamps=True, vad_filter=True)
            segments = []
            for s in found:
                check_cancel(cancel)
                segments.append({
                    "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                    "words": [{"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word.strip()}
                              for w in s.words or []],
                })
                progress(min(1, s.end / duration), "Writing down the speech")
            return segments
        except (RuntimeError, OSError, ValueError) as error:
            problem = error  # usually no usable GPU, so try the processor
    raise RuntimeError(f"Couldn't transcribe: {problem}")
