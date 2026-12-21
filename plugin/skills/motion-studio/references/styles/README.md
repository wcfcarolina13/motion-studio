# Style catalogue

The looks and formats the engine can make, and the ones studied but not built yet. A built style has its own reference with the settings that turn it on. A studied one has a short breakdown and a build route here until someone builds it, and then it moves up and gets its own file.

Every style follows the same rules. We reverse-engineer from frames of public videos and describe the look in our own words. The cast, palette and sets are always our own. No code, prompt, character or asset comes from the source unless its licence is recorded and allows commercial use. A build starts with a frame study of the original, the same way the cel style did.

## Built

| Style | Reference | Turn it on |
|---|---|---|
| Old hand-inked cartoon cel | `styles/cel.md` | the cel prompt block in codex_stills; sharp frames (`"finish": "cel"` only on request) |
| Engraved paper map with collage pieces | `maps.md` | a `map` segment |
| Collage house style (tags, marker ink, paint on stills) | `longform.md`, "Collage style" | `"style": "collage"` in script.json |
| Paper cutouts in toon-lit 3D sets (2.5D) | `set3d.md` | a `set3d` segment |
| Papercraft: printed card people and places under a macro lens | `papercraft.md` | a `papercraft` segment |
| Sprite stacks: pixel props that turn | `sprite-stacks.md` | props in a canvas-drawn pixel film |
| Cut-open backyard diorama (first test built 2026-12-04) | `set3d.md`, "Cut-open yard" | a `set3d` segment with `"render": "pbr"`, `"set": "yard"` and a `cutaway`; `"caption_style": "word"` |

## Which style for which format

Pick the style from the format and the stream first, then read its reference. "Used in" is what has shipped or been boarded; "fits" is a recommendation that no film has tested yet. Formats and safe areas are in `formats.md`.

| Style | Long-form 16:9 | Short 9:16 | Feed 4:5 | Used in | Fits best | Weak for |
|---|---|---|---|---|---|---|
| Hand-inked cartoon cel | Yes: both Survive Year 1 episodes | Yes: native portrait stills (`"aspect": "portrait"`) | Untested | Shoestring FYI, Survive Year 1 (porta-potty, lawn care) and its Shorts | Money stories with people, trades and physical props; a lead against a caricatured antagonist | Abstract topics with nothing to hold (software, policy with no object) |
| Engraved paper map with collage pieces | Yes: wide camera flights | Untested: tags sit at the 56 px floor, so a 9:16 map holds fewer at once | Untested | Map segments inside the porta-potty long-form | Where a place carries the argument: counties, routes, states | Anything without geography |
| Collage house style (tags, marker ink, paint on stills) | Yes | Untested | Untested | Survive Year 1 long-forms, over cel stills and maps | Tying stills, maps and HUD numbers into one hand | Use on its own: it is a layer over another style, not a look by itself |
| Paper cutouts in toon-lit 3D sets (2.5D) | Built, not yet used in a film (35° lens) | Built, not yet used in a film (58° lens) | Untested | None yet | Fast acted Shorts with many cheap camera cuts | Hero close-ups: cutouts are flat and turn side-on |
| Papercraft | Built, not yet used in a film | Built: a 12 s sample, 2026-12-15 | Untested | None yet | Openers, places, story scenes | Scenes led by characters and face close-ups: use set3d |
| Sprite stacks | In a pixel film only | In a pixel film only | In a pixel film only | `examples/stack/` only | Turning pixel props inside a canvas-drawn pixel film | Any non-pixel look |

K-factory's drama panels are a separate route (`longform.md`, "panel" and "Gemini route"), not a style in this catalogue yet.

## Specimens

Every specimen is one of our own frames, never a frame from a reference video. Sources are listed so each can be traced to its film.

