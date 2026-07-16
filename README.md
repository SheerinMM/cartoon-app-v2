# cartoon-app-v2

Upload a video, get back a cartoon-stylized version with the original audio untouched. Stylization runs locally through ComfyUI (Stable Diffusion 1.5 + ControlNet lineart + IP-Adapter face-conditioning), with the option to point at a cloud GPU (e.g. RunPod) later via one environment variable.

This is a clean rebuild of `cartoon-app` in its own folder. It started as an intentionally simple frame-by-frame pipeline with no face-conditioning; IP-Adapter face-conditioning was added afterward specifically to reduce frame-to-frame identity drift (see "Identity consistency" below). Temporal consistency (e.g. optical-flow-based frame warping) is still not implemented — each frame is generated independently, so some flicker is expected even with face-conditioning in place.

## Architecture

```
frontend (React/Vite/Tailwind)  --HTTP-->  backend (FastAPI)  --HTTP-->  ComfyUI (SD1.5 + ControlNet + IP-Adapter)
                                                  |
                                                  v
                                              ffmpeg (extract/downscale/upscale/reassemble/remux)
```

Pipeline stages, in order:

1. Extract original audio (untouched, stream-copied)
2. Extract frames at the source resolution
3. Extract ONE reference face frame, ~20% into the video (for IP-Adapter — see below), once per job
4. Downscale each frame + the reference frame to 512px on the long edge (**required** on a 4GB GPU — see Troubleshooting)
5. Stylize each downscaled frame via ComfyUI (ControlNet holds structure/edges, IP-Adapter holds face identity against the single reference frame)
6. Upscale each stylized frame back to the original resolution
7. Reassemble the upscaled frames into a video
8. Remux the original audio back on

Only one video is processed at a time — the 4GB VRAM target GPU can't run concurrent ComfyUI generations.

## Identity consistency: what's tried and why

