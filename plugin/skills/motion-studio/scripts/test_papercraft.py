"""The papercraft look and the Lumina check. Run: python3 -m unittest test_papercraft (MS_CHROMIUM set for the drawn ones).
The Lumina recipes here are written for these tests; none of Lumina's own files are in this repo."""
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
BROWSER = unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")

SEG = {"id": "a", "type": "papercraft", "t0": 0.0, "t1": 5.0,
       "words": [["Ada", 0.5, 0.8], ["walks", 0.9, 1.2], ["in.", 1.3, 1.6]],
       "data": {"set": "plain", "pieces": [{"id": "sign", "prop": "sign", "at": [1.4, 0, 0], "text": "OPEN", "rise": {"t": 3.6}}],
                "cast": [{"id": "ada", "look": "ada", "at": [-1.5, 0], "talks": True,
                          "keys": [{"t": 0.9, "to": [0.2, 0], "walk": 2.0}, {"t": 3.2, "pose": "point", "aim": "sign"}]},
                         {"id": "eli", "look": "eli", "at": [2.4, -0.4], "face": "left"}],
                "camera": [{"shot": "wide"}, {"t": 3.0, "shot": "med", "on": "ada", "cut": True}],
                "text": [{"t": 1.0, "text": "OPEN|AT DAWN", "for": 2.0}]}}


