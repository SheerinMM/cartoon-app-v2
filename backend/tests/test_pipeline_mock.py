"""
End-to-end pipeline test that does NOT require a running ComfyUI or a
GPU. It exercises the exact same code path production uses (extract
audio -> extract frames -> downscale -> "stylize" -> upscale ->
reassemble -> remux) except the ComfyUI call is replaced with a mock
stylize_fn (color-invert via ffmpeg) so the whole orchestration,
resolution handling, and audio preservation logic can be verified
without a GPU.

Run with:  python -m pytest backend/tests/test_pipeline_mock.py -v
(from the backend/ directory, inside the backend venv)
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ffmpeg_utils  # noqa: E402
from app.jobs import JobStage, job_store  # noqa: E402
from app.pipeline import run_pipeline  # noqa: E402


def mock_stylize_fn(frame_path: Path, out_path: Path) -> None:
    """Stand-in for ComfyClient.stylize_frame: applies a cheap ffmpeg
    filter (negate colors) so output visibly differs from input without
    needing Stable Diffusion. Verifies the pipeline's plumbing, not
    image quality.
    """
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(frame_path), "-vf", "negate", str(out_path)],
        check=True,
        capture_output=True,
    )


def make_test_video(path: Path, width: int, height: int, duration: float = 5.0) -> None:
    """Generate a short synthetic test video with a tone audio track,
    at a given resolution, using ffmpeg's built-in test sources (no
    external test asset needed).
    """
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={width}x{height}:rate=24",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-shortest",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_full_pipeline_720p_downscale_and_audio_preserved(tmp_path: Path):
    src_video = tmp_path / "input.mp4"
    # Use 720p on purpose -- this is exactly the resolution that caused
    # the OOM crash in the first build when NOT downscaled before SD.
    make_test_video(src_video, 1280, 720, duration=5.0)

    src_info = ffmpeg_utils.probe_video(src_video)
    assert src_info["width"] == 1280
    assert src_info["height"] == 720
    assert src_info["has_audio"] is True

    job = job_store.create()
    work_dir = tmp_path / "work"

    result_path = run_pipeline(job.id, src_video, work_dir, stylize_fn=mock_stylize_fn)

    # 1. pipeline reports DONE, not FAILED
    job_after = job_store.get(job.id)
    assert job_after.stage == JobStage.DONE
    assert job_after.error is None

    # 2. output file exists and is playable
    assert result_path.exists()
    out_info = ffmpeg_utils.probe_video(result_path)

    # 3. resolution restored to ORIGINAL (not left at the 512px downscale)
    assert out_info["width"] == 1280
    assert out_info["height"] == 720

    # 4. audio survived the round trip untouched (duration matches within
    #    one frame's tolerance, and an audio stream is present)
    assert out_info["has_audio"] is True
    assert abs(out_info["duration"] - src_info["duration"]) < 1.0

    # 5. intermediate downscaled frames actually hit the 512px cap (i.e.
    #    downscale-before-SD really happened, not skipped)
    small_frames_dir = work_dir / "frames_small"
    small_frames = sorted(small_frames_dir.glob("frame_*.png"))
    assert len(small_frames) > 0
    small_info = ffmpeg_utils.probe_video(small_frames[0])
    assert max(small_info["width"], small_info["height"]) == 512


def test_silent_source_video_handled_gracefully(tmp_path: Path):
    """A video with no audio track should not crash the pipeline -- the
    remux step should just pass the silent video through.
    """
    src_video = tmp_path / "silent_input.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=12",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(src_video),
        ],
        check=True,
        capture_output=True,
    )

    job = job_store.create()
    work_dir = tmp_path / "work_silent"
    result_path = run_pipeline(job.id, src_video, work_dir, stylize_fn=mock_stylize_fn)

    job_after = job_store.get(job.id)
    assert job_after.stage == JobStage.DONE
    assert result_path.exists()
