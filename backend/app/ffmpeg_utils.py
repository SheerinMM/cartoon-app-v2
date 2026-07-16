"""
All ffmpeg-based video/audio operations for the pipeline. Kept
deliberately simple (no temporal consistency, no face conditioning --
that's a later phase). The one hard rule baked in here: frames are
always downscaled to STYLIZE_MAX_EDGE on the long edge BEFORE they are
sent to Stable Diffusion, and upscaled back afterward. Skipping the
downscale step is what caused OOM crashes on the 4GB card in the first
build.
"""
import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional


class FFmpegError(RuntimeError):
    pass


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(
            f"Command failed ({' '.join(cmd)}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def probe_video(path: Path) -> dict:
    """Return width, height, fps, duration, has_audio for a video file."""
    proc = _run(
        [
            "ffprobe",
            "-v", "error",
            "-print_format", "json",
            "-show_streams",
            "-show_format",
            str(path),
        ]
    )
    data = json.loads(proc.stdout)
    video_stream = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio_stream = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if video_stream is None:
        raise FFmpegError(f"No video stream found in {path}")

    # frame rate can be like "30000/1001"
    fps_raw = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "25/1"
    num, _, den = fps_raw.partition("/")
    fps = float(num) / float(den) if den and float(den) != 0 else float(num)

    return {
        "width": int(video_stream["width"]),
        "height": int(video_stream["height"]),
        "fps": fps,
        "duration": float(data["format"].get("duration", 0.0)),
        "has_audio": audio_stream is not None,
    }


def extract_audio(video_path: Path, out_audio_path: Path) -> bool:
    """Extract original audio untouched (stream copy, no re-encode).

    Returns False (and does not raise) if the source has no audio track --
    some short test clips are silent, and the rest of the pipeline should
    tolerate that gracefully.
    """
    info = probe_video(video_path)
    if not info["has_audio"]:
        return False
    _run(
        [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vn",
            "-acodec", "copy",
            str(out_audio_path),
        ]
    )
    return True


def extract_frames(video_path: Path, out_dir: Path, fps: float) -> int:
    """Extract frames at the given fps as sequentially numbered PNGs.

    Frames are extracted at ORIGINAL resolution here; downscaling for
    Stable Diffusion happens as a separate explicit step (downscale_frame)
    so the pipeline stays easy to reason about and the original-resolution
    frames remain available for the final upscale-to-match step.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "frame_%06d.png")
    _run(
        [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vf", f"fps={fps}",
            "-start_number", "0",
            pattern,
        ]
    )
    frame_count = len(list(out_dir.glob("frame_*.png")))
    if frame_count == 0:
        raise FFmpegError("Frame extraction produced 0 frames")
    return frame_count


def extract_reference_frame(video_path: Path, out_path: Path, fraction: float = 0.2) -> None:
    """Grab a single representative frame partway into the video (default
    20%) for use as an IP-Adapter face reference, once per job.

    Frame 0 is deliberately avoided as the default -- it's more likely to
    catch motion blur, a partially-turned face, or the subject not yet
    settled into frame. -ss before -i does a fast keyframe-ish seek, which
    is fine here since this is a reference image, not something requiring
    frame-exact precision.
    """
    info = probe_video(video_path)
    timestamp = max(0.0, min(info["duration"], info["duration"] * fraction))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg", "-y",
            "-ss", f"{timestamp:.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            str(out_path),
        ]
    )
    if not out_path.exists():
        raise FFmpegError(f"Reference frame extraction produced no output at {out_path}")


def downscale_frame(src: Path, dst: Path, max_edge: int) -> None:
    """Downscale so the LONG edge is exactly max_edge, preserving aspect
    ratio, before the frame is sent to Stable Diffusion + ControlNet.

    Critical lesson from the first build: sending source-resolution frames
    (we hit this at 720p) into SD1.5 + ControlNet on a 4GB card causes an
    out-of-memory crash that kills ComfyUI outright. Always downscale first.
    """
    # scale filter: fit long edge to max_edge, keep aspect ratio, ensure
    # even dimensions (required by many video/image codecs).
    vf = (
        f"scale='if(gt(iw,ih),{max_edge},-2)':'if(gt(iw,ih),-2,{max_edge})',"
        "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    )
    _run(["ffmpeg", "-y", "-i", str(src), "-vf", vf, str(dst)])


def upscale_frame(src: Path, dst: Path, target_width: int, target_height: int) -> None:
    """Upscale a stylized frame back to the original source resolution."""
    vf = f"scale={target_width}:{target_height}:flags=lanczos"
    _run(["ffmpeg", "-y", "-i", str(src), "-vf", vf, str(dst)])


def reassemble_video(frames_dir: Path, fps: float, out_path: Path, frame_glob: str = "frame_%06d.png") -> None:
    """Reassemble a sequence of PNG frames into a silent video."""
    pattern = str(frames_dir / frame_glob)
    _run(
        [
            "ffmpeg", "-y",
            "-framerate", str(fps),
            "-i", pattern,
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(out_path),
        ]
    )


def remux_audio(silent_video_path: Path, audio_path: Optional[Path], out_path: Path) -> None:
    """Mux the original (untouched) audio track back onto the stylized,
    reassembled video. If there is no audio (audio_path is None), just
    copy the silent video through unchanged.
    """
    if audio_path is None or not audio_path.exists():
        shutil.copy(silent_video_path, out_path)
        return
    _run(
        [
            "ffmpeg", "-y",
            "-i", str(silent_video_path),
            "-i", str(audio_path),
            "-c:v", "copy",
            "-c:a", "aac",
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-shortest",
            str(out_path),
        ]
    )
