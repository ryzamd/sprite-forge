"""The four stages: master -> turnaround -> motion clips -> packed sheets."""
from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from . import imaging, qa
from .config import Config
from .project import Project
from .select import motion_energy, select_columns
from .workflows import OUTPUT_NODE, motion_graph, turnaround_graph

Log = Callable[[str], None]


def _seed() -> int:
    return random.randint(1, 2**48)


# ---------------------------------------------------------------- stage 0: master
def create_project(char: str, data: bytes, cfg: Config) -> Project:
    p = Project(char)
    if p.exists():
        raise ValueError(f"Character {char} already exists")
    p.root.mkdir(parents=True, exist_ok=True)
    p.master.write_bytes(data)
    try:
        hd = imaging.normalize_hd(imaging.load_rgba(p.master), cfg)
    except Exception:
        p.delete()
        raise
    p.view_dir("S").mkdir(parents=True, exist_ok=True)
    hd.save(p.approved("S"))
    p.write({"views": {"S": {"candidates": [], "approved": "master", "mirror": False}},
             "clips": {}, "palette_stale": True})
    return p


def _green(p: Project, d: str, cfg: Config) -> Path:
    path = p.view_dir(d) / "approved_green.png"
    imaging.on_background(imaging.load_rgba(p.approved(d)), cfg.hd_bg).save(path)
    return path


# ---------------------------------------------------------------- stage 1: turnaround
def view_score(p: Project, d: str, candidate: Image.Image, cfg: Config) -> float:
    """Higher is better. Rear views must not share the front's head colours (face leak)."""
    sprite = imaging.hd_to_sprite(candidate, cfg)
    front = imaging.hd_to_sprite(imaging.load_rgba(p.approved("S")), cfg)
    if d in ("N", "NE"):
        a, b = qa._head_hist(sprite), qa._head_hist(front)
        return qa._l1(a, b) if a is not None and b is not None else 0.0
    return 1.0 if qa.check_still(sprite, cfg)["passed"] else 0.0


def run_turnaround(p: Project, cfg: Config, client, log: Log,
                   directions: list[str] | None = None, candidates: int | None = None,
                   auto_approve: bool = False) -> None:
    dirs = [d for d in (directions or cfg.directions) if d != "S"]
    n = int(candidates or cfg.turnaround["candidates"])
    source = client.upload(_green(p, "S", cfg))
    for d in dirs:
        for _ in range(n):
            seed = _seed()
            log(f"turnaround {d}: seed {seed}")
            raw = client.run(turnaround_graph(cfg, source, d, seed), OUTPUT_NODE)[0]
            state = p.read()
            k = len(state["views"].get(d, {}).get("candidates", []))
            p.view_dir(d).mkdir(parents=True, exist_ok=True)
            raw.save(p.view_dir(d) / f"raw_{k}.png")
            try:
                view = imaging.normalize_hd(raw, cfg)
            except ValueError as error:
                log(f"turnaround {d}: candidate rejected ({error})")
                continue
            view.save(p.candidate(d, k))
            score = view_score(p, d, view, cfg)

            def add(s: dict[str, Any], d=d, k=k, seed=seed, score=score) -> None:
                v = s["views"].setdefault(d, {"candidates": [], "approved": None, "mirror": False})
                v["candidates"].append({"k": k, "seed": seed, "score": round(score, 3)})
            p.update(add)
        if auto_approve:
            cands = p.read()["views"][d]["candidates"]
            if cands:
                best = max(cands, key=lambda c: c["score"])
                approve_view(p, cfg, d, best["k"], mirror=False)
                log(f"turnaround {d}: auto-approved candidate {best['k']}")


