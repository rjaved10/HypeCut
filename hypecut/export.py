"""Checks a clip request and renders it."""
import math
import re
import tempfile
from pathlib import Path

from . import captions, headline, layouts, media

MIN_SECONDS, MAX_SECONDS = 1, 180
CLIP_FILE = re.compile(r"clip-[a-z0-9-]+\.mp4")


class BadRequest(Exception):
    """The message is shown to the person using the app."""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check(data, duration):
    """Returns a clean copy of the request, or raises BadRequest."""
    start, end = data.get("start"), data.get("end")
    if not _number(start) or not _number(end):
        raise BadRequest("Start and end must be times.")
    if start < 0 or end > duration:
        raise BadRequest("The clip has to be inside the recording.")
    if end - start < MIN_SECONDS:
        raise BadRequest("The end has to be at least a second after the start.")
    if end - start > MAX_SECONDS:
        raise BadRequest(f"Clips can be at most {MAX_SECONDS} seconds.")

    layout = data.get("layout", "blur")
    if layout not in layouts.NAMES:
        raise BadRequest("Pick one of the layouts.")
    cam = None
    if layout == "split":
        cam = data.get("cam")
        if not isinstance(cam, dict) or not all(_number(cam.get(k)) for k in "xywh"):
            raise BadRequest("Draw a box around the facecam first.")
        inside = cam["x"] >= 0 and cam["y"] >= 0 and cam["x"] + cam["w"] <= 1.001 and cam["y"] + cam["h"] <= 1.001
        if not inside or cam["w"] < 0.02 or cam["h"] < 0.02:
            raise BadRequest("The facecam box is too small or outside the picture.")
    return {
        "start": start, "end": end, "layout": layout, "cam": cam,
        "name": str(data.get("name") or "")[:80],
        "headline": " ".join(str(data.get("headline") or "")[:120].split()),
        "captions": data.get("captions") is True,
    }


def safe_name(name):
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.lower())[:60].strip("-")
    # The prefix also avoids names Windows reserves, such as "con" and "nul".
    return f"clip-{cleaned or 'untitled'}"


def free_path(folder, base):
    path, n = folder / f"{base}.mp4", 1
    while path.exists():
        n += 1
        path = folder / f"{base}-{n}.mp4"
    return path


def render(video, segments, request, folder, cancel=None):
    """Makes the clip and returns its file name."""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    info = media.probe(video)
    start, end = request["start"], request["end"]
    final = free_path(folder, safe_name(request["name"]))
    # Working next to the clips means the finished file can simply be renamed into place.
    with tempfile.TemporaryDirectory(dir=folder, prefix=".work-") as work:
        inputs = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(Path(video).resolve())]
        height = 0
        if request["headline"]:
            height = headline.draw(request["headline"], Path(work) / "headline.png")
            inputs += ["-i", "headline.png"]
        subtitles = captions.ass(segments, start, end) if request["captions"] else None
        if subtitles:
            (Path(work) / "captions.ass").write_text(subtitles, encoding="utf-8")
        graph = layouts.graph(request["layout"], info["width"], info["height"], request["cam"], height,
                              "captions.ass" if subtitles else None)
        # Running inside the work folder keeps drive letters out of the filter graph,
        # where a colon means something else.
        media.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]", "-map", "0:a:0?",
                   "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   "-c:a", "aac", "-b:a", "160k", "-map_metadata", "-1", "-movflags", "+faststart", "clip.mp4"],
                  cancel, cwd=work)
        (Path(work) / "clip.mp4").rename(final)
    return final.name


def listing(folder):
    files = [p for p in Path(folder).glob("clip-*.mp4") if CLIP_FILE.fullmatch(p.name)]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"file": p.name, "size": p.stat().st_size} for p in files]
