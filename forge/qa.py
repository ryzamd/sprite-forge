"""Automatic checks on processed sprite frames. Failures trigger an automatic retake."""
from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from .config import Action, Config
from .imaging import opaque_box


def _head_hist(image: Image.Image) -> np.ndarray | None:
    px = np.asarray(image.convert("RGBA"))
    box = opaque_box(image)
    if box is None:
        return None
    top = box[1]
    rows = max(4, round((box[3] - box[1]) * 0.22))
    head = px[top:top + rows, box[0]:box[2]]
    colors = head[head[..., 3] == 255, :3] // 32
    if len(colors) == 0:
        return None
    bins = np.bincount(colors[:, 0].astype(int) * 64 + colors[:, 1].astype(int) * 8 + colors[:, 2].astype(int),
                       minlength=512).astype(np.float64)
    return bins / bins.sum()


def _l1(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).sum() / 2)


def check_still(view: Image.Image, cfg: Config) -> dict[str, Any]:
    """Geometry check of an approved view after the sprite transform."""
    box = opaque_box(view)
    failures = []
    if box is None:
        return {"passed": False, "failures": ["empty"], "height": 0}
    height, bottom = box[3] - box[1], box[3] - 1
    if abs(height - cfg.char_height) > 2:
        failures.append(f"height {height}px != {cfg.char_height}px")
    if abs(bottom - cfg.foot_y) > 1:
        failures.append(f"feet at y={bottom}, expected {cfg.foot_y}")
    return {"passed": not failures, "failures": failures, "height": height, "bottom_y": bottom}


def check_clip(action: Action, direction: str, frames: list[Image.Image], palette_errors: list[float],
               base: Image.Image, front_base: Image.Image, cfg: Config) -> dict[str, Any]:
    """frames = the selected sprite columns (sprite scale, hard alpha, before palette)."""
    q = cfg.qa
    failures: list[str] = []
    per_frame: list[dict[str, Any]] = []
    base_box = opaque_box(base)
    assert base_box is not None
    base_height = base_box[3] - base_box[1]
    rear = direction in ("N", "NE")
    rear_hist = _head_hist(base) if rear else None
    front_hist = _head_hist(front_base) if rear else None
    for col, frame in enumerate(frames):
        info: dict[str, Any] = {"col": col}
        box = opaque_box(frame)
        if box is None:
            failures.append(f"col {col}: empty frame")
            per_frame.append(info)
            continue
        px = np.asarray(frame)[..., 3] == 255
        if px[0].any() or px[-1].any() or px[:, 0].any() or px[:, -1].any():
            failures.append(f"col {col}: clipped by the cell edge")
        height, bottom = box[3] - box[1], box[3] - 1
        info.update(height=height, bottom_y=bottom, palette_error=round(palette_errors[col], 2))
        if palette_errors[col] > q["max_palette_error"]:
            failures.append(f"col {col}: colours drift from the character palette ({palette_errors[col]:.1f})")
        if action.select == "peak" and abs(bottom - cfg.foot_y) > q["foot_tolerance_px"]:
            failures.append(f"col {col}: feet leave the baseline (y={bottom})")
        if rear and rear_hist is not None and front_hist is not None:
            hist = _head_hist(frame)
            if hist is not None:
                margin = _l1(hist, front_hist) - _l1(hist, rear_hist)
                info["rear_margin"] = round(margin, 3)
                if margin < q["rear_face_margin_min"]:
                    failures.append(f"col {col}: rear view looks like the front (face leak, {margin:.2f})")
        per_frame.append(info)
    if action.select == "peak":
        hit = frames[cfg.hit_column]
        box = opaque_box(hit)
        if box is not None:
            if box[3] - box[1] < q["min_height_ratio_at_hit"] * base_height:
                failures.append(f"hit column: body collapses ({box[3] - box[1]}px)")
            if action.qa_reach:
                reach = max(base_box[0] - box[0], box[2] - base_box[2], base_box[1] - box[1])
                per_frame[cfg.hit_column]["reach_px"] = int(reach)
                if reach < q["peak_min_reach_px"]:
                    failures.append(f"hit column: strike too short (+{reach}px)")
    return {"passed": not failures, "failures": failures, "frames": per_frame}
