# Cel style: an old hand-inked cartoon

The cel look is a vertical Short (or a long-form film) drawn like a 1940s–50s hand-inked cartoon cel and printed on film. It was set up in the cel style test (2026-11-27 to 2026-11-28) from frames of a reference video, described here in our own words. It is a style only: every film brings its own cast, palette and sets, and nothing is taken from the reference's characters.

## Formats and fit

| Format | Status | Notes |
|---|---|---|
| Long-form 16:9 | Made (porta-potty, an upload candidate) and boarded (lawn care) | Room for a lead and an antagonist in one frame, wide sets and props side by side. |
| Short 9:16 | Made: porta-potty Shorts cut from the long-form, redrawn as native portrait stills | `"aspect": "portrait"`. Faces, hands and writing areas stay above the bottom 20%. |
| Feed 4:5 | Untested | |

It fits money stories about people who work with their hands: a sympathetic lead, one caricatured antagonist, and a drawn prop for every number. It is weak for topics with nothing physical to draw. Which stream uses it, and how it sits beside the other styles: `README.md`, "Which style for which format".

## Specimens

Our own frames, from the porta-potty episode, which is the closest we have come to the look so far.

| 16:9 long-form | 9:16 Short |
|---|---|
| ![cel 16:9](images/cel/sample-16x9-longform.jpg) | ![cel 9:16](images/cel/sample-9x16-short.jpg) |

| The antagonist's sheet | The lead's sheet |
|---|---|
| ![antagonist](images/cel/cast-sheet-antagonist.jpg) | ![lead](images/cel/cast-sheet-lead.jpg) |

![The test Short's palette](images/cel/palette-strip.jpg)

What drift looks like (lawn care b015, 2026-11-29): a smiling, round-faced lead, flat midday light, saturated green and a big blank tag. Nothing is wrong in the drawing, but the edge is gone. See "Drift and the origin" below.

![drift](images/cel/drift-lawn-b015.jpg)

## Turn it on

| Where | Setting | What it does |
|---|---|---|
| shots.json (codex_stills) | `"style"`: the prompt block below, with the film's palette | Every still is drawn in the look. |
| shots.json | `"aspect": "portrait"` | 1024x1536 from the model, cropped to 9:16 (references/colab.md). |
| shots.json | `"cast"` and `"props"` (file level) | The lead, the antagonist and the recurring things look the same in every still and every edit. |
| shots.json, per shot | `"write_on": ["the price tag"]` | The prompt asks for a clean, empty writing area on that prop (see Blank props). |
| script.json | no `"finish"` (the default) | Sharp frames. The owner chose sharp over the `"cel"` print pass after an A/B on Survive Year 1 (2026-11-28): "I prefer a sharp finish. Higher contrast is better for mobile." `"finish": "cel"` (softened ink with a pale rim, chroma off register, a slow mottle, bloom, warm lifted blacks, a vignette, grain on twos; references/longform.md, "Finish passes") stays available, but use it only when he asks for it. |
| script.json | `"captions": true, "caption_style": "chunk"` | 1 to 3 words at a time in Nunito Black, yellow with a dark outline, above the YouTube overlay zone. They go on after the finish, so they stay crisp. |

## Prompt block

This goes in the job's `"style"`. Swap the palette for the film's own five colours, and keep the rest.

> Old hand-inked cartoon cel look, vertical 9:16. Thin dip-pen ink lines in warm sepia-black that swell and taper to points, with a slight hand wobble; never thick, even sticker outlines. Flat colour fills, with no gradients on people. Locked palette for this film: [shadow colour] for shadows and night, one skin tone for every person, [cream] for paper and pale surfaces, [accent] as the accent, one red used sparingly. Skin gets one darker shade where something throws a shadow and one lighter shade where bone catches light. Texture is short ticks and dots, never long hatching: tick-mark stubble and pores, rows of dashes on knit and fur, grain ticks on wood, broken course lines on brick. Light is two flat tones split by hard diagonal edges. By day: pale blue sky, warm sunlit surfaces, blue-violet shadows. Indoors: one warm shaft from a window across a cool room. At night: lit surfaces go pink and shadows go to the shadow colour. One small sparkle glint on any metal or glass. Backgrounds behind a close-up are softly out of focus. Caricature, not anatomy: big heads, small features set close together in the middle. Each person has two hands with padded fingers and short nails that stop at the fingertip.

The test Short's palette was cobalt #2F4DB0 (shadows, night, the units), salmon #EE8A72 (every person's skin), cream #F2E4C4 (paper), ochre #B07A1E (accent) and red #C8402F (sparingly).

