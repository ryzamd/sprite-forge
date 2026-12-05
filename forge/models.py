"""Download model weights listed in config/models.yaml into $MODELS_DIR (skips existing files)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from .config import MODELS_DIR, load_models


def missing() -> list[dict[str, str]]:
    return [m for m in load_models() if not (MODELS_DIR / m["dir"] / m["name"]).exists()]


def download_all() -> None:
    os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")
    from huggingface_hub import hf_hub_download

    todo = missing()
    if not todo:
        print("All models present.", flush=True)
        return
    for m in todo:
        target = MODELS_DIR / m["dir"] / m["name"]
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {m['repo']}/{m['path']} ...", flush=True)
        staging = MODELS_DIR / ".download"
        fetched = Path(hf_hub_download(repo_id=m["repo"], filename=m["path"], local_dir=str(staging)))
        fetched.replace(target)
        print(f"  -> {target} ({target.stat().st_size / 1e9:.2f} GB)", flush=True)
    shutil.rmtree(MODELS_DIR / ".download", ignore_errors=True)
