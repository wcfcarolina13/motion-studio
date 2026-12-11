#!/usr/bin/env python3
"""Talking-head pipeline: raw camera take -> cut -> person matte -> animated background + graphics + captions.

One project folder holds the decisions; this script does the work. Rerun it on a new take by pointing
edit.json at the new raw file and fixing the cut list (see README.md).

    python3 th.py all <project>            # every step below, in order
    python3 th.py overlay <project>        # screen+PiP fast lane: cut -> timeline -> render-fg -> compose-overlay
    python3 th.py transcribe <project>     # raw take -> work/words_raw.json (local Whisper, word times)
    python3 th.py cut <project>            # edit.json -> work/cut.mov + work/cut.wav + work/words.json
    python3 th.py words <project>          # redo work/words.json only (after editing insert/spelling)
    python3 th.py plain <project>          # graded cut, no graphics -> edit.json "out_plain" + before/after still
    python3 th.py matte <project>          # work/cut.mov -> work/mask.mp4 (Apple Vision person segmentation)
    python3 th.py timeline <project>       # words + graphics.json -> work/timeline.js (what the film reads)
    python3 th.py render <project>         # film.html -> work/bg/*.jpg (opaque) + work/fg/*.png (alpha)
    python3 th.py compose <project>        # layers + audio -> out file from edit.json, plus a still
    python3 th.py stills <project> 5 30 60 # quick look at the film layers only (no video), review/*.png

Project folder:
    edit.json      raw take, cut list, crop, output path (the manual decisions live here)
    graphics.json  graphics, each anchored to words the speaker says ("at": "First, I map")
    film.html      copied from this folder on first run; edit the copy to restyle one project
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1] / "plugin/skills/motion-studio/scripts"   # render.py (the Film class) from this repo
W, H, FPS = 1920, 1080, 30
WHISPER = "mlx-community/whisper-large-v3-turbo"
VERBATIM_PROMPT = "Umm, let me think like, hmm... Okay, here's what I'm, like, thinking. I- I b- build"


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def load(p):
    return json.loads(Path(p).read_text())


def paths(proj):
    proj = Path(proj).expanduser().resolve()
    work = proj / "work"
    work.mkdir(exist_ok=True)
    (proj / "review").mkdir(exist_ok=True)
    return proj, work, load(proj / "edit.json")


# ── transcribe ────────────────────────────────────────────────────────────
def transcribe(proj):
    proj, work, e = paths(proj)
    raw = Path(e["raw"]).expanduser()
    run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-vn", "-ac", "1", "-ar", "16000", work / "raw16k.wav"])
    run(["mlx_whisper", work / "raw16k.wav", "--model", WHISPER, "--word-timestamps", "True",
         "--output-format", "json", "--output-dir", work, "--language", "en",
         "--initial-prompt", VERBATIM_PROMPT, "--condition-on-previous-text", "False"], stdout=subprocess.DEVNULL)
    d = load(work / "raw16k.json")
    words = [{"w": w["word"].strip(), "s": round(w["start"], 3), "e": round(w["end"], 3)}
             for s in d["segments"] for w in s.get("words", [])]
    # Whisper repeats the last line over trailing silence; drop words inside long silences later in cut().
    (work / "words_raw.json").write_text(json.dumps(words, indent=0))
    with open(work / "words_raw.txt", "w") as f:
        for w in words:
            f.write(f"{w['s']:8.2f} {w['e']:8.2f}  {w['w']}\n")
    print("transcript ->", work / "words_raw.txt", f"({len(words)} words). Read it, then set start/end/remove in edit.json.")


# ── cut ───────────────────────────────────────────────────────────────────
def silences(wav, start, end, db, min_len):
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(wav), "-af", f"silencedetect=n={db}dB:d={min_len}", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r)]
    en = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r)]
    return [(a, b) for a, b in zip(st, en) if a > start and b < end]


def plan_segments(e, wav):
    start, end = e["start"], e["end"]
    cuts = [tuple(x[:2]) for x in e.get("remove", [])]
    keep = e.get("keep_pause", 0.2) / 2
    for a, b in silences(wav, start, end, e.get("silence_db", -45), e.get("pause_max", 0.5)):
        cuts.append((a + keep, b - keep))
    cuts.sort()
    merged = []
    for a, b in cuts:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    segs, cur = [], start
    for a, b in merged:
        if a > cur:
            segs.append((round(cur, 3), round(a, 3)))
        cur = max(cur, b)
    segs.append((round(cur, 3), round(end, 3)))
    return [s for s in segs if s[1] - s[0] > 0.05]


def remap(t, segs, snap=None):
    """Raw time -> cut time. A time inside a removed gap returns None, or with snap="next"/"prev" the
    nearest kept edge (Whisper often starts a word a little before the audio a cut keeps)."""
    off = 0.0
    for i, (a, b) in enumerate(segs):
        if a - 1e-3 <= t <= b + 1e-3:
            return off + min(max(t, a), b) - a
        if t < a and snap == "next" and (i == 0 or t > segs[i - 1][1]) and a - t < 0.6:
            return off
        off += b - a
        if snap == "prev" and t > b and (i + 1 == len(segs) or t < segs[i + 1][0]) and t - b < 0.6:
            return off
    return None


# ── grade ─────────────────────────────────────────────────────────────────
# Named webcam grade, applied once at final scale inside the cut. Override any key in edit.json "grade",
# or set "grade": false to skip it. Order: denoise -> white balance -> contrast curve -> saturation -> sharpen.
GRADE = {
    "denoise": "hqdn3d=1.2:1.2:4:4",                  # light temporal denoise, before sharpening
    "white_balance": "colorchannelmixer=rr=0.99:bb=1.03",  # this wall reads slightly yellow; neutral after
    "curve": "curves=master='0/0.015 0.25/0.235 0.5/0.5 0.75/0.775 1/0.985'",  # gentle S, shadows lifted a hair
    "saturation": "eq=saturation=1.07",                # +7%, skin stays natural
    "sharpen": "unsharp=5:5:0.4:3:3:0",                # mild luma sharpening only
}


def grade_chain(e):
    g = e.get("grade", {})
    if g is False:
        return ""
    steps = {**GRADE, **(g or {})}
    return "".join("," + v for v in steps.values() if v)


def cut(proj):
    proj, work, e = paths(proj)
    raw = Path(e["raw"]).expanduser()
    if not (work / "raw16k.wav").exists():
        transcribe(proj)
    segs = plan_segments(e, work / "raw16k.wav")
    f = []
    for i, (a, b) in enumerate(segs):
        f.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}];"
                 f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={b - a - 0.022:.3f}:d=0.02[a{i}]")
    n = len(segs)
    crop = e.get("crop", [W, H, 0, 0])
    if crop is False:
        vc_chain = f"[vc]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}{grade_chain(e)}[vo]"
    else:
        cw, ch, cx, cy = crop
        vc_chain = f"[vc]crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}:flags=lanczos,setsar=1,fps={FPS}{grade_chain(e)}[vo]"
    f.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac];"
             f"{vc_chain};[ac]highpass=f=80[ao]")
    (work / "cut_filter.txt").write_text(";\n".join(f))
    run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-/filter_complex", work / "cut_filter.txt",
         "-map", "[vo]", "-c:v", "prores_ks", "-profile:v", "2", work / "cut.mov",
         "-map", "[ao]", "-c:a", "pcm_s16le", "-ar", "48000", work / "cut.wav"])
    (work / "segments.json").write_text(json.dumps(segs))
    words_step(proj)
    dur = sum(b - a for a, b in segs)
    lines = [f"keep {a:7.2f} - {b:7.2f}" for a, b in segs]
    (proj / "review" / "cutlist.txt").write_text("\n".join(lines) + f"\ncut length {dur:.2f} s\n")
    print("\n".join(lines), f"\ncut -> {work / 'cut.mov'} ({dur:.2f} s)")


def words_step(proj):
    """Raw word times -> cut times (work/words.json). Rerun alone after editing "insert"/"spelling"."""
    proj, work, e = paths(proj)
    segs = load(work / "segments.json")
    words = []
    raw_words = load(work / "words_raw.json")
    # Whisper sometimes smooths a misread into one word that spans the removed gap; edit.json "insert"
    # adds the words actually kept, in raw-take time: [{"w": "then", "s": 43.18, "e": 43.36}, ...]
    for a, b, *_ in e.get("remove", []):
        raw_words = [w for w in raw_words if not (w["s"] < b and w["e"] > a)]
    raw_words = sorted(raw_words + e.get("insert", []), key=lambda w: w["s"])
    # zero-length words are Whisper filling a gap with text nobody said (seen: "secure your business")
    raw_words = [w for w in raw_words if w["e"] - w["s"] >= 0.03]
    for w in raw_words:
        s, en = remap(w["s"], segs, "next"), remap(w["e"], segs, "prev")
        if s is not None and en is not None and en > s:
            words.append({"w": w["w"], "s": round(s, 3), "e": round(en, 3)})
    for k, v in e.get("spelling", {}).items():
        for w in words:
            if w["w"] == k:
                w["w"] = v
    (work / "words.json").write_text(json.dumps(words, indent=0))
    print("words ->", work / "words.json", f"({len(words)} words)")


# ── matte ─────────────────────────────────────────────────────────────────
def matte(proj):
    proj, work, e = paths(proj)
    tool = HERE / "matte"
    if not tool.exists() or tool.stat().st_mtime < (HERE / "matte.swift").stat().st_mtime:
        run(["swiftc", "-O", HERE / "matte.swift", "-o", tool])
    p1 = subprocess.Popen([str(tool), str(work / "cut.mov"), str(W), str(H), e.get("matte_quality", "accurate")], stdout=subprocess.PIPE)
    # tmix softens frame-to-frame flicker at the edges; the person moves slowly in a talking head.
    run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-vf", "tmix=frames=3:weights='1 2 1'", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", work / "mask.mp4"],
        stdin=p1.stdout)
    p1.wait()
    print("matte ->", work / "mask.mp4")


# ── timeline ──────────────────────────────────────────────────────────────
def norm(s):
    return re.sub(r"[^a-z0-9+]", "", s.lower())


def find(words, phrase, after=0.0):
    want = [norm(x) for x in phrase.split() if norm(x)]
    toks = [norm(w["w"]) for w in words]
    for i in range(len(words)):
        if words[i]["s"] < after:
            continue
        if toks[i:i + len(want)] == want:
            return words[i]["s"], words[i + len(want) - 1]["e"]
    raise SystemExit(f'graphics.json: phrase not found in the transcript: "{phrase}" (after {after:.1f}s). '
                     f"Check work/words.json for how Whisper wrote it.")


def captions(words, max_words=6, max_chars=34):
    cues, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        if len(cur) >= max_words or len(text) >= max_chars or w["w"][-1:] in ".?!" or (w["w"].endswith(",") and len(cur) >= 3):
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    out = []
    for i, c in enumerate(cues):
        nxt = cues[i + 1][0]["s"] if i + 1 < len(cues) else c[-1]["e"] + 1.0
        out.append({"s": c[0]["s"], "e": min(nxt, c[-1]["e"] + 0.7), "t": " ".join(x["w"] for x in c)})
    return out


def vtt(caps, dest):
    def ts(t):
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
    lines = ["WEBVTT", ""]
    for c in caps:
        lines += [f"{ts(c['s'])} --> {ts(c['e'])}", c["t"], ""]
    Path(dest).write_text("\n".join(lines))


def timeline(proj):
    proj, work, e = paths(proj)
    words = load(work / "words.json")
    dur = sum(b - a for a, b in load(work / "segments.json"))
    g = load(proj / "graphics.json")
    resolved = []
    for item in g["items"]:
        r = dict(item)
        if "at" in item:
            r["t0"] = find(words, item["at"])[0] + item.get("lead", 0.0)
        else:
            r["t0"] = item.get("t0", 0.0) if item.get("t0", 0.0) >= 0 else dur + item["t0"]
        if "until" in item:
            r["t1"] = find(words, item["until"], after=r["t0"])[0] + item.get("tail", 0.0)
        elif "hold" in item:
            r["t1"] = r["t0"] + item["hold"]
        else:
            r["t1"] = dur
        for k, sub in enumerate(item.get("parts", [])):
            if "at" in sub:
                sub["t0"] = find(words, sub["at"], after=r["t0"] - 0.5)[0]
        resolved.append(r)
    caps = captions(words)
    vtt(caps, work / "captions.vtt")
    tl = {"dur": round(dur, 3), "w": W, "h": H, "fps": FPS, "items": resolved, "captions": caps, "style": g.get("style", {})}
    (work / "timeline.js").write_text("window.TL = " + json.dumps(tl, indent=1) + ";\n")
    for r in resolved:
        print(f"{r['t0']:6.2f}-{r['t1']:6.2f}  {r['type']:8s} {r.get('text', r.get('title', ''))[:50]}")
    print("timeline ->", work / "timeline.js", f"({len(caps)} captions)")


# ── render ────────────────────────────────────────────────────────────────
def film_html(proj):
    dst = proj / "film.html"
    if not dst.exists():
        shutil.copy(HERE / "film.html", dst)
    return dst


def layer_film(proj, layer):
    sys.path.insert(0, str(SKILL))
    import render

    class LayerFilm(render.Film):
        def __enter__(self):
            super().__enter__()
            self.page.goto((self.project / "film.html").as_uri() + f"?layer={layer}")
            self.page.evaluate("document.fonts.ready")
            self.page.wait_for_timeout(250)
            self.page.set_viewport_size({"width": self.w, "height": self.h})
            return self

        def shot(self, t):
            self.page.evaluate(f"window.seek({min(max(t, 0), self.dur - 1e-4):.6f})")
            if layer == "bg":
                return self.page.locator("#stage").screenshot(type="jpeg", quality=92, animations="disabled")
            return self.page.locator("#stage").screenshot(type="png", omit_background=True, animations="disabled")

    return LayerFilm(proj)


def render_layers(proj, only=None):
    proj, work, e = paths(proj)
    film_html(proj)
    dur = load(work / "segments.json")
    n = int(sum(b - a for a, b in dur) * FPS)
    for layer, step, ext in (("bg", e.get("bg_step", 2), "jpg"), ("fg", 1, "png")):
        if only and layer != only:
            continue
        d = work / layer
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        with layer_film(proj, layer) as f:
            for i in range(0, n, step):
                (d / f"{i // step:05d}.{ext}").write_bytes(f.shot(i / FPS))
                if i % 300 == 0:
                    print(f"{layer} {i}/{n}", flush=True)
            if f.errors:
                raise SystemExit(f"{len(f.errors)} page error(s) rendering {layer}")
    print("layers ->", work / "bg", work / "fg")


def stills(proj, times):
    proj, work, e = paths(proj)
    film_html(proj)
    for layer in ("bg", "fg"):
        with layer_film(proj, layer) as f:
            for t in times:
                (proj / "review" / f"{layer}-{t:06.2f}.png").write_bytes(f.shot(t))
    print("stills ->", proj / "review")


# ── compose ───────────────────────────────────────────────────────────────
def plain(proj):
    """The cut without graphics: graded picture, optional soft vignette, -14 LUFS audio. Also a before/after still."""
    proj, work, e = paths(proj)
    out = Path(e["out_plain"]).expanduser()
    vig = e.get("vignette", "vignette=angle=0.22")
    vw = voice(proj)
    run(["ffmpeg", "-v", "error", "-y", "-i", work / "cut.mov", "-i", vw, "-map", "0:v", "-map", "1:a",
         "-vf", (vig + "," if vig else "") + "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
         "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-color_range", "tv", "-af", loudnorm_args(vw),
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out])
    # before (left) / after (right) at the same moment: raw frame through the same crop without the grade, vs the graded cut
    t = e.get("still_at", 12)
    segs = load(work / "segments.json")
    off, raw_t = 0.0, segs[0][0]
    for a, b in segs:
        if off + (b - a) >= t:
            raw_t = a + (t - off)
            break
        off += b - a
    cw, ch, cx, cy = e.get("crop", [W, H, 0, 0])
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{raw_t:.3f}", "-i", Path(e["raw"]).expanduser(), "-ss", f"{t:.3f}", "-i", out,
         "-filter_complex", f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale=960:540[a];"
         f"[1:v]scale=960:540[b];[a][b]hstack",
         "-frames:v", "1", "-q:v", "2", out.with_name(out.stem + "-before-after.jpg")])
    print("plain ->", out)


# Voice EQ for a lav/wireless mic that sounds muffled (DJI Mic Mini under a collar): less boxy low-mid,
# more presence and air. Override in edit.json "voice_eq" (a filter string), or "" to skip.
VOICE_EQ = "equalizer=f=300:t=q:w=1:g=-3,equalizer=f=3500:t=q:w=1.2:g=4,highshelf=f=7000:g=4"


def voice(proj):
    """work/cut.wav -> work/voice.wav with the voice EQ; plain and compose master from this."""
    proj, work, e = paths(proj)
    eq = e.get("voice_eq", VOICE_EQ)
    run(["ffmpeg", "-v", "error", "-y", "-i", work / "cut.wav"] + (["-af", eq] if eq else []) + ["-c:a", "pcm_s24le", work / "voice.wav"])
    return work / "voice.wav"


def loudnorm_args(wav):
    """Two-pass loudnorm filter string for -14 LUFS integrated, -1.5 dB true peak."""
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(wav), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    j = json.loads(r[r.rindex("{"):r.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
            f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample=48000")


def compose(proj):
    proj, work, e = paths(proj)
    out = Path(e["out"]).expanduser()
    bg_step = e.get("bg_step", 2)
    pre = work / "composed_noaudio.mov"
    run(["ffmpeg", "-v", "error", "-y",
         "-framerate", f"{FPS / bg_step}", "-i", work / "bg" / "%05d.jpg",
         "-i", work / "cut.mov", "-i", work / "mask.mp4",
         "-framerate", str(FPS), "-i", work / "fg" / "%05d.png",
         "-filter_complex",
         f"[0:v]fps={FPS},format=rgb24[bg];[2:v]format=gray[m];[1:v]format=rgba[c];[c][m]alphamerge[p];"
         f"[bg][p]overlay=shortest=1:format=auto[b1];[b1][3:v]overlay=shortest=1:format=auto,"
         f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]",
         "-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "17",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", pre])
    vw = voice(proj)
    af = loudnorm_args(vw)
    run(["ffmpeg", "-v", "error", "-y", "-i", pre, "-i", vw, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-af", af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out])
    shutil.copy(work / "captions.vtt", out.with_suffix(".vtt"))
    run(["ffmpeg", "-v", "error", "-y", "-ss", str(e.get("still_at", 12)), "-i", out, "-frames:v", "1", "-q:v", "2",
         out.with_name(out.stem + "-still.jpg")])
    print("out ->", out)


def compose_overlay(proj):
    """Overlay transparent fg graphics + captions directly onto work/cut.mov (no matte or bg)."""
    proj, work, e = paths(proj)
    out = Path(e["out"]).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    pre = work / "composed_noaudio.mov"
    run(["ffmpeg", "-v", "error", "-y",
         "-i", work / "cut.mov",
         "-framerate", str(FPS), "-i", work / "fg" / "%05d.png",
         "-filter_complex",
         "[0:v][1:v]overlay=shortest=1:format=auto,"
         "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]",
         "-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "17",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", pre])
    vw = voice(proj)
    af = loudnorm_args(vw)
    run(["ffmpeg", "-v", "error", "-y", "-i", pre, "-i", vw, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-af", af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out])
    shutil.copy(work / "captions.vtt", out.with_suffix(".vtt"))
    run(["ffmpeg", "-v", "error", "-y", "-ss", str(e.get("still_at", 5)), "-i", out, "-frames:v", "1", "-q:v", "2",
         out.with_name(out.stem + "-still.jpg")])
    print("out ->", out)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    step, proj = sys.argv[1], sys.argv[2]
    if step == "stills":
        return stills(Path(proj).expanduser().resolve(), [float(x) for x in sys.argv[3:]])
    steps = {"transcribe": transcribe, "cut": cut, "words": words_step, "voice": voice, "matte": matte, "timeline": timeline,
             "render": render_layers, "render-fg": lambda p: render_layers(p, only="fg"),
             "compose": compose, "compose-overlay": compose_overlay, "plain": plain}
    if step == "all":
        for s in ("cut", "plain", "matte", "timeline", "render", "compose"):
            print(f"── {s}", flush=True)
            steps[s](proj)
    elif step == "overlay":
        for s in ("cut", "timeline", "render-fg", "compose-overlay"):
            print(f"── {s}", flush=True)
            steps[s](proj)
    else:
        steps[step](proj)


if __name__ == "__main__":
    main()
