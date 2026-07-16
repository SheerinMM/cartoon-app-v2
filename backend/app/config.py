"""
Central configuration. Everything that might differ between "run ComfyUI
locally on this laptop" and "point at a RunPod cloud GPU instance" lives
here and is driven entirely by environment variables -- no code changes
needed to retarget.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/

# --- ComfyUI target -----------------------------------------------------
# Swap this to a RunPod URL (e.g. https://xxxx-8188.proxy.runpod.net) via
# the COMFY_URL env var / .env file. No code changes required.
COMFY_URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188").rstrip("/")

# How long to wait for a single frame to finish generating on ComfyUI
# before treating it as a failure (seconds). Cloud GPUs are much faster
# than the 4GB laptop card, but keep this generous.
COMFY_POLL_TIMEOUT_S = int(os.environ.get("COMFY_POLL_TIMEOUT_S", "180"))
COMFY_POLL_INTERVAL_S = float(os.environ.get("COMFY_POLL_INTERVAL_S", "1.0"))

# --- Pipeline behavior ----------------------------------------------------
# Critical lesson from the first build: sending full-resolution frames
# (720p+) into SD1.5 + ControlNet blows past 4GB VRAM and kills ComfyUI
# outright. Always downscale to this size on the long edge before
# generation, then upscale the result back to the source resolution with
# ffmpeg afterward.
STYLIZE_MAX_EDGE = int(os.environ.get("STYLIZE_MAX_EDGE", "512"))

# Frame extraction rate. Lower = fewer frames = faster/cheaper but choppier
# motion. This rebuild intentionally keeps the pipeline simple (no
# temporal consistency yet), so a modest fps keeps runtime sane on a 4GB
# card.
EXTRACT_FPS = float(os.environ.get("EXTRACT_FPS", "8"))

# Only one job is processed at a time -- the 4GB VRAM card cannot handle
# concurrent ComfyUI generations.
MAX_CONCURRENT_JOBS = 1

# --- Workflow / model file names -----------------------------------------
WORKFLOW_PATH = Path(
    os.environ.get("WORKFLOW_PATH", str(BASE_DIR / "workflows" / "cartoon_workflow.json"))
)

# --- Storage --------------------------------------------------------------
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "data")))
UPLOADS_DIR = DATA_DIR / "uploads"
JOBS_DIR = DATA_DIR / "jobs"

for d in (DATA_DIR, UPLOADS_DIR, JOBS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# --- Positive/negative prompt overrides (optional) -------------------------
STYLE_POSITIVE_PROMPT = os.environ.get("STYLE_POSITIVE_PROMPT")  # None = use workflow default
STYLE_NEGATIVE_PROMPT = os.environ.get("STYLE_NEGATIVE_PROMPT")
DENOISE_STRENGTH = os.environ.get("DENOISE_STRENGTH")  # None = use workflow default
CONTROLNET_STRENGTH = os.environ.get("CONTROLNET_STRENGTH")  # None = use workflow default

# KSampler steps. None = use workflow default (20). Phase 2 (IP-Adapter)
# adds VRAM pressure on top of an already-tight 4GB budget -- if ComfyUI
# OOMs, try KSAMPLER_STEPS=15 here before dropping STYLIZE_MAX_EDGE further.
KSAMPLER_STEPS = os.environ.get("KSAMPLER_STEPS")

# --- IP-Adapter face-conditioning (Phase 2) --------------------------------
# Strength of face-identity conditioning vs. style freedom. None = use
# workflow default (0.6). Higher values lock the face closer to the
# reference image but can fight the cartoon stylization; lower values give
# the model more room to stylize but let identity drift more. This is the
# primary knob to tune once real output is visible on real hardware.
IPADAPTER_WEIGHT = os.environ.get("IPADAPTER_WEIGHT")

# How far into the source video (0.0-1.0) to grab the single reference
# face frame used for IP-Adapter, once per job. Default 20% in: avoids
# frame 0, which is more likely to have motion blur or a partial/turned
# face before the subject settles.
REFERENCE_FRAME_FRACTION = float(os.environ.get("REFERENCE_FRAME_FRACTION", "0.2"))

# --- CORS (frontend dev server) --------------------------------------------
FRONTEND_ORIGINS = os.environ.get(
    "FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",")
