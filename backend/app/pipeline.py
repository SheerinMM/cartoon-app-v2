"""
Orchestrates the full upload -> cartoon video pipeline:

  1. extract original audio (untouched)
  2. extract frames at original resolution
  3. extract ONE reference face frame (~20% into the video) for IP-Adapter,
     once per job -- see Phase 2 note below
  4. downscale each frame (+ the reference frame) to config.STYLIZE_MAX_EDGE
     before stylization (critical: prevents 4GB-VRAM OOM crashes -- see
     ffmpeg_utils.py)
  5. stylize each downscaled frame via ComfyUI (SD1.5 + ControlNet lineart
     + IP-Adapter face-conditioning against the single reference frame)
  6. upscale each stylized frame back to the ORIGINAL source resolution
  7. reassemble the upscaled stylized frames into a silent video
  8. remux the original untouched audio back onto it

No temporal-consistency techniques (e.g. optical-flow warping between
frames) are used here -- each frame is still stylized independently. IP-
Adapter face-conditioning (Phase 2) reduces identity drift by giving every
frame's generation a persistent reference of the person's actual face; it
does not eliminate frame-to-frame flicker on its own.

The actual "stylize one frame" call is injected as `stylize_fn` so this
module can be exercised in tests/CI with a mock stylizer that doesn't
require a running ComfyUI/GPU, while production code builds the real one
via make_default_stylize_fn below.
"""
from pathlib import Path
from typing import Callable, Optional

from . import config, ffmpeg_utils
from .comfy_client import ComfyClient
from .jobs import JobStage, job_store

StylizeFn = Callable[[Path, Path], None]


def make_default_stylize_fn(reference_frame_path: Optional[Path] = None) -> StylizeFn:
    """Builds the real per-frame stylize callable for one job.

    Phase 2 (IP-Adapter): a single ComfyClient is created HERE, once per
    job, and (if a reference frame is given) that reference image is
    uploaded to ComfyUI exactly ONCE via this same client. The returned
    closure reuses that client and the already-uploaded reference filename
    for every subsequent per-frame call, rather than re-uploading the same
    reference face on every single frame.
    """
    client = ComfyClient()

    reference_filename: Optional[str] = None
    if reference_frame_path is not None:
        reference_filename = client.upload_image(reference_frame_path)

    ipadapter_weight = float(config.IPADAPTER_WEIGHT) if config.IPADAPTER_WEIGHT else None
    steps = int(config.KSAMPLER_STEPS) if config.KSAMPLER_STEPS else None

    def _stylize(frame_path: Path, out_path: Path) -> None:
        client.stylize_frame(
            frame_path,
            out_path,
            positive_prompt=config.STYLE_POSITIVE_PROMPT,
            negative_prompt=config.STYLE_NEGATIVE_PROMPT,
            denoise=float(config.DENOISE_STRENGTH) if config.DENOISE_STRENGTH else None,
            controlnet_strength=float(config.CONTROLNET_STRENGTH) if config.CONTROLNET_STRENGTH else None,
            steps=steps,
            reference_image_filename=reference_filename,
            ipadapter_weight=ipadapter_weight,
        )

    return _stylize