Two things were tried, in this order, to reduce faces/identity drifting between frames (each frame is still generated independently — there's no temporal/optical-flow consistency):

1. **Config-only tuning** (denoise, ControlNet strength, fixed seed) — removes *sampling randomness* only. A fixed seed + low denoise + high ControlNet strength makes every frame start from the same noise and stick closer to the source frame's structure, but none of these give the model any actual notion of what the person's face looks like. In testing this alone traded away stylization quality (got blurry/under-stylized) without fully fixing drift.
2. **IP-Adapter face-conditioning** — gives the model an actual reference image of the person's face (extracted once per job, ~20% into the video) and conditions every single frame's generation against it via `ComfyUI_IPAdapter_plus`. This is the mechanism actually aimed at identity, not just randomness.

Both are combined: denoise 0.5 / ControlNet strength 0.95 / fixed seed 42, plus IP-Adapter at weight 0.6 (all tunable via `backend/.env`, see Configuration below).

## Prerequisites (install once, system-wide)

These are the only things installed outside a venv/node_modules — everything else stays isolated per the requirements:

- Python 3.10 (with the `py` launcher — the official Windows installer includes it)
- Node.js (LTS)
- Git for Windows
- ffmpeg + ffprobe on `PATH`
- NVIDIA drivers (for the RTX 3050 / 4GB VRAM path) — CUDA toolkit itself is *not* needed separately; the cu124 PyTorch wheels bundle their own CUDA runtime
- curl.exe (ships with Windows 10/11 by default)

## One-time setup

From the project root in PowerShell:

```powershell
cd D:\cartoon-app-v2
.\setup.ps1
```

It first checks prerequisites (Python 3.10 via the `py` launcher, git, node/npm, ffmpeg/ffprobe, curl.exe, and warns if `nvidia-smi` isn't found) and stops with a clear list of anything missing before touching your system. Then it creates two isolated Python virtual environments (`backend\venv` and `ComfyUI\venv`), clones ComfyUI plus the `comfyui_controlnet_aux` and `ComfyUI_IPAdapter_plus` custom node packs, installs a matched `torch`/`torchvision`/`torchaudio` triple against the `cu124` CUDA build, downloads the SD1.5 checkpoint (~4.3GB), ControlNet lineart model (~1.4GB), CLIP vision encoder (~2.5GB), and IP-Adapter face model (~98MB) with `curl.exe`, and runs `npm install` in `frontend/` (local `node_modules`, nothing global). It's safe to re-run — each step skips work that's already done, and large downloads resume instead of restarting.

Useful flags:
- `-SkipComfyUI` — skip cloning/setting up ComfyUI entirely (e.g. if you already have it running elsewhere, like RunPod)
- `-SkipModelDownload` — skip the ~8.3GB of model downloads (e.g. you already have the files)
- `-SkipIPAdapter` — skip cloning `ComfyUI_IPAdapter_plus` and its two models, if you only want the ControlNet-only baseline (Phase 1 denoise/strength/seed tuning still works without it; you'd need to remove the IP-Adapter nodes from the workflow JSON to actually run ComfyUI without them installed, though — see "The ComfyUI workflow" below)

If PowerShell refuses to run the script ("running scripts is disabled on this system"), either run once per session:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```
or invoke it directly without changing the policy:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

## Running it (three services, three terminals)

```powershell
# 1) ComfyUI
cd ComfyUI; .\venv\Scripts\Activate.ps1; python main.py

# 2) Backend
cd backend; .\venv\Scripts\Activate.ps1; uvicorn app.main:app --reload

# 3) Frontend
cd frontend; npm run dev
```

Then open http://localhost:5173 and drop in a video.

## Configuration

All config is environment-variable driven — see `backend/.env.example` and `frontend/.env.example` (copy each to `.env`; `setup.ps1` does this automatically if `.env` doesn't already exist).

The one that matters most:

```
COMFY_URL=http://127.0.0.1:8188
```

To later run stylization on a RunPod GPU instead of this laptop, change this to your RunPod proxy URL (e.g. `https://<pod-id>-8188.proxy.runpod.net`) and restart the backend. **No code changes required** — `backend/app/config.py` reads this at startup, and `backend/app/comfy_client.py` never hardcodes a host.

Other tunables in `backend/.env`:
- `STYLIZE_MAX_EDGE` (default `512`) — long-edge size frames are downscaled to before hitting Stable Diffusion. Don't raise this on the 4GB laptop GPU without testing; see Troubleshooting.
- `EXTRACT_FPS` (default `8`) — frames sampled per second of source video.
- `STYLE_POSITIVE_PROMPT` / `STYLE_NEGATIVE_PROMPT` / `DENOISE_STRENGTH` (workflow default `0.5`) / `CONTROLNET_STRENGTH` (workflow default `0.95`) — optional overrides of the workflow JSON's baked-in defaults.
- `KSAMPLER_STEPS` (workflow default `20`) — lower this (e.g. `15`) first if adding IP-Adapter pushes ComfyUI into an OOM crash.
- `IPADAPTER_WEIGHT` (workflow default `0.6`) — face-identity conditioning strength. Higher locks the face closer to the reference image (fights stylization); lower gives more style freedom (more identity drift). The main knob to tune once you can see real output.
- `REFERENCE_FRAME_FRACTION` (default `0.2`) — how far into the source video (0.0–1.0) to grab the single IP-Adapter reference face frame. Bump this if the 20%-mark frame doesn't have a clear front-facing view for your specific clip.

## API

- `POST /upload` — multipart video file upload, returns `{ job_id }`
- `GET /status/{job_id}` — `{ stage, frame_index, frame_total, message, error, done }`, poll this for progress
- `GET /result/{job_id}` — downloads the finished stylized video (409 until done)
- `GET /original/{job_id}` — the original upload, used for the side-by-side comparison
- `GET /health` — reports whether the configured `COMFY_URL` is currently reachable

## The ComfyUI workflow

`backend/workflows/cartoon_workflow.json` is the SD1.5 + ControlNet lineart + IP-Adapter face img2img graph. `backend/app/comfy_client.py` patches specific node IDs at runtime (input image, prompts, denoise strength, ControlNet strength, seed, steps, reference face image, IP-Adapter weight) — see the `NODE_*` constants at the top of that file. If you edit the workflow in the ComfyUI web UI and re-export it, **preserve those node IDs** or update the constants to match.

The checkpoint filename baked into the workflow (`v1-5-pruned-emaonly.safetensors`) must exactly match a file in `ComfyUI/models/checkpoints/` — `setup.ps1` downloads exactly that file for this reason. If you swap in a different checkpoint, update both the file on disk and the `ckpt_name` in the workflow JSON.

Node map (for reference — see the `_meta.title` / `_meta.note` fields inside the JSON for the same info):

| Node ID | Node | Purpose |
|---|---|---|
| 4 | CheckpointLoaderSimple | SD1.5 base model |
| 5 | LoadImage | Per-frame input (patched every frame) |
| 6 / 7 | CLIPTextEncode | Positive / negative prompt |
| 8 | VAEEncode | Encode source frame to latent |
| 9 | AIO_Preprocessor | Lineart edge extraction (from `comfyui_controlnet_aux`) |
| 10 | ControlNetLoader | Loads the lineart ControlNet model |
| 11 | ControlNetApplyAdvanced | Structure/edge conditioning → KSampler positive/negative |
| 15 | CLIPVisionLoader | CLIP vision encoder (core ComfyUI node) |
| 16 | IPAdapterModelLoader | Loads the IP-Adapter face model (from `ComfyUI_IPAdapter_plus`) |
| 17 | LoadImage | The **single** reference face image, patched once per job |
| 18 | IPAdapterAdvanced | Face-identity conditioning → outputs a patched MODEL that feeds KSampler directly (from `ComfyUI_IPAdapter_plus`) |
| 3 | KSampler | Takes its `model` input from node 18 (not node 4 directly) and `positive`/`negative` from node 11 — both conditioning paths converge here |
| 13 / 14 | VAEDecode / SaveImage | Decode + save the stylized frame |

If you ever want to run without IP-Adapter (e.g. you set up with `-SkipIPAdapter`), you'd need to remove nodes 15/16/17/18 from the JSON and point KSampler's `model` input back at `["4", 0]` — the current JSON assumes those nodes and their models are present.

## Testing without a GPU

`backend/tests/test_pipeline_mock.py` exercises the full pipeline (extract → downscale → "stylize" → upscale → reassemble → remux) with a mock stylizer standing in for ComfyUI, so the ffmpeg orchestration and resolution/audio handling can be verified without a GPU:

```powershell
cd backend; .\venv\Scripts\Activate.ps1; pip install pytest; pytest tests/ -v
```

## Troubleshooting (lessons from the first build)

**ComfyUI crashes / backend reports "connection forcibly closed"**
Almost always VRAM exhaustion. Check that `STYLIZE_MAX_EDGE` is 512 or lower and that frames are actually being downscaled before generation (check `backend/data/jobs/<job_id>/work/frames_small/` — those files should be ≤512px on the long edge). Sending full source resolution (e.g. 720p) straight to SD1.5 + ControlNet on a 4GB card **will** OOM and kill ComfyUI outright.

**pip installed a package but Python can't find it / "installed globally by mistake"**
Before installing anything, verify which `python` you're using:
```powershell
Get-Command python
```
It must point at `...\venv\Scripts\python.exe`, not a system Python. `setup.ps1` checks this automatically and aborts if activation didn't take effect — if you're installing something manually later, check this yourself first.

**ComfyUI fails to start with a DLL load error (WinError 127)**
`torch`, `torchvision`, and `torchaudio` are out of sync (e.g. one got upgraded without the others). Reinstall all three together, pinned to matching versions and the same CUDA build:
```powershell
cd ComfyUI; .\venv\Scripts\Activate.ps1
pip install torch==2.6.0 torchvision==0.21.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124 --force-reinstall --no-deps
```

**ComfyUI's requirements.txt wants a newer torch than what's installed**
Check what it actually requires (`ComfyUI/requirements.txt`) and switch the CUDA index if needed (e.g. `cu124` instead of `cu121`) to one that has a matching build for that torch version.

**"Checkpoint not found" / ComfyUI can't find the model**
The `ckpt_name` in `backend/workflows/cartoon_workflow.json` must exactly match a filename in `ComfyUI/models/checkpoints/`. Don't assume — open the folder and check.

**Large model downloads keep failing with connection resets**
Use `curl.exe`, not `Invoke-WebRequest` — `setup.ps1` already does this, but if you're downloading a model manually, do the same:
```powershell
curl.exe -L --fail --retry 5 -C - -o model.safetensors <url>
```

**Deleting a venv or ComfyUI folder hangs or fails partway through**
Make sure ComfyUI (or anything else with files open inside that folder) is fully stopped first — a running process holding files open will block the delete.

**ComfyUI OOMs after adding IP-Adapter (worked fine before, crashes now)**
IP-Adapter adds a CLIP vision encoder (~2.5GB) and its own cross-attention weights on top of an already-tight 4GB budget. In order:
1. Set `KSAMPLER_STEPS=15` in `backend/.env` (down from 20).
2. If still tight, drop `STYLIZE_MAX_EDGE` from `512` to `448` in `backend/.env`.
3. As a last resort, `-SkipIPAdapter` and fall back to Phase 1 (ControlNet-only) tuning.

**"IPAdapter model not present in the pipeline" / "invalid IPAdapter model"**
Usually means `ComfyUI/models/ipadapter/ip-adapter-plus-face_sd15.bin` is missing, in the wrong folder, or the filename doesn't match `ipadapter_file` in node 16 of the workflow JSON. Check the file actually exists and the name matches exactly.

**CLIP vision "invalid" or ComfyUI can't find the CLIP vision file**
The file downloaded from Hugging Face is named `model.safetensors` generically — it must be renamed to `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors` in `ComfyUI/models/clip_vision/` (this is a community-documented convention for `ComfyUI_IPAdapter_plus`, not something ComfyUI enforces itself). `setup.ps1` downloads straight to the renamed filename for this reason — if you downloaded it manually, check the rename happened.

**Face still doesn't look consistent even with IP-Adapter on**
Try raising `IPADAPTER_WEIGHT` (e.g. `0.6` → `0.8`) — but watch for the cartoon style getting flattened out as a side effect, since a very high weight can fight the ControlNet/stylization conditioning. Also check that the auto-picked reference frame (20% into the video, see `REFERENCE_FRAME_FRACTION`) actually has a clear, front-facing view of the person — if that frame happens to be a bad angle or motion-blurred, try a different fraction.

## What's intentionally not here yet

Temporal consistency (e.g. optical-flow-based frame warping) — each frame is still generated independently even with IP-Adapter's face-conditioning in place, so some frame-to-frame flicker is expected. This is planned as a separate follow-up once face identity consistency is confirmed good enough on real hardware.
