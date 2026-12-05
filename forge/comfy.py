"""Minimal ComfyUI HTTP client (+ a mock for testing without a GPU)."""
from __future__ import annotations

import io
import json
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw

from .config import COMFY_URL, MOCK_COMFY


class ComfyError(RuntimeError):
    pass


class ComfyClient:
    def __init__(self, base_url: str = COMFY_URL):
        self.base = base_url.rstrip("/")
        self.client_id = uuid.uuid4().hex
        self.session = requests.Session()

    def ready(self) -> bool:
        try:
            return self.session.get(f"{self.base}/system_stats", timeout=5).ok
        except requests.RequestException:
            return False

    def wait_ready(self, timeout: float = 600) -> None:
        deadline = time.monotonic() + timeout
        while not self.ready():
            if time.monotonic() > deadline:
                raise ComfyError(f"ComfyUI not reachable at {self.base}")
            time.sleep(3)

    def upload(self, path: Path) -> str:
        with open(path, "rb") as f:
            r = self.session.post(f"{self.base}/upload/image",
                                  files={"image": (path.name, f, "image/png")},
                                  data={"overwrite": "true", "subfolder": "forge"}, timeout=120)
        r.raise_for_status()
        data = r.json()
        return f"{data['subfolder']}/{data['name']}" if data.get("subfolder") else data["name"]

    def run(self, graph: dict[str, Any], output_node: str, timeout: float = 3600) -> list[Image.Image]:
        body = {"prompt": {k: v for k, v in graph.items() if not k.startswith("_")},
                "client_id": self.client_id}
        r = self.session.post(f"{self.base}/prompt", json=body, timeout=60)
        if r.status_code != 200:
            raise ComfyError(f"ComfyUI rejected the workflow: {r.text[:2000]}")
        prompt_id = r.json()["prompt_id"]
        deadline = time.monotonic() + timeout
        while True:
            h = self.session.get(f"{self.base}/history/{prompt_id}", timeout=60).json()
            if prompt_id in h:
                entry = h[prompt_id]
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    detail = [m[1] for m in status.get("messages", []) if m and m[0] == "execution_error"]
                    if detail:
                        d = detail[0]
                        raise ComfyError(f"ComfyUI error in {d.get('node_type')}: {d.get('exception_message', '').strip()}")
                    raise ComfyError(f"ComfyUI execution error: {json.dumps(status.get('messages', []))[:1500]}")
                if status.get("completed", True):
                    break
            if time.monotonic() > deadline:
                raise ComfyError(f"Timed out waiting for prompt {prompt_id}")
            time.sleep(2)
        images = entry.get("outputs", {}).get(output_node, {}).get("images", [])
        if not images:
            raise ComfyError(f"Node {output_node} produced no images")
        out = []
        for item in images:
            v = self.session.get(f"{self.base}/view", params={"filename": item["filename"],
                                 "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")},
                                 timeout=120)
            v.raise_for_status()
            out.append(Image.open(io.BytesIO(v.content)).convert("RGB"))
        return out


class MockComfy:
    """Stands in for ComfyUI so the whole app can be exercised on a CPU box.

    Turnaround: returns the input (mirrored for odd seeds) with a hue nudge.
    Video: returns frames where a block 'arm' extends from the body and returns.
    """

    def __init__(self) -> None:
        self.uploads: dict[str, Path] = {}

    def ready(self) -> bool:
        return True

    def wait_ready(self, timeout: float = 0) -> None:
        return None

    def upload(self, path: Path) -> str:
        name = f"forge/{uuid.uuid4().hex}_{path.name}"
        self.uploads[name] = Path(path)
        return name

    def run(self, graph: dict[str, Any], output_node: str, timeout: float = 0) -> list[Image.Image]:
        meta = graph["_forge"]
        src = Image.open(self.uploads[meta["image"]]).convert("RGB")
        if meta["kind"] == "turnaround":
            out = src.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if meta["seed"] % 2 else src.copy()
            arr = np.asarray(out).astype(np.int16)
            arr[..., 2] = np.clip(arr[..., 2] + 6, 0, 255)
            return [Image.fromarray(arr.astype(np.uint8)).resize((1024, 1024))]
        frames = []
        n = meta["length"]
        w = src.width
        for i in range(n):
            f = src.copy()
            t = np.sin(np.pi * i / (n - 1)) if meta["end_same"] else i / (n - 1)
            d = ImageDraw.Draw(f)
            if meta["end_same"]:
                reach = int(t * w * 0.18)
                d.rectangle([w // 2 + 40, 300, w // 2 + 60 + reach, 330], fill=(200, 160, 120))
            else:
                d.rectangle([w // 2 - 80, 600 - int(t * 200), w // 2 + 80, 600], fill=(200, 160, 120))
            frames.append(f)
        time.sleep(0.05)
        return frames


def make_client():
    return MockComfy() if MOCK_COMFY else ComfyClient()
