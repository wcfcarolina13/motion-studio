---
name: motion-studio
description: Make motion-graphics films in code, from short reels, promos, article trailers and launch films to long narrated YouTube explainers with rigged human figures, with a live scrub-and-annotate preview, licensed music cut to the beat, recorded foley, and a blind-read gate that proves the film still makes its source's point. Use whenever the user wants to turn an article, essay, newsletter or Substack post, inbox or notes digest, idea, product or brand into an animated video, reel, short, teaser, trailer or motion graphic; when they ask to preview, iterate on, re-time, re-score, review or fix a film made this way; or say things like "make this into a video", "animate this", "motion design", "storyboard this", "Remotion-style video", "make a YouTube explainer", "narrated video", "upload to YouTube". Not for editing camera footage or screen recordings.
---

# motion-studio

Films are one HTML file where every style is a pure function of time (`window.seek(t)`), rendered frame by frame in headless Chrome and encoded with ffmpeg. The skill adds the craft around that: a thesis contract, music measured and cut on bars, recorded sound on measured peaks, a live preview the user can annotate, and a blind read before anything ships.

## Non-negotiables (each one cost a film to learn)

- **The source's point survives.** Write the thesis and its argument chain at the top of the storyboard; every cut answers to it. One film was beautiful and had lost its article's argument through cuts that were each reasonable alone.
- **The blind read is the ship gate.** A reader who never saw the source states the thesis from stills and on-screen text. If it doesn't match the contract, the film isn't done.
- **Recorded, licensed sound only.** A real track cut on its bars, real foley on measured peaks. No synthesized beeps.
- **Variety by construction.** Read the film ledger first; don't reuse the previous film's signature move, track or sound palette.
- **Every frame is a pure function of t.** No CSS transitions, timers or state between frames; that is what makes stills, motion blur and scrubbing possible.

## Setup

`S=${CLAUDE_SKILL_DIR}/scripts/studio.py`. Run `python3 $S config` first: it prints the films folder, audio library, ledger and house-notes paths from `~/.motion-studio.json` (and creates the ledger if missing). **If a house-notes file exists, read it before anything else**: it carries the owner's style, standing rules, gates, and which models play reviewer. Needs Python 3.10+ with `playwright numpy scipy`, Google Chrome, and ffmpeg.

## Commands

| Step | Command |
|---|---|
| scaffold | `python3 $S new <slug> [--format 4x5\|9x16\|16x9] --bpm <exact catalog bpm> --bars <n> --title "..."` |
| stills | `python3 $S stills <film> --bars` (one per bar, at 0.72 of it) or `python3 $S stills <film> 12.4 12.45 12.5` |
| preview | `python3 $S serve <film> --launch`, then the Browser pane's `preview_start` with name `motion-studio` |
| notes | `python3 $S notes <film>` · mark one in progress: `--ack 3 --reply "redrawing"` · `--audit` |
| release | `python3 $S release <film> v4 --plan review/release-v4.json` (snapshot, close the notes it fixed, print the change list) |
| music | `python3 $S library` (bpm, duration, sections) · `search music house` · `fetch music <id>` (also measures) · `measure mixkit-<id>` |
| sfx | `python3 $S search sfx footsteps` · `fetch sfx <id>` · `fetch kenney impact-sounds` |
| sound | edit the film's `sound.py`, then `python3 $S mix <film>` |
| renders | `python3 $S draft <film>` (half-res, fast) · `python3 $S final <film>` (motion blur, muxes the mix, runs verify) |
| checks | `python3 $S verify <film>` · `python3 $S blindpack <film>` (`--redo` rebuilds the latest round if no reader has seen it) |

## Workflow

