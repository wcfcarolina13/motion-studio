# papercraft: printed paper people and places

A `papercraft` segment builds a small scene out of printed card: people, houses, a shop, trees, a cart, each with a cut edge, paper fibre and a soft shadow, shot by a macro lens with a camera that moves on the narrator's words. Judged by the owner on 2026-12-15 from a test shot and approved as a second paper look beside `set3d`.

## Which paper look

| Use `papercraft` for | Keep `set3d` for |
|---|---|
| Openers: the first seconds, a place popping up like a book | Scenes led by characters: acting, reactions, dialogue |
| Places: a street, a park, a shop front | Many quick cuts and close-ups on faces |
| Story scenes: someone arrives, points, waves, walks on | Full-turn poses, figures seen from behind at length, `.glb` props, the cut-open yard |

A character keeps its colours in both, since the cast (`ada`, `bo`, `cy`, `dee`, `eli`) and palette come from `set3d.js`. A film can mix them; cut between the looks at a change of place, not inside one scene.

## Scene data

```json
{"id": "s1", "type": "papercraft", "narration": "Six in the morning. Ada walks out to her cart.",
 "data": {"set": "street", "rise": true,
          "pieces": [{"id": "cart", "prop": "cart", "at": [1.55, 0, -0.2], "rise": {"at": "in the morning"}}],
          "cast": [{"id": "ada", "look": "ada", "at": [-2.6, 0.4],
                    "keys": [{"at": "Ada walks", "to": [-0.35, 0.4], "walk": 2.0}, {"at": "her cart", "pose": "point", "aim": "cart"}]}],
          "text": [{"at": "Six", "text": "6:00 AM", "for": 2.6}],
          "camera": [{"shot": "wide", "on": [0.55, 0]}, {"at": "her cart", "shot": "med", "on": "ada"}]}}
```

Units are metres, floor at y = 0. Every `"at": "<phrase>"` is a cue on the spoken word, as everywhere in the engine (a piece's or a person's own `at` is a position).

- **set**: `park`, `street` or `plain` (a bare table and wall). `bare: true` keeps the ground and sky and leaves out the set's own pieces.
- **pieces**: `{prop, at: [x, y, z], id, scale, yaw, color, accent, sway, drift, rise}`. Props: `tree`, `pine`, `bush`, `hill`, `cloud`, `house`, `shop` (`text` on its sign), `building` (`floors`), `lamp`, `bench`, `sign` (`text`, `|` breaks the line, `width`), `crates`, `desk`, `cart`.
- **rise**: a piece stands up from the page, on a cue or (`true`) as the scene opens. `data.rise` does the whole set, nearest first.
- **cast**: `{id, look, at: [x, z], face, back, talks, pose, keys}`. Keys take `pose`, `to` (walks there; `walk` is the seconds), `face`, `aim` (a piece or cast id, or `[x, y, z]`: the near arm points at it) and `hand` (`mitt`, `point`, `open`). `stand`, `point`, `present`, `wave` and `shrug` were redrawn for this jointed figure; every other `figure.js` pose works too. Feet stay planted through a walk and it always takes whole steps. About 1.1 m a second looks natural.
- **camera**: `wide`, `med`, `close`, `low`, `high` on a cast or piece id, a list of them, or a spot `[x, z]`; or `pos`/`look`. `cut: true` cuts, otherwise it moves over `move` seconds (1.1). In 9:16 the shots stand back and sit higher, so feet stay above the captions; a vertical wide shot is only about 4 m across, so keep people within 1.8 m of its centre.
- **light**: `{az, el}` degrees. `lens`: the library's lens settings (`focusBand`, `maxBlur`, `exposure`...).

## On-screen text

Words never sit straight on the paper. `text` cards (`{at, text, for, y, size}`) and the captions are drawn on plain cream slips, and the sky and wall have no fibre, so nothing busy is behind a word. One card at a time: two on screen together need their own `y`.

## Grain

`"papercraft": {"grain": "fixed"}` at the top of script.json, or `grain` in one scene's data.

| grain | What it does |
|---|---|
| `fixed` (default) | one grain pattern that never changes, so it can't shimmer |
| `calm` | half strength, a new pattern four times a second |
| `live` | the library's own: a new pattern every frame, the one most likely to shimmer once a platform compresses it |
| `off` | none |

The fibre printed on the cards is separate and always stays. Measured on the 12 s sample at 3 Mbit/s: fixed and moving grain changed by the same amount from frame to frame, because the encoder smooths grain this fine away. What still moves is the fibre on the ground as the camera drifts; if that bothers you, set `"drift": 0` in the scene.

## Steps

The usual ones (longform.md): `init`, voice, `align`, `timeline`, `stills --every 1`, `check`, `mix`, `render`, `final`. `init` copies the library into the film. A Short wants `timeline --lead 0`, so frame one is the picture. The page loads modules, so open it through the preview server or the engine, not a double-click.

## What was borrowed, and the trade-offs

The paper (cards, light, shadows, lens) is the Papercraft library, MIT, pinned at commit `47495a7fbaa21841a8d6623f862556e41c7c8c58` and kept unedited in `scripts/papercraft/` with its notice, hashes and its own three.js 0.187 (`SOURCE.md`). Nothing loads from the network. People, props, sets, walk and camera are ours, apart from the tree, pine, bush and house shapes, which are the library's examples. None of its sounds or music are here: sound follows sound.md.

- Two copies of three.js: set3d keeps r159, because Papercraft patches shaders tested on r187. About 2.3 MB more per film folder.
- A frame takes about half a second on an M2 Pro at 1080x1920, with one worker. Without a GPU it has not been tried.
- People are side-on dolls. They turn by flipping, so a long dialogue or a face close-up belongs in set3d.
- Pop-ups rise slowly on purpose: faster, a front full of windows broke `check`'s flash limit.
