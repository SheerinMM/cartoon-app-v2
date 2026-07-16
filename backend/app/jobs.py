"""
In-memory job tracking. No database -- a single Python process dict is
enough for a single-user, single-GPU, one-job-at-a-time tool. Jobs are
lost on backend restart by design (keeps this rebuild simple).
"""
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class JobStage(str, Enum):
    QUEUED = "queued"
    EXTRACTING = "extracting"
    STYLIZING = "stylizing"
    UPSCALING = "upscaling"
    REASSEMBLING = "reassembling"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Job:
    id: str
    stage: JobStage = JobStage.QUEUED
    frame_index: int = 0
    frame_total: int = 0
    message: str = ""
    error: Optional[str] = None
    original_path: Optional[str] = None
    result_path: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_public_dict(self) -> dict:
        return {
            "job_id": self.id,
            "stage": self.stage.value,
            "frame_index": self.frame_index,
            "frame_total": self.frame_total,
            "message": self.message,
            "error": self.error,
            "done": self.stage in (JobStage.DONE, JobStage.FAILED),
        }


class JobStore:
    """Thread-safe in-memory job registry with a single-worker queue.

    The 4GB VRAM card can only run one ComfyUI generation at a time, so we
    enforce that at the application level: only one job is ever "active"
    (being processed by the background worker thread) regardless of how
    many upload requests arrive.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def create(self) -> Job:
        job = Job(id=str(uuid.uuid4()))
        with self._lock:
            self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def update(self, job_id: str, **kwargs) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for k, v in kwargs.items():
                setattr(job, k, v)
            job.updated_at = time.time()


job_store = JobStore()