1. **Config, house notes, ledger, source.** Read the source in full (fetch articles; read every inbox item) and save it under the film's `sources/`.
2. **Contract.** Fill the top of `storyboard.md`: thesis, argument chain, screen/time budget, "about X, not Y". → `references/contract-and-story.md`
3. **Three variants, pick one.** Beat sheets for three different structures; pick and say why in one line (ask the user only if they're steering live). For each act, sketch three to five visual ideas before writing shot prompts; list every place the work happens and give each a shot; build object sheets and the `"sizes"` sheet for recurring people and props; add a breakdown segment when the story turns on how something is built (the `cutaway` scene draws it to scale). → `references/picture-truth.md`
4. **Music first.** `library`/`search`/`fetch`; choose a track whose sections fit the chain (drop on the turn, breakdown under the quiet part, return on the punchline). The film runs at the track's catalog bpm, exactly (e.g. 129.999). → `references/sound.md`
5. **Scaffold and build.** `new`, then `film.html` with the kit: one `K.scene()` per chain step, captions from the source's own words, in-scene text registered with `K.label()`. → `references/motion-vocabulary.md`, `references/formats.md`
6. **Stills before motion.** `stills --bars`, look; then 0.05 s stills around every transition. For generated stills: `longform.py scale` (proportions against the size sheet), the garbled-text check, and the lighting check. Fix before rendering anything long. → `references/review.md`
7. **Preview with the user.** `serve --launch` + `preview_start`. They scrub, step frame by frame, play with sound, drag on the frame to circle what's wrong and pin a note. Every note saves a still of its exact frame (`review/notes/note-<id>.png`, the circle drawn on it); `notes` prints the path. Open each still before fixing, so the fix lands on that frame and that element.
   **Notes and versions, every film** (owner, 2026-12-05: "deal with the notes cleanly"; 22 fixed notes were still open). He reviews only a frozen snapshot, so his page never changes under him; all fixes happen in the working copy. Work it like this:
   - When he writes notes, mark each one you start with `notes --ack <id> --reply "<what you're doing>"`, so the dashboard shows it in progress.
   - Every cut he is sent is a version, v1, v2 and up, made with `release`. Never point him at a cut any other way. The plan file lists `"changes"` (what changed, in his words, one line each), `"fixed"` (`{"<note id>": "one line on what changed"}`), and `"kept"` (`{"<note id>": "why it is still open, or what's next"}`).
   - `release` refuses, changing nothing, while any open note is missing from `fixed` or `kept`. Otherwise it makes the snapshot and closes every fixed note on the dashboard with its reply ("v4: slowed the push to 0.7x"), so "hide done" clears them. It marks kept notes in progress with why, writes `review/versions.json` and the ledger `review/notes-ledger.md` (one row per note: status, the version that closed it, the reply), and prints the change list.
   - Announce "vN is ready" with that change list. He loads it with R, and the dashboard header names the version.
   - `notes --audit` fails if a note from before the last release is open and that release didn't keep it.
   - `--resolve` remains for a single note closed outside a release. Don't use it to close fixes that ship in a version; the release closes those.
   **Takes and section locks (long-form).** When a panel has several takes, the owner picks one in the dashboard and locks sections there; agents never pick or lock. Send him the dashboard link (`serve <film> --lan` for his phone) with every batch. See `references/longform.md` "Review dashboard".
   **Reviewing a rendered cut** (an MP4, not a code film): wrap it in a `film.html` whose `#stage` is the muted `<video>`, with `seek(t)` plus `play(t, rate)`, `pause()` and `time()`. The preview then plays it natively and only corrects drift; with `seek` alone it seeks every frame, which freezes on H.264's sparse keyframes.
   **Preview first, render on the owner's word.** After a fix, the proof is the hot-reloaded preview (and a `stills` frame when the user isn't watching). Don't run `draft`, `final` or `longform.py render` after each fix; render when the owner says to, or once at step 9 when the notes are all closed.
