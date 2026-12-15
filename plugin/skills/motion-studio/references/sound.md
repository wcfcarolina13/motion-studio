# Sound

Recorded or licensed audio only: never default to synthesized beeps or procedural jingles.

## Licences (recorded in `library/catalog.json` per asset)

- **Mixkit music** (Free License): social posts, YouTube, ads; not TV/radio broadcast, CDs/DVDs, games or music-only remixes. Editing a track under a film is fine. YouTube Content ID claims: forward to team@mixkit.co.
- **Mixkit SFX** (Free License): any video use, no attribution.
- **Kenney packs**: CC0.
- **Lumina** (game-audio library, "Lumina Open Game Audio License 1.0" over CC0 recordings): paid videos are fine, no credit line. Passing the sounds on as a set is not, and this repo is public, so no Lumina sound or recipe is ever committed. Rules in "Lumina" below.
- Downloads: `studio.py fetch` uses plain HTTP with a browser User-Agent. Chrome's ad blocker blocks assets.mixkit.co, so don't try to fetch through the browser. Pexels refuses non-browser downloads.

## Choosing the track

1. `studio.py search music <category>` (house, downtempo, hip-hop, corporate, cinematic…), then `fetch music <id>` for 3–4 candidates. Fetching measures each one.
2. Read the bar-loudness map from `measure`: an intro, a build, a drop (+6 dB or more), a groove, a breakdown (−8 dB or so), a return. Tracks that sit flat are hard to cut a story to.
3. Map the chain onto the sections: the problem over the sparse intro or build; the turn on the drop; the quiet or shaping part on the breakdown; the punchline on the return; the handoff on the ring-out.
4. **The film runs at the track's measured bpm.** Set `K.setup({bpm})` to the catalog value exactly (`library` prints it, e.g. 134.003); never time-stretch the song. The film's length is a whole number of bars.

`measure` corrects the downbeat automatically: product-film's `beats.py` found Cat Walk's grid perfectly but put the downbeat two beats early, and section changes happen on downbeats. It prints the shift; if it's non-zero on a track with a loose grid (spread over ~6 ms), confirm by ear before trusting it.

## sound.py

```python
m = A.Mix(Path(__file__).parent); b = m.b
m.music("mixkit-371", [(7, 10), (11, 15), (15, 21), (31, 33), (47, 49), (59, 61)])   # song bars → film bars, back to back
m.bed("mixkit-1213", [(b(7), b(13, 1.5), 1.0)], gain=0.55)                           # forest bed under the walk
m.put(A.asset("mixkit-1113"), b(0, 1), 0.5)                                           # a click on a tab, on its beat
steps = A.single_hits("mixkit-1230", "mixkit-1214")                                    # single footsteps from recordings
m.put(A.asset("impactSoft_heavy_003"), b(7) + 0.22, 0.7)                              # a lid shutting (Kenney)
m.master()                                                                             # two-pass loudnorm −14 LUFS / −1.5 dBTP
```

