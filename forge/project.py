"""On-disk layout and durable state of one character."""
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from .config import PROJECTS_DIR

_LOCK = threading.RLock()
CHAR_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class Project:
    """projects/<char>/
        master.png                     original upload, never modified
        views/<DIR>/cand_<k>.png       HD candidates (transparent, normalized)
        views/<DIR>/approved.png       chosen HD view (mirror already applied)
        clips/<action>/<DIR>/<take>/   raw PNG frames from ComfyUI
        frames/<action>/<DIR>/<take>/  6 selected sprite columns before palette + preview strip
        output/                        final sheets, metadata.json, palette.png
        state.json
    """

    def __init__(self, char: str):
        if not CHAR_ID.fullmatch(char):
            raise ValueError("Character id: letters, digits, _ and -, max 64")
        self.char = char
        self.root = PROJECTS_DIR / char

    # ---------- paths ----------
    @property
    def master(self) -> Path:
        return self.root / "master.png"

    def view_dir(self, d: str) -> Path:
        return self.root / "views" / d

    def candidate(self, d: str, k: int) -> Path:
        return self.view_dir(d) / f"cand_{k}.png"

    def approved(self, d: str) -> Path:
        return self.view_dir(d) / "approved.png"

    def clip_dir(self, action: str, d: str, take: int) -> Path:
        return self.root / "clips" / action / d / f"take_{take}"

    def frames_dir(self, action: str, d: str, take: int) -> Path:
        return self.root / "frames" / action / d / f"take_{take}"

    @property
    def output(self) -> Path:
        return self.root / "output"

    @property
    def palette_path(self) -> Path:
        return self.root / "palette.json"

    # ---------- state ----------
    def exists(self) -> bool:
        return self.master.exists()

    def read(self) -> dict[str, Any]:
        path = self.root / "state.json"
        with _LOCK:
            if not path.exists():
                return {"views": {}, "clips": {}}
            return json.loads(path.read_text(encoding="utf-8"))

    def write(self, state: dict[str, Any]) -> None:
        path = self.root / "state.json"
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)

    def update(self, fn) -> dict[str, Any]:
        with _LOCK:
            state = self.read()
            fn(state)
            self.write(state)
            return state

    def views_approved(self, directions: list[str]) -> bool:
        views = self.read().get("views", {})
        return all(views.get(d, {}).get("approved") is not None and self.approved(d).exists()
                   for d in directions)

    def delete(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def list_projects() -> list[str]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(p.name for p in PROJECTS_DIR.iterdir() if (p / "master.png").exists())
