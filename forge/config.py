"""Paths and configuration. All tunables live in config/pipeline.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR", "/workspace"))
MODELS_DIR = Path(os.environ.get("MODELS_DIR", str(DATA_DIR / "models")))
PROJECTS_DIR = DATA_DIR / "projects"
COMFY_URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
MOCK_COMFY = os.environ.get("FORGE_MOCK", "0") == "1"


def _config_path(name: str) -> Path:
    """A copy in $DATA_DIR/config survives re-deploys and overrides the bundled file."""
    override = DATA_DIR / "config" / name
    return override if override.exists() else REPO_DIR / "config" / name


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


@dataclass(frozen=True)
class Action:
    name: str
    file: str
    frames: int
    select: str
    end_frame: str
    prompt: str
    qa_reach: bool
    fps: int


class Config:
    def __init__(self, data: dict[str, Any]):
        self.raw = data
        s, hd = data["sprite"], data["hd"]
        self.cell: int = int(s["cell"])
        self.char_height: int = int(s["char_height"])
        self.foot_y: int = int(s["foot_y"])
        self.columns: int = int(s["columns"])
        self.hit_column: int = int(s["hit_column"])
        self.palette_colors: int = int(s["palette_colors"])
        self.alpha_threshold: int = int(s["alpha_threshold"])
        self.directions: list[str] = list(data["directions"])
        self.mirror_in_game: dict[str, str] = dict(data["mirror_in_game"])
        self.hd_canvas: int = int(hd["canvas"])
        self.hd_char_height: int = int(hd["char_height"])
        self.hd_foot_y: int = int(hd["foot_y"])
        self.hd_bg: tuple[int, int, int] = _hex_rgb(hd["background"])
        self.turnaround: dict[str, Any] = data["turnaround"]
        self.video: dict[str, Any] = data["video"]
        self.qa: dict[str, Any] = data["qa"]
        self.actions: dict[str, Action] = {}
        for name, a in data["actions"].items():
            frames = int(a["frames"])
            if (frames - 1) % 4:
                raise ValueError(f"{name}: Wan needs 4n+1 frames, got {frames}")
            if a["select"] not in ("loop", "peak", "linear"):
                raise ValueError(f"{name}: unknown select {a['select']}")
            if a["end_frame"] not in ("same", "none"):
                raise ValueError(f"{name}: end_frame must be same|none")
            self.actions[name] = Action(name, a["file"], frames, a["select"], a["end_frame"],
                                        " ".join(str(a["prompt"]).split()),
                                        bool(a.get("qa_reach", False)), int(a.get("fps", 10)))
        self._validate()

    def _validate(self) -> None:
        if self.directions[0] != "S":
            raise ValueError("Row 0 must be S: it is the untouched master")
        if not 0 <= self.hit_column < self.columns:
            raise ValueError("hit_column outside columns")
        if self.hd_canvas % 16:
            raise ValueError("hd.canvas must be a multiple of 16 for Wan")
        if self.foot_y >= self.cell or self.char_height > self.foot_y + 1:
            raise ValueError("sprite.char_height/foot_y do not fit in the cell")
        if self.hd_foot_y >= self.hd_canvas or self.hd_char_height > self.hd_foot_y + 1:
            raise ValueError("hd.char_height/foot_y do not fit in the canvas")
        for d in self.directions[1:]:
            if d not in self.turnaround["angles"]:
                raise ValueError(f"turnaround.angles missing {d}")

    @property
    def scale(self) -> float:
        """HD -> sprite scale. Identical for every direction and every frame."""
        return self.char_height / self.hd_char_height

    @property
    def origin(self) -> tuple[float, float]:
        return 0.5, (self.foot_y + 1) / self.cell


def load_config() -> Config:
    with open(_config_path("pipeline.yaml"), encoding="utf-8") as f:
        return Config(yaml.safe_load(f))


def load_models() -> list[dict[str, str]]:
    with open(_config_path("models.yaml"), encoding="utf-8") as f:
        return list(yaml.safe_load(f)["models"])
