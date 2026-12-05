"""Pick the sprite columns out of a generated clip."""
from __future__ import annotations

import numpy as np
from PIL import Image


def motion_energy(frames: list[Image.Image]) -> list[float]:
    """Silhouette change against frame 0 (the locked rest pose)."""
    base = np.asarray(frames[0].convert("RGBA"))[..., 3] > 0
    energy = []
    for frame in frames:
        alpha = np.asarray(frame.convert("RGBA"))[..., 3] > 0
        energy.append(float((alpha ^ base).sum()))
    return energy


def select_columns(kind: str, energy: list[float], columns: int, hit_column: int) -> list[int]:
    n = len(energy)
    if n < 2:
        raise ValueError("Clip too short")
    if kind == "loop":
        # Last frame equals frame 0 (same start/end image), so it is excluded:
        # column 5 -> column 0 then plays without a doubled frame.
        return [round(k * (n - 1) / columns) for k in range(columns)]
    if kind == "linear":
        return [round(k * (n - 1) / (columns - 1)) for k in range(columns)]
    if kind != "peak":
        raise ValueError(f"Unknown select kind: {kind}")
    inner = energy[1:n - 1] or energy
    peak = int(np.argmax(inner)) + (1 if len(energy) > 2 else 0)
    before = [round(v) for v in np.linspace(0, max(0, peak - 1), hit_column)] if hit_column else []
    after_slots = columns - hit_column - 1
    after = [round(peak + (n - 1 - peak) * k / after_slots) for k in range(1, after_slots + 1)]
    return before + [peak] + after
