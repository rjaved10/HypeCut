import http.client
import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from hypecut import media
from hypecut.jobs import Jobs
from hypecut.server import App, serve

NO_FFMPEG = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None


@unittest.skipIf(NO_FFMPEG, "ffmpeg isn't installed")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.app = App(clips=cls.folder.name)
        cls.server = serve(cls.app, port=0)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    def ask(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response, response.read()
        finally:
            connection.close()

    def post(self, path, data):
        response, body = self.ask("POST", path, json.dumps(data), {"content-type": "application/json"})
        return response.status, json.loads(body)

    def finish(self, job):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            status = json.loads(self.ask("GET", f"/api/jobs/{job['id']}")[1])
            if status["state"] not in ("waiting", "running"):
                return status
            time.sleep(0.05)
        self.fail("The job never finished")

    def test_pages_load(self):
        for path in ("/", "/app.js", "/graph.js", "/time.js", "/style.css", "/api/recordings", "/api/clips"):
            self.assertEqual(self.ask("GET", path)[0].status, 200, path)

    def test_other_files_cannot_be_read(self):
        for path in ("/../README.md", "/clips/../README.md", "/clips/..%2f..%2fREADME.md", "/README.md",
                     "/api/recordings/../video", "/api/recordings/nope", "/clips/clip-nope.mp4", "/api/jobs/999"):
            self.assertEqual(self.ask("GET", path)[0].status, 404, path)

    def test_video_is_sent_in_pieces(self):
        path = "/api/recordings/sample/video"
        size = int(self.ask("GET", path)[0].getheader("content-length"))
        for header, expected in (("bytes=100-199", 100), ("bytes=-5", 5), (f"bytes={size - 10}-", 10)):
            response, body = self.ask("GET", path, headers={"range": header})
            self.assertEqual((response.status, len(body)), (206, expected))
        self.assertEqual(self.ask("GET", path, headers={"range": f"bytes={size}-"})[0].status, 416)

    def test_bad_posts_are_refused(self):
        path = "/api/recordings/sample/clips"
        self.assertEqual(self.ask("POST", path, "{}", {"content-type": "text/plain"})[0].status, 415)
        self.assertEqual(self.ask("POST", path, "nope", {"content-type": "application/json"})[0].status, 400)
        self.assertEqual(self.ask("POST", path, "[]", {"content-type": "application/json"})[0].status, 400)
        self.assertEqual(self.post(path, {"start": 9, "end": 5})[0], 400)
        self.assertEqual(self.post("/api/recordings/sample/analyse", {"clips": 0})[0], 400)

    def test_moments_are_found_in_the_sample(self):
        status, job = self.post("/api/recordings/sample/analyse", {"clips": 6})
        self.assertEqual(status, 202)
        found = self.finish(job)["result"]["moments"]
        self.assertEqual(len(found), 3)
        self.assertTrue(all(m["why"] == ["loud", "words", "chat"] for m in found))

    def test_every_layout_makes_a_vertical_clip_and_nothing_is_overwritten(self):
        cam = {"x": 0, "y": 0.72, "w": 0.25, "h": 0.28}
        for layout in ("blur", "crop", "split"):
            _, job = self.post("/api/recordings/sample/clips", {
                "start": 41.5, "end": 44, "name": "Same name", "headline": "It's 100% real: [wow], \\ 'ok'",
                "layout": layout, "cam": cam, "captions": True})
            done = self.finish(job)
            self.assertEqual(done["state"], "done", done)
            info = media.probe(Path(self.folder.name) / done["result"]["file"])
            self.assertEqual((info["width"], info["height"], info["audio"]), (1080, 1920, True))
            self.assertAlmostEqual(info["duration"], 2.5, delta=0.15)
        names = sorted(p.name for p in Path(self.folder.name).iterdir())
        self.assertEqual(names, ["clip-same-name-2.mp4", "clip-same-name-3.mp4", "clip-same-name.mp4"])


class JobQueue(unittest.TestCase):
    def wait(self, job):
        deadline = time.monotonic() + 5
        while job.state in ("waiting", "running") and time.monotonic() < deadline:
            time.sleep(0.01)
        return job.state

    def test_waiting_and_running_jobs_can_be_cancelled(self):
        jobs, started = Jobs(), threading.Event()

        def slow(job):
            started.set()
            while True:
                media.check_cancel(job.cancel)
                time.sleep(0.01)

        running, waiting = jobs.add(slow), jobs.add(lambda job: 1)
        self.assertTrue(started.wait(5))
        waiting.cancel.set()
        running.cancel.set()
        self.assertEqual([self.wait(running), self.wait(waiting)], ["cancelled", "cancelled"])
        self.assertEqual(self.wait(jobs.add(lambda job: 1)), "done")


if __name__ == "__main__":
    unittest.main()