codex_stills already adds its own line against writing, letters, numbers and logos, so the block doesn't repeat it.

## Cast

Two people carry most films in this look. They go in the job's `"cast"`, written as what each one has, so the lead and the antagonist are never mixed up. Each shot names who is in it with `"char_in_frame"` (`[]` for nobody), and only those people are described in its prompt. An empty list asks for a picture with nobody in it. Sending the whole cast with every shot put both men into 14 of 41 lawn care stills meant to be empty or to hold one of them (2026-11-29). With a cast set, a shot that doesn't say who is in it, or whose words name someone its list leaves out, stops the run before any call. An edit keeps its base shot's people. Unnamed people (a laborer, a crew, an official's hands) go in the shot's `"extras"`, a list of short descriptions written into the prompt with no sheet; an empty `"char_in_frame"` with no `"extras"` told the model nobody was there, so federal shots meant to show a laborer or a crew came back empty (2026-12-05). A shot with `"char_in_frame": []`, no `"extras"` and people words in its prompt (crew, worker, hands, official) stops the run; `"extras": []` says nobody is meant. Extras are not held to one look across shots: a figure who must look the same twice belongs in the cast. Trade-off: a cast member drawn small in the background must be listed too, or the run describes nobody for them and they may come out as a stranger.

- **The lead** (the viewer's stand-in, "you"): sympathetic. Slight caricature only: a rounder head and slightly small features. Give them one signature item that reads at thumbnail size (a coloured cap, a jacket). The camera is always on their side, and they are never mocked.
- **The antagonist** (a caricature): every grotesque feature goes to them and never to the lead. That means a huge lumpy head with tiny features crowded in the middle, jowls, a smug grin and a signature item of their own (a hard hat tipped back, a gold ring).

## Acting

- Faces change from shot to shot. An open mouth is fully drawn: lip rim, dark inside, teeth one by one.
- Shock is big pale discs with pinprick pupils and the head thrown back. Smug is chin up and head cocked. Worry is brows raised in the middle.
- Every noun in the line gets a drawn prop: the truck, the pump, the envelope, the pile of invoices, the calendar, the cash.
- Fill the 9:16 frame and make subjects big. Nothing essential goes in the bottom 20%, where the captions and YouTube's overlay sit.

## Blank props: the model draws the paper, the engine writes the number

Image models garble writing, and the engine never uses theirs (picture-truth.md rule 9; "Generated text" in longform.md). In this look, though, a number reads best written on a thing in the picture: a price on a hang tag, a total on a receipt, a date on a calendar page, an amount on an envelope. A card pasted over the picture looks out of place. So:

1. **The still asks for the writing area.** List the props in the shot's `"write_on"`. The prompt then says each one "has a clean, empty writing area in plain paper or screen colour, turned enough toward the camera to read". It names what the prop has, never what it lacks (rule 14: "blank doors" lost their handles). Don't write "blank tag" or "no text on the receipt" in the prompt yourself.
2. **The panel letters it.** Give the panel a `"screen"` for each prop: a list when there are several. Each has the prop's writing area as a `quad` (four corners, 0..1 of the still, clockwise from top left) and the words as `lines` cued to their word with `"at"`. For paper, set `"bg": false` so the prop's own paper shows, `"ink"` to the film's ink colour, and `"font": "marker"` for a hand-written price (or `"elite"`, `"caslon"`, `"anton"` or `"nunito"`, the engine's OFL faces). The words sit in the prop's perspective, ride the camera, and land on their word.