def run_pipeline(
    job_id: str,
    input_video_path: Path,
    work_dir: Path,
    stylize_fn: Optional[StylizeFn] = None,
) -> Path:
    """Runs the full pipeline synchronously (called from a background
    thread by main.py, one job at a time). Returns the path to the final
    output video. Raises on any failure; caller is responsible for
    catching and marking the job FAILED.
    """
    work_dir.mkdir(parents=True, exist_ok=True)

    raw_frames_dir = work_dir / "frames_raw"
    small_frames_dir = work_dir / "frames_small"
    stylized_small_dir = work_dir / "frames_stylized_small"
    stylized_full_dir = work_dir / "frames_stylized_full"
    audio_path = work_dir / "audio.m4a"
    silent_video_path = work_dir / "silent_stylized.mp4"
    final_output_path = work_dir / "output.mp4"
    reference_frame_raw_path = work_dir / "reference_frame_raw.png"
    reference_frame_small_path = work_dir / "reference_frame_small.png"

    for d in (raw_frames_dir, small_frames_dir, stylized_small_dir, stylized_full_dir):
        d.mkdir(parents=True, exist_ok=True)

    # ---- Stage: extracting -------------------------------------------------
    job_store.update(job_id, stage=JobStage.EXTRACTING, message="Reading source video")
    info = ffmpeg_utils.probe_video(input_video_path)
    src_width, src_height = info["width"], info["height"]

    job_store.update(job_id, message="Extracting original audio")
    has_audio = ffmpeg_utils.extract_audio(input_video_path, audio_path)

    job_store.update(job_id, message="Extracting frames")
    frame_count = ffmpeg_utils.extract_frames(input_video_path, raw_frames_dir, config.EXTRACT_FPS)
    job_store.update(job_id, frame_total=frame_count, message=f"Extracted {frame_count} frames")

    raw_frames = sorted(raw_frames_dir.glob("frame_*.png"))

    # ---- Phase 2: extract + downscale the single IP-Adapter reference frame
    job_store.update(job_id, message="Extracting reference face frame")
    ffmpeg_utils.extract_reference_frame(
        input_video_path, reference_frame_raw_path, fraction=config.REFERENCE_FRAME_FRACTION
    )
    ffmpeg_utils.downscale_frame(reference_frame_raw_path, reference_frame_small_path, config.STYLIZE_MAX_EDGE)

    # stylize_fn is built here (not as a module-level default) specifically
    # so it can be handed the reference frame path -- only relevant for the
    # real ComfyUI client; injected mock stylize_fns (tests) ignore it.
    if stylize_fn is None:
        stylize_fn = make_default_stylize_fn(reference_frame_small_path)

    # ---- Stage: downscale (part of "stylizing" from the user's POV) -------
    job_store.update(job_id, stage=JobStage.STYLIZING, frame_index=0, message="Downscaling frames for Stable Diffusion")
    for frame in raw_frames:
        small_path = small_frames_dir / frame.name
        ffmpeg_utils.downscale_frame(frame, small_path, config.STYLIZE_MAX_EDGE)

    # ---- Stage: stylize each frame via ComfyUI -----------------------------
    small_frames = sorted(small_frames_dir.glob("frame_*.png"))
    for i, frame in enumerate(small_frames, start=1):
        job_store.update(
            job_id,
            frame_index=i,
            frame_total=frame_count,
            message=f"Stylizing frame {i} of {frame_count}",
        )
        out_frame = stylized_small_dir / frame.name
        stylize_fn(frame, out_frame)

    # ---- Stage: upscale back to source resolution --------------------------
    job_store.update(job_id, stage=JobStage.UPSCALING, frame_index=0, message="Upscaling stylized frames")
    stylized_small_frames = sorted(stylized_small_dir.glob("frame_*.png"))
    for i, frame in enumerate(stylized_small_frames, start=1):
        out_frame = stylized_full_dir / frame.name
        ffmpeg_utils.upscale_frame(frame, out_frame, src_width, src_height)
        job_store.update(job_id, frame_index=i, message=f"Upscaling frame {i} of {frame_count}")

    # ---- Stage: reassemble + remux original audio --------------------------
    # IMPORTANT: reassemble at the rate frames were EXTRACTED at
    # (config.EXTRACT_FPS), not the source video's original fps. Frames
    # were sampled at EXTRACT_FPS, so reassembling at the source fps would
    # play the frame sequence back too fast and produce a video shorter
    # than the original (and then -shortest in remux would truncate the
    # audio to match, silently losing the tail of the clip).
    job_store.update(job_id, stage=JobStage.REASSEMBLING, message="Reassembling video")
    ffmpeg_utils.reassemble_video(stylized_full_dir, config.EXTRACT_FPS, silent_video_path)

    job_store.update(job_id, message="Restoring original audio")
    ffmpeg_utils.remux_audio(silent_video_path, audio_path if has_audio else None, final_output_path)

    job_store.update(job_id, stage=JobStage.DONE, message="Done", result_path=str(final_output_path))
    return final_output_path
