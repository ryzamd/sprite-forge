"""One background worker: the GPU runs one ComfyUI job at a time."""
from __future__ import annotations

import queue
import threading
import time
import traceback
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


@dataclass
class Job:
    id: str
    kind: str
    char: str
    params: dict[str, Any]
    status: str = "queued"          # queued | running | done | error
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    error: str | None = None


class JobQueue:
    def __init__(self, handler: Callable[[Job, Callable[[str], None]], None]):
        self.handler = handler
        self.q: queue.Queue[Job] = queue.Queue()
        self.jobs: dict[str, Job] = {}
        self.log: deque[str] = deque(maxlen=500)
        self.lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    def submit(self, kind: str, char: str, params: dict[str, Any]) -> Job:
        job = Job(uuid.uuid4().hex[:8], kind, char, params)
        with self.lock:
            self.jobs[job.id] = job
        self.q.put(job)
        self._log(f"[{job.id}] queued {kind} {char} {params}")
        return job

    def _log(self, message: str) -> None:
        line = time.strftime("%H:%M:%S ") + message
        print(line, flush=True)
        with self.lock:
            self.log.append(line)

    def _worker(self) -> None:
        while True:
            job = self.q.get()
            job.status, job.started = "running", time.time()
            self._log(f"[{job.id}] start {job.kind} {job.char}")
            try:
                self.handler(job, lambda m, j=job: self._log(f"[{j.id}] {m}"))
                job.status = "done"
            except Exception as error:  # surfaced in the UI, worker keeps running
                job.status, job.error = "error", f"{type(error).__name__}: {error}"
                self._log(f"[{job.id}] ERROR {job.error}\n{traceback.format_exc(limit=3)}")
            job.finished = time.time()
            self._log(f"[{job.id}] {job.status} in {job.finished - job.started:.0f}s")

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            jobs = sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)[:50]
            return {"jobs": [asdict(j) for j in jobs], "log": list(self.log)[-200:]}

    def busy(self, char: str) -> bool:
        with self.lock:
            return any(j.char == char and j.status in ("queued", "running") for j in self.jobs.values())
