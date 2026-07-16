"""
FastAPI backend for cartoon-app-v2.

Endpoints:
  POST /upload            -> accepts a video file, starts the pipeline
                              in the background, returns {job_id}
  GET  /status/{job_id}    -> current stage + progress for polling
  GET  /result/{job_id}    -> downloads the finished stylized video
  GET  /original/{job_id}  -> downloads the original uploaded video
                              (used for the side-by-side comparison)
  GET  /health             -> basic health check + ComfyUI reachability

Only one job is processed at a time (a background worker thread pulls
from a queue) because the target GPU has only 4GB of VRAM and cannot
handle concurrent ComfyUI generations.
"""
import queue
import shutil
import threading
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import config
from .comfy_client import ComfyClient
from .jobs import JobStage, job_store
from .pipeline import run_pipeline

app = FastAPI(title="cartoon-app-v2 backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_work_queue: "queue.Queue[tuple[str, Path, Path]]" = queue.Queue()


def _worker_loop() -> None:
    """Single background worker -- processes exactly one job at a time,
    enforcing the one-job-at-a-time constraint the 4GB VRAM card needs.
    """
    while True:
        job_id, input_path, work_dir = _work_queue.get()
        try:
            run_pipeline(job_id, input_path, work_dir)
        except Exception as exc:  # noqa: BLE001 - report any failure to the client
            job_store.update(
                job_id,
                stage=JobStage.FAILED,
                error=f"{exc}",
                message="Pipeline failed",
            )
            traceback.print_exc()
        finally:
            _work_queue.task_done()


_worker_thread = threading.Thread(target=_worker_loop, daemon=True)
_worker_thread.start()


ALLOWED_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".avi"}


@app.get("/health")
def health():
    client = ComfyClient()
    return {
        "status": "ok",
        "comfy_url": config.COMFY_URL,
        "comfy_reachable": client.ping(),
        "queue_size": _work_queue.qsize(),
    }


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {sorted(ALLOWED_SUFFIXES)}",
        )

    job = job_store.create()
    job_dir = config.JOBS_DIR / job.id
    job_dir.mkdir(parents=True, exist_ok=True)

    original_path = job_dir / f"original{suffix}"
    with open(original_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    job_store.update(job.id, original_path=str(original_path))

    work_dir = job_dir / "work"
    _work_queue.put((job.id, original_path, work_dir))

    return {"job_id": job.id}


@app.get("/status/{job_id}")
def status(job_id: str):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown job_id")
    return job.to_public_dict()


@app.get("/result/{job_id}")
def result(job_id: str):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown job_id")
    if job.stage != JobStage.DONE or not job.result_path:
        raise HTTPException(status_code=409, detail=f"Job not finished yet (stage={job.stage.value})")
    path = Path(job.result_path)
    if not path.exists():
        raise HTTPException(status_code=410, detail="Result file no longer available")
    return FileResponse(path, media_type="video/mp4", filename=f"cartoon_{job_id}.mp4")


@app.get("/original/{job_id}")
def original(job_id: str):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown job_id")
    if not job.original_path or not Path(job.original_path).exists():
        raise HTTPException(status_code=404, detail="Original file not available")
    return FileResponse(job.original_path, media_type="video/mp4")