- `put` lands each clip's measured peak on the cue, so a sound is on the frame even when the file starts with silence.
- One sound per meaningful event, not every animation. Music gain ~0.8; cues 0.2–0.6; beds 0.4–0.6.
- The last ~1.4 s of the music fades (`m.music(..., fade_out=1.4)`) and `master()` fades the final 0.8 s, so the final card sits on a fade. End on a ring-out segment, or pass `fade_out=0` if the card needs full level.
- Every cue time reads the same constants as the picture (`b(bar, beat)` and the film's named times). Move a picture event and move its cue.
- Vary repeated sounds: cycle a list of footsteps or taps, jitter gain ±15%, alternate the pan.
- The sound palette is part of the ledger row: the next film uses different foley, not the same clicks.

## Long-form UI sounds

The channel owner's rule (2026-10-15): professional sounds only, free and cleared for commercial use, recorded or AI-generated. Record the licence in `catalog.json` for every clip; a clip without one doesn't ship.

`longform.py mix` places UI sounds from the timeline (longform.md, UI sounds). To replace a drawn kind with recordings: fetch 2–4 clips per kind (`studio.py fetch sfx <id>`; search words: buzz "phone vibration", ping "message notification" or "soft notification", pin "paper" or "pin board", thud "stamp" or "rubber stamp"), then add `"role": "<kind>"` to each clip's entry under `sfx` in `catalog.json`. Pick short single hits (under about 0.6 s, since the transient is searched for in the first 0.6 s), or cut them first. Mixkit can't be reached from the cloud container or the desktop app's shell; fetch on the owner's Mac through a Remote Control session and stage the files into the container.

Clips found elsewhere (Openverse, Freesound, a pack) come in as a staged folder: `<dir>/<kind>/<file>.wav` plus `manifest.json`, a list of {kind, file, source, upstream, title, creator, licence, licence_url, source_page, duration_s, attribution}, and optionally earshot's `ranking.json`. `studio.py import-sfx <dir>` copies them to `<library>/sfx/<source>/<kind>/` and catalogues each with its licence, creator, attribution and earshot score as a candidate for its kind (`"candidates": [<kind>]`; a file staged under two kinds is one entry with both). It refuses any licence marked NC, ND or SA, and any clip whose source or licence says it was generated in code (a synthesised beep is a drawn sound, which the owner ruled out). A candidate is not played until it has the role, so `studio.py audition` builds a page with every candidate per kind (publish it as a private artifact), the owner picks by ear, and `studio.py role <id> <kind>` (or `--clear`) records the pick. `--roles N` on import gives earshot's top N the role straight away as a provisional pick; earshot is a first pass, not a judge (it heard ping winners as a "success chime"). Mix cuts a recording to the time its kind may ring (`SFX_MAX` in longform.py: buzz 0.9 s, ping 1.2 s, pin 0.4 s, thud 0.8 s, whoosh 1.0 s) with a short fade, so a 3 s vibration loop plays as one buzz. The drama foley kinds have their own limits (gavel 3 s, glass-break and door 2 s, slap and paper-slap 0.8 s; the rest 1 to 3 s). Ambience kinds such as rain-glass and crowd-murmur are played as a segment's `bed`, looped and never cut (longform.md). There is no code-drawn fallback for any foley kind: a kind with no recorded clip stays silent. The audition page plays the whole file.

Every clip mix plays is written to `out/sounds_used.json`. `longform.py credits <film>` turns it into `out/credits.txt`, the attribution lines for every CC BY clip, for the video description. It stops on a used clip with no licence. CC0, Mixkit and Kenney need no line.

A clip with `"role": "whoosh"` plays at each chapter start by default (`--whoosh <id|file>` picks another, `--no-whoosh` turns it off). `pop` clips are catalogued but nothing in the timeline places them yet.

## Lumina, the second sound source

Approved by the owner on 2026-12-15, beside the existing library, never instead of it. For each sound, listen to the best library clip and the best Lumina clip against the picture and keep the better match; a Lumina clip gets no preference for being new.

1. **Recordings only.** Use a recipe only when it plays a credited CC0 recording and nothing a computer made. Many recipes add drawn layers (noise, tones, "contact" and "brush" hits), and those are the code-drawn sounds the owner ruled out.
2. **Stage and import.** Render the clip from your own copy of Lumina into a staged folder (above), with `"source": "lumina-sfx"`, `"recipe": "<id>"`, the version in `upstream`, and the licence. Then `studio.py import-sfx <dir> --lumina <your copy>` (or set `"lumina"` in `~/.motion-studio.json`). It reads each recipe and records in `catalog.json`, per clip, the recipe, what its layers are, and every recording's title, author, link and licence.
3. **Heed the warning.** A clip is `recorded`, `computer-made` or `unclassified`. The last two are imported with a `WARN`, get no role from `--roles`, and don't go in a film. `unclassified` means the check couldn't tell (an unknown helper, no copy of Lumina to read, a recording not credited as CC0), so it is a no until someone reads the recipe.

The check (`lumina.py`) reads the recipe's text against a short list of helpers read in v1.5.0, and calls everything else unclassified. Trade-offs: it turns away some good clips, and a later Lumina version could change a helper under the same name, so re-read the listed helpers when the version moves.

## The bed under the voice

A fixed bed gain hides how loud the music lands once it is ducked: tracks differ by ten decibels or more, and the ducking takes off a different amount under every voice. A bed at -25 dB measured about 28 LU under the voice and could not be heard on a phone without the voice hurting (the owner, 2026-11-08). So `longform.py mix` sets and checks the bed by the gap, in LU, between the voice stem's integrated loudness and the ducked bed stem's (ebur128, before the final mix; both stems are kept in `out/voice-stem.wav` and `out/bed-stem.wav`).

| Profile | Target | Noted outside | Used for |
|---|---|---|---|
| short | 16 LU | 14-18 | a 9x16 film, by default |
| long | 18 LU | 16-20 | everything else |

`--bed-profile short|long` overrides the choice; `--bed-gap LU` sets another target. With neither `--bed-db` nor `--bed-gap`, `mix` sets the bed's gain itself: it mixes once at -14.7 dB, measures, moves the gain by the difference, and mixes again. The ducking's gain reduction follows the voice (the sidechain key), not the bed, so the bed's loudness moves one for one with its gain and one correction lands within 0.3 LU. `--bed-db DB` fixes the gain instead and only checks it.

Whatever sets the gain, the mix stops, writes no `out/mix.wav` and deletes an old one, when:
- the bed sits more than 22 LU under the voice (it can't be heard);
- it sits less than 10 LU under (it fights the words);
- in the 1-4 kHz band, where consonants carry, it comes within 10 LU of the voice (12 dB/octave filters at each edge). Cut the bed there with `--bed-dip 3` (a 3 dB dip at 2.5 kHz, Q 1) rather than lowering the whole bed.

A gap inside the hard limits but outside the profile's range is printed as a note. Every mix with a bed writes `out/bed_check.json` (profile, target, gain, gaps, dip, problems, exemption).

A build already published keeps its old sound: `--bed-db <its old gain> --bed-exempt "<why>"` measures and records the bed but doesn't stop. The reason goes into `bed_check.json`.

Trade-offs:
- Integrated loudness is a whole-film average. A plan that changes tracks can still have one quiet or loud run, so listen at the track changes.
- The automatic level can raise a quiet track well above 0 dB of gain. The premix is float, so nothing clips before loudnorm, but a very quiet file is usually a poor master.
- A Short cut from its long film keeps the long film's mix and its 18 LU gap. `mix --remix` on the Short gives it its own 16 LU bed.
- The setting pass mixes the film twice, about 12 s on a 53 s film, mostly ebur128.
- The thresholds came from one owner's ears on phone playback.

## Encoding the delivered audio

`final` (long-form, Shorts, and `studio.py final`) encodes the mix to AAC, then decodes the result and measures its highest sample. A lossy encode can overshoot its source: ffmpeg's own AAC turned a toll-text mix that peaked at -2.5 dBFS into a +4.7 dBFS spike, which is an audible click (2026-10-23). The track must decode at -1 dBFS or lower, which also leaves room for YouTube's own re-encode. Encodes are tried in order until one passes: 192k; 256k; 256k behind a peak limiter at -2 dBFS, run on 4x-oversampled audio so it catches peaks between samples; and the same at -3 dBFS. Any attempt after the first is printed. If none passes, `final` stops. The encoder is AudioToolbox's `aac_at` where ffmpeg has it (macOS), because it held -2.3 dBTP on the mix that clicked; elsewhere it is ffmpeg's `aac`. Trade-offs: the limiter rungs shave the loudest transients by a decibel or two, and only on films that need them. The measurement sees what a player decodes, not what YouTube's re-encode will do.

Still open for long-form sound, in order: drama foley (slap, gavel, glass, door) for the K-drama channel; a sound for counters and bars landing; checking each sound's level against the bed so none masks a word; varied clips per film so one channel's films don't share every click.

## Where sounds came from so far

| Event | Asset |
|---|---|
| tab/mouse clicks | mixkit-1113, mixkit-2997, mixkit-1111 |
| key presses, typing, backspace | mixkit-2541, mixkit-2531, mixkit-2539 |
| forest bed, footsteps | mixkit-1213, mixkit-1230, mixkit-1214 |
| whooshes | mixkit-1490, mixkit-1489 |
| siren, horn, crowd | mixkit-1652, mixkit-1654, mixkit-3022 |
| soft/wood/heavy impacts | Kenney impact-sounds (impactSoft_*, impactWood_*) |
