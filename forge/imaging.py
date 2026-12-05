"""Deterministic image ops: background keying, HD normalization, sprite transform, palette."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .config import Config

Box = tuple[int, int, int, int]


def load_rgba(path: Path | str) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGBA")


def _rgb_to_cbcr(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return np.stack([cb, cr], axis=-1)


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255) -> CIE Lab. Palette work happens here: small hue differences such as
    blue-grey eyes vs brown hair are large in Lab but small in raw RGB."""
    c = np.asarray(rgb, dtype=np.float32) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]],
                       dtype=np.float32)
    xyz /= np.array([0.95047, 1.0, 1.08883], dtype=np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def border_color(rgb: np.ndarray, width: int = 4) -> np.ndarray:
    """Median colour of the image border = the backdrop the model actually painted."""
    edge = np.concatenate([rgb[:width].reshape(-1, 3), rgb[-width:].reshape(-1, 3),
                           rgb[:, :width].reshape(-1, 3), rgb[:, -width:].reshape(-1, 3)])
    return np.median(edge.astype(np.float32), axis=0)


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(radius):
        grown = out.copy()
        grown[1:] |= out[:-1]
        grown[:-1] |= out[1:]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def key_background(image: Image.Image, *, soft: float = 18.0, hard: float = 42.0) -> Image.Image:
    """Chroma-key the solid backdrop. Already-transparent input is returned as is.

    Distance is measured in the CbCr plane against the border colour, so slight
    brightness drift in generated frames does not leave halos.
    """
    rgba = np.asarray(image.convert("RGBA")).astype(np.float32)
    alpha_in = rgba[..., 3]
    if (alpha_in < 250).mean() > 0.02:  # source PNG already has transparency
        return image.convert("RGBA")
    rgb = rgba[..., :3]
    bg = border_color(rgb)
    dist = np.linalg.norm(_rgb_to_cbcr(rgb) - _rgb_to_cbcr(bg[None, None, :])[0, 0], axis=-1)
    alpha = np.clip((dist - soft) / (hard - soft), 0.0, 1.0)
    # Despill only in a thin band next to the background, so real character colours stay.
    band = _dilate(alpha < 0.5, 3) & (alpha > 0)
    dominant = int(np.argmax(bg))
    others = [c for c in range(3) if c != dominant]
    limit = rgb[..., others].max(axis=-1)
    channel = rgb[..., dominant]
    rgb[..., dominant] = np.where(band & (channel > limit), limit, channel)
    out = np.dstack([rgb, alpha * 255.0]).round().clip(0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def hard_alpha(image: Image.Image, threshold: int) -> Image.Image:
    px = np.array(image.convert("RGBA"), dtype=np.uint8)
    visible = px[..., 3] >= threshold
    px[..., 3] = np.where(visible, 255, 0)
    px[~visible, :3] = 0
    return Image.fromarray(px, "RGBA")


def opaque_box(image: Image.Image, threshold: int = 128) -> Box | None:
    alpha = np.asarray(image.convert("RGBA"))[..., 3] >= threshold
    rows, cols = np.flatnonzero(alpha.any(axis=1)), np.flatnonzero(alpha.any(axis=0))
    if len(rows) == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _keep_largest_blob(image: Image.Image, threshold: int) -> Image.Image:
    """Drop stray specks the keyer left in the corners (they would ruin the bbox)."""
    px = np.array(image, dtype=np.uint8)
    mask = px[..., 3] >= threshold
    if not mask.any():
        return image
    try:
        from scipy import ndimage
        labels, count = ndimage.label(mask)
        sizes = np.bincount(labels.ravel())
        sizes[0] = 0
        biggest = int(np.argmax(sizes))
        keep = (labels == biggest) | ((sizes[labels] >= max(64, sizes[biggest] // 50)) & (labels > 0))
        px[~keep & (px[..., 3] > 0)] = 0
        return Image.fromarray(px, "RGBA")
    except ImportError:
        pass
    labels = np.zeros(mask.shape, dtype=np.int32)
    sizes: list[int] = [0]
    current = 0
    for y, x in zip(*np.nonzero(mask)):
        if labels[y, x]:
            continue
        current += 1
        stack, count = [(y, x)], 0
        labels[y, x] = current
        while stack:
            cy, cx = stack.pop()
            count += 1
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] and mask[ny, nx] and not labels[ny, nx]:
                    labels[ny, nx] = current
                    stack.append((ny, nx))
        sizes.append(count)
    biggest = int(np.argmax(sizes))
    keep = (labels == biggest) | (np.array(sizes)[labels] >= max(64, sizes[biggest] // 50))
    px[~keep & (px[..., 3] > 0)] = 0
    return Image.fromarray(px, "RGBA")


def normalize_hd(image: Image.Image, cfg: Config) -> Image.Image:
    """Cut the character out, scale it to hd.char_height and stand it on hd.foot_y.

    This is the only place a per-image scale is computed. It runs on still poses
    (master and turnaround views), never on animation frames.
    """
    keyed = _keep_largest_blob(key_background(image), cfg.alpha_threshold)
    box = opaque_box(keyed, cfg.alpha_threshold)
    if box is None:
        raise ValueError("No character found after background removal")
    crop = keyed.crop(box)
    scale = cfg.hd_char_height / crop.height
    size = (max(1, round(crop.width * scale)), cfg.hd_char_height)
    resized = crop.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")
    canvas = Image.new("RGBA", (cfg.hd_canvas, cfg.hd_canvas), (0, 0, 0, 0))
    x = round(cfg.hd_canvas / 2 - size[0] / 2)
    y = cfg.hd_foot_y + 1 - size[1]
    if x < 0 or x + size[0] > cfg.hd_canvas:
        raise ValueError("Character too wide for the HD canvas; lower hd.char_height")
    canvas.alpha_composite(resized, (x, y))
    return canvas


def on_background(image: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    bg = Image.new("RGBA", image.size, color + (255,))
    bg.alpha_composite(image.convert("RGBA"))
    return bg.convert("RGB")


def hd_to_sprite(image: Image.Image, cfg: Config) -> Image.Image:
    """Map an HD canvas frame into the sprite cell with ONE fixed affine transform.

    HD point (canvas/2, hd.foot_y + 1) lands on (cell/2, foot_y + 1) and the scale is
    cfg.scale for every frame, so motion inside the clip (lunges, falls) is kept
    instead of being re-centred frame by frame.
    """
    s = cfg.scale
    span = cfg.cell / s
    left = cfg.hd_canvas / 2 - (cfg.cell / 2) / s
    top = (cfg.hd_foot_y + 1) - (cfg.foot_y + 1) / s
    pad = int(np.ceil(max(0.0, -left, -top, left + span - cfg.hd_canvas,
                          top + span - cfg.hd_canvas))) + 2
    padded = Image.new("RGBA", (cfg.hd_canvas + 2 * pad,) * 2, (0, 0, 0, 0))
    padded.alpha_composite(image.convert("RGBA"), (pad, pad))
    box = (left + pad, top + pad, left + pad + span, top + pad + span)
    small = padded.convert("RGBa").resize((cfg.cell, cfg.cell), Image.Resampling.LANCZOS,
                                          box=box).convert("RGBA")
    return hard_alpha(small, cfg.alpha_threshold)


def build_palette(images: list[Image.Image], colors: int) -> list[tuple[int, int, int]]:
    """One palette per character, from all approved still views."""
    pixels = []
    for im in images:
        px = np.asarray(im.convert("RGBA"))
        pixels.append(px[px[..., 3] == 255, :3])
    data = np.concatenate(pixels)
    if len(data) == 0:
        raise ValueError("Cannot build a palette from empty images")
    def median_cut(px: np.ndarray, n: int) -> list[tuple[int, int, int]]:
        strip = Image.fromarray(px.reshape(1, -1, 3).astype(np.uint8), "RGB")
        quant = strip.quantize(colors=n, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        full = quant.getpalette() or []
        return [tuple(full[3 * int(i):3 * int(i) + 3]) for i in np.unique(np.asarray(quant))]

    # Median cut alone spends the budget on large areas (robe) and drops small but
    # identity-critical colours (eyes, mouth, emblem). Reserve a quarter of the budget
    # for pixels the first pass represents badly.
    reserve = max(4, colors // 4)
    palette = median_cut(data, colors - reserve)
    unique, counts = np.unique(data, axis=0, return_counts=True)
    # Downscaled art has many near-duplicate shades; count support per coarse colour bin
    # so a small eye (many 1-2 pixel shades) still qualifies but lone edge pixels do not.
    bins = (unique // 32).astype(np.int32)
    keys = bins[:, 0] * 64 + bins[:, 1] * 8 + bins[:, 2]
    support = np.bincount(keys, weights=counts)[keys]
    candidates = to_lab(unique[support >= 3])
    if len(candidates):
        dist = np.sqrt(((candidates[:, None, :] - to_lab(np.array(palette))[None]) ** 2).sum(-1)).min(1)
        rgb_candidates = unique[support >= 3]
        for _ in range(reserve):
            i = int(np.argmax(dist))
            if dist[i] < 6:  # delta-E below ~6 is hard to tell apart at sprite size
                break
            palette.append(tuple(int(v) for v in rgb_candidates[i]))
            dist = np.minimum(dist, np.sqrt(((candidates - candidates[i]) ** 2).sum(-1)))
    return palette


def palette_image(colors: list[tuple[int, int, int]]) -> Image.Image:
    """P-mode image usable by Image.quantize(palette=...)."""
    entries = list(colors) + [colors[0]] * (256 - len(colors))  # no stray black padding
    image = Image.new("P", (1, 1))
    image.putpalette([c for e in entries for c in e])
    return image


def apply_palette(image: Image.Image, palette: Image.Image | list[tuple[int, int, int]]
                  ) -> tuple[Image.Image, float]:
    """Snap every opaque pixel to the nearest palette colour (in Lab). Returns image and
    mean RGB error of the opaque pixels before snapping (large = off-model colours)."""
    colors = palette_colors_of(palette)
    px = np.array(image.convert("RGBA"), dtype=np.uint8)
    opaque = px[..., 3] == 255
    if not opaque.any():
        return Image.fromarray(px, "RGBA"), 0.0
    src = px[opaque, :3]
    pal_rgb = np.array(colors, dtype=np.uint8)
    pal_lab = to_lab(pal_rgb)
    lab = to_lab(src)
    idx = np.empty(len(src), dtype=np.int64)
    for start in range(0, len(src), 65536):
        chunk = lab[start:start + 65536]
        idx[start:start + 65536] = ((chunk[:, None, :] - pal_lab[None]) ** 2).sum(-1).argmin(1)
    snapped = pal_rgb[idx]
    error = float(np.linalg.norm(snapped.astype(np.float32) - src.astype(np.float32), axis=-1).mean())
    px[opaque, :3] = snapped
    px[~opaque] = 0
    return Image.fromarray(px, "RGBA"), error


def palette_colors_of(palette: Image.Image | list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
    if isinstance(palette, list):
        return palette
    flat = palette.getpalette() or []
    out: list[tuple[int, int, int]] = []
    for i in range(0, len(flat), 3):
        c = (flat[i], flat[i + 1], flat[i + 2])
        if c not in out:
            out.append(c)
    return out


def mirror(image: Image.Image) -> Image.Image:
    return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
