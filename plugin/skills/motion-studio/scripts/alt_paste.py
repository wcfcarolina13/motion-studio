"""Paste only the changed patch of an edited still onto its base, so the rest of the drawing can't drift.

    python3 alt_paste.py <base.png> <edit.png> <out.png> [--box x0 y0 x1 y1] [--thresh 28] [--grow 0.012] [--masks DIR]

Codex edits of one still redraw the whole texture (likeness 0.71-0.82 against the base; codex_stills.py notes), so a cut
between the base and an altered state reads as jitter. Here the edit is resized to the base, the pixels that changed by
more than --thresh (mean RGB difference, 0-255) inside --box (fractions of the frame; default the whole frame) are grown
by --grow of the width and feathered, and only those are laid over the base. Everything outside the box is the base,
byte for byte. codex_stills runs this for an edit shot with "paste" (codex_stills.py docstring, "Altered states").
Ported from the Survive Year 1 lawn care build (round 5, 2026-11-30).

The mask fades to 0 over the feather width inside every box side that is not the frame's own edge, so the patch never
ends in a hard line at the box (federal v3, 2026-12-05: the feathered mask was cut by the box afterwards, so each edit
whose change reached the box landed as a visible rectangle, and anything drawn past the box was cut off: a cap, a
booklet, gloves, a mailbox latch). paste() also reports two faults through `report`: "crossing", the share of the box's
inner sides where strong change (twice --thresh) runs on past the box, which is an object the box cuts off; and "share"
over FILL, an edit that redrew most of the box, which lands as a patch however it is feathered.

Pasted states suit small changes to what is already drawn (a light on, a number changed, a door ajar). An added object
or a redrawn area is a new picture: draw the whole frame, or a separate shot, rather than pasting it.

Trade-offs: a change the edit drew more faintly than --thresh (a pale shadow, a thin line on a light ground) is left out,
and texture drift inside the box that crosses --thresh comes along with the change; draw the box tight around the change,
with the feather width of room on each side, since the change fades out over the last stretch inside the box.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

THRESH = 28      # mean RGB difference that counts as a change: under it is the redraw's texture noise (lawn r5)
GROW = 0.012     # share of the width the changed pixels are grown and feathered by, so the patch has no hard edge
FILL = 0.6       # an edit that changed more of the box than this redrew the area: it reads as a patch (federal v3)
CROSS = 0.02     # share of the box's inner sides where strong change runs past the box: something is cut off


def paste(base, edit, out, box=(0, 0, 1, 1), thresh=THRESH, grow=GROW, masks=None, report=None):
    """Write out = base with the changed part of edit inside box laid over it. Returns the share of the box taken from
    the edit (0..1). With masks, the feathered mask is saved there as <out stem>-mask.png for a look. A dict passed as
    report gets "share", "crossing" (see the module docstring) and "problems", a list of plain-language faults."""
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
    # fade to nothing over the feather width inside each box side that is not the frame's edge, so the box never shows
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ramp = np.ones((H, W), np.float32)
    for inner, d in ((x0 > 0, xx - x0), (x1 < W, x1 - 1 - xx), (y0 > 0, yy - y0), (y1 < H, y1 - 1 - yy)):
        if inner:
            ramp = np.minimum(ramp, np.clip(d / g, 0, 1))
    mk = np.asarray(mask).astype(np.float32) / 255 * keep * ramp    # never outside the box, and no edge at it
    # change that runs on past an inner side: strong change both just inside and just outside it
    strong, cross = np.abs(b - e).mean(axis=2) > 2 * thresh, []
    if x0 > 0: cross.append(strong[y0:y1, x0:x0 + 2].any(axis=1) & strong[y0:y1, max(0, x0 - 2):x0].any(axis=1))
    if x1 < W: cross.append(strong[y0:y1, x1 - 2:x1].any(axis=1) & strong[y0:y1, x1:x1 + 2].any(axis=1))
    if y0 > 0: cross.append(strong[y0:y0 + 2, x0:x1].any(axis=0) & strong[max(0, y0 - 2):y0, x0:x1].any(axis=0))
    if y1 < H: cross.append(strong[y1 - 2:y1, x0:x1].any(axis=0) & strong[y1:y1 + 2, x0:x1].any(axis=0))
    crossing = float(np.concatenate(cross).mean()) if cross and sum(len(c) for c in cross) else 0.0
    res = (b * (1 - mk[..., None]) + e * mk[..., None]).round().clip(0, 255).astype(np.uint8)
    Image.fromarray(res).save(out)
    if masks:
        Path(masks).mkdir(parents=True, exist_ok=True)
        Image.fromarray((mk * 255).astype(np.uint8)).save(Path(masks) / (Path(out).stem + "-mask.png"))
    share = float((mk[y0:y1, x0:x1] > 0.5).mean()) if y1 > y0 and x1 > x0 else 0.0
    if report is not None:
        probs = []
        if crossing > CROSS:
            probs.append(f"the edit's change runs past the box on {crossing:.0%} of its inner sides, so whatever it drew there "
                         "is cut off at the box: widen the box, or draw the whole frame")
        if share > FILL:
            probs.append(f"the edit changed {share:.0%} of the box, so it redrew the area and will read as a pasted patch: "
                         "draw the whole frame (or a new shot) for this change")
        report.update(share=share, crossing=crossing, problems=probs)
    return share


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("base"); ap.add_argument("edit"); ap.add_argument("out")
    ap.add_argument("--box", nargs=4, type=float, default=[0, 0, 1, 1], help="x0 y0 x1 y1 as fractions of the frame")
    ap.add_argument("--thresh", type=float, default=THRESH)
    ap.add_argument("--grow", type=float, default=GROW)
    ap.add_argument("--masks", help="folder for the mask PNG")
    a = ap.parse_args()
    rep = {}
    share = paste(a.base, a.edit, a.out, a.box, a.thresh, a.grow, a.masks, report=rep)
    print(f"{a.out}: {share:.0%} of the box taken from the edit")
    for p_ in rep["problems"]:
        print("PROBLEM", p_)


if __name__ == "__main__":
    main()