| Style | 16:9 long-form | 9:16 Short | Cast sheet | Palette |
|---|---|---|---|---|
| Cel | ![cel 16:9](images/cel/sample-16x9-longform.jpg) | ![cel 9:16](images/cel/sample-9x16-short.jpg) | ![antagonist](images/cel/cast-sheet-antagonist.jpg) ![lead](images/cel/cast-sheet-lead.jpg) | ![cel palette](images/cel/palette-strip.jpg) |
| Map | ![map 16:9](images/maps/sample-16x9-longform.jpg) | none yet | not used (cut-outs, no recurring cast) | ![map palette](images/maps/palette-strip.jpg) |
| Collage | ![collage 16:9](images/collage/sample-16x9-longform.jpg) | none yet | not used | uses the map palette |
| Papercraft | none yet | ![papercraft 9:16](images/papercraft/sample-9x16-short.jpg) | uses the set3d cast | the set3d palette |
| 3D sets, sprite stacks | none yet | none yet | `longform.py cast-sheet` draws one per film | in `set3d.md`, `sprite-stacks.md` |

- Cel 16:9 and collage 16:9: frames at 27 s and 205.2 s of the porta-potty film (`experiments/survive-year-1-cel/film/out/film.mp4`, ChatGPT image stills via Codex, lettered by the engine).
- Cel 9:16: `survive-year-1-cel/shorts-cut/portrait-stills/d009.png`. Cast sheets: `survive-year-1-cel/cast/cast_contractor.png` and `cast_owner.png`.
- Map 16:9: 82 s of the same film (Natural Earth, public domain). Palette strips are drawn from the hex values in `cel.md` and `maps.md`.
- Papercraft 9:16: a frame of the 2026-12-15 look sample, drawn by the engine.
- When a film first ships a style in a new format, add its frame here in the same turn. Keep each image under about 300 KB (JPEG, 1280 px wide or 720 px for 9:16).

## Studied, not built

### Cut-open backyard diorama (studied 2026-11-30, first priority)

**Built, first test (2026-12-04).** Route A is in the engine: `set3d` has a PBR mode with a hazy gradient sky, a `yard` set with our own house, a cutaway with eight timed stages, a hard-hat worker, force arrows and yellow callouts, and the one-word caption style. The test is a 22 s pond loop (dig, the water soaks away, shotcrete, the walls crack, rebar) voiced by Kokoro at 4.6 words a second. Put next to the reference frames, it matches the camera height and angle, the sky share, the caption and callout size and the story loop. The captions sit lower than the reference's when our 9:16 frame is cropped to its 1008x1152, because we don't know whether that size is the original or a crop. It still misses the reference's textured surfaces (gravel shell, clods of soil, rough lawn), the falling dirt during the dig, ambient occlusion in the corners, and refractive water, and the worker is plainer. It rendered 22 s in 1 min 45 s on the M2 Pro, so a 60 s Short is about 5 minutes. The rest of this entry is the study as written before the build.

The owner picked this one first (2026-11-30). The five formats below come after it.