def approve_view(p: Project, cfg: Config, d: str, k: int, mirror: bool) -> None:
    if d == "S":
        raise ValueError("S is the master itself and is always approved")
    path = p.candidate(d, k)
    if not path.exists():
        raise ValueError(f"No candidate {k} for {d}")
    view = imaging.load_rgba(path)
    if mirror:
        view = imaging.mirror(view)
    view.save(p.approved(d))

    def upd(s: dict[str, Any]) -> None:
        v = s["views"].setdefault(d, {"candidates": [], "mirror": False})
        v["approved"], v["mirror"] = k, mirror
        s["palette_stale"] = True
        for action in s.get("clips", {}).values():
            if d in action:
                action[d]["stale"] = True
    p.update(upd)


# ---------------------------------------------------------------- palette
def ensure_palette(p: Project, cfg: Config) -> Image.Image:
    state = p.read()
    if state.get("palette_stale", True) or not p.palette_path.exists():
        sprites = [imaging.hd_to_sprite(imaging.load_rgba(p.approved(d)), cfg) for d in cfg.directions]
        colors = imaging.build_palette(sprites, cfg.palette_colors)
        p.palette_path.write_text(json.dumps(["#%02X%02X%02X" % c for c in colors]), encoding="utf-8")
        p.update(lambda s: s.__setitem__("palette_stale", False))
    return imaging.palette_image(load_palette_colors(p))


def load_palette_colors(p: Project) -> list[tuple[int, int, int]]:
    hexes = json.loads(p.palette_path.read_text(encoding="utf-8"))
    return [(int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)) for h in hexes]


# ---------------------------------------------------------------- stage 2: motion
def process_take(p: Project, cfg: Config, action: str, d: str, take: int,
                 palette: Image.Image) -> dict[str, Any]:
    a = cfg.actions[action]
    raw_paths = sorted(p.clip_dir(action, d, take).glob("frame_*.png"))
    sprites = [imaging.hd_to_sprite(imaging.key_background(Image.open(f).convert("RGB")), cfg)
               for f in raw_paths]
    energy = motion_energy(sprites)
    cols = select_columns(a.select, energy, cfg.columns, cfg.hit_column)
    chosen = [sprites[i] for i in cols]
    out = p.frames_dir(action, d, take)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    quantized, errors = [], []
    for i, frame in enumerate(chosen):
        frame.save(out / f"sprite_{i}.png")
        q, err = imaging.apply_palette(frame, palette)
        quantized.append(q)
        errors.append(err)
    strip = Image.new("RGBA", (cfg.cell * len(quantized), cfg.cell), (0, 0, 0, 0))
    for i, q in enumerate(quantized):
        strip.alpha_composite(q, (i * cfg.cell, 0))
    strip.save(out / "preview.png")
    base = imaging.hd_to_sprite(imaging.load_rgba(p.approved(d)), cfg)
    front = imaging.hd_to_sprite(imaging.load_rgba(p.approved("S")), cfg)
    report = qa.check_clip(a, d, chosen, errors, base, front, cfg)
    report["columns"] = cols
    (out / "qa.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run_actions(p: Project, cfg: Config, client, log: Log, actions: list[str] | None = None,
                directions: list[str] | None = None) -> None:
    if not p.views_approved(cfg.directions):
        raise ValueError("Approve all five turnaround views first")
    palette = ensure_palette(p, cfg)
    names = actions or list(cfg.actions)
    dirs = directions or cfg.directions
    uploads = {d: client.upload(_green(p, d, cfg)) for d in dirs}
    retries = int(cfg.video["auto_retry"])
    for name in names:
        a = cfg.actions[name]
        for d in dirs:
            for attempt in range(retries + 1):
                for _ in range(int(cfg.video["candidates"])):
                    state = p.read()
                    slot = state["clips"].get(name, {}).get(d, {})
                    take = len(slot.get("takes", []))
                    seed = _seed()
                    log(f"{name}/{d}: take {take}, seed {seed}")
                    end = uploads[d] if a.end_frame == "same" else None
                    frames = client.run(motion_graph(cfg, name, d, uploads[d], end, seed), OUTPUT_NODE)
                    clip = p.clip_dir(name, d, take)
                    clip.mkdir(parents=True, exist_ok=True)
                    for i, f in enumerate(frames):
                        f.save(clip / f"frame_{i:03d}.png")
                    report = process_take(p, cfg, name, d, take, palette)
                    log(f"{name}/{d}: take {take} QA {'PASS' if report['passed'] else 'FAIL'} "
                        f"{'; '.join(report['failures'])}")

                    def add(s: dict[str, Any], take=take, seed=seed, report=report) -> None:
                        slot = s["clips"].setdefault(name, {}).setdefault(d, {"takes": [], "approved": None})
                        slot["takes"].append({"take": take, "seed": seed, "passed": report["passed"],
                                              "failures": report["failures"], "columns": report["columns"]})
                        if report["passed"] and (slot.get("approved") is None or slot.get("stale")):
                            slot["approved"] = take
                            slot["stale"] = False
                    p.update(add)
                slot = p.read()["clips"][name][d]
                if slot.get("approved") is not None and not slot.get("stale"):
                    break
                if attempt < retries:
                    log(f"{name}/{d}: QA failed, automatic retake {attempt + 1}/{retries}")


