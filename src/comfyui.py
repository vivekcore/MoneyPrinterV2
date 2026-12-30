"""Local ComfyUI portrait generation using only built-in nodes."""

import secrets
import threading
import time
from urllib.parse import quote

import requests

BASE_URL = "http://127.0.0.1:8188"
JOB_TIMEOUT = 600
# The Shorts pipeline normally launches several image workers at once.
_gpu = threading.Lock()


class ComfyError(RuntimeError):
    """A local setup or generation failure."""


def _request(route, *, graph=None, params=None):
    try:
        with requests.Session() as client:
            client.trust_env = False  # Keep local prompts away from HTTP proxies.
            response = client.request(
                "GET" if graph is None else "POST", BASE_URL + route,
                json=None if graph is None else {"prompt": graph},
                params=params, timeout=(4, 30), allow_redirects=False,
            )
            if response.status_code != 200:
                raise ComfyError(
                    f"ComfyUI rejected {route} (HTTP {response.status_code}). "
                    "Check the checkpoint name and ComfyUI console."
                )
            if route == "/view":
                return response.content
            data = response.json()
            if not isinstance(data, dict):
                raise ComfyError("Unexpected response from ComfyUI.")
            return data
    except (requests.RequestException, ValueError) as exc:
        raise ComfyError(f"Check that ComfyUI is running at {BASE_URL}.") from exc


def check_checkpoint(name: str) -> None:
    """Check the local model list without loading a model or queuing a job."""
    data = _request("/object_info/CheckpointLoaderSimple")
    try:
        names = data["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise ComfyError("ComfyUI did not return a checkpoint list.") from exc
    if not isinstance(names, list) or name not in names:
        raise ComfyError("Set comfyui_checkpoint to the exact name in ComfyUI's Load Checkpoint menu.")


def _node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def _workflow(prompt, checkpoint):
    return {
        "1": _node("CheckpointLoaderSimple", ckpt_name=checkpoint),
        "2": _node("CLIPTextEncode", clip=["1", 1], text=prompt),
        "3": _node("CLIPTextEncode", clip=["1", 1], text="watermark, text, blurry"),
        "4": _node("EmptyLatentImage", width=432, height=768, batch_size=1),
        "5": _node("KSampler", model=["1", 0], positive=["2", 0], negative=["3", 0],
                   latent_image=["4", 0], seed=secrets.randbits(48), steps=20, cfg=7.0,
                   sampler_name="euler", scheduler="normal", denoise=1.0),
        "6": _node("VAEDecode", samples=["5", 0], vae=["1", 2]),
        "7": _node("PreviewImage", images=["6", 0]),
    }


def generate(prompt: str, checkpoint: str) -> bytes:
    with _gpu:
        result = _request("/prompt", graph=_workflow(prompt, checkpoint))
        job = result.get("prompt_id")
        if not isinstance(job, str) or not job:
            raise ComfyError("ComfyUI returned no prompt ID.")
        deadline = time.monotonic() + JOB_TIMEOUT
        while time.monotonic() < deadline:
            record = _request("/history/" + quote(job, safe="")).get(job)
            if record is None:
                time.sleep(1)
                continue
            try:
                if record.get("status", {}).get("status_str") == "error":
                    raise ComfyError("ComfyUI generation failed. Check its console and available VRAM.")
                image = record["outputs"]["7"]["images"][0]
                params = {"filename": image["filename"], "type": "temp",
                          "subfolder": image.get("subfolder", "")}
            except (AttributeError, KeyError, IndexError, TypeError) as exc:
                raise ComfyError("ComfyUI returned no preview image.") from exc
            return _request("/view", params=params)
        raise ComfyError("Timed out waiting for ComfyUI. Check its queue before retrying.")