Source: a public 3D Short shared on X by @theoardley (2026-11-20), made by another creator. The study used a 24 s excerpt at 1008x1152 (X's crop), one frame a second, and a local Whisper transcript. Neon (Gemini 4 Neon in Antigravity) ran the measurements, and Claude rechecked the pace (from the word timings) and the caption and callout positions (from the frames). The other numbers are Neon's. The study, its scripts and its annotated crops are kept outside the repo (`experiments/style-study-cutaway/study.md`) because they hold the source's frames. Nothing from the source's set, signs or wording goes into a build.

- **What it is:** one continuous 3D take of a fixed house and lawn, with the yard in front cut open like a cake on a single front plane. A calm, fast narrator builds an everyday thing (a pool, a road, a pond) one problem at a time, and each try, failure and fix happens inside the same hole. It has semi-real lighting (soft sun shadows, a hazy sky, matte bumpy surfaces), a small hard-hat worker, and props that swap per stage, such as soil clods, water, a concrete shell, cracks and a rebar grid.
- **Measured:**
  - **Pace:** about 4.4 words a second, with no pause over 0.4 s.
  - **Cuts and camera:** no hard cuts. The camera drifts slowly while a step is explained, pushes in on the fix, and jumps back to the wide shot in about 0.3 s between loops.
  - **Sound:** no music bed, only the voice and timed effects, at about -15 LUFS. Neon's identification of individual effects is unverified.
  - **Captions:** one word at a time, white with a thick black outline and a soft shadow, centred at about 73% of the frame height. A yellow number callout ("= N things") sits at about 27%, with white force arrows inside the hole.
  - **Story:** loops of try, fail, then fix and name the fix, at about 11 to 12 s per loop. That gives four or five loops in a 60 s Short, and every loop ends on a visible change.
- **Reuses:**
  - Engine: the `set3d` segment and its three.js r159 (MIT), `window.seek(t)` rendering, Kokoro word timings for the captions, the yellow-callout idea from panel callouts, and the mix.
  - Story grammar: the odd-act story template's "every sentence is a visible action" rule applies here too.
- **New work (Route A, in the engine):**
  - A PBR light mode for `set3d`: standard materials, soft sun shadows and a CC0 sky or HDRI from Poly Haven.
  - A cutaway builder: a soil block with a turf cap, topsoil walls, a warm subsoil face and a dark section rim, with stage geometry driven by time (dig depth, water level and tint, shell, cracks, mesh, debris).
  - Procedural bump maps, or CC0 textures from ambientCG.
  - Our own house, trees and worker, from Kenney or Quaternius (CC0) kits or our own geometry.
  - A camera path helper for drifts, push-ins, holds and the 0.3 s pull-back.
  - A one-word caption preset in an OFL rounded face (Fredoka or Baloo 2).
- **Route B, Blender:** Blender 5.1 is installed on the Mac (GPL as a tool; renders are ours). It would get closer to the look, with true boolean cuts, better corner shading and refractive water. It would also be a second 3D pipeline with no browser scrub preview and a Python API that shifts between versions.
- **Fit:** "how things are built" and "why it fails" explainers, strongest as explainer-channel Shorts. The try, fail, fix loop is the format; the backyard is one set among many (Neon's study names roads, ponds and foundations).
- **Trade-off:** Route A keeps one engine, previews in the browser and renders fast. Neon estimates 2 to 4 minutes for a 60 s Short on the M2 Pro, which is unmeasured. It will look a step plainer than the original, mostly in deep corners and in the water. Route B looks closer but costs a new pipeline. The format is also widely copied, so ours needs its own house, palette and worker to read as ours.
- **Build order (Route A):**
  1. A PBR and sky preset for `set3d`.
  2. The cutaway builder, with water as layered translucent planes.
  3. Our own set and worker.
  4. The camera helper and the force arrows.
  5. The caption and callout presets.
  6. A 20 to 25 s test with two loops, with its frames under the reference's to compare light, sky share and caption size before going further.

### Five Shorts formats from one X article (2026-11-27)

Source: an X article by @theoardley, "i turned 5 of the biggest video formats on YouTube into Claude prompts", posted 2026-11-27 and read on the Mac through fxtwitter the same day. Only the article's text came through. Its frames, its clips and its five prompt boxes did not, and the prompts carry no licence, so we don't use them. Each entry below comes from the article's description and has not been measured against the original channel yet. The author tested every prompt on one Windows PC with an NVIDIA card and never on a Mac.

The article's own lessons match rules we already keep:
- Judge a format by its worst video, not its best. growth.md already reads the floor.
- Measure the original's sound before adding any. Is there music, at what tempo, and how loud is it under the voice? Two of the five run no music at all.
- Put your frames under the original's before posting. His first building Short had sky in 10% of its frames against the original's 69%.
- When the result is plainer than the original, fix the prompt or the engine and run it again. Don't fix the video by hand. This is the same as our rule that every fix goes into the engine.

All five would use Kokoro (Apache-2.0) for every draft voice. ElevenLabs comes in only after Bradley signs off the final cut. Sound effects come from Kenney (CC0), Mixkit or our own recorded foley, never ElevenLabs effects.

#### 1. World-history whirlwind (after bill wurtz)

- **What it is:** a 45 to 60 second Short. A globe dives from place to place while big lowercase words land one phrase at a time, fast enough that people watch it twice. The subject is one thing that travelled, such as a food, a drink or an invention. The originals run no music under the voice.
- **Reuses:** three.js (already in `scripts/`, MIT) for the globe, the map pipeline's camera-on-words timing, and the panel's word cues for the type.
- **New work:** a globe segment (a sphere textured from Natural Earth, which is public domain) and a kinetic-type layer of big lowercase phrases cued to words.
- **Fit:** explainer-channel Shorts. A trend topic that travelled becomes a 60 second history.
- **Trade-off:** most of the appeal is the creator's own deadpan voice and timing. A Kokoro voice may make it feel flat, which the article itself found with its free voice. The look is plain on purpose, so it can read as a copy of one person. It needs our own type and palette to stand apart.

#### 2. Stick figure against the screen (after Alan Becker)

- **What it is:** a 30 to 50 second wordless cartoon. A stick figure fights an app on the screen, friends join in, and it ends in a smash. The sound is all effects and the originals run no music.
- **Reuses:** `figure.js` posing and blending, panel UI screens, and the foley pipeline.
- **New work:** a thin stick-figure rig with fast action poses (a fight needs speed that `figure.js` poses weren't built for), smear frames, and UI parts that break apart. The article says the figure's size against the screen mattered and had to be measured from the originals.
- **Fit:** weak. Neither K-factory nor the explainer channel is wordless.
- **Trade-off:** this is the highest look-alike risk of the five. The creator's characters are distinctive and well known, so anything close reads as a rip-off. If built at all, it needs our own figure, colours and screens. Recommended last.

#### 3. One odd act, then "You see," (after Zack D. Films)

- **What it is:** a 38 to 50 second 3D story Short. Line one is the strangest act, every sentence after it is one visible action, and the reason comes last, after "You see,". The article says to keep the camera calm because fast action looks stiff in Blender.
- **Grammar built (2026-11-27):** the story grammar is now a script chain in `contract-and-story.md` ("Story Short") with a fill-in template, `assets/templates/odd-act-script.md`. It needs no new code and works with any look, cel and set3d included. The 3D look below is still not built.
- **New work for the full look:** the engine has no Blender route. A 3D build needs one: Blender (GPL, and what it renders is ours), CC0 characters and props (Quaternius, Kenney or Poly Haven, licence recorded per asset), and a headless render step with word cues. That is a large build.
- **Fit:** strong for K-factory Shorts and explainer hooks, as a grammar first.
- **Trade-off:** the grammar is cheap and portable. The Blender look is the costliest build here, and the article warns that it looks stiff.

#### 4. Science Short in flat shapes (after Kurzgesagt)

- **What it is:** a science Short of about a minute. Flat shapes in a few tones on a dark indigo base, round-eyed characters, and one surprising answer to an everyday question (why onions make you cry), with every action the script names happening on screen. A quiet music bed is fine here.
- **Reuses:** the code-drawn pipeline, `figure.js` restyled with round-eyed faces, panel reveals, and the mix with its gap check.
- **New work:** a flat-vector house look (palette, soft glows, round-eyed figures) and a "the script names it, the picture does it" check, which is close to our picture-truth rules.
- **Fit:** strong for the explainer channel.
- **Already queued:** the Content Factory research queue has an open item for the same look from a different author's prompt ("Can't replicate kurgezakt? Bah! Examine this"). Do them as one study.
- **Trade-off:** the original's polish is very high, and a near miss looks cheap. It is also the most imitated look on YouTube, so ours needs its own palette to stand out.

#### 5. "How it was designed" building Short

- **What it is:** a 3D city to the horizon with the real neighbouring buildings. You are the designer, each site problem gets its fix, and the building's name comes in the last line. Sky fills most frames, from a long lens and a low camera.
- **Reuses:** set3d's camera-on-words, and three.js if we build it in the browser.
- **New work:** a city from OpenStreetMap footprints and heights. OSM is ODbL, so every render needs the credit "© OpenStreetMap contributors" in the description. It also needs a sky (a CC0 HDRI from Poly Haven) and a lens and camera spec measured from the original. In the browser, three.js can extrude the footprints, which avoids Blender at the cost of a plainer look.
- **Fit:** an explainer-channel niche (architecture "why"), not a stream we run today.
- **Trade-off:** fetching OSM data, sky files and models needs the Mac, because the cloud can't reach those sites. Real buildings shown as designed by named firms need the facts sourced.

#### Order if we build any

1. Story grammar from #3, as a script template. Done 2026-11-27; the 3D look stays unbuilt.
2. #4 science Short, together with the queued Kurzgesagt item. It has the most engine reuse and fits the explainer channel.
3. #1 globe whirlwind. It reuses three.js and the map timing.
4. #5 building Short, only if the explainer channel takes on the niche.
5. #2 stick figure, last or never, because of the look-alike risk and the weak fit.