def approve_take(p: Project, action: str, d: str, take: int) -> None:
    def upd(s: dict[str, Any]) -> None:
        slot = s["clips"][action][d]
        if not any(t["take"] == take for t in slot["takes"]):
            raise ValueError("Unknown take")
        slot["approved"], slot["stale"] = take, False
    p.update(upd)


# ---------------------------------------------------------------- stage 3: pack
def pack(p: Project, cfg: Config, log: Log) -> list[str]:
    palette = ensure_palette(p, cfg)
    state = p.read()
    out = p.output
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    packed: dict[str, Any] = {}
    for name, a in cfg.actions.items():
        slots = state["clips"].get(name, {})
        if not all(slots.get(d, {}).get("approved") is not None for d in cfg.directions):
            log(f"pack: skip {name} (not every direction has an approved take)")
            continue
        sheet = Image.new("RGBA", (cfg.cell * cfg.columns, cfg.cell * len(cfg.directions)), (0, 0, 0, 0))
        for row, d in enumerate(cfg.directions):
            take = slots[d]["approved"]
            for col in range(cfg.columns):
                frame = imaging.load_rgba(p.frames_dir(name, d, take) / f"sprite_{col}.png")
                q, _ = imaging.apply_palette(frame, palette)
                sheet.alpha_composite(q, (col * cfg.cell, row * cfg.cell))
        sheet.save(out / a.file)
        packed[name] = {"file": a.file, "columns": cfg.columns, "rows": len(cfg.directions),
                        "fps": a.fps, "loop": a.select == "loop",
                        "hitFrame": cfg.hit_column if a.select == "peak" else None}
        log(f"pack: {a.file}")
    ox, oy = cfg.origin
    meta = {
        "character": p.char,
        "cell": {"width": cfg.cell, "height": cfg.cell},
        "origin": {"x": ox, "y": round(oy, 6)},
        "displayScale": 1,
        "filter": "NEAREST",
        "rows": [{"row": i, "direction": d} for i, d in enumerate(cfg.directions)],
        "mirror": {k: {"row": cfg.directions.index(v), "flipX": True} for k, v in cfg.mirror_in_game.items()},
        "actions": packed,
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    template = (Path(__file__).parent / "static" / "preview.html").read_text(encoding="utf-8")
    (out / "preview.html").write_text(template.replace("/*META*/null", json.dumps(meta)), encoding="utf-8")
    colors = load_palette_colors(p)
    swatch = Image.new("RGB", (len(colors), 1))
    swatch.putdata(colors)
    swatch.resize((len(colors) * 16, 16), Image.Resampling.NEAREST).save(out / "palette.png")
    shutil.copy(p.palette_path, out / "palette.json")
    return list(packed)
