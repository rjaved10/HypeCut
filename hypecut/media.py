"""Everything that talks to ffmpeg and ffprobe."""
import json
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # don't flash console windows
SAMPLE_RATE = 16000


class Cancelled(Exception):
    pass


class MediaError(Exception):
    pass


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled()


def _start(cmd, **options):
    try:
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, **options)
    except FileNotFoundError:
        raise MediaError(f"{cmd[0]} isn't installed or isn't on the PATH") from None


def run(cmd, cancel=None, cwd=None):
    process = _start(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    while True:
        try:
            out, err = process.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.is_set():
                process.kill()
                process.communicate()
                raise Cancelled() from None
    if process.returncode != 0:
        raise MediaError(f"{cmd[0]} failed: {err.decode('utf-8', 'replace')[-1500:].strip()}")
    return out.decode("utf-8", "replace")


def probe(path):
    """{'duration', 'width', 'height', 'audio'} for a video file."""
    path = Path(path)
    return _probe(str(path), path.stat().st_mtime_ns)


@lru_cache(maxsize=64)
def _probe(path, _modified):
    data = json.loads(run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", path]))
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    duration = float(data["format"].get("duration", 0))
    if video is None or duration <= 0:
        raise MediaError("That file isn't a video that can be read.")
    return {
        "duration": duration, "width": video["width"], "height": video["height"],
        "audio": any(s["codec_type"] == "audio" for s in data["streams"]),
    }


def loudness(path, hop, cancel=None):
    """Loudness in dB for every `hop` seconds. Reads the sound as it's decoded, so
    a six hour recording doesn't have to fit in memory."""
    if not probe(path)["audio"]:
        return np.zeros(0)
    per_hop = int(SAMPLE_RATE * hop)
    size = per_hop * 2
    levels = []
    with tempfile.TemporaryFile() as errors:
        process = _start(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
                          "-f", "s16le", "-"], stdout=subprocess.PIPE, stderr=errors)
        try:
            while True:
                chunk = process.stdout.read(size * 240)
                if not chunk:
                    break
                check_cancel(cancel)
                samples = np.frombuffer(chunk[: len(chunk) // size * size], dtype=np.int16)
                blocks = samples.reshape(-1, per_hop).astype(np.float32) / 32768
                levels.append(20 * np.log10(np.sqrt((blocks ** 2).mean(axis=1)) + 1e-6))
        finally:
            process.stdout.close()
            if process.poll() is None and cancel is not None and cancel.is_set():
                process.kill()
            code = process.wait()
        if code != 0:
            errors.seek(0)
            raise MediaError(f"ffmpeg failed: {errors.read().decode('utf-8', 'replace')[-1500:].strip()}")
    return np.concatenate(levels) if levels else np.zeros(0)


def samples(path, cancel=None):
    """The whole soundtrack as one array, which is what the speech model wants.
    Goes through a file on disk, so long recordings aren't held in memory twice."""
    with tempfile.TemporaryDirectory() as folder:
        raw = Path(folder) / "sound.raw"
        run(["ffmpeg", "-v", "error", "-i", str(Path(path).resolve()), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
             "-f", "s16le", str(raw)], cancel)
        return np.fromfile(raw, dtype=np.int16).astype(np.float32) / 32768
