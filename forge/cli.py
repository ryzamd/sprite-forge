"""Headless commands.

  python -m forge.cli download-models
  python -m forge.cli check
  python -m forge.cli auto --char default-male --master /workspace/inbox/default-male.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import models, pipeline
from .comfy import make_client
from .config import load_config
from .project import Project


def log(message: str) -> None:
    print(message, flush=True)


def cmd_auto(args: argparse.Namespace) -> int:
    """Fully automatic: best-scoring turnaround candidate, first QA-passing take."""
    cfg = load_config()
    client = make_client()
    client.wait_ready()
    p = Project(args.char)
    if not p.exists():
        p = pipeline.create_project(args.char, Path(args.master).read_bytes(), cfg)
    missing = [d for d in cfg.directions if d != "S" and p.read()["views"].get(d, {}).get("approved") is None]
    if missing:
        pipeline.run_turnaround(p, cfg, client, log, missing, auto_approve=True)
    pipeline.run_actions(p, cfg, client, log, args.actions)
    packed = pipeline.pack(p, cfg, log)
    state = p.read()
    failed = {f"{a}/{d}": s["takes"][-1]["failures"] for a, ds in state["clips"].items()
              for d, s in ds.items() if s.get("approved") is None}
    print(json.dumps({"packed": packed, "output": str(p.output), "unresolved": failed}, indent=2,
                     ensure_ascii=False))
    return 0 if not failed else 2


def cmd_check(_: argparse.Namespace) -> int:
    cfg = load_config()
    gone = models.missing()
    ready = make_client().ready()
    print(json.dumps({"config_ok": True, "actions": list(cfg.actions), "missing_models": [m["name"] for m in gone],
                      "comfy_ready": ready}, indent=2))
    return 0 if not gone and ready else 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="forge")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("download-models")
    sub.add_parser("check")
    auto = sub.add_parser("auto")
    auto.add_argument("--char", required=True)
    auto.add_argument("--master", help="PNG of the south-facing master (needed the first time)")
    auto.add_argument("--actions", nargs="+")
    args = parser.parse_args()
    if args.cmd == "download-models":
        models.download_all()
        sys.exit(0)
    if args.cmd == "auto" and not Project(args.char).exists() and not args.master:
        parser.error("--master is required for a new character")
    sys.exit({"check": cmd_check, "auto": cmd_auto}[args.cmd](args))


if __name__ == "__main__":
    main()
