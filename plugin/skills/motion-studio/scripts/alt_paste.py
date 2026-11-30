"""Paste only the changed patch of an edited still onto its base, so the rest of the drawing can't drift.

    python3 alt_paste.py <base.png> <edit.png> <out.png> [--box x0 y0 x1 y1] [--thresh 28] [--grow 0.012] [--masks DIR]

Codex edits of one still redraw the whole texture (likeness 0.71-0.82 against the base; codex_stills.py notes), so a cut
between the base and an altered state reads as jitter. Here the edit is resized to the base, the pixels that changed by
more than --thresh (mean RGB difference, 0-255) inside --box (fractions of the frame; default the whole frame) are grown
by --grow of the width and feathered, and only those are laid over the base. Everything outside the box is the base,
byte for byte. codex_stills runs this for an edit shot with "paste" (codex_stills.py docstring, "Altered states").
Ported from the Survive Year 1 lawn care build (round 5, 2026-11-30).

Trade-offs: a change the edit drew more faintly than --thresh (a pale shadow, a thin line on a light ground) is left out,
and texture drift inside the box that crosses --thresh comes along with the change; draw the box tight around the change.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

THRESH = 28      # mean RGB difference that counts as a change: under it is the redraw's texture noise (lawn r5)
GROW = 0.012     # share of the width the changed pixels are grown and feathered by, so the patch has no hard edge


def paste(base, edit, out, box=(0, 0, 1, 1), thresh=THRESH, grow=GROW, masks=None):
    """Write out = base with the changed part of edit inside box laid over it. Returns the share of the box taken from
    the edit (0..1). With masks, the feathered mask is saved there as <out stem>-mask.png for a look."""
    b_im = Image.open(base).convert("RGB")
    W, H = b_im.size
    e_im = Image.open(edit).convert("RGB")
    if e_im.size != (W, H):
        e_im = e_im.resize((W, H), Image.LANCZOS)
    b, e = np.asarray(b_im).astype(np.int16), np.asarray(e_im).astype(np.int16)
    m = (np.abs(b - e).mean(axis=2) > thresh).astype(np.uint8) * 255
    x0, y0, x1, y1 = (int(round(v * s)) for v, s in zip(box, (W, H, W, H)))
    keep = np.zeros_like(m)
    keep[y0:y1, x0:x1] = 1
    g = max(3, int(grow * W) | 1)
    mask = Image.fromarray(m * keep).filter(ImageFilter.MaxFilter(g)).filter(ImageFilter.MaxFilter(g)).filter(ImageFilter.GaussianBlur(g / 3))
    mk = np.asarray(mask).astype(np.float32) / 255 * keep        # never outside the box, even after the feather
    res = (b * (1 - mk[..., None]) + e * mk[..., None]).round().clip(0, 255).astype(np.uint8)
    Image.fromarray(res).save(out)
    if masks:
        Path(masks).mkdir(parents=True, exist_ok=True)
        Image.fromarray((mk * 255).astype(np.uint8)).save(Path(masks) / (Path(out).stem + "-mask.png"))
    return float((mk[y0:y1, x0:x1] > 0.5).mean()) if y1 > y0 and x1 > x0 else 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("base"); ap.add_argument("edit"); ap.add_argument("out")
    ap.add_argument("--box", nargs=4, type=float, default=[0, 0, 1, 1], help="x0 y0 x1 y1 as fractions of the frame")
    ap.add_argument("--thresh", type=float, default=THRESH)
    ap.add_argument("--grow", type=float, default=GROW)
    ap.add_argument("--masks", help="folder for the mask PNG")
    a = ap.parse_args()
    share = paste(a.base, a.edit, a.out, a.box, a.thresh, a.grow, a.masks)
    print(f"{a.out}: {share:.0%} of the box taken from the edit")


if __name__ == "__main__":
    main()
