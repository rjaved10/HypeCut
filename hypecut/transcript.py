"""What was said and when, read from a subtitle file next to the video."""
import json
import re
from pathlib import Path

_TIMES = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}[,.]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[,.]\d{1,3})")


def load(folder):
    """Segments from transcript.json (which has a time for every word) or captions.srt."""
    folder = Path(folder)
    if (folder / "transcript.json").exists():
        return json.loads((folder / "transcript.json").read_text(encoding="utf-8"))
    if (folder / "captions.srt").exists():
        return parse_srt((folder / "captions.srt").read_text(encoding="utf-8-sig", errors="replace"))
    return []


def parse_srt(source):
    segments = []
    for block in re.split(r"\n\s*\n", source.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        at = next((i for i, line in enumerate(lines) if _TIMES.search(line)), None)
        if at is None:
            continue
        start, end = (_seconds(t) for t in _TIMES.search(lines[at]).groups())
        text = " ".join(re.sub(r"<[^>]*>", "", " ".join(lines[at + 1:])).split())
        if text and end > start:
            segments.append({"start": start, "end": end, "text": text, "words": _spread(text, start, end)})
    return sorted(segments, key=lambda s: s["start"])


def _seconds(text):
    total = 0.0
    for part in text.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


def _spread(text, start, end):
    """Subtitle files only time whole lines, so longer words get a bigger share of the line."""
    words = text.split()
    sizes = [len(w) + 1 for w in words]
    step, t, out = (end - start) / sum(sizes), start, []
    for word, size in zip(words, sizes):
        out.append({"start": round(t, 3), "end": round(t + size * step, 3), "word": word})
        t += size * step
    return out
