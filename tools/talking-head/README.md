# talking-head

Turns a raw webcam take into a finished talking-head video: cut, graded, the plain wall replaced by a
slow animated background, graphics timed to the words, and captions at the bottom. Everything runs
locally (Whisper on Apple Silicon, Apple Vision for the person matte, headless Chrome for the layers,
ffmpeg for the rest). It uses the skill's `render.py` for the headless Chrome layers and changes nothing
in the skill. Needs macOS (Vision, `swiftc`), `ffmpeg`, `mlx_whisper` and Playwright with Chrome.

## Rerun on a new take

```bash
P=~/videos/my-take          # project folder: edit.json + graphics.json (see below); keep it outside this repo
T=path/to/motion-studio/tools/talking-head
# 1. point edit.json at the new take: "raw", and reset "start"/"end"/"remove"/"insert"
python3 $T/th.py transcribe $P      # read work/words_raw.txt
# 2. decide the cut (manual, see below), save edit.json
python3 $T/th.py all $P             # cut, plain, matte, timeline, render, compose
```

`all` takes about 15 minutes for a 90-second take on the M2 Pro. Each step can be run on its own:
`cut`, `words`, `plain`, `matte`, `timeline`, `render`, `render-fg`, `compose`, `compose-overlay`, and `stills <t> <t>` for a quick look at the layers.

For OBS screen-capture + webcam PiP recordings (where replacing the background would cut out the screen), use `th.py overlay $P` with `"crop": false` and `"grade": false` in `edit.json`: it skips `matte` and `bg`, renders transparent `fg` graphics + captions directly over `cut.mov`, and normalizes audio to −14 LUFS.

## The manual decisions (edit.json)

| Key | What to decide |
|---|---|
| `raw`, `out`, `out_plain` | the take, the finished video, the graded cut without graphics |
| `start`, `end` | first and last word, in raw-take seconds (look at `work/words_raw.txt`) |
| `remove` | `[from, to, "why"]` for restarts and misreads; keep the corrected reading |
| `insert` | words Whisper smoothed away at a removed slip, so captions stay right |
| `spelling` | caption fixes, e.g. `"weak,": "week,"` |
| `pause_max`, `keep_pause` | pauses longer than 0.5 s shrink to a 0.2 s breath (automatic) |
| `crop` | `[w, h, x, y]` punch-in, at most ~10%; `[1920,1080,0,0]` for none |
| `grade` | override any of the named grade steps (denoise, white_balance, curve, saturation, sharpen), or `false` |
| `vignette` | soft vignette on the plain cut only |

Finding slips: Whisper smooths over misreads. Read `words_raw.txt` for words with odd timing (one word
lasting over a second, or a word with zero length), then re-transcribe that spot alone. `transcribe`
already uses a verbatim-style prompt. Zero-length words are dropped automatically: they are words
Whisper invented to fill a gap.

## Graphics (graphics.json)

Each item is anchored to words the speaker says, so it moves with the cut when the take changes:
`"at": "First, I map"`, `"until": "And importantly"`. If a phrase isn't found, `timeline` says
which one; check `work/words.json` for how Whisper wrote it. Types: `namestrip`, `chips` (stacked
cards, each with its own `at`), `steps` (numbered cards, the current one outlined), `stat` (number
that counts up), `endcard` (`"t0": -6` = six seconds before the end), `image` (added 2026-11-29: a diagram or screenshot shown large and centred over the person; `src` relative to the project folder, optional `kick`, `width`, `top`; keep the bottom ~180 px clear for captions). Wording rules: only claims you
can back, and say "estimated" for estimates.

## Look

`film.html` (copied into the project on first run; edit the copy to restyle one project): near-black panels, warm ink, orange `#e8772e`, Helvetica Neue,
letter-spaced kickers. The background is a light warm-grey grid drifting slowly with ghost record
tables in the margins, rows flipping from Stale to Fixed. It's kept light so the matte's edges (the wall was
white) don't show a halo.

## Files

- `th.py`: the pipeline
- `matte.swift` → `matte`: Vision person segmentation, gray frames on stdout (compiled on first use, git-ignored)
- `film.html`: the layer template (`?layer=bg` opaque, `?layer=fg` transparent)