```json
"data": {"image": "panels/s12.png",
         "screen": [{"quad": [[0.58, 0.31], [0.74, 0.29], [0.75, 0.40], [0.59, 0.42]], "bg": false, "ink": "#2a1710",
                     "font": "marker", "align": "center", "lines": [{"text": "$1,200", "at": "twelve"}]},
                    {"quad": [[0.12, 0.55], [0.30, 0.55], [0.30, 0.70], [0.12, 0.70]], "bg": false, "ink": "#2a1710",
                     "font": "elite", "lines": ["RENT", {"text": "$950/mo", "at": "nine"}]}]}
```

Set `"weight": "bold"` on every screen. Special Elite has one weight, and on a phone it reads thin without it (owner, note #63, 2026-11-28). In an A/B at phone size, Special Elite with the 4% stroke kept the typewriter look and stayed clean, while Courier Prime Bold was as legible but wider, so the same prop held it smaller. A line may take its own `"ink"` (`{"text": "-$400", "at": "lost", "ink": "#C8402F"}`), its own `"size"` (a big figure over a small caption on one cheque) and `"count"` (a total that ticks up on its word; references/longform.md, Panel screen). With `"pre": "blur"` on the screen (or one line), the writing sits on the prop as a soft blur until its word, then sharpens, so the prop is never empty while it is on screen (owner, 2026-11-28: "blur it before the reveal rather than it being blank").

3. **A blank prop only appears on the beat that writes on it.** A prop with `"pre": "blur"` is not blank, so this applies only to screens without it. A blank tag or empty calendar with nothing written on it fails review ("No idle placeholders", review.md). If the number isn't said in that beat, draw the prop without a writing area, or leave it out. On a flipbook panel, give each screen the `"frame"` it is drawn on, so the writing leaves with its drawing, and `"until": {"at": "word"}` when it should go sooner (references/longform.md, Flipbook panels). When the same prop carries the same words across several states of one drawing, give the screen every frame as a list, `"frame": [0, 1, 2]`: it is then one screen, so the lettering holds through each state cut instead of every copy fading in again (lawn care round 5, 2026-11-30).

4. **States of one drawing change one patch.** An altered state (a stain on the tag, a door opened) is an edit with `"edit_from"`, `"change"` and `"paste": [x0, y0, x1, y1]`, the box around the change as fractions of the frame. codex_stills keeps only what changed inside that box and lays it on the base still, so the prop and its quad stay exactly where they were and the lettering still sits on them (scripts/alt_paste.py; codex_stills.py docstring, "Altered states"). Only small changes to what is already drawn: keep the box the feather width clear of the change on each side, and never paste in a new object or a redrawn area. A change that runs past the box is cut off, and one that fills the box reads as a patch; codex_stills marks both PROBLEM (federal v3, 2026-12-05). Those are whole-frame edits or new stills. To keep a machine or prop the same across stills or films (the long-form's mower in a Short), give the edit `"refs": [{"image": "<shot id or PNG>", "what": "the zero-turn mower"}]`: each is attached after the base and the prompt takes only that thing from it (at most 4).

5. **No lettering without a drawn prop.** New films have panel callout cards off (references/longform.md, Panel callouts): a figure with no prop in the still to carry it means the still needs that prop, not a box beside it. Redraw or edit the still with the prop and its writing area, then letter it.

`pace` and `check` treat each screen line like any other reveal: a line with no `"at"` is reported, and `pace --apply` cues it to the word that says its number. `check` compares a number on a prop with the narration, the same as a callout.

## Drift and the origin (2026-11-30)

Bradley's note on the lawn care boards: we drifted from the origin and lost the edge. The look's origin is an X post by treyscalez (2026-11-26) that shares a prompt and a 102 s vertical film. On 2026-11-30 the Mac saved the post's text and video for study only, in `content-factory-intake/xpost-2026-11-26-cel-origin/`. The prompt carries no licence, so none of its text goes into the engine. Gemini 4 Neon compared 34 of its frames with the lawn stills (`experiments/survive-year-1-lawn/review/style-origin/out/analysis.md`, machine text). It scored the lawn stills at about 28% of the origin. Most of the drift traces to the lawn episode's own prompt lines, not to the image model:

- **No antagonist.** The lawn cast is two pleasant young men, so nothing asks for caricature. The porta-potty contractor (specimen above) carried the edge.
- **"A clear margin of background on all four sides".** This came from the edge-cut fixes. It pushed every shot wide and empty. The origin crops tight and shoots low.
- **"Round friendly face", "wide easy grin", "clean-shaven".** These took out the stubble ticks and the deadpan acting.
- **Flat midday light and saturated lawn greens.** The origin keeps a large share of each frame in deep blue-violet shadow, from a low sun, a single window shaft or one practical lamp at night.
- **Few people.** The origin puts a second character reacting, or a crowd, in many shots. The lawn boards rarely have more than one person.
- **Big blank tags as the subject of a shot.** The writing area should sit on a prop inside the action.

The grit restyle tested on 2026-11-29 (`review/style-grit/`) went the wrong way. It added dirt, sickness and bad teeth, and Bradley rejected it ("makes them look like meth addicts"). Edge is not dirt. It comes from caricature in the build and the face, hard low light with deep shadow, tight framing and deadpan acting.

**The restore block, picked for the next episode.** Neon's restore block is in `experiments/survive-year-1-lawn/review/style-origin/out/style-block.md`. It adds a dealer antagonist and a reaction character to the lawn cast. Bradley chose the look of its Codex redraw for the government contracts episode on 2026-12-04 ("I actually like the redraw Codex did"). The film's version, with the rules below applied, is `experiments/survive-year-1-federal/STYLE-origin-restore.md`. The lawn episode is not being redrawn. Once that episode's boards prove the block, it replaces the prompt block above, and this section keeps only the rules that held.

Trade-offs of the candidate:
- Muted greens and deep shadow lose some bright colour at thumbnail size.
- Dropping the margin rule brings back the risk of cut-off heads and tags. Each shot then needs its own safe-area line, and the edge check has to catch it.
- A grotesque antagonist needs a real role in the story. Adding one only for the look reads as forced.

Test results (2026-12-01, the same seven prompts in five models; sheets in `review/style-origin/sheets/`): ChatGPT images through Codex came closest to the origin. MOSS-Image was the best open model, but it drew garbled text on one prop. Nano Banana got the mood and kept generic faces. ERNIE-Image got the mood and slipped on details. GLM-Image was the weakest. Two lessons for prompts:
- Neon's prompts end in "ZERO text, letters, numbers", and GLM-Image drew the word ZERO. Say what the surface has ("a plain cream tag"), never a shouted negative (picture-truth.md rule 14).
- Without the margin rule, ChatGPT images cropped Andrew's head off the top of the frame twice, and every full-body view on the new cast sheets lost the top of the head. A shot whose figure acts needs "his whole head and cap inside the frame".

## What's enforced, and what isn't

- Enforced: codex_stills refuses a `"write_on"` that isn't a list of names. The cue checks cover screen lines. The finish and the chunk captions are validated by `timeline`.
- Not enforced: nothing checks that a still made with `"write_on"` gets a `screen` on its panel. That is a review item for now. Nothing checks either that the quad matches the drawn writing area: look at the `finish` stills (`longform.py finish <film> --at <s>`) at full size.
