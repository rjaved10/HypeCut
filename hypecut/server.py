"""The web server. It only uses Python's standard library."""
import json
import re
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import chat, export, library, media, moments, transcript
from .jobs import Jobs

ROOT = Path(__file__).resolve().parent.parent
# Only these files are served, so there's no path from a URL to the disk.
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/graph.js": ("graph.js", "text/javascript; charset=utf-8"),
    "/time.js": ("time.js", "text/javascript; charset=utf-8"),
}


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def byte_range(header, size):
    """Reads a Range header, which is how browsers jump around a video. Returns
    None to send everything, or raises Problem if the range is past the end."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header or "")
    if not match or match.group(0) == "bytes=-":
        return None
    first, last = match.groups()
    if first == "":
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), min(int(last) if last else size - 1, size - 1)
    if start > end:
        raise Problem(416, "That part of the file doesn't exist.")
    return start, end


class App:
    def __init__(self, recordings=ROOT / "recordings", clips=ROOT / "clips"):
        self.recordings, self.clips = Path(recordings), Path(clips)
        self.jobs = Jobs()

    def recording(self, name):
        found = library.find(self.recordings, name)
        if not found:
            raise Problem(404, "There's no recording with that name.")
        return found

    def describe(self, name):
        r = self.recording(name)
        messages, skipped = r.chat()
        return {"id": r.id, "title": r.title, "duration": r.duration, "messages": messages, "skipped": len(skipped),
                "hasTranscript": bool(r.transcript()), "canTranscribe": transcript.available()}

    def analyse(self, name, data):
        r = self.recording(name)
        clips = data.get("clips", 6)
        if not isinstance(clips, int) or not 1 <= clips <= 50:
            raise Problem(400, "Ask for between 1 and 50 clips.")
        speech = data.get("transcribe") is True
        if speech and not transcript.available():
            raise Problem(400, "Speech to text isn't installed. See the README.")

        def work(job):
            duration = r.duration
            job.report(0, "Listening for loud parts")
            levels = media.loudness(r.video, moments.HOP, job.cancel)
            segments = r.transcript()
            if speech and not segments:
                segments = transcript.transcribe(r.video, duration, job.report, job.cancel)
                transcript.save(r.transcript_path, segments)
            job.report(1, "Picking moments")
            messages, _ = r.chat()
            counts = chat.count(messages, duration)
            parts = moments.score(levels, segments, counts, duration)
            picks = moments.pick(parts, segments, messages, duration, moments.Settings(clips=clips))
            return {"moments": picks, "graph": moments.graph(parts, counts), "hasTranscript": bool(segments)}

        return self.jobs.add(work).describe()

    def export(self, name, data):
        r = self.recording(name)
        request = export.check(data, r.duration)

        def work(job):
            job.report(0, "Making the clip")
            return {"file": export.render(r.video, r.transcript(), request, self.clips, job.cancel)}

        return self.jobs.add(work).describe()

    def job(self, job_id):
        job = self.jobs.get(job_id)
        if not job:
            raise Problem(404, "There's no job with that number.")
        return job


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    app = None

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def answer(self, action):
        self.started = False
        try:
            action(urlsplit(self.path).path)
        except (ConnectionError, TimeoutError):
            self.close_connection = True  # browsers drop video requests all the time while seeking
        except Exception as error:
            status = {Problem: getattr(error, "status", 500), export.BadRequest: 400}.get(type(error), 500)
            if status == 500:
                traceback.print_exc()
            if self.started:
                self.close_connection = True
            else:
                self.json({"error": str(error)}, status)

    def get(self, path):
        app = self.app
        if path in PAGES:
            name, kind = PAGES[path]
            return self.send((ROOT / "web" / name).read_bytes(), kind)
        if path == "/api/recordings":
            return self.json([{"id": r.id, "title": r.title} for r in library.listing(app.recordings)])
        if path == "/api/clips":
            return self.json(export.listing(app.clips))
        if match := re.fullmatch(r"/api/recordings/([\w-]+)", path):
            return self.json(app.describe(match[1]))
        if match := re.fullmatch(r"/api/recordings/([\w-]+)/video", path):
            recording = app.recording(match[1])
            return self.file(recording.video, recording.type)
        if match := re.fullmatch(r"/api/jobs/(\d+)", path):
            return self.json(app.job(match[1]).describe())
        if path.startswith("/clips/") and export.CLIP_FILE.fullmatch(path[7:]):
            return self.file(app.clips / path[7:], "video/mp4")
        raise Problem(404, "Not found.")

    def post(self, path):
        data = self.body()
        if match := re.fullmatch(r"/api/recordings/([\w-]+)/analyse", path):
            return self.json(self.app.analyse(match[1], data), 202)
        if match := re.fullmatch(r"/api/recordings/([\w-]+)/clips", path):
            return self.json(self.app.export(match[1], data), 202)
        if match := re.fullmatch(r"/api/jobs/(\d+)/cancel", path):
            job = self.app.job(match[1])
            job.cancel.set()
            return self.json(job.describe())
        raise Problem(404, "Not found.")

    def body(self):
        # Until the body is read, the connection can't be used for another request.
        self.close_connection = True
        # Requiring JSON also stops other websites from posting to this server.
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Send JSON.")
        length = self.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 10_000:
            raise Problem(413, "That's too much data, or its length is missing.")
        try:
            data = json.loads(self.rfile.read(int(length)))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise Problem(400, "That isn't valid JSON.")
        return data

    def json(self, data, status=200):
        self.send(json.dumps(data).encode(), "application/json; charset=utf-8", status)

    def send(self, body, kind, status=200):
        self.started = True
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-cache")
        if self.close_connection:
            self.send_header("connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def file(self, path, kind):
        if not path.is_file():
            raise Problem(404, "Not found.")
        size = path.stat().st_size
        part = byte_range(self.headers.get("range"), size)
        start, end = part or (0, size - 1)
        with path.open("rb") as source:
            source.seek(start)
            self.started = True
            self.send_response(206 if part else 200)
            self.send_header("content-type", kind)
            self.send_header("accept-ranges", "bytes")
            self.send_header("content-length", str(end - start + 1))
            if part:
                self.send_header("content-range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            left = end - start + 1
            while left > 0 and (chunk := source.read(min(left, 256 * 1024))):
                self.wfile.write(chunk)
                left -= len(chunk)


def serve(app, host="127.0.0.1", port=4180):
    server = ThreadingHTTPServer((host, port), type("AppHandler", (Handler,), {"app": app}))
    server.daemon_threads = True
    return server
