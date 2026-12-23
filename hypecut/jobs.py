"""Runs slow work one piece at a time, so the page can show progress and cancel it."""
import itertools
import queue
import threading
import traceback

from .media import Cancelled

KEEP = 100


class Job:
    def __init__(self, number, work):
        self.id = str(number)
        self.work = work
        self.cancel = threading.Event()
        self.state, self.progress, self.message, self.result = "waiting", 0.0, "Waiting", None

    def report(self, progress, message):
        self.progress, self.message = float(progress), message

    def describe(self):
        return {"id": self.id, "state": self.state, "progress": round(self.progress, 3),
                "message": self.message, "result": self.result}


class Jobs:
    def __init__(self):
        self._numbers = itertools.count(1)
        self._jobs = {}
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, work):
        """`work` is called with the job and returns its result."""
        with self._lock:
            job = Job(next(self._numbers), work)
            self._jobs[job.id] = job
            finished = [j.id for j in self._jobs.values() if j.state in ("done", "failed", "cancelled")]
            for old in finished[: max(0, len(self._jobs) - KEEP)]:
                del self._jobs[old]
        self._queue.put(job)
        return job

    def get(self, job_id):
        return self._jobs.get(job_id)

    def _loop(self):
        while True:
            job = self._queue.get()
            if job.cancel.is_set():
                job.message, job.state = "Cancelled", "cancelled"
                continue
            job.state = "running"
            try:
                job.result = job.work(job)
                # State is set last: once it says "done", the rest must be ready to read.
                job.progress, job.message, job.state = 1.0, "Done", "done"
            except Cancelled:
                job.message, job.state = "Cancelled", "cancelled"
            except Exception as error:
                traceback.print_exc()
                job.message, job.state = str(error) or type(error).__name__, "failed"