8. **Sound.** Write `sound.py` (music segments, beds, cues on the picture's events), then `mix`.
9. **Draft, then final.** `draft` and read its per-beat contact sheet; `final` must pass verify.
10. **Blind read.** `blindpack`, dispatch one or two fresh readers who see only the packet, compare their thesis to the contract, fix what they couldn't read, repeat with a new packet and new readers. → `references/panel.md`
11. **Panel on request** (or a first cut of a new kind of film): a motion-design reviewer, a creative-director reviewer and an advisor. → `references/panel.md`
   **Spoken line edit, always, before voicing** (Bradley's films; his ask, 2026-11-25): run the `spoken-line-edit` skill on the narration before `lines` hands it to any voice (on the Mac: `~/pontus/vault/copilot/skills/spoken-line-edit/SKILL.md`; it applies the "Spoken scripts (narration)" section of *Writing Rules - AI Tells*). Order: line edit, then the claim audit again on every line the edit changed (an edit that rewords a claim can change what it says), then the AI-tells check below, then `lines`. Off the Mac, apply that section's rules by hand. The rules live in the vault, not here.
   **AI-tells check on the words, always** (Bradley's films): before voicing narration or locking on-screen text, write them to a text file and run `/usr/bin/python3 ~/pontus/vault/copilot/skills/ai-tells-check/scripts/check_tells.py words.txt --register essay` (on the Mac; it is deterministic and costs no model calls). Fix HARD hits before `lines` records any voice. Off the Mac, check the words against the rules block in *Writing Rules - AI Tells* in the Notion Content Mirror. Rules live in the Pontus vault, not here.
   **Substance and stance before voice, enforced** (2026-12-05, from a re-read of YouTube's monetization policy 1311392: a series format is fine, each video needs its own storyline, focus or concept). script.json `"substance"` holds `"new"` (one sentence: what this episode adds that the channel's last three didn't; policy.json's M1 asks the same at upload), `"same_outcome": false` (M2), `"stance"` (the one position the episode takes), `"stance_by"` (who signed the stance off: the owner, set only on his word) and `"crowd_attributed": true` (every opinion from forums, comments or surveys is quoted and named in the narration, never said as ours). `lines` refuses to hand over narration until all five are there and `"new"` differs from every film beside this one. A Short cut from an episode (`"short_of"`) carries its episode's answers.
   **Engine tell lint, enforced** (owner, 2026-11-29, on "his own books, published by Jobber": "make sure it's always penalized for using this in any text we plan to display anywhere"): `scripts/tells.py` fails the tacked-on clause "[Noun], [past participle] by [Noun]" and its family (", which was published by", ", founded in 1998", ", a company based in Ohio"). `lines` refuses narration with a hit, `check` stops (render waits) on a hit in the narration, the title or any text the page draws, and `youtube.py upload` refuses one in the title, description or English localizations. Rewrite the sentence rather than swapping the verb; a quotation or name that must stay goes in script.json `"allow_tells"` (upload: `--allow-tell`). `tells.py FILE` runs it on any other text (Shorts captions, community posts, thumbnails).
   **No callout boxes** (owner, 2026-11-30, lawn care round 6): new films have `"callouts": false` in engine.json, so `timeline` and `check` refuse panel callout cards; every figure is lettered onto a prop the still draws, with a panel screen. A still without the prop gets an edit that redraws the whole frame with it, or a new still; never a `"paste"` (references/styles/cel.md, Blank props). **Pasted states are for small changes to what is already drawn** (a light on, a figure changed, a door ajar), never for adding an object or redrawing an area: a paste whose change runs past its box cuts the object off, and one that redraws most of its box lands as a visible patch, and `codex_stills` marks both as PROBLEM in review.tsv (federal v3, 2026-12-05: seams, a copy-paste look, and caps, booklets and gloves cut off at the box). The raw edit is kept at `edits/<id>.png`, so a paste can be redone with `alt_paste.py` without a new Codex call. Lettering and the camera carry across states of one board by themselves (`timeline` boards).
12. **Packaging (titles, cover, first second, publish time)**: the growth specialist seat, before boards, before upload and 48 hours after publish. → `references/growth.md`
13. **Deliver.** Send the final file to the user; append the ledger row; record "as built" and the blind-read verdicts in the storyboard. Don't post or publish anything: that's the user's call.

## Long-form narrated films (YouTube explainers)

When the film is narrated and longer than about a minute, use `scripts/longform.py` instead of `studio.py new`: the narration sets the clock, scenes are built from `script.json` segments, beats land on spoken words, figures act scenes out, music is picked per chapter mood, and `check` measures dead air before anyone watches. The workflow, script format and scene types are in `references/longform.md`; figures in `references/figures.md`; the critic pass in `references/critic.md`. `longform.py share` builds a streaming page for sending a draft as a private artifact link. Drafts are voiced with free, commercially licensed engines (Kokoro locally, or an open model on Colab); a paid voice only reads the final cut after the owner signs off the last animation pass (longform.md). Colab jobs follow `references/colab.md`. Uploads go through `scripts/youtube.py` and default to private; never publish publicly without the user's explicit go-ahead. The order from locked script to public video (gates before the full render, upload, the Advanced-features check, publishing the episode and its Short in one sitting, the Studio-only steps, the 48-hour review) is in `references/publish.md`. Word timing needs an aligner, and render refuses estimated times. On the Mac use `pipx install mlx-whisper`; elsewhere use `pip install faster-whisper`, with `pip install pocketsphinx` as the fallback. See longform.md, `align`.

For the 2.5D look (code-drawn paper cutouts acting in a toon-lit 3D set, a camera cutting on the words), a `set3d` segment builds the set from primitives and shoots it in the page; design sheet first, contact sheet before render. → `references/set3d.md`

For openers, places and story scenes there is a second paper look: a `papercraft` segment stands printed-card people, houses and props on a paper ground under a macro lens, with pop-ups, walks, pointing and text timed to the words. Scenes led by characters stay in `set3d`. → `references/papercraft.md`

For a story told on a map (a war, a voyage, a trade route), a `map` segment flies a camera across an engraved paper map with collage pieces pinned to places: `scripts/mapart.py` builds the map and the cut-outs, `scripts/mapscene.js` draws it. → `references/maps.md`

For the old hand-inked cartoon look (vertical Shorts or long-form), `references/styles/cel.md` is the style bible: the prompt block, cast and acting rules, sharp frames by default (the `"finish": "cel"` print pass only on request), `"chunk"` captions, and blank props the engine letters. `references/styles/README.md` lists every built style and the ones studied but not built yet.

For pixel-art films, props that turn (a bin, a stall, a van) are sprite stacks: four flat drawings carved into layers by `scripts/stack.py carve`, drawn on a canvas by `scripts/stack.js`. Look at the check sheet it writes before using a strip. → `references/sprite-stacks.md`

To pick topics, `scripts/trends.py` finds TikTok and YouTube videos that broke out against their own creator's median views, from free sources only. It picks topics; it never downloads footage. → `references/trends.md`

## Where things live

- The skill (read-only once installed): `scripts/` (studio.py, kit.js, figure.js, closeup.js, mapart.py + mapscene.js, stack.py + stack.js, render.py, verify.py, preview.py + preview.html, review_state.py, audio.py, beats.py, longform.py, panelqa.py, gemini.py, align.py, youtube.py, policycheck.py, trends.py), `assets/templates/`, `references/` (+ `references/prompts/`).
- Shared data (paths from `config`): the audio library with `catalog.json`, the film ledger, optional house notes.
- One folder per film: `film.html`, `kit.js` and `audio.py` (vendored copies, so films never break on a skill update), `storyboard.md`, `sound.py`, `sources/`, `review/`, `out/`, `notes.json`.

## Bank what works (owner's standing rule, 2026-11-24)

When a change proves out in a run (a faster route, a better default, a fix that held), fold it into this skill at once, unasked: the reference page that owns it, the engine default, or a check. Then tell the owner in one line. A lesson left in a thread or a log is lost to the next film. Also look for work that can run in parallel (two Colab lanes, the Mac alongside Colab, independent reviews) before running steps one after another.

## Working with the owner (2026-11-27)

- Every choice goes to him as a click card (a decision card with 2 to 4 options), recommended option first, never as a question buried in prose.
- His call line (the soft invitation for business owners to book a call) is standing house material, kept in the studio's house file (`_studio/house.md` on the Mac). Reuse it as written in every episode that has a call; don't rewrite it per film.

## Dead space gets the facts (owner's house rule, 2026-11-27)

One figure per shot (picture-truth.md rule 17, the owner's pick 2026-12-05): a shot gets at most one key figure, a money amount or a date the picture can't show. Counts become the picture (seven bids are seven trucks), and explanatory labels come off. `check` and `deadspace` follow this by default (`"figures": "one"`); `"figures": "all"` brings back every spoken number. When a still has quiet room and the voice says a key figure, a quote or a named source, put it in the shot (longform.md). Run `longform.py deadspace <film>` after `timeline` and paste its suggestions. `check` flags any beat that still has room and an unshown fact; a beat opts out only with `"deadspace": "<why>"`. Numbers that belong on a screen in the picture go on the screen (`screen`), not in a card. Callouts are lettered into the picture by default (`"style": "ink"`), because boxed cards read to him as "plastered-on". Point one at what it's about with `"point"`. `"style": "collage"` in script.json puts the whole film in the map's collage look: paper tags slapped on at the word, marker ink and a paint sweep on stills (`data.ink`), a ledger HUD, a FIG card on charts (longform.md, "Collage style"). For costs, use napkin math: price tags tied to objects (`"kind": "price"`), a running `"tally"` that adds a line per cost on its word, and `"cash": true` items that tick the cash card. Beat sync: `check` flags narration over 4 s with nothing new landing on a word, and reveals not on their words. `longform.py pace <film> --apply` cues the ones it can match.

## Intros (owner's rule, 2026-11-27)

From his study of a YouTube strategist's intro system. A long-form intro:
- Runs 45 s at most.
- Starts from the plot promise. Write the title and thumbnail first, and make the intro deliver on what they promise.
- Passes a mute test: the first 5 s confirm the subject with the sound off, through the pictures alone.
- Keeps context to the minimum the promise needs. The rest goes to the first chapter.
- Opens 1 to 3 curiosity gaps: a contradiction, a spoken question, an interruption or a tease.
- Stacks 2 or more of the channel's levers: data rigour, craft, tone or proof.
- Front-loads the best pictures, with flashes of animations that come later.

Script it as a T-sheet before boards, one row per line with an audio column and a visual column. `longform.py tsheet <film>` writes `review/intro-tsheet.md` from script.json. `check` enforces two of these rules:
- the intro's length: the segments marked `"intro": true`, else the first chapter;
- the mute test: a picture scene in the first 5 s, plus script.json's `"subject"` named on screen or in that segment's `"shows"` line. It also writes `review/mute-0-5s.jpg` for a stranger's read.

The other rules are judgement and stay with the writer and the creative-director review. Details: longform.md, Intro.

## When something breaks

`references/review.md` lists every trap hit so far (shell globbing, literal characters, clipped descenders, captions too wide, a preview that won't launch from an unattended session, and more). Check it before debugging from scratch.

## Related studio skills
- `ambient-tv-studio`: 3D/2.5D Blender ambient TV worlds
- `ambient-soundbar-audio`: soundbar-safe CC0 mastering & QA
- `creative-council`: parallel multi-chair pre-render review
