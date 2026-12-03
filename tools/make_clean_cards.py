"""Make text-free copies of the card faces for translated text.

images/cards/<id>.jpg  ->  images/cards/clean/<id>.jpg

The Ukrainian version draws its text in HTML on top of these, so frame,
portrait and ornaments stay the original pixels. Run from the repo root:
    python tools/make_clean_cards.py        (needs numpy + pillow)

Two designs, both 939x1416:
- beige: text and name areas are refilled with beige grain taken from the
  same card (the strips beside the portrait);
- gold (a_51..a_75): the frame is identical on every gold card, so one
  clean template is built once and its text areas are pasted onto each card.
"""
import glob
import os

import numpy as np
from PIL import Image

SRC = "images/cards"
OUT = "images/cards/clean"
GOLD = {f"a_{n}" for n in range(51, 76)}

# beige: (x0, y0, x1, y1), kept clear of the rounded inner frame corners
BEIGE_AREAS = [(66, 46, 874, 427), (66, 1112, 874, 1373)]
BEIGE_GRAIN = [(46, 440, 131, 1100), (830, 440, 893, 1100)]

# gold
PANEL = (140, 118, 800, 400)        # text panel interior
PLATE = (185, 1162, 755, 1237)      # inside the name plate border
EARTH = (392, 1280, 548, 1330)      # the role word between the two lines
LATTICE_X = [(110, 221), (720, 831)]  # clean lattice columns on the Earth rows
LATTICE_P = 46                      # lattice period, px


def load(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32)


def dilate(mask, r):
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def harmonic_fill(img, mask, iters=4000):
    """Replace masked pixels by a smooth (Laplace) fill from their border."""
    out = img.copy()
    if not mask.any():
        return out
    # start from row-wise interpolation, then relax
    for y in np.nonzero(mask.any(axis=1))[0]:
        known = np.nonzero(~mask[y])[0]
        if len(known):
            for ch in range(3):
                out[y, mask[y], ch] = np.interp(np.nonzero(mask[y])[0], known, img[y, known, ch])
    m = mask.copy()
    m[0, :] = m[-1, :] = m[:, 0] = m[:, -1] = False
    for _ in range(iters):
        avg = (np.roll(out, 1, 0) + np.roll(out, -1, 0) + np.roll(out, 1, 1) + np.roll(out, -1, 1)) / 4
        out[m] = avg[m]
    return out


def beige(img, rng):
    grain = [img[y0:y1, x0:x1] for x0, y0, x1, y1 in BEIGE_GRAIN]
    out = img.copy()
    b = 32
    for x0, y0, x1, y1 in BEIGE_AREAS:
        for y in range(y0, y1, b):
            for x in range(x0, x1, b):
                g = grain[rng.integers(len(grain))]
                h, w = min(b, y1 - y), min(b, x1 - x)
                sy = rng.integers(g.shape[0] - h)
                sx = rng.integers(g.shape[1] - w)
                out[y:y + h, x:x + w] = g[sy:sy + h, sx:sx + w]
    return out


def gold_template(cards):
    stack = np.stack(cards)
    tpl = np.median(stack, axis=0)

    # panel: per pixel, median over the cards that have no text there
    x0, y0, x1, y1 = PANEL
    reg = stack[:, y0:y1, x0:x1]
    text = np.stack([dilate(c.sum(axis=2) > 200, 6) for c in reg])
    masked = np.where(text[..., None], np.nan, reg)
    with np.errstate(all="ignore"):
        panel = np.nanmedian(masked, axis=0)
    hole = np.isnan(panel[..., 0])  # text on every card at this pixel
    panel[hole] = 0
    tpl[y0:y1, x0:x1] = harmonic_fill(panel, dilate(hole, 1))

    # plate: smooth gold gradient, fill the lettering from its surroundings
    x0, y0, x1, y1 = PLATE
    p = tpl[y0:y1, x0:x1]
    tpl[y0:y1, x0:x1] = harmonic_fill(p, dilate(p.sum(axis=2) < 330, 4))

    # "Earth": same-row lattice pixels one or more periods away
    x0, y0, x1, y1 = EARTH
    for y in range(y0, y1):
        for x in range(x0, x1):
            src = [tpl[y, xs] for a, b in LATTICE_X for xs in range(a, b) if (xs - x) % LATTICE_P == 0]
            tpl[y, x] = np.median(src, axis=0)
    return tpl


def paste(dst, src, box):
    x0, y0, x1, y1 = box
    dst[y0:y1, x0:x1] = src[y0:y1, x0:x1]


def main():
    os.makedirs(OUT, exist_ok=True)
    paths = sorted(glob.glob(f"{SRC}/*.jpg"))
    cid = lambda p: os.path.basename(p)[:-4]
    gold_cards = [load(p) for p in paths if cid(p) in GOLD]
    assert len(gold_cards) == len(GOLD), "missing gold cards"
    tpl = gold_template(gold_cards)
    rng = np.random.default_rng(4)
    for p in paths:
        img = load(p)
        assert img.shape == (1416, 939, 3), p
        if cid(p) in GOLD:
            out = img.copy()
            for box in (PANEL, PLATE, EARTH):
                paste(out, tpl, box)
        else:
            out = beige(img, rng)
        Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(
            f"{OUT}/{cid(p)}.jpg", quality=90, subsampling=0)
    print(len(paths), "cards written to", OUT)


if __name__ == "__main__":
    main()
