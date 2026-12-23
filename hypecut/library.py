"""Recordings on disk. Each is a folder in recordings/ holding one video and,
optionally, chat.jsonl or chat.txt, transcript.json and recording.json (a title)."""
import json
import re
from pathlib import Path

from . import chat, media, transcript

TYPES = {".webm": "video/webm", ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime"}
NAME = re.compile(r"[A-Za-z0-9_-]+")


class Recording:
    def __init__(self, folder, video):
        self.folder, self.video, self.id = folder, video, folder.name
        self.type = TYPES[video.suffix.lower()]
        info = folder / "recording.json"
        self.title = json.loads(info.read_text(encoding="utf-8")).get("title", self.id) if info.exists() else self.id

    @property
    def duration(self):
        return media.probe(self.video)["duration"]

    def chat(self):
        for name in ("chat.jsonl", "chat.txt"):
            if (self.folder / name).exists():
                return chat.parse((self.folder / name).read_text(encoding="utf-8", errors="replace"))
        return [], []

    @property
    def transcript_path(self):
        return self.folder / "transcript.json"

    def transcript(self):
        return transcript.load(self.transcript_path)


def find(root, name):
    if not NAME.fullmatch(name):
        return None
    folder = Path(root) / name
    videos = sorted(p for p in folder.glob("*") if p.suffix.lower() in TYPES) if folder.is_dir() else []
    return Recording(folder, videos[0]) if videos else None


def listing(root):
    root = Path(root)
    found = [find(root, p.name) for p in sorted(root.iterdir())] if root.is_dir() else []
    return [r for r in found if r]
