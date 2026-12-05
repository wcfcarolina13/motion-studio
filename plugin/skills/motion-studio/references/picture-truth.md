# Picture truth: scale, objects, light, places

These are the owner's rules from a review of a long-form explainer's stills (2026-11-24). The notes were: a man shining a flashlight into an overturned portable toilet drawn the size of a car; no shot showing what the unit's underside really looks like; a night scene under a bright sky; a ground too white to look at for long; and the job never shown in the places it actually happens. He asked for them to be thought through "with high creative temperature" and applied to every film. Each rule below is the rule, then what it opens up. Rules marked **gate** are enforced by the engine; the rest are checked in review (review.md) and by the "spot the mistake" pass in rule 10.

## 1. True scale, every time (gate)

- **Size sheet.** script.json `"sizes"` lists every person and recurring prop with its real height in metres, plus width and depth when it can lie on its side or be seen end-on, and a `source` (spec sheet, catalogue, measured note):
  ```json
  "sizes": {"man": {"h": 1.78, "source": "adult male median, CDC"},
            "porta-potty": {"h": 2.31, "w": 1.12, "d": 1.22, "source": "https://www.satelliteindustries.com/restrooms/standard/tufway/"}}
  ```
  A panel names what is in it with `char_in_frame` and `"props": [...]`. This is the studio line-up sheet: every character and prop drawn to one scale.
- **Prompts.** `longform.py panels` adds a scale sentence before each prompt's style ending, built from the sheet: "Scale: the porta-potty stands about 1.3 times the man's height (2.31 m against 1.78 m), its top well above his head." Image models pull objects toward a "typical" size, and without size cues the best of them get only about 57% of object pairs plausible (GenScale, 2026). Body landmarks ("level with his hip") work better than numbers alone. Reference images can override scale: say a reference is for face and clothes only, and when scale and identity fight, get the scale right first and apply identity in a second edit.
- **Check.** `longform.py scale <film>` writes `out/scale/index.html`. For each panel with two or more sized things: click the horizon (eye level; type a percentage when it is off the frame), then mark each thing's base where it meets the ground and its top, choosing height, width or depth (an overturned unit is measured by the side now facing up). **Ruler** draws, wherever you click on the ground, how tall each thing in the sheet should stand there; **Grid** stands 2 m posts, with a tick at 1 m, on the ground at several depths (the owner's grid idea, drawn in perspective so it reads true anywhere in the frame). Download the marks and run `longform.py scale <film> --marks marks.json`; verdicts go to `out/scale.json`. A failure names the size error and the exact fix ("make the porta-potty 0.72x its drawn size relative to the people"), which edit models follow far better than "fix the scale".
- **Gate.** A film with `"sizes"` will not `render` until every such panel has passed on its current image; a redrawn image needs a new check. `"skip": "<reason>"` on a panel's marks (the Skip button) passes a still that can't be measured: an overhead shot, a hard camera tilt, or nothing standing on the ground.
- **How it measures.** Single-view metrology (Criminisi, Reid and Zisserman; Hoiem, Efros and Hebert 2008, eq. 6): on level ground, a thing standing at image row `y_base` with its top at `y_top` is `H_cam * (y_base - y_top) / (y_base - y_horizon)` tall. Each mark gives an estimate of the camera height; the people in frame set it, and each prop must agree within 20%. So a toilet nearer the camera can look bigger than the man and still pass. Without a horizon, only things standing on the same ground row are compared, by pixel height. Trade-offs: someone marks each still by hand (a few clicks a still), because no licence-safe detector reliably finds a drawn porta-potty (OWLv2 and Grounding DINO are Apache-2.0 and Florence-2 is MIT, but none was tested on our drawings; Depth Anything V2 is Apache-2.0 only in its Small size, and the larger ones are non-commercial). The formula assumes a level camera and upright things on the ground; it drifts for objects far from the image centre with a wide lens, and the method's own error is around 5-10%, which is why the tolerance is 20% rather than tighter.
- **Further.** Scale is a storytelling tool: plan at least one deliberate scale shot per act (one truck against a yard of two thousand units; a small tank beside a vault; a tiny wallet beside a huge receipt).

## 2. Object sheets, like character sheets

- Any object the story keeps returning to (the product, the vehicle, the tank) gets a researched object sheet before any drawing: real dimensions (they go in `"sizes"`), parts, the underside, materials, and sources, kept in the film's `sources/`. Its visual description is reused word for word in every prompt, as a character's is.
- **Further.** The sheet doubles as a teaching asset (rule 3). The hero object can age through the film: clean in month 1, scuffed by month 6, cracked by winter.