def film_with(d, segs, **top):
    import longform
    film = Path(d)
    with contextlib.redirect_stdout(io.StringIO()):
        longform.cmd_init(mock.Mock(film=str(film)))
    tl = dict({"duration": segs[-1]["t1"], "segments": segs}, **top)
    (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
    return film


class Engine(unittest.TestCase):
    def test_vendored_files_are_the_pinned_ones(self):
        import longform
        src = (longform.PAPERCRAFT / "SOURCE.md").read_text()
        self.assertIn("47495a7fbaa21841a8d6623f862556e41c7c8c58", src)
        listed = dict((n, h) for h, n in re.findall(r"^\s+([0-9a-f]{64})\s+(\S+)$", src, re.M))
        js = {p.relative_to(longform.PAPERCRAFT).as_posix() for p in longform.PAPERCRAFT.rglob("*.js")}
        self.assertEqual(set(listed), js)
        for name, want in listed.items():
            self.assertEqual(hashlib.sha256((longform.PAPERCRAFT / name).read_bytes()).hexdigest(), want, name)
        self.assertIn("MIT License", (longform.PAPERCRAFT / "LICENSE").read_text())
        self.assertFalse([n for n in js if "sound" in n or "music" in n])

    def test_nothing_is_loaded_from_the_network(self):
        import longform
        for p in (longform.HERE / "papercraft.js", *longform.PAPERCRAFT.glob("lib/*.js"), *longform.PAPERCRAFT.glob("examples/*.js")):
            self.assertFalse(re.findall(r"(?:from|import\()\s*['\"]https?:", p.read_text()), p.name)

    def test_init_copies_the_library_and_the_engine_knows_the_type(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = film_with(d, [SEG])
            self.assertEqual(longform.engine_drift(film, [SEG]), ([], []))
            (film / "papercraft" / "lib" / "paperkit-3d.js").write_text("// edited\n")
            self.assertIn("papercraft/lib/paperkit-3d.js", longform.engine_drift(film, [SEG])[1][0])
            shutil.rmtree(film / "papercraft")
            self.assertTrue(longform.engine_drift(film, [SEG])[0])         # an older film: the type is unknown, not drawn empty

    def test_copy_leaves_same_files_alone(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = film_with(d, [SEG]); p = film / "papercraft" / "LICENSE"
            os.utime(p, (1, 1)); longform.copy_papercraft(film)
            self.assertEqual(p.stat().st_mtime, 1)

    def test_short_takes_the_library_along(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = film_with(Path(d) / "long", [SEG])
            seg = {"id": "a", "type": "papercraft", "narration": "Ada walks in.", "data": {"set": "plain"}}
            (film / "script.json").write_text(json.dumps({"title": "t", "papercraft": {"grain": "calm"}, "segments": [seg]}))
            (film / "timeline.js").unlink()
            with contextlib.redirect_stdout(io.StringIO()):
                longform.cmd_short(mock.Mock(film=str(film), dest=str(Path(d) / "short"), first="a", last="a", title=None))
            self.assertTrue((Path(d) / "short" / "papercraft" / "three" / "three.module.js").exists())
            self.assertEqual(json.loads((Path(d) / "short" / "script.json").read_text())["papercraft"], {"grain": "calm"})

    def test_cues_shots_and_workers(self):
        import longform
        self.assertEqual(longform.shot_starts([SEG]), [0.0, 3.0])
        self.assertEqual(longform.render_workers({"segments": [SEG]}, "darwin"), 1)
        self.assertEqual(longform.render_workers({"segments": [SEG]}, "linux"), 4)


WALK_JS = """async () => {
  const PC = window.PC, total = 7.2, r = { planted: 0, slide: 0, lowest: 9, reach: 0, clips: [] };
  let prev = null;
  for (let i = 0; i <= 720; i++) {
    const w = PC.gait(total * i / 720, total), feet = [w.near, w.far], air = Math.min(...feet.map(f => f.lift));
    r.lowest = Math.min(r.lowest === 9 ? 0 : r.lowest, 0); r.lowest = Math.max(r.lowest, air);
    if (prev) feet.forEach((f, k) => { if (f.lift < 1e-6 && prev[k].lift < 1e-6) { r.planted++; r.slide = Math.max(r.slide, Math.abs(f.x - prev[k].x)); } });
    prev = feet.map(f => ({ ...f }));
  }
  for (const [x, y] of [[0.2, -1.1], [-0.4, -1.0], [0.5, -0.9]]) {
    const [h, k] = PC.reach(x, y), b = PC.BODY;
    r.reach = Math.max(r.reach, Math.hypot(Math.sin(h) * b.thigh + Math.sin(h + k) * b.shin - x, -Math.cos(h) * b.thigh - Math.cos(h + k) * b.shin - y));
  }
  const L = await import("./papercraft/lib/paperkit-3d.js"), seg = window.TIMELINE.segments[0];
  for (let t = 0.9; t < 3.0; t += 0.15) { window.seek(t); const sc = PC.scene(seg, { W: 1920, H: 1080, film: {} });
    L.cardClips(sc.cast.ada.P.g).forEach(c => r.clips.push(t.toFixed(2) + " " + JSON.stringify(c))); }
  return r;
}"""


@BROWSER
class Drawn(unittest.TestCase):
    def test_same_time_same_frame_and_grain_holds_still(self):
        import render
        still = copy.deepcopy(SEG); still["data"].update(cast=[], text=[], drift=0, camera=[{"shot": "wide"}], pieces=[{"prop": "desk", "at": [0, 0, 0]}])
        with tempfile.TemporaryDirectory() as d:
            film = film_with(d, [SEG])
            with render.Film(film) as f:
                a = f.shot(2.0); f.shot(4.2); b = f.shot(2.0)
                self.assertFalse(f.errors); self.assertFalse(f.studio.get("warnings"))
            self.assertEqual(a, b)                               # a frame depends on t alone
        for grain, same in (("fixed", True), ("live", False)):
            with tempfile.TemporaryDirectory() as d:
                film = film_with(d, [still], papercraft={"grain": grain}, captions=False)
                with render.Film(film) as f:
                    a, b = f.shot(2.0), f.shot(2.1)
                    self.assertFalse(f.errors)
                self.assertEqual(a == b, same, grain)

    def test_cues_move_people_pieces_and_text(self):
        import render
        read = "[...document.querySelectorAll('[data-proxy=papercraft] rect')].map(r => [+r.getAttribute('x'), r.getAttribute('class')])"
        with tempfile.TemporaryDirectory() as d:
            film = film_with(d, [SEG])
            with render.Film(film) as f:
                got = {}
                for t in (0.5, 1.8, 3.4, 4.5):
                    f.seek(t); got[t] = f.page.evaluate(read)
                    got[t, "text"] = f.page.evaluate("[...document.querySelectorAll('#svg text')].filter(e => e.textContent === 'AT DAWN' && e.checkVisibility({ visibilityProperty: true, opacityProperty: true })).length")
                self.assertFalse(f.errors)
        self.assertNotEqual(got[0.5][1], got[1.8][1])                  # ada walks
        self.assertIn("point r", [c for _, c in got[4.5]])
        self.assertIn("down", [c for _, c in got[3.4]]); self.assertIn("up", [c for _, c in got[4.5]])
        self.assertEqual([got[t, "text"] for t in (0.5, 1.8, 3.4)], [0, 1, 0])

    def test_lint_names_mistakes(self):
        import render
        bad = copy.deepcopy(SEG); bad["data"]["pieces"].append({"prop": "rocket", "at": [0, 0, 0]}); bad["data"]["camera"][1]["on"] = "nobody"
        with tempfile.TemporaryDirectory() as d:
            with render.Film(film_with(d, [bad])) as f:
                warned = " ".join(f.studio.get("warnings") or [])
        self.assertIn("rocket", warned); self.assertIn("nobody", warned)

    def test_walk_plants_its_feet(self):
        """Through a stride one foot is always down, and a planted foot doesn't slide; the arm's reach lands on its target."""
        import render
        with tempfile.TemporaryDirectory() as d:
            with render.Film(film_with(d, [SEG])) as f:
                r = f.page.evaluate(WALK_JS)
        self.assertGreater(r["planted"], 40)
        self.assertLess(r["slide"], 0.03)                              # paper units; a figure is about 3.7 tall
        self.assertLess(r["lowest"], 0.03)
        self.assertLess(r["reach"], 0.01)
        self.assertEqual(r["clips"], [])                               # no card cuts into another through the stride


CLIP = """import recording from './_recordings/x.ts';
import type { SoundRecipe } from '../engine/types.ts';
"""


class Lumina(unittest.TestCase):
    def kind(self, text):
        import lumina
        return lumina.classify(CLIP + text)

    def test_recordings_only(self):
        self.assertEqual(self.kind("import { renderRecording } from '../engine/recording.ts';\nrender(c) { return renderRecording(c, recording, {}); }")[0], "recorded")
        for q in "'\"":
            self.assertEqual(self.kind("import { scene, sceneCredits } from './_shared/material-scenes.ts';\ntags: ['contact', \"motor\"],\n"
                                       f"scene(c, 1, 1, [[{q}clip{q}, recording, 0, 1, 1, 0, 900]])")[0], "recorded")

    def test_computer_made_layers_in_either_quote_style(self):
        for q in "'\"":
            for layer in ("contact", "brush", "grains", "tone", "motor"):
                kind, why = self.kind("import { scene } from './_shared/material-scenes.ts';\n"
                                      f"scene(c, 1, 1, [[{q}clip{q}, recording, 0, 1, 1, 0, 900], [{q}{layer}{q}, {q}wood{q}, 0, 1, 1, 400, .01]])")
                self.assertEqual(kind, "computer-made"); self.assertIn(layer, why)
        self.assertEqual(self.kind("import { noise, biquad } from '../engine/dsp.ts';\nnoise(ctx.random, 'pink')")[0], "computer-made")

    def test_anything_it_does_not_know_is_unclassified(self):
        for text in ("import { hum } from './_shared/hum.ts';\nhum(recording)",
                     "import { scene as s } from './_shared/material-scenes.ts';\ns(c, 1, 1, [['tone', 0]])",
                     "import * as dsp from '../engine/dsp.ts';\ndsp.noise()",
                     "import { scene } from './_shared/material-scenes.ts';\nscene(c, 1, 1, layers)",
                     "import { renderRecording } from '../engine/recording.ts';\nout[i] = Math.sin(i) + renderRecording(c, recording)[i]",
                     "render() { return new Float32Array(9); }"):
            self.assertEqual(self.kind(text)[0], "unclassified", text)

    def test_import_logs_sources_warns_and_gives_no_role(self):
        import audio, studio
        cc0 = {"title": "Door", "author": "someone", "url": "https://example.org/1", "license": "CC0-1.0"}
        good = CLIP + "import { renderRecording } from '../engine/recording.ts';\nrenderRecording(c, recording, {})"
        bad = CLIP + "import { scene } from './_shared/material-scenes.ts';\nscene(c, 1, 1, [['clip', recording], ['brush', 'wood']])"
        sounds = [("a-good", good, cc0), ("b-drawn", bad, cc0), ("c-by", good, dict(cc0, license="CC-BY-4.0")), ("d-none", good, None)]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); lum = d / "lumina"; stage = d / "stage"; (lum / "recipes").mkdir(parents=True); (stage / "door").mkdir(parents=True)
            for n, text, _ in sounds:
                (lum / "recipes" / f"{n}.ts").write_text(text); (stage / "door" / f"{n}.wav").write_bytes(b"RIFF")
            (lum / "catalog.json").write_text(json.dumps({"sounds": [{"id": n, "file": f"recipes/{n}.ts", "recording": r} for n, _, r in sounds]}))
            (stage / "manifest.json").write_text(json.dumps([{"kind": "door", "file": f"door/{n}.wav", "source": "lumina-sfx", "recipe": n,
                "licence": "Lumina Open Game Audio License 1.0 over a CC0-1.0 recording"} for n, *_ in sounds]))
            (stage / "ranking.json").write_text(json.dumps({"kinds": {"door": {"top3": [f"door/{n}.wav" for n, *_ in sounds[:3]]}}}))
            out = io.StringIO()
            with mock.patch.object(audio, "library_dir", lambda: d / "lib"), contextlib.redirect_stdout(out):
                (d / "lib").mkdir()
                studio.cmd_import_sfx(mock.Mock(dir=str(stage), roles=3, lumina=str(lum)))
                cat = audio.catalog()["sfx"]
                studio.cmd_import_sfx(mock.Mock(dir=str(stage), roles=0, lumina=str(d / "missing")))
                unread = audio.catalog()["sfx"]
        self.assertEqual({k: e["lumina"]["layers"] for k, e in cat.items()},
                         {"a-good": "recorded", "b-drawn": "computer-made", "c-by": "unclassified", "d-none": "unclassified"})
        self.assertEqual(cat["a-good"]["lumina"]["recordings"], [cc0])
        self.assertEqual([k for k, e in cat.items() if e.get("role")], ["a-good"])
        for k in ("b-drawn", "c-by", "d-none"):
            self.assertIn(f"WARN {k}", out.getvalue())
        self.assertNotIn("WARN a-good", out.getvalue().split("imported")[1])
        self.assertEqual(unread["a-good"]["lumina"]["layers"], "unclassified")       # no copy to read: warned, never assumed

    def test_other_sources_are_untouched(self):
        import lumina
        self.assertFalse(lumina.is_lumina({"source": "freesound", "licence": "CC0"}))
        self.assertIsNone(lumina.warning("x", {"title": "x"}))


if __name__ == "__main__":
    unittest.main()
