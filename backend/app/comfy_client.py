"""
Thin client for talking to a running ComfyUI instance over its HTTP API.

The ComfyUI instance to talk to is entirely config-driven via
COMFY_URL (see config.py) -- this module never hardcodes a host. Point
it at http://127.0.0.1:8188 for local testing or a RunPod proxy URL for
cloud runs; no code changes needed either way.
"""
import json
import time
import uuid
from pathlib import Path
from typing import Optional

import requests

from . import config

# Node-id contract with backend/workflows/cartoon_workflow.json. If you
# change node ids in the workflow JSON, update these to match.
NODE_LOAD_IMAGE = "5"
NODE_POSITIVE_PROMPT = "6"
NODE_NEGATIVE_PROMPT = "7"
NODE_CONTROLNET_APPLY = "11"
NODE_KSAMPLER = "3"
NODE_SAVE_IMAGE = "14"
# Phase 2 (IP-Adapter face-conditioning) nodes.
NODE_REFERENCE_IMAGE = "17"
NODE_IPADAPTER_APPLY = "18"


class ComfyClientError(RuntimeError):
    pass


class ComfyClient:
    def __init__(self, base_url: Optional[str] = None, workflow_path: Optional[Path] = None):
        self.base_url = (base_url or config.COMFY_URL).rstrip("/")
        self.workflow_path = workflow_path or config.WORKFLOW_PATH
        self.client_id = str(uuid.uuid4())
        with open(self.workflow_path, "r", encoding="utf-8") as f:
            self._workflow_template = json.load(f)
            # strip documentation-only keys before ever submitting
            self._workflow_template.pop("_comment", None)

    # -- health -----------------------------------------------------------
    def ping(self, timeout: float = 5.0) -> bool:
        try:
            r = requests.get(f"{self.base_url}/system_stats", timeout=timeout)
            return r.status_code == 200
        except requests.RequestException:
            return False

    # -- image upload -------------------------------------------------------
    def upload_image(self, image_path: Path) -> str:
        """Upload a local frame to ComfyUI's input folder. Returns the
        filename ComfyUI assigned it (used to patch the LoadImage node).
        """
        with open(image_path, "rb") as f:
            files = {"image": (image_path.name, f, "image/png")}
            data = {"overwrite": "true"}
            r = requests.post(f"{self.base_url}/upload/image", files=files, data=data, timeout=60)
        if r.status_code != 200:
            raise ComfyClientError(f"upload/image failed: {r.status_code} {r.text}")
        payload = r.json()
        return payload["name"]

    # -- workflow patching --------------------------------------------------
    def _build_prompt(
        self,
        uploaded_filename: str,
        positive_prompt: Optional[str] = None,
        negative_prompt: Optional[str] = None,
        denoise: Optional[float] = None,
        controlnet_strength: Optional[float] = None,
        seed: Optional[int] = None,
        steps: Optional[int] = None,
        reference_image_filename: Optional[str] = None,
        ipadapter_weight: Optional[float] = None,
    ) -> dict:
        wf = json.loads(json.dumps(self._workflow_template))  # deep copy

        wf[NODE_LOAD_IMAGE]["inputs"]["image"] = uploaded_filename

        if positive_prompt:
            wf[NODE_POSITIVE_PROMPT]["inputs"]["text"] = positive_prompt
        if negative_prompt:
            wf[NODE_NEGATIVE_PROMPT]["inputs"]["text"] = negative_prompt
        if denoise is not None:
            wf[NODE_KSAMPLER]["inputs"]["denoise"] = float(denoise)
        if controlnet_strength is not None:
            wf[NODE_CONTROLNET_APPLY]["inputs"]["strength"] = float(controlnet_strength)
        if seed is not None:
            wf[NODE_KSAMPLER]["inputs"]["seed"] = int(seed)
        if steps is not None:
            wf[NODE_KSAMPLER]["inputs"]["steps"] = int(steps)
        # Phase 2: reference face image is uploaded ONCE per job (see
        # pipeline.py's make_default_stylize_fn), not per frame -- this just
        # patches every frame's submitted graph to point at that one
        # already-uploaded filename. Only patched if the workflow actually
        # has the IP-Adapter nodes (node 17); older/simpler workflow JSONs
        # without Phase 2 nodes are tolerated by skipping this.
        if reference_image_filename is not None and NODE_REFERENCE_IMAGE in wf:
            wf[NODE_REFERENCE_IMAGE]["inputs"]["image"] = reference_image_filename
        if ipadapter_weight is not None and NODE_IPADAPTER_APPLY in wf:
            wf[NODE_IPADAPTER_APPLY]["inputs"]["weight"] = float(ipadapter_weight)

        return wf

    # -- submission + polling -----------------------------------------------
    def stylize_frame(
        self,
        frame_path: Path,
        out_path: Path,
        positive_prompt: Optional[str] = None,
        negative_prompt: Optional[str] = None,
        denoise: Optional[float] = None,
        controlnet_strength: Optional[float] = None,
        seed: Optional[int] = None,
        steps: Optional[int] = None,
        reference_image_filename: Optional[str] = None,
        ipadapter_weight: Optional[float] = None,
        poll_timeout: Optional[float] = None,
        poll_interval: Optional[float] = None,
    ) -> None:
        """Upload one frame, run it through the workflow, download the
        stylized result to out_path. Blocks until done or raises on
        timeout/failure.

        reference_image_filename should already be uploaded to ComfyUI --
        this method does not upload it itself. It's expected to be uploaded
        ONCE per job by the caller (see pipeline.py's
        make_default_stylize_fn) and then passed into every per-frame call,
        rather than re-uploading the same reference face on every frame.
        """
        poll_timeout = poll_timeout if poll_timeout is not None else config.COMFY_POLL_TIMEOUT_S
        poll_interval = poll_interval if poll_interval is not None else config.COMFY_POLL_INTERVAL_S

        uploaded_name = self.upload_image(frame_path)
        prompt = self._build_prompt(
            uploaded_name,
            positive_prompt=positive_prompt,
            negative_prompt=negative_prompt,
            denoise=denoise,
            controlnet_strength=controlnet_strength,
            seed=seed,
            steps=steps,
            reference_image_filename=reference_image_filename,
            ipadapter_weight=ipadapter_weight,
        )

        r = requests.post(
            f"{self.base_url}/prompt",
            json={"prompt": prompt, "client_id": self.client_id},
            timeout=30,
        )
        if r.status_code != 200:
            raise ComfyClientError(f"/prompt submission failed: {r.status_code} {r.text}")
        prompt_id = r.json().get("prompt_id")
        if not prompt_id:
            raise ComfyClientError(f"/prompt response missing prompt_id: {r.text}")

        deadline = time.time() + poll_timeout
        history = None
        while time.time() < deadline:
            hr = requests.get(f"{self.base_url}/history/{prompt_id}", timeout=15)
            if hr.status_code == 200:
                payload = hr.json()
                if prompt_id in payload:
                    history = payload[prompt_id]
                    break
            time.sleep(poll_interval)

        if history is None:
            raise ComfyClientError(
                f"Timed out after {poll_timeout}s waiting for ComfyUI to finish frame {frame_path.name}"
            )

        status = history.get("status", {})
        if status.get("status_str") == "error" or not status.get("completed", True):
            raise ComfyClientError(f"ComfyUI reported failure for {frame_path.name}: {status}")

        outputs = history.get("outputs", {})
        save_node_output = outputs.get(NODE_SAVE_IMAGE)
        if not save_node_output or "images" not in save_node_output or not save_node_output["images"]:
            raise ComfyClientError(f"No output image found for {frame_path.name} in ComfyUI history")

        image_info = save_node_output["images"][0]
        self._download_image(image_info, out_path)

    def _download_image(self, image_info: dict, out_path: Path) -> None:
        params = {
            "filename": image_info["filename"],
            "subfolder": image_info.get("subfolder", ""),
            "type": image_info.get("type", "output"),
        }
        r = requests.get(f"{self.base_url}/view", params=params, timeout=60)
        if r.status_code != 200:
            raise ComfyClientError(f"/view download failed: {r.status_code} {r.text}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(r.content)