## 3. Breakdown segments when parts matter

- When the script turns on how something is built (repairs, costs, failure points), add a 30-60 s anatomy segment early, before the problems it explains: a cutaway or exploded view drawn without text, with labels in a real font laid over it by the engine, each arriving on its word. Each part named there should pay off later in the film (the part that breaks in act 2 was introduced in the breakdown).
- Draw anatomy from the object sheet's sources, not from a model's guess. Image models invent internals, so a diagram-style drawing the engine builds is usually more accurate than a generated still. The `cutaway` scene (longform.md) is that drawing: the object to scale from `"sizes"`, a person beside it, and each part in real units with its label on its word. **When the image model gets an object's insides wrong twice, stop re-prompting and use the cutaway.** A generated still can still carry the mood around it (the hero lifting the lid), with the cutaway carrying the facts.
- **Further.** An X-ray reveal (the shell fades to show the tank); "the five parts that break" as a countdown; a before-and-after of a repair; a cost tag pinned to each part, only with a sourced figure (or "price on request" when the price isn't public).

## 4. Light matches time and place (lint)

- Every shot's prompt says its time of day and weather. Night, dusk and dawn use their own style recipe: the sky is dark, the light sources in the scene (a flashlight, headlights, a work lamp) are the only light, and shadows fall away from them. A layout shared across shots (a pale sky band, a paper corner) never applies to a dark scene. Weather stays the same within a scene.
- `lint` and `panels` warn on a dark scene (night, flashlight, dusk…) whose prompt doesn't say its sky, and on a prompt that says both night and a bright sky.
- **Further.** The palette can follow the calendar (warm spring, hard summer light, grey-blue winter), so the season reads before any month tag does; a HUD counter's colour can echo the light.

## 5. Show every real place the work lives

- The shot list covers every place the script names, and every place the business actually runs (for a rental business: the yard, the route, construction sites, remote campgrounds, festivals, the dump station). A business explainer that never leaves the yard has a missing shot list.
- **Further.** A recurring route montage (the same truck in a new place every 2 s) shows a week of work; a map scene (maps.md) shows how far apart the places are.

## 6. Show the work, not just the worker

- For every process the narration describes, at least one close shot of hands doing that step. POV shots put the viewer's own hands on the tool, which suits second-person scripts. Insert shots can carry a number without text: a fuel gauge, a tank gauge, an empty wallet.

## 7. No static holds (flag)

- Something new every 5-8 s. `check`'s beat-length flag (critic.md, 5 s) already flags any stretch of voice where nothing new enters or starts moving; a camera move that only continues does not count as new. Vary the kind of change, not just the picture: a push-in on the same still, a cut to a close-up, a map flight, a counter tick, a match cut between months (the same yard, fuller). Trade-off: it is a flag, not a stop, because a held moment can be the point; mark those `"steady": true`.

## 8. Easy on the eyes (flag)

- Grounds are warm cream paper, never paper white. `panels` flags a still where over 25% of pixels have every channel at 235 or more, and `lint` flags prompts asking for a white background. Grade upscaled stills down after upscaling, since upscalers brighten highlights. Map paper matches the stills.
- **Further.** Each channel can have its own paper tone, so a thumbnail is recognisable by its tone alone.

## 9. No fake writing

- Covered by the generated-text rule (review.md): prompts never ask for writing; any text on screen is ours, in a real font, laid on top; every still gets a garbled-text check. Real-font text can become a design element of its own: tags, stamps, receipts, cut-paper letters.
- **Facts on a screen in the picture go on that screen.** When a still shows a laptop, a phone or a sign that the narration's numbers belong to, put them on it with the panel's `screen` overlay (longform.md), not in a corner card. The owner, on the laptop shot v01a (2026-11-27): "Shouldn't the stats be literally on the screen?" Prompt the still with a plain lit screen, then map our text into it.

## 10. Places and objects true to life

- Settings are researched like facts (forest vault toilets are small wooden or concrete buildings, not plastic units). When unsure, find a reference photo first and record it in `sources/`.
- **Spot the mistake.** Before render, a second model looks at each still for physics, scale, lighting and anatomy only, never style: is anything floating, too big, lit from the wrong side, lit by a sky that shouldn't be bright, built wrong? Its findings are leads for a person to confirm, since vision judges agreed with people only about 60% of the time in our tests (longform.md, Panel quality).

## 11. High creative temperature, on purpose

- For each act, sketch three to five distinct visual ideas before writing shot prompts, then pick the strongest. Never only the literal illustration of the sentence.
- **Idea bank:** visual metaphors (a holding tank whose gauge drops as the month's money runs out; never drawn cash, rule 12); recurring motifs (the truck as a character, the hero's jacket getting dirtier); match cuts; split screens (your month 3 against a big company's month 3); a time-lapse of the yard filling; weather as mood; one colour accent tracking money through the film.

## 12. What the first ChatGPT pass taught (owner's review of 85 stills, 2026-11-25)

- **No illustrated money (lint).** Drawn cash, wallets and hands passing bills all read as weird. A beat whose point is a number becomes a `stat` (or `bars`, `compare`) scene with the number set in a real font; a still can show what the money buys or costs (a full tank, an empty yard), never the money. `lint` and `codex_stills.py` flag prompts that mention cash, money, bills, coins or wallets.
- **Hands need bodies (lint, anatomy gate).** Hand-only close-ups gave a badly bent arm coming in from the frame edge, and one shot a third hand. Show a hand action waist-up, with the person's arm and shoulder in frame; a faceless hero is shown from behind or cropped at the shoulders, not as hands alone. Every `codex_stills.py` prompt says each visible hand belongs to a person in the frame with exactly two hands, and that head, neck and limbs face and bend as a real body can; the anatomy gate below judges every still with people. `lint` flags hand-only framing (close-ups and inserts of hands).
- **Tipped objects keep their physics (lint).** A porta-potty on its side had its seat drawn upright on what was now a wall. For a fallen or tipped object, either keep it shut ("door shut and latched") or say where each inside part now is ("the seat is now on the left wall, sideways"). `lint` flags tipped, overturned and fallen objects that say neither.
- **Hidden things are drawn X-ray style.** What is inside or behind something (a tank under the floor, pipes in a wall) shows as a faint see-through outline of the object while the cover stays solid, so the viewer sees both. Say it in the prompt: "the wall is solid, and the tank behind it shows as a faint see-through outline". `lint` flags hidden or buried things that don't say how they show.
- **Image edits don't hold a composition still.** Asking ChatGPT to change one thing in a still moved the figure and redrew the whole texture (likeness 0.71 and 0.82 to the base). Motion over a still comes from the panel's `fx` layer (rain, snow, beam, flicker, steam; longform.md, Panel fx); edits are only for a deliberate cut to a new drawing.
- **Anatomy gate (gate).** After a head twisted far over a man's shoulder got past review, the owner: "Be sure anatomy horror is nipped in the process from now on." Every still with people is judged by `scripts/anatomy.py` (a Claude vision judge) for a head or neck turned past a real neck's range, joints bent the wrong way, wrong limb counts, hands (five fingers, none fused, every hand on an arm), head-to-body proportion, floating or detached parts, swapped left and right, and a face on a faceless hero. `codex_stills.py` re-rolls a FAIL within `--tries`, up to `--anatomy-rerolls` a run (a quarter of the shots, at least 3); on the Colab route `anatomy.py <stills> --jobs jobs.json --fix` deletes a failed still and moves its seed, so the next run redraws only it. Every verdict and reason goes to `judge.tsv`, so misses can be audited; a still that fails its last try is kept and listed in review.tsv. The judge agreed with people only about 60% of the time in earlier tests, so the pick pass still looks at every still, and a miss that gets through should be added to the judge's criteria (anatomy.py CRITERIA).

## 13. Wan clips only on wide shots (lint, judge)

- **What 33 takes showed** (Survive Year 1 intro, Wan 2.2 I2V on an L4, 832x480, 49 frames at 16 fps, Lightning 4-step, 2026-11-25): Wan invents people, with faces, wherever a frame has a desk, a door, a gate or a close-up. A laptop with nobody at it got a man with a visible face in 3 of 3 takes, folders a smiling man in 2 of 3, a padlock a face behind the fence in 2 of 3, icicles a ghost face in 1 of 3; strangers stepped out of the porta-potties, and boots grew a third boot in 2 of 3. Wide shots that already held the hero, or no people at all, came out clean in 3 of 3 on four shots.
- **The rule.** Wan only on wide shots, never on close-ups, interiors or empty rooms; those stay stills with panel `fx` (rain, steam, flicker, highlight) or a camera move. Every source still gets at least 3 seeds. `wan_lint.py` runs before any GPU time (in `run_colab.sh` and `run_lanes.sh`) and refuses close-ups, interiors and the props above; a job can pass with `"wan_ok": "<why>"`. With the Lightning LoRAs the guidance is 1.0, so the negative prompt has no effect, and "no people" there can't stop it.
- **Judge.** `anatomy.py <clips> --jobs <in_dir>/jobs.json --fix` judges each clip's last frame against its first for anatomy and for any person, face or doubled object the source still didn't have; a failed clip is deleted and its seed moved, so the next run redraws only it. Verdicts go to `judge.tsv`. The last frame is where invented people have fully formed; a face that appears and leaves mid-clip can still get past it, so the pick pass watches every clip.

## 14. Name what an object has, never what it lacks (refused)

- **"Blank doors" took the handles off.** Prompts that called porta-potty doors "blank" gave doors with no handle or latch on about ten stills, the owner's most repeated note (review of Survive Year 1, 2026-11-26). A word that strips features (blank, featureless, handleless, bare door) is read literally. Say what the door has, as the object sheet does: "a gray pull handle and a red/green occupancy dot".
- **Enforced.** `panelqa.REFUSED` holds these phrases. `codex_stills.py` and the Colab `shots_to_jobs.py` stop before any model call when a prompt uses one, and `lint` lists them as REFUSED. Add a phrase there whenever a word is found to strip what an object needs.
- **Faceless wording is fine.** "Face hidden in black shadow" is how a faceless hero is written; the hidden-thing lint (rule 12) no longer fires on a face, head or features hidden in shadow or darkness.

## 15. Finished pictures come from ChatGPT, not local models (enforced)

- **The rule.** Local image models are not good enough for finished pictures; the owner ruled it out after the bake-offs ("The local model isn't any good for images, we already proved that", 2026-11-26). That covers repairs as well as whole stills.
- **Repairs.** `longform.py repair` sends the crop around the fault to ChatGPT through codex as the edit base (`--model chatgpt`, the default, with `--allow-codex` once he has said yes). Each take costs one image from the Codex allowance. The crop, paste, feather and colour match stay as before. The local Qwen-Image-Edit and klein models run only with `--draft-local`, labelled drafts only.
- **Enforced.** `panelqa.repair` refuses a local model without the draft flag. An accepted local repair stamps the panel as a draft, and `draft_stills` also reads `repairs/log.json`, so the render refuses the panel (a JPEG included) until the repair is reverted. Turbo and distilled stills were already drafts only (2026-11-25).

## 16. How to redraw: photo first, one flaw one spot, blockout, then the gate (enforced)

The owner's rules after the Survive Year 1 redraws (2026-11-27, "update the skillset for that"). What the run showed: restyling one of his real photos landed first time and in proportion (the wedding trailer, the liftgate). A to-scale blockout used as the edit base fixed the scale but drifted the style. Whole-picture "change only X" edits redrew other parts (likeness 0.73 to 0.93, the back row lost once, broken limbs). Crop repairs worked when the box missed other objects and failed when it cut through a tilted unit.

1. **Reference photo first.** Restyle a real photo, his own or one cleared for commercial use, with the licence recorded. Keep its layout and change the setting, light and style. In `codex_stills.py` a shot takes `"photo": path` and `"photo_licence"` ("own", or the licence and source). A photo with no licence stops the run before any call.
   What the real thing looks like decides the photo (Survive Year 1, 2026-11-27). Haulers carry units in two tight strapped rows, doors facing out. Small operators move single units on a towable trailer or a pickup's liftgate. Big yards load with a skid steer. A restyle of a photo that shows this beats a prompt that describes it.
   - **Vehicle interiors need both a viewpoint and a photo** (owner's note, 2026-11-29: a lawn care truck cab came back with a bench seat in front of the dash). A prompt drawn inside a vehicle names where the camera sits ("from the driver's seat looking forward", "over the passenger's shoulder", "through the windshield from outside") and the shot starts from a photo of a real cab. It counts as inside a vehicle when it says "inside the truck" or "the truck's interior", or names the dashboard, steering wheel, a seat, the glove box, the rear-view mirror, or "behind the wheel". "Inside the truck bed" doesn't count. `codex_stills.py` stops the run before any call without both, `longform.py panels` lists it as a PROBLEM, and `lint` marks it REFUSED. An edit of another still keeps its base's layout and is exempt. Trade-off: it is a word match, so an outside shot that mentions the steering wheel through a window needs the viewpoint "through the windshield from outside" and a photo too.
2. **One flaw, one spot.** Fix one note with a box repair (`longform.py repair --box`) or a reframe, never a whole-picture redraw. An edit shot that names a `"note"` is refused, and so is an edit `"change"` with more than one sentence.
3. **Scale with no photo: paint over a to-scale blockout, then a style pass.** A shot with `"blockout": path` makes two calls: a paint-over that keeps every object's place and size, then a restyle of the surfaces only. A shot with two or more sized things and neither a photo nor a blockout is linted.
4. **Gate every take before he sees it.** Look at it at full size against the note's own question, with a scale ruler where size matters (the door handle sits at 3.5 ft). Then record the verdict: `studio.py gate <film> <take> --question "..." --pass|--fail [--ruler x,ground_y,ref_y,ref_ft]`. The ruler draws foot ticks on a full-size copy in `review/gates/`. The review dashboard hides a take made after this rule until it passes, and a take redrawn under the same name needs a new check. Takes made before the rule show as before.

**How to talk to the model** (research, 2026-11-27, from the Codex source and OpenAI's image guide):
- **No masks.** Codex's image tool takes no mask, and its size, quality and fidelity are fixed. With any image attached it calls the edits endpoint, which regenerates the whole frame; even the API's mask only guides it. So nothing outside the fix is trusted from the model: the engine pastes back only the region (box plus margin, feathered, colour-matched).
- **Name each image by number and role.** The picture to edit or restyle goes first, because only the first input gets the extra fidelity; style references follow, named "a style reference only: medium, palette, line weight, paper, never its subject". `codex_stills` builds these lines, and codex takes at most five images.
- **For the series, keep reusing the same original style reference.** Never feed a previous output back in as the style reference, and restate the style traits in every prompt.
- **Markup.** `repair --method markup` sends the clean panel first and a copy with the region outlined in red second. Only the region is pasted back, so a model that redraws the whole frame can't move anything else, and an outline left in is flagged. A box drawn on the panel was tested on older models (VIBE benchmark, 2026-02), with added objects landing outside the box and style drifting. Whether it beats the crop for us is being settled by A/B (`editab.py`).
- **A/B so far.** Sample 1, merged back-row roofs on m0c (2026-11-27):
  - The crop route didn't fix it and came out soft (detail 0.57).
  - Markup didn't fix it either (detail 0.65, no red left in).
  - The whole-panel edit separated the roofs cleanly (likeness outside the fix 0.964). Pasted back over the region with a 16 px blend, it showed a faint seam at the roof line.

  So `repair --method whole` sends the whole panel and pastes back only the region, with a wider blend (64 px margin, 48 px feather).
- **A/B sample 2.** The liftgate platform on m10b, a prop beside a person, faceless. All four takes were fixed and clean. Markup was the sharpest, with the best-attached arms (detail 0.70, likeness outside 0.94). Crop (0.51) and whole pasted (0.54) were soft, and the man was unchanged in all four.
- **The default since then: `pair`.** On the ChatGPT route, `repair` runs markup and whole together, one take each, for 2 Codex images instead of the 3 crop takes it used before. Whichever passes the gate is kept. Each method won one sample, and one call of each covers both kinds of fault. Crop is the last resort (`--method crop`).
- **Sharpen to match.** Every pasted redraw came back softer than the panel (detail 0.51 to 0.57). A redraw under 0.85 of the panel's detail on the paste margin is now unsharp-masked by the amount that brings it closest to the panel's (0.5 to 3), and `accept` pastes the same sharpened redraw. `--no-sharpen` turns this off.

## 17. One figure per shot; counts are the picture (gate)

The owner's pick on 2026-12-05, which replaces "every spoken number on screen at its word" (2026-11-27).

- **One key figure per shot.** Put one number in a shot, and only when the picture can't show it: a money amount or a date. Letter it onto a prop in the shot on its word (a panel screen, the counter with `"at"`), as rule 9 and the panel screen rules say.
- **Counts become the picture.** Seven bids are seven trucks in the yard, and fifteen offers are fifteen envelopes on the desk. Draw the number of things; don't write it.
- **Labels come off.** Words such as NOT SELECTED or "rule of two" are stamped over a picture to explain it. Take them off and let the picture and the voice carry the point.
- **Enforced.** Engine "figures" defaults to `"one"`, for old films as well as new, because the rule only flags less.
  - `check` asks for one money amount on screen per shot that says money. It no longer flags counts, durations, percentages, or any amount past the first.
  - A figure on screen before it is said still fails.
  - `deadspace` suggests only the first money amount in a beat, plus quotes and sources.
  - `tsheet` marks a shot that says money and shows none.
  - `"figures": "all"` in script.json or engine.json brings back the old rule.
- **Trade-offs.**
  - Money is recognised by "$" or a money word ("dollars", "bucks", "grand"). A bare "twenty-five thousand" with no money word reads as a count.
  - Dates aren't checked: a year the picture can't show is allowed, never required.
  - The engine can't count the trucks in a still, so the count in the picture is checked in review, not by `check`.
  - Labels are not detected. Taking them off is a review call.
  - Quotes and named sources are still suggested by `deadspace`.
