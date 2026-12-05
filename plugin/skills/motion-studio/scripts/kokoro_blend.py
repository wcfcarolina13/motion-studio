"""Kokoro voice blends: a channel's own draft voice, mixed from Kokoro's stock voices.

Every film voiced with the same stock Kokoro voice sounds like every other channel that uses it. A blend is a weighted
average of two or three stock voicepacks (Kokoro's voices are style vectors, so their average is a new voice of the
same model, Apache-2.0 like the rest). It is the draft voice only: the paid clone still reads the final cut after the
owner signs off the animation (longform.md, "Paid voices wait").

A blend is written as a voice name, so it records and checks like any other (longform.py `voiced`, `timeline`):

  "am_michael:60+bm_george:40"      weights in percent, summing to 100; one name alone is the stock voice

A channel's draft voice lives in ~/.motion-studio.json, kept off the public repo:

  {"draft_voices": {"<show>": {"engine": "kokoro", "pack": "v1.0", "name": "am_michael:60+bm_george:40", "speed": 1.0}}}

and a film picks it with script.json "show": "<show>" (its own "voice" still wins).

  python3 kokoro_blend.py check "am_michael:60+bm_george:40"           parse and normalise a blend
  python3 kokoro_blend.py audition "<blend>" [...] --text "..." [-o DIR] one WAV per blend, to pick by ear
  python3 kokoro_blend.py say <film> [ids...]                          voice the film's missing clips (narration/<id>.mp3)

`audition` and `say` need the kokoro package (pip install kokoro soundfile) and its weights, which come from Hugging
Face, so they run on the Mac or Colab, not in the cloud container. Run `longform.py voiced <film>` after `say`.

Trade-offs: a blend of voices with different accents ("a" American, "b" British) is read with the first voice's
pronunciation rules, so `check` warns on it; a blend is a new voice nobody has heard, so each channel's is picked by
ear from auditions, never set by default; and the blend math (a weighted sum of the packs) is checked here on stand-in
arrays, while the call into Kokoro itself was written against its KPipeline API without a run in this container.
"""
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"[a-z]{2}_[a-z0-9]+")


def parse(name):
    """[(voice, weight 0..1)] from "am_michael:60+bm_george:40" or a stock name. Raises ValueError on a bad blend."""
    parts = str(name).strip().split("+")
    if len(parts) == 1 and ":" not in parts[0]:
        if not NAME.fullmatch(parts[0]):
            raise ValueError(f"{name!r} is not a Kokoro voice name (like am_michael)")
        return [(parts[0], 1.0)]
    out = []
    for p in parts:
        m = re.fullmatch(r"\s*([a-z]{2}_[a-z0-9]+)\s*:\s*(\d+(?:\.\d+)?)\s*", p)
        if not m:
            raise ValueError(f"{p!r} in {name!r}: write each part as voice:percent (am_michael:60)")
        out.append((m.group(1), float(m.group(2))))
    if len({v for v, _ in out}) != len(out):
        raise ValueError(f"{name!r} names a voice twice")
    if any(w <= 0 for _, w in out):
        raise ValueError(f"{name!r}: every weight must be above 0")
    total = sum(w for _, w in out)
    if abs(total - 100) > 0.5:
        raise ValueError(f"{name!r}: weights add to {total:g}, not 100")
    return [(v, w / 100) for v, w in out]


def normal(name):
    """The blend written one way (heaviest first, then by name; whole percents), so the same mix records the same."""
    parts = parse(name)
    if len(parts) == 1:
        return parts[0][0]
    parts = sorted(parts, key=lambda x: (-x[1], x[0]))
    return "+".join(f"{v}:{round(w * 100):d}" for v, w in parts)


def accents(name):
    """The language letters of the blend's voices ("a" American English, "b" British English, ...)."""
    return sorted({v[0] for v, _ in parse(name)})


def pack(name, load):
    """The blended voicepack: sum of weight * load(voice). `load` returns an array or tensor for one stock voice
    (KPipeline.load_single_voice)."""
    total = None
    for v, w in parse(name):
        x = load(v) * w
        total = x if total is None else total + x
    return total


def pipeline(name, pack_ver=None):
    from kokoro import KPipeline
    return KPipeline(lang_code=parse(name)[0][0][0])


def speak(pipe, name, text, speed=1.0):
    """24 kHz mono samples for one line in a blend (a stock name goes straight to Kokoro)."""
    import numpy as np
    voice = name if len(parse(name)) == 1 else pack(name, pipe.load_single_voice)
    chunks = [np.asarray(audio) for _, _, audio in pipe(text, voice=voice, speed=speed)]
    return np.concatenate(chunks) if chunks else np.zeros(0)


def _write(samples, dest):
    import subprocess
    import tempfile
    import soundfile as sf
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix == ".wav":
        sf.write(dest, samples, 24000); return
    with tempfile.NamedTemporaryFile(suffix=".wav") as t:
        sf.write(t.name, samples, 24000)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", t.name, "-b:a", "192k", str(dest)], check=True)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "check":
        for n in rest:
            print(f"{n} -> {normal(n)} ({', '.join(f'{v} {w:.0%}' for v, w in parse(n))}; accents {'/'.join(accents(n))})")
        return 0
    if cmd == "audition":
        text, out, names = "This is how this channel sounds when it reads a line about money.", Path("auditions"), []
        i = 0
        while i < len(rest):
            if rest[i] == "--text":
                text = rest[i + 1]; i += 2
            elif rest[i] == "-o":
                out = Path(rest[i + 1]); i += 2
            else:
                names.append(rest[i]); i += 1
        for n in names:
            dest = out / (normal(n).replace(":", "-").replace("+", "_") + ".wav")
            _write(speak(pipeline(n), n, text), dest)
            print(dest)
        return 0
    if cmd == "say":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import longform
        film = Path(rest[0]).resolve()
        ids = set(rest[1:])
        sc = longform.load_script(film)
        pipes = {}
        for s, text in longform.spoken_lines(sc):
            if ids and s["id"] not in ids:
                continue
            clip = film / "narration" / f"{s['id']}.mp3"
            if clip.exists() and not ids:
                continue
            v = longform.voice_for(sc, s)
            if v["engine"] != "kokoro":
                raise SystemExit(f"{s['id']}: its voice is {v['engine']}, not kokoro")
            key = parse(v["name"])[0][0][0]
            pipes.setdefault(key, pipeline(v["name"]))
            _write(speak(pipes[key], v["name"], text, float(v["speed"])), clip)
            print(clip)
        print(f"now run: longform.py voiced {film}")
        return 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
