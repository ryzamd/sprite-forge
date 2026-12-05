"""CPU-only tests. The end-to-end test drives every stage through MockComfy.

    FORGE_MOCK=1 DATA_DIR=/tmp/forge-test python -m pytest -q tests
"""
from __future__ import annotations

import json
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="forge-test-"))
os.environ["FORGE_MOCK"] = "1"

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from forge import imaging, pipeline  # noqa: E402
from forge.comfy import MockComfy  # noqa: E402
from forge.config import load_config  # noqa: E402
from forge.project import Project  # noqa: E402
from forge.select import select_columns  # noqa: E402

CFG = load_config()


def fake_master(path) -> None:
    """A 'character' on transparency: hair, face, robe, trousers, shoes."""
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([88, 20, 168, 100], fill=(120, 70, 40, 255))      # hair
    d.ellipse([98, 40, 158, 100], fill=(250, 220, 190, 255))    # face
    d.rectangle([90, 100, 166, 190], fill=(235, 200, 110, 255))  # robe
    d.rectangle([100, 190, 156, 225], fill=(230, 190, 90, 255))  # trousers
    d.rectangle([96, 225, 126, 236], fill=(200, 160, 60, 255))   # shoes
    d.rectangle([130, 225, 160, 236], fill=(200, 160, 60, 255))
    im.save(path)


def test_hd_and_sprite_geometry(tmp_path):
    src = tmp_path / "m.png"
    fake_master(src)
    hd = imaging.normalize_hd(imaging.load_rgba(src), CFG)
    box = imaging.opaque_box(hd)
    assert box[3] - box[1] == CFG.hd_char_height and box[3] - 1 == CFG.hd_foot_y
    sprite = imaging.hd_to_sprite(hd, CFG)
    sbox = imaging.opaque_box(sprite)
    assert sprite.size == (CFG.cell, CFG.cell)
    assert abs((sbox[3] - sbox[1]) - CFG.char_height) <= 1
    assert abs((sbox[3] - 1) - CFG.foot_y) <= 1
    assert abs((sbox[0] + sbox[2]) / 2 - CFG.cell / 2) <= 1
    assert set(np.unique(np.asarray(sprite)[..., 3])) <= {0, 255}


def test_green_key_roundtrip(tmp_path):
    src = tmp_path / "m.png"
    fake_master(src)
    hd = imaging.normalize_hd(imaging.load_rgba(src), CFG)
    green = imaging.on_background(hd, CFG.hd_bg)
    keyed = imaging.key_background(green)
    a, b = np.asarray(hd)[..., 3] >= 128, np.asarray(keyed)[..., 3] >= 128
    assert (a & b).sum() / (a | b).sum() > 0.98


def test_palette_snaps_colors(tmp_path):
    src = tmp_path / "m.png"
    fake_master(src)
    sprite = imaging.hd_to_sprite(imaging.normalize_hd(imaging.load_rgba(src), CFG), CFG)
    colors = imaging.build_palette([sprite], 16)
    q, err = imaging.apply_palette(sprite, imaging.palette_image(colors))
    px = np.asarray(q)
    used = {tuple(c) for c in px[px[..., 3] == 255, :3]}
    assert used <= set(colors) and err < 20 and (0, 0, 0) not in used


def test_select_columns():
    assert select_columns("loop", [0] * 25, 6, 3) == [0, 4, 8, 12, 16, 20]
    assert select_columns("linear", [0] * 33, 6, 3) == [0, 6, 13, 19, 26, 32]
    energy = [0, 1, 2, 5, 9, 14, 20, 30, 41, 50, 44, 30, 20, 10, 5, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0]
    cols = select_columns("peak", energy, 6, 3)
    assert cols[3] == 9 and cols[2] == 8 and cols[0] == 0 and cols[-1] == 24


def test_end_to_end_mock(tmp_path):
    src = tmp_path / "m.png"
    fake_master(src)
    client = MockComfy()
    p = pipeline.create_project("e2e", src.read_bytes(), CFG)
    pipeline.run_turnaround(p, CFG, client, print, candidates=2)
    for d in CFG.directions[1:]:
        assert len(p.read()["views"][d]["candidates"]) == 2
        pipeline.approve_view(p, CFG, d, 0, mirror=(d == "E"))
    assert p.views_approved(CFG.directions)
    pipeline.run_actions(p, CFG, client, print, ["attack_punch", "idle", "death"])
    packed = pipeline.pack(p, CFG, print)
    assert set(packed) == {"attack_punch", "idle", "death"}
    meta = json.loads((p.output / "metadata.json").read_text())
    assert meta["origin"]["y"] == round((CFG.foot_y + 1) / CFG.cell, 6)
    with Image.open(p.output / "attack_punch.png") as sheet:
        assert sheet.size == (CFG.cell * CFG.columns, CFG.cell * 5)
    takes = p.read()["clips"]["attack_punch"]["S"]["takes"]
    assert takes[0]["columns"][CFG.hit_column] > 0
    assert "/*META*/" not in (p.output / "preview.html").read_text()
    Project("e2e").delete()
