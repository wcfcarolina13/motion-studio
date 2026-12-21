"""Tests for motioncheck.py, overlapcheck.py and readcheck.py: python3 -m unittest test_checks (from scripts/). Needs ffmpeg."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

import motioncheck
import overlapcheck
import readcheck


def clip(path, still_first):
    """A 6 s 180x320 clip: a moving test pattern, optionally preceded by a 2 s still frame."""
    moving = "testsrc2=size=180x320:rate=30:duration=4" if still_first else "testsrc2=size=180x320:rate=30:duration=6"
    if still_first:
        fc = "[0:v]trim=end_frame=1,loop=loop=59:size=1:start=0,setpts=N/30/TB[s];[s][1:v]concat=n=2:v=1[o]"
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=1",
               "-f", "lavfi", "-i", moving, "-filter_complex", fc, "-map", "[o]", "-pix_fmt", "yuv420p", str(path)]
    else:
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", moving, "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)



SUBSTANCE = {"new": "The first episode about a hauler who lost money on federal paperwork alone.", "same_outcome": False,
             "stance": "A first-year owner should skip federal bids until the books show three clean months.",
             "stance_by": "owner", "crowd_attributed": True}


class TextAcrossCuts(unittest.TestCase):
    def test_a_figure_held_across_a_cut_reads_as_one(self):
        # federal episode v3, 2026-12-05: a figure lettered on both states of a still was flagged too short on each side
        import longform
        row = lambda tid, seg, x=600: [tid, seg, "$4,860", 1, x, 300, 180, 60, 0, 48]
        smp = [(round(k * 0.25, 2), [row("t1", "a")] if k < 5 else [row("t2", "b")] if k < 11 else [], None) for k in range(14)]
        sheet = longform.text_holds(smp, 3.5, [], 0.25)
        self.assertEqual(len(sheet), 1, sheet)
        self.assertAlmostEqual(sheet[0]["hold"], 2.75)
        self.assertGreaterEqual(sheet[0]["hold"], sheet[0]["need"])
        moved = [(t, [row(r[0], r[1], 600 if r[0] == "t1" else 900) for r in rows], p) for t, rows, p in smp]
        self.assertEqual(len(longform.text_holds(moved, 3.5, [], 0.25)), 2)      # a figure that jumps is a new reading

    def test_a_dissolve_and_another_scene_space(self):
        # federal v3 after #234: across a state cut the copies dissolve (both up, neither fully) and the next segment's
        # scene space puts the same on-screen figure at other scene coordinates
        import longform
        def row(tid, seg, full, sx):           # scene x differs per segment; the screen box is the same
            return [tid, seg, "$23,450", full, sx, 300, 180, 60, 0, 48, 700, 400, 180, 60]
        smp = []
        for k in range(16):
            t, rows = round(k * 0.25, 2), []
            if k < 7:
                rows.append(row("t1", "a", 1 if k < 5 else 0, 600))                # fades out over samples 5-6
            if k >= 5 and k < 14:
                rows.append(row("t2", "b", 1 if k >= 7 else 0, 200))               # fades in over samples 5-6
            smp.append((t, rows, None))
        sheet = longform.text_holds(smp, 4.0, [], 0.25)
        self.assertEqual(len(sheet), 1, sheet)
        self.assertAlmostEqual(sheet[0]["hold"], 3.5)
        # a one-sample gap where neither copy is past half opacity still joins
        gapped = [(t, [r for r in rows if not (5 <= round(t / 0.25) <= 5)], p) for t, rows, p in smp]
        self.assertEqual(len(longform.text_holds(gapped, 4.0, [], 0.25)), 1)

    def test_a_carried_figure(self):
        # a figure the film hands from one element to another (data-carry): one reading from its settle, through the flight
        import longform
        def row(tid, s_, x, y, w, full=1):
            return [tid, "", s_, full, x, y, w, w / 3, 0, 48, x, y, w, w / 3, "counter $7,800"]
        smp = []
        for k in range(30):
            t, rows = round(k * 0.1, 2), []
            if k < 4:
                rows.append(row("h", f"${1000 + k * 1700:,}", 700, 400, 500))      # counting at the centre
            elif k < 14:
                rows.append(row("h", "$7,800", 700, 400, 500))                   # holds
            elif k < 19:
                rows.append(row("h", "$7,800", 700 + (k - 13) * 200, 400 - (k - 13) * 70, 500 - (k - 13) * 60))   # flies
            else:
                rows.append(row("c", "$7,800", 1650, 60, 180))                   # the corner card takes over
            smp.append((t, rows, None))
        sheet = longform.text_holds(smp, 3.0, [], 0.1)
        self.assertEqual([b["text"] for b in sheet], ["$7,800"], sheet)
        self.assertAlmostEqual(sheet[0]["t"], 0.4)
        self.assertAlmostEqual(sheet[0]["hold"], 2.6)
        uncarried = [(t, [r[:14] for r in rows], p) for t, rows, p in smp]
        self.assertGreater(len(longform.text_holds(uncarried, 3.0, [], 0.1)), 1)

class TechniqueMix(unittest.TestCase):
    """One technique carrying most of an episode, or the same mix as the last one, warns (2026-12-05; thresholds are guesses)."""
    def test_mix_and_previous(self):
        import longform
        seg = lambda i, typ, t0, t1, **d: {"id": i, "type": typ, "t0": t0, "t1": t1, "data": d}
        segs = [seg("a", "panel", 0, 70, image="x.png"), seg("b", "panel", 70, 80, frames=["x.png"]), seg("c", "map", 80, 90),
                seg("d", "statement", 90, 100, text="t")]
        self.assertEqual(longform.technique_mix(segs), {"still": 0.7, "flipbook": 0.1, "map": 0.1, "text": 0.1})
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); film, prev = root / "ep2", root / "ep1"
            film.mkdir(); (prev / "out").mkdir(parents=True)
            line, fl = longform.technique_flags(film, segs, {})
            self.assertIn("still 70%", line); self.assertIn("no \"previous\"", line)
            self.assertEqual(len(fl), 1); self.assertIn("still carries 70%", fl[0])
            self.assertEqual(json.loads((film / "out" / "technique_mix.json").read_text())["still"], 0.7)
            (prev / "out" / "technique_mix.json").write_text(json.dumps({"still": 0.65, "map": 0.2, "text": 0.15}))
            line, fl = longform.technique_flags(film, segs, {"previous": "../ep1"})
            self.assertTrue(any("the same as ep1" in x for x in fl), fl)
            (prev / "out" / "technique_mix.json").write_text(json.dumps({"map": 0.6, "still": 0.4}))
            line, fl = longform.technique_flags(film, segs, {"previous": "../ep1"})
            self.assertFalse(any("the same as" in x for x in fl)); self.assertIn("apart from ep1", line)
            # federal v3, 2026-12-05: the lawn episode had no timeline.js; read its script.json and clips, one folder down
            (prev / "out" / "technique_mix.json").unlink()
            lawn = prev / "film"; (lawn / "narration").mkdir(parents=True)
            (lawn / "script.json").write_text(json.dumps({"title": "l", "segments": [
                {"id": "a", "type": "panel", "data": {"image": "x.png"}}, {"id": "b", "type": "map", "hold": 1.0}]}))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=3", str(lawn / "narration" / "a.mp3")], check=True)
            mix, how = longform.previous_mix(prev)
            self.assertIn("estimated", how); self.assertGreater(mix["still"], 0.7); self.assertIn("map", mix)
            self.assertIsNone(longform.previous_mix(root / "nothing")[0])

class Substance(unittest.TestCase):
    """lines refuses to hand over narration until the episode says what it adds and where it stands (policy 1311392)."""
    def test_lines_needs_substance(self):
        import argparse, longform
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); film = root / "ep2"; film.mkdir()
            sc = {"title": "t", "segments": [{"id": "s1", "narration": "Plain words here."}]}
            (film / "script.json").write_text(json.dumps(sc))
            with self.assertRaises(SystemExit) as e:
                longform.cmd_lines(argparse.Namespace(film=str(film), allow_homographs=False, json=False))
            self.assertIn('no "substance"', str(e.exception))
            bad = dict(SUBSTANCE, new="Something new.", same_outcome=True, stance_by="", crowd_attributed=None)
            p = longform.substance_problems(film, dict(sc, substance=bad))
            self.assertEqual([x.split(":")[0] for x in p], ['substance "new"', 'substance "same_outcome"', 'substance "stance_by"',
                                                           'substance "crowd_attributed"'])
            self.assertEqual(longform.substance_problems(film, dict(sc, substance=SUBSTANCE)), [])
            # the same M1 sentence as another film beside it
            (root / "ep1").mkdir(); (root / "ep1" / "script.json").write_text(json.dumps(dict(sc, substance=SUBSTANCE)))
            p = longform.substance_problems(film, dict(sc, substance=SUBSTANCE))
            self.assertEqual(len(p), 1); self.assertIn("ep1", p[0])
            self.assertEqual(longform.substance_problems(film, dict(sc, short_of={"film": "../ep1"})), [])     # a cut Short
            (film / "script.json").write_text(json.dumps(dict(sc, substance=dict(SUBSTANCE, new=SUBSTANCE["new"] + " Again."))))
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                longform.cmd_lines(argparse.Namespace(film=str(film), allow_homographs=False, json=False))
            self.assertIn("s1\tPlain words here.", out.getvalue())

class Motion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.still, cls.moving = Path(cls.tmp.name) / "still.mp4", Path(cls.tmp.name) / "moving.mp4"
        clip(cls.still, True); clip(cls.moving, False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_still_opening_fails(self):
        floor, f = motioncheck.check(motioncheck.windows(self.still))
        self.assertTrue(any("first 3 s" in x for x in f), f)

    def test_moving_passes(self):
        floor, f = motioncheck.check(motioncheck.windows(self.moving))
        self.assertEqual(f, [])

    def test_marked_still_is_excused(self):
        floor, f = motioncheck.check(motioncheck.windows(self.still), stills=[(0.0, 2.5)])
        self.assertEqual(f, [])


class Overlap(unittest.TestCase):
    CAPTION = {"k": "text", "s": "CERTIFIED DIVER", "b": [100, 100, 300, 60]}
    PAD = {"k": "paint", "b": [150, 90, 200, 80]}

    def test_covered_caption_fails(self):
        self.assertEqual(len(overlapcheck.faults([self.CAPTION, self.PAD])), 1)

    def test_paint_drawn_before_text_passes(self):
        self.assertEqual(overlapcheck.faults([self.PAD, self.CAPTION]), [])

    def test_intended_overlap_passes(self):
        self.assertEqual(overlapcheck.faults([self.CAPTION, dict(self.PAD, over=True)]), [])

    def test_key_prop_is_protected(self):
        card = {"k": "box", "what": "certification card", "key": True, "b": [100, 100, 300, 200]}
        self.assertEqual(len(overlapcheck.faults([card, self.PAD])), 1)

    def test_source_line_is_not_protected(self):
        self.assertEqual(overlapcheck.faults([dict(self.CAPTION, role="source"), self.PAD]), [])


def text_on(ground, ink, w=60, h=20):
    """A picture of three 'glyphs' (bars) in colour ink on a ground, and the same ground without them."""
    behind = np.zeros((h, w, 3), np.uint8) + np.array(ground, np.uint8)
    drawn = behind.copy()
    for x0 in (5, 25, 45):
        drawn[4:16, x0:x0 + 8] = ink
    return drawn, behind


class Contrast(unittest.TestCase):
    def test_wcag_ratio(self):
        white, black = readcheck.luminance(np.array([[[255, 255, 255]]], np.uint8)), readcheck.luminance(np.array([[[0, 0, 0]]], np.uint8))
        self.assertAlmostEqual(float(readcheck.ratio(white, black)[0, 0]), 21.0, places=2)
        grey = readcheck.luminance(np.array([[[118, 118, 118]]], np.uint8))      # #767676 is 4.54:1 on white
        self.assertAlmostEqual(float(readcheck.ratio(white, grey)[0, 0]), 4.54, places=1)

    def test_glyphs_split_and_pass(self):
        g = readcheck.glyph_contrasts(*text_on((255, 255, 255), (0, 0, 0)))
        self.assertEqual(len(g), 3)
        self.assertTrue(all(r > 20 for _, _, r in g), g)

    def test_low_contrast_fails(self):
        r, n = readcheck.worst_contrast(*text_on((200, 200, 200), (150, 150, 150)))
        self.assertLess(r, 3.0)

    def test_one_glyph_on_a_matching_patch_is_the_worst(self):
        drawn, behind = text_on((255, 255, 255), (0, 0, 0))
        behind[:, 40:60] = (20, 20, 20); drawn[:, 40:60] = (20, 20, 20)
        drawn[4:16, 45:53] = (0, 0, 0)               # the third glyph sits on a near-black patch
        r, n = readcheck.worst_contrast(drawn, behind)
        self.assertLess(r, 1.5)

    def test_invisible_text_is_ratio_one(self):
        drawn, behind = text_on((90, 90, 90), (91, 91, 91))
        self.assertEqual(readcheck.worst_contrast(drawn, behind), (1.0, 0))


def frames(levels, w=48, h=36, part=1.0):
    """Frames whose left `part` of the width has the given grey levels, the rest mid grey."""
    for v in levels:
        f = np.full((h, w, 3), 128, np.uint8)
        f[:, :int(w * part)] = v
        yield f


class FlashRate(unittest.TestCase):
    def test_five_flashes_a_second_fail(self):
        lv = ([0] * 3 + [255] * 3) * 10                   # 30 fps: 5 black-white cycles a second for 2 s
        self.assertTrue(readcheck.flash_frames(frames(lv), 30, 48, 36))

    def test_two_flashes_a_second_pass(self):
        lv = ([0] * 8 + [255] * 7) * 4                    # 2 cycles a second
        self.assertEqual(readcheck.flash_frames(frames(lv), 30, 48, 36), [])

    def test_small_dim_change_passes(self):
        lv = ([100] * 3 + [110] * 3) * 10                 # fast, but a change far under 0.1 relative luminance
        self.assertEqual(readcheck.flash_frames(frames(lv), 30, 48, 36), [])

    def test_bright_pair_passes(self):
        lv = ([235] * 3 + [255] * 3) * 10                 # both states over 0.8: no flash under WCAG
        self.assertEqual(readcheck.flash_frames(frames(lv), 30, 48, 36), [])

    def test_small_area_passes(self):
        lv = ([0] * 3 + [255] * 3) * 10
        self.assertEqual(readcheck.flash_frames(frames(lv, part=0.04), 30, 48, 36), [])

    def test_video(self):
        with tempfile.TemporaryDirectory() as d:
            v = Path(d) / "strobe.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:size=160x90:rate=30:duration=2",
                            "-vf", "geq=lum='if(lt(mod(N,6),3),16,235)':cb=128:cr=128", "-pix_fmt", "yuv420p", str(v)], check=True)
            self.assertTrue(readcheck.flash_spans(v))


class MapBoil(unittest.TestCase):
    """The map's boil steps every 8th frame on purpose; final passes exactly those frames to the pop check."""

    def test_frames_inside_map_segments_only(self):
        import longform
        segs = [{"type": "map", "t0": 1.0, "t1": 2.0}, {"type": "stat", "t0": 2.0, "t1": 3.0}]
        self.assertEqual(sorted(longform.map_boil_steps(segs)), [32, 40, 48, 56])
        self.assertEqual(sorted(longform.map_boil_steps(segs[:1], end=2.5)), [32, 40, 48, 56, 64, 72])

    def test_final_asks_for_the_mix(self):
        import argparse
        import longform
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "out").mkdir()
            with self.assertRaises(SystemExit) as e:
                longform._final(argparse.Namespace(film=d))
            self.assertIn("run `longform.py mix", str(e.exception.code))


class PartialRender(unittest.TestCase):
    TL = {"duration": 40.0, "segments": [{"id": "a", "type": "panel", "t0": 0.3, "t1": 10.0},
                                         {"id": "b", "type": "map", "t0": 10.0, "t1": 12.0},
                                         {"id": "c", "type": "map", "t0": 12.0, "t1": 14.0},
                                         {"id": "d", "type": "stat", "t0": 14.0, "t1": 40.0}]}

    def test_parts_cut_at_segments_and_heads(self):
        import longform
        r = longform.part_ranges(self.TL, 1200)
        self.assertEqual(r[0], (0, 9))                      # before the first segment
        self.assertIn((300, 318), r)                        # b's head (0.6 s), then the rest of b
        self.assertTrue(all(b - a <= longform.CHUNK for a, b in r))
        self.assertEqual([x for p in r for x in p][1:-1:2], [x for p in r for x in p][2::2])   # contiguous

    def test_map_brings_its_run_and_ranges_check(self):
        import longform
        self.assertEqual(longform.segment_pick(self.TL, "c", None, None), ["b", "c"])
        self.assertEqual(longform.segment_pick(self.TL, None, "a", "a"), ["a"])
        with self.assertRaises(SystemExit):
            longform.segment_pick(self.TL, "zz", None, None)


    def test_map_change_splices_every_map_segment(self):
        import copy, json, os, time
        import longform
        with tempfile.TemporaryDirectory() as d:
            film, parts = Path(d), Path(d, "out", "parts")
            (film / "maps").mkdir(); (film / "maps" / "tile.png").write_bytes(b"x")
            parts.mkdir(parents=True)
            tl = copy.deepcopy(self.TL); tl["map"] = {"proj": 1}
            n = int(tl["duration"] * 30); ranges = longform.part_ranges(tl, n)
            for i0, i1 in ranges:
                (parts / f"p{i0:07d}-{i1:07d}.mp4").write_bytes(b"v")
            longform.write_manifest(film, tl, parts, 1.0)
            new = copy.deepcopy(tl); new["map"] = {"proj": 2}; new["segments"][2]["data"] = {"camera": {"zoom": 2}}
            dirty, only = longform.partial_problems(film, new, parts, ["c"], 1.0, ranges)
            self.assertEqual(only, ["b", "c"])
            self.assertTrue(all(a < 14 * 30 + 18 and b > 10 * 30 for a, b in dirty))   # only b, c and d's head
            # a tile repainted with no timeline change: the map segments again, nothing else
            time.sleep(0.01); (film / "maps" / "tile.png").write_bytes(b"yy")
            dirty, only = longform.partial_problems(film, tl, parts, ["b", "c"], 1.0, ranges)
            self.assertEqual(only, ["b", "c"])
            # a change outside the map still refuses
            other = copy.deepcopy(tl); other["grade"] = {"vignette": 0.5}
            with self.assertRaises(SystemExit):
                longform.partial_problems(film, other, parts, ["b", "c"], 1.0, ranges)

    def test_engine_code_and_named_cues(self):
        # the first cel render mixed chunks from before and after an engine pull: a step at every old/new join
        import copy, os
        import longform
        with tempfile.TemporaryDirectory() as d:
            film, parts = Path(d), Path(d, "out", "parts")
            parts.mkdir(parents=True)
            tl = copy.deepcopy(self.TL); tl["cues"] = [{"seg": "a", "at": "x", "t": 1.0}, {"seg": "c", "at": "y", "t": 12.0}]
            n = int(tl["duration"] * 30); ranges = longform.part_ranges(tl, n)
            for i0, i1 in ranges:
                (parts / f"p{i0:07d}-{i1:07d}.mp4").write_bytes(b"v")
            longform.write_manifest(film, tl, parts, 1.0)
            new = copy.deepcopy(tl); new["cues"][1]["t"] = 12.5; new["segments"][2]["data"] = {"x": 1}
            longform.partial_problems(film, new, parts, ["c"], 1.0, ranges)          # c's own cue moved: fine
            tl2 = dict(new, script_sha="after-the-edit")                             # script.json edited for c only
            longform.partial_problems(film, tl2, parts, ["c"], 1.0, ranges)
            other = copy.deepcopy(new); other["cues"][0]["t"] = 1.5
            with self.assertRaises(SystemExit) as e:
                longform.partial_problems(film, other, parts, ["c"], 1.0, ranges)
            self.assertIn("cues changed in segments that are not named", str(e.exception))
            s0 = longform.render_stamp(film, 1.0)
            old = os.environ.get("MS_FRAME_FORMAT")
            os.environ["MS_FRAME_FORMAT"] = "png"
            try:
                self.assertNotEqual(longform.render_stamp(film, 1.0), s0)            # engine render settings are in the stamp
                with self.assertRaises(SystemExit) as e:
                    longform.partial_problems(film, new, parts, ["c"], 1.0, ranges)
                self.assertIn("render code changed", str(e.exception))
            finally:
                if old is None: os.environ.pop("MS_FRAME_FORMAT", None)
                else: os.environ["MS_FRAME_FORMAT"] = old


class RenderWhatChanged(unittest.TestCase):
    # owner, 2026-11-29: "just render what it needs to render whenever it needs to iterate vs. re-rendering the entire
    # thing for an hour each time"
    TL = {"duration": 12.0, "segments": [
        {"id": "a", "type": "statement", "t0": 0.0, "t1": 3.0, "data": {"text": "One"}, "counter": {"value": "−$100", "label": "Cash"}},
        {"id": "b", "type": "statement", "t0": 3.0, "t1": 6.0, "data": {"text": "Two"}, "tracker": {"value": 1, "label": "Lawns"}},
        {"id": "c", "type": "chart", "t0": 6.0, "t1": 9.0, "data": {"x": {"ticks": [1, 2]}, "series": [{"label": "A", "points": [[1, 1], [2, 2]]}]},
         "counter": {"value": "−$50"}},
        {"id": "d", "type": "statement", "t0": 9.0, "t1": 12.0, "data": {"text": "Four"}, "counter": {"value": "$10"}}]}

    def _finished(self, d, tl):
        import longform
        film, parts = Path(d), Path(d, "out", "parts")
        parts.mkdir(parents=True)
        ranges = longform.part_ranges(tl, int(tl["duration"] * 30))
        for i0, i1 in ranges:
            (parts / f"p{i0:07d}-{i1:07d}.mp4").write_bytes(b"v")
        longform.write_manifest(film, tl, parts, 1.0)
        return film, parts

    def test_plan_redoes_the_changed_segments_and_what_carries(self):
        import copy, longform
        with tempfile.TemporaryDirectory() as d:
            film, parts = self._finished(d, self.TL)
            plan = lambda tl: longform.plan_changes(film, tl, parts, 1.0, probe=False)
            new = copy.deepcopy(self.TL); new["segments"][1]["data"]["text"] = "Two!"
            self.assertEqual(plan(new), ({"b": "its entry changed"}, []))
            new = copy.deepcopy(self.TL); new["segments"][0]["counter"]["value"] = "−$90"
            self.assertEqual(sorted(plan(new)[0]), ["a", "b", "c"])          # the card shows on b, and c counts from it
            new = copy.deepcopy(self.TL); new["segments"][2]["t1"] = new["segments"][3]["t0"] = 9.5
            self.assertEqual(sorted(plan(new)[0]), ["c", "d"])               # from the first segment that moved
            new = copy.deepcopy(self.TL); new["cues"] = [{"seg": "d", "at": "x", "t": 10.0}]
            self.assertEqual(sorted(plan(new)[0]), ["d"])
            new = copy.deepcopy(self.TL); new["palette"] = {"INK": "#000000"}
            self.assertEqual(plan(new), (None, ["film-wide setting changed: palette"]))   # without probing, a whole render
            self.assertEqual(longform.plan_changes(film, self.TL, parts, 0.5)[1][0][:22], "render settings change")

    def test_comments_are_not_engine_changes(self):
        import longform
        a = "def f(x):\n    \"\"\"doc\"\"\"\n    # note\n    return x + 1\n"
        self.assertEqual(longform._code_shape(a), longform._code_shape("def f(x):\n    return x + 1\n"))
        self.assertNotEqual(longform._code_shape(a), longform._code_shape("def f(x):\n    return x + 2\n"))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_render_redoes_only_what_changed(self):
        import argparse, copy, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            def write(tl): (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            write(self.TL)
            (film / "script.json").write_text(json.dumps({"segments": []}))
            args = lambda **k: argparse.Namespace(**dict(dict(film=str(film), scale=0.25, only=None, seg_from=None, seg_to=None, fresh=False,
                                                              plan=False, skip_gate=True, allow_spread=True, workers=2, retries=0), **k))
            def go(**k):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    longform.cmd_render(args(**k))
                return buf.getvalue()
            go()
            parts = film / "out" / "parts"
            kept = {p.name: p.stat().st_mtime_ns for p in parts.glob("p*.mp4")}
            # a comment in the page code: drawn again frame by frame, nothing differs, nothing is redone
            html = (film / "film.html").read_text()
            (film / "film.html").write_text(html.replace("<script>", "<script>\n// a note", 1))
            out = go()
            self.assertIn("0 of 4 segment(s) changed", out)
            # a page change that shows only on the chart: only c (and d's head) is redone
            (film / "film.html").write_text(html.replace("B.chart = (s, g) => {", "B.chart = (s, g) => { s.data.title = 'Changed';", 1))
            out = go(plan=True)
            self.assertIn("1 of 4 segment(s) changed", out); self.assertIn("c: draws differently", out)
            out = go()
            now = {p.name: p.stat().st_mtime_ns for p in parts.glob("p*.mp4")}
            redone = sorted(k for k in now if now[k] != kept.get(k))
            self.assertTrue(redone and all(180 <= int(k[1:8]) < 288 for k in redone), redone)    # c's parts and d's head
            self.assertTrue((film / "out" / "silent.mp4").exists())
            # a re-timed tail: from the first segment that moved
            tl = copy.deepcopy(self.TL); tl["segments"][3]["t1"] = tl["duration"] = 12.5
            write(tl)
            out = go(plan=True)
            self.assertIn("d: timing moved from d on", out); self.assertIn("1 of 4", out)


class CheckSampling(unittest.TestCase):
    # lawn care round 6, 2026-11-30: 21 contrast flags were all the sampler (a moment past the cut, or on a whip)
    def test_contrast_moments_stay_in_the_segment_and_off_whips(self):
        import longform
        b = {"t": 10.0, "hold": 4.0}
        seg = {"id": "s", "t0": 9.0, "t1": 13.5}
        ts = longform.contrast_moments(b, seg, [], 3)
        self.assertEqual(ts[0], 10.0); self.assertAlmostEqual(ts[-1], 13.4)            # not 13.95, past the cut
        ts = longform.contrast_moments(b, seg, [{"t0": 11.57, "t1": 11.83}], 3)
        self.assertTrue(all(not 11.52 <= t <= 11.88 for t in ts), ts)                    # stepped off the whip
        self.assertEqual(len(ts), 3)
        self.assertEqual(longform.contrast_moments({"t": 13.45, "hold": 0.5}, seg, [], 3), [])   # nothing left inside

    def test_check_keeps_earlier_reports(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            longform.write_check_txt(film, "run one\n"); longform.write_check_txt(film, "run two\n")
            self.assertEqual((film / "review" / "check.txt").read_text(), "run two\n")
            hist = sorted((film / "review" / "check-history").glob("check-*.txt"))
            self.assertEqual([h.read_text() for h in hist], ["run one\n", "run two\n"])


class CalloutsOff(unittest.TestCase):
    def test_callout_cards_refused_where_the_film_turns_them_off(self):
        # owner, 2026-11-30 (lawn care round 6): no floating callout boxes; every figure is lettered on a drawn prop
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            segs = [{"id": "s1", "type": "panel", "data": {"image": "a.png", "callouts": [{"kind": "stat", "value": "$4"}]}},
                    {"id": "s2", "type": "panel", "data": {"image": "a.png", "screen": {"quad": [[0, 0], [1, 0], [1, 1], [0, 1]]}}}]
            self.assertEqual(longform.callout_problems(film, {}, segs), [])            # an older film keeps its callouts
            (film / "engine.json").write_text(json.dumps(longform.ENGINE_DEFAULTS))  # what init writes now
            p = longform.callout_problems(film, {}, segs)
            self.assertEqual(len(p), 1); self.assertIn("s1: 1 callout card(s)", p[0]); self.assertIn("panel screen", p[0])
            self.assertEqual(longform.callout_problems(film, {"callouts": True}, segs), [])   # script.json opts back in
            row = {"id": "s1", "opt_out": False, "region": {"px": [600, 400], "pos": "left"},
                   "candidates": [{"value": "$4", "shown": False}]}
            self.assertIn("drawn prop", longform.deadspace_flags([row], callouts=False)[0])
            self.assertIn("panel callout", longform.deadspace_flags([row])[0])


class CutawayAndCallouts(unittest.TestCase):
    def test_callout_landings_are_allowed_hits(self):
        # Survive Year 1 v41a, 2026-11-29: a stat callout with a point leader landing on "haulers" was final's last pop
        import longform
        segs = [{"id": "v41a", "type": "panel", "t0": 730, "t1": 736, "data": {"callouts": [{"kind": "stat", "t": 733.58, "point": [0.4, 0.5]}, {"kind": "note"}]}},
                {"id": "m", "type": "map", "t0": 736, "t1": 740, "data": {"callouts": [{"t": 737}]}}]
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b in longform.callout_hits(segs)], [(733.48, 734.68)])
        self.assertTrue(any(a <= 22005 / 30 <= b for a, b in longform.callout_hits(segs)))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_cutaway_drifts_like_a_stat(self):
        # Survive Year 1 an02, 2026-11-29: a cutaway held still and failed final's motion check; "camera" did nothing
        import json, longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            seg = {"id": "an02", "type": "cutaway", "t0": 0, "t1": 8, "data": {"subject": "unit", "person": "man", "parts": [
                {"label": "Waste tank", "rect": [0.05, 0, 1.0, 0.5], "t": 2.0}, {"label": "Vent pipe", "rect": [0.9, 0.5, 0.08, 1.7], "t": 4.0}]}}
            tl = {"duration": 8, "stat_drift": True, "sizes": {"unit": {"h": 2.3, "w": 1.1, "d": 1.2}, "man": {"h": 1.78}}, "segments": [seg]}
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            def write(): (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            top = """(() => { const g = document.querySelector('#scenes > [data-seg=an02]'), st = document.getElementById('stage').getBoundingClientRect();
                       return g.getBoundingClientRect().top - st.top; })()"""
            write()
            with render.Film(film) as f:
                f.seek(1.0); a = f.page.evaluate(top)
                f.seek(7.8); b = f.page.evaluate(top)
                self.assertGreater(a - b, 60)                 # it rises, about 14 px/s
                self.assertGreater(b, 50)                     # and stays below the top margin
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
            seg["data"]["drift"] = False; seg["data"]["camera"] = "slow-push"
            write()
            with render.Film(film) as f:
                tf = "document.querySelector('#scenes > [data-seg=an02]').getAttribute('transform')"
                f.seek(1.0); a = f.page.evaluate(tf)
                f.seek(7.8); self.assertEqual(f.page.evaluate(tf), a)      # no camera move at all
                self.assertIn('a cutaway has no "camera"', " ".join(f.page.evaluate("window.STUDIO.warnings || []")))


class AiTells(unittest.TestCase):
    # owner, 2026-11-29, on "his own books, published by Jobber": "make sure it's always penalized for using this in any
    # text we plan to display anywhere"
    def test_tacked_on_clauses_are_caught(self):
        import tells
        bad = ["He sold his own books, published by Jobber.", "The units, built by PolyJohn, last ten years.",
               "Jobber, which was founded by two brothers, prints them.", "PolyJohn, founded in 1965, makes them.",
               "Ask Jobber, a publisher based in Ohio.", "A slow spring, followed by a rush in May.",
               "Prices rose, driven by fuel.", "The company, originally launched in Texas, grew."]
        for b in bad:
            self.assertTrue(tells.find(b), b)
        good = ["Jobber, a small Ohio publisher, printed them.", "Cleaned by hand, it takes an hour.", "Each unit is serviced by a truck.",
                "He left by the back door.", "That estimate, based on county numbers, holds.", "He published his own books through Jobber.",
                "A truck costs $60,000, and most people finance it."]
        for g in good:
            self.assertFalse(tells.find(g), g)
        self.assertFalse(tells.find("his own books, published by Jobber", allow=["published by Jobber"]))
        self.assertEqual(tells.main([]), 2)

    def test_lines_and_upload_stop_on_a_tell(self):
        import argparse, longform, youtube
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            sc = {"title": "Survive Year 1", "segments": [{"id": "s1", "narration": "He sold his own books, published by Jobber."}]}
            self.assertTrue(longform.tell_problems(film, sc, page=False))
            sc["allow_tells"] = ["published by Jobber"]
            self.assertFalse(longform.tell_problems(film, sc, page=False))
            (film / "script.json").write_text(json.dumps({"title": "t", "substance": SUBSTANCE,
                                                          "segments": [{"id": "s1", "narration": "A truck, built by Ford, hauls it."}]}))
            with self.assertRaises(SystemExit) as e:
                longform.cmd_lines(argparse.Namespace(film=str(film), allow_homographs=False))
            self.assertIn("AI tells", str(e.exception))
            loc = film / "loc.json"; loc.write_text(json.dumps({"en-GB": {"title": "Units, built by PolyJohn"}, "es": {"title": "Unidades, hechas por PolyJohn"}}))
            a = argparse.Namespace(title="Year one", allow_tell=None, localizations=str(loc))
            with self.assertRaises(SystemExit) as e:
                youtube.tell_check(a, "Plain words.", "en")
            self.assertIn("en-GB title", str(e.exception))
            a.localizations = None
            youtube.tell_check(a, "Plain words.", "en")                         # clean: passes
            youtube.tell_check(argparse.Namespace(title="Libros, publicados por Jobber", allow_tell=None, localizations=None), "", "es")

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_check_reads_what_the_page_shows(self):
        import longform
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "p.png")
            seg = {"id": "v1", "type": "panel", "t0": 0, "t1": 4, "data": {"image": "panels/p.png", "screen": {
                   "quad": [[0.3, 0.3], [0.7, 0.3], [0.7, 0.6], [0.3, 0.6]], "lines": ["The guide, written by an old hauler"]}}}
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": [seg]}) + ";\n")
            hits = longform.tell_problems(film, {"segments": [{"id": "v1", "narration": "Plain words."}]})
            self.assertEqual(len(hits), 1, hits)
            self.assertIn("on screen (screen)", hits[0])


class RunwayHud(unittest.TestCase):
    # lawn care Survive Year 1, 2026-11-29: the owner picked "Runway HUD and stat card": an owner stat card (start and
    # verdict, real figures only), a cash bar that drains and refills, a corner counter for lawns
    SEGS = [
        {"id": "s1", "type": "title", "t0": 0, "t1": 6, "data": {"text": "Month 0"},
         "statcard": {"title": "You, day one", "t": 0.5, "rows": [{"label": "Cash", "value": "−$11,600", "src": "H1", "t": 1.0},
                      {"label": "Lawns", "value": "0", "src": "H", "t": 1.6}, {"label": "First month ahead", "value": "?", "t": 2.2}]}},
        {"id": "s2", "type": "title", "t0": 6, "t1": 12, "data": {"text": "April"},
         "counter": {"value": "−$11,250", "label": "Cash", "bar": True, "t": 6.2, "hero": False}, "tracker": {"value": 1, "label": "Lawns", "of": 16, "t": 6.4}},
        {"id": "s3", "type": "title", "t0": 12, "t1": 16, "data": {"text": "May"},
         "counter": {"value": "−$11,730", "t": 12.2, "hero": False}, "tracker": {"value": 2, "t": 13}},
        {"id": "s4", "type": "title", "t0": 16, "t1": 20, "data": {"text": "October"},
         "counter": {"value": "−$3,266", "t": 16.2, "hero": False}, "tracker": {"value": 16, "t": 17}},
        {"id": "s5", "type": "title", "t0": 20, "t1": 28, "data": {"text": "Year end"}, "counter": None, "tracker": None,
         "statcard": {"title": "You, day one", "t": 20.3, "rows": [{"label": "Cash", "value": "−$3,620", "src": "H6", "t": 21},
                      {"label": "Lawns", "value": "16", "src": "H", "t": 22}, {"label": "First month ahead", "value": "May", "t": 23}],
                      "verdict": {"text": "Still in the red", "tone": "neg", "t": 24.5}}},
    ]

    def test_pace_counts_the_cues(self):
        import pace
        def worded(x):              # timeline leaves "at" beside every word time it resolves
            if isinstance(x, dict):
                return {k: worded(v) for k, v in x.items()} | ({"at": "w"} if "t" in x else {})
            return [worded(v) for v in x] if isinstance(x, list) else x
        self.assertEqual(pace.events(worded(self.SEGS[4])), [20, 20.3, 21, 22, 23, 24.5])
        self.assertIn(13, pace.events(worded(self.SEGS[2])))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_stat_card_bar_and_tracker(self):
        import longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 28, "segments": self.SEGS}) + ";\n")
            bar = "(() => { const r = [...document.querySelectorAll('#svg rect[rx=\"3\"]')].find(e => e.style.display !== 'none' && +e.getAttribute('height') > 10); return r ? +r.getAttribute('width') : null; })()"
            dim = "document.getElementById('scenes').getAttribute('opacity')"
            with render.Film(film) as f:
                def seen(t):
                    f.seek(t); return " | ".join(f.page.evaluate(longform.VISIBLE_TEXT) if isinstance(f.page.evaluate(longform.VISIBLE_TEXT), list) else [])
                f.seek(0.8); early = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(2.6); start = str(f.page.evaluate(longform.VISIBLE_TEXT)); d1 = f.page.evaluate(dim)
                f.seek(2.6); d2 = f.page.evaluate(dim)
                f.seek(7.0); calm = f.page.evaluate(dim); w_apr = f.page.evaluate(bar); apr = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(15.0); w_may = f.page.evaluate(bar); may = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(19.5); w_oct = f.page.evaluate(bar); octo = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(20.8); before = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(23.5); after = str(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(25.5); stamped = str(f.page.evaluate(longform.VISIBLE_TEXT))
                warns = " ".join(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
        self.assertNotIn("−$11,600", early)                       # a row waits for its word
        self.assertIn("−$11,600", start); self.assertIn("FIRST MONTH AHEAD", start)
        self.assertAlmostEqual(float(d1), 0.3, places=2); self.assertEqual(d1, d2)      # the scene steps back, the same on every seek
        self.assertIsNone(calm)                                    # and comes back with the card gone
        self.assertIn("/ 16", apr); self.assertIn("2", may); self.assertIn("16", octo)
        self.assertLess(w_may, w_apr); self.assertGreater(w_oct, 3 * w_may)              # drains with a cost, refills with income
        self.assertIn("−$11,600", before); self.assertNotIn("−$3,620", before)          # the verdict card starts from the old figure
        self.assertIn("−$3,620", after); self.assertIn("May", after)
        self.assertNotIn("STILL IN THE RED", after); self.assertIn("STILL IN THE RED", stamped)
        self.assertIn('row "First month ahead" (May) has no "src"', warns)                # real figures only
        self.assertNotIn('"Cash"', warns)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_open_value_on_a_verdict_warns(self):
        import longform, render
        seg = {"id": "v", "type": "title", "t0": 0, "t1": 6, "data": {"text": "x"},
               "statcard": {"title": "You", "rows": [{"label": "Cash", "value": "?"}], "verdict": "Survived"}}
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 6, "segments": [seg]}) + ";\n")
            with render.Film(film) as f:
                warns = " ".join(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
        self.assertIn('is still "?" on a verdict card', warns)


class ChartLeadIn(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_chart_slides_in_while_it_waits_for_its_first_line(self):
        # Survive Year 1 v38b, 2026-11-29: an empty chart held 3.8 s before its first line and failed final's motion check
        import json, longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            def cam_x(first, **extra):
                seg = {"id": "c", "type": "chart", "t0": 0, "t1": 8, "data": dict({"x": {"ticks": [1, 2, 3]}, "y": {"format": "money"},
                       "series": [{"label": "People", "points": [[1, 0], [2, 5000], [3, 9000]], "t": first}]}, **extra)}
                (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": [seg]}) + ";\n")
                xs = []
                with render.Film(film) as f:
                    for t in (0.5, 2.0, first, first + 1):
                        f.seek(t); xs.append(f.page.evaluate("(() => { const m = document.querySelector('#scenes > [data-seg=c]').getCTM(); return m.e; })()"))
                    self.assertFalse(f.errors)
                return xs
            still = cam_x(3.8, lead_pan=False)                                # the slow push alone
            pan = [p - q for p, q in zip(cam_x(3.8), still)]
            self.assertGreater(pan[0] - pan[1], 15); self.assertGreater(pan[1] - pan[2], 15)   # sliding left into place
            self.assertLess(abs(pan[2]), 0.5); self.assertLess(abs(pan[3]), 0.5)              # landed as the line starts
            self.assertAlmostEqual(pan[0], 16 * 3.3, delta=4)                                 # 16 px/s at 1080 lines
            early = [p - q for p, q in zip(cam_x(1.5), cam_x(1.5, lead_pan=False))]           # a line within 2 s: no slide
            self.assertLess(max(map(abs, early)), 0.5)


class PanelMotion(unittest.TestCase):
    def test_flags_only_quiet_panels(self):
        import longform
        est = {"still": [0.003] * 8, "busy": [0.5] * 8, "short": [0.0] * 3}
        floor, low = longform.motion_flags(est, floor=0.07)
        self.assertEqual([x[0] for x in low], ["still"])

    def test_floor_has_a_ceiling(self):
        import motioncheck
        busy = [1.7] * 40 + [0.25] * 4             # a busy film: a quarter of its median would be 0.425
        floor, faults = motioncheck.check(busy, first=0)
        self.assertEqual(floor, 0.2)
        self.assertEqual(faults, [])
        self.assertEqual(motioncheck.floor_of([0.3] * 9), 0.075)
        self.assertEqual(motioncheck.check([1.7] * 40 + [0.1] * 4, first=0)[1][0].split(":")[0], "20.0-22.0 s")


class StillsRoute(unittest.TestCase):
    """Owner's rule (2026-11-25): turbo stills are drafts; full-quality models ship."""
    CLI = Path(__file__).resolve().parent.parent / "assets" / "colab" / "cli"

    def run_jobs(self, d, *extra):
        Path(d, "shots.json").write_text('{"style": "ink", "shots": [{"id": "a", "prompt": "a yard"}]}')
        return subprocess.run(["python3", str(self.CLI / "shots_to_jobs.py"), str(Path(d, "shots.json")), str(Path(d, "in")), *extra],
                              capture_output=True, text=True)

    def test_default_is_full_quality_and_turbo_needs_draft(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            r = self.run_jobs(d)
            self.assertEqual(r.returncode, 0, r.stderr)
            m = json.loads(Path(d, "in", "model.json").read_text())
            self.assertFalse(m.get("draft"))
            self.assertGreater(m["call"]["num_inference_steps"], 20)
            self.assertNotEqual(self.run_jobs(d, "--model", "z-image-turbo").returncode, 0)
            self.assertEqual(self.run_jobs(d, "--model", "z-image-turbo", "--draft").returncode, 0)
            self.assertEqual(self.run_jobs(d, "--model", "qwen-image-2512").returncode, 0)
            self.assertEqual(Path(d, "in", "min_vram_gb").read_text(), "40")

    def test_render_refuses_draft_stills(self):
        import longform
        try:
            from PIL import Image
            from PIL.PngImagePlugin import PngInfo
        except ImportError:
            self.skipTest("PIL not installed")
        with tempfile.TemporaryDirectory() as d:
            i = PngInfo(); i.add_text("motion-studio-model", "z-image-turbo"); i.add_text("motion-studio-draft", "1")
            Image.new("RGB", (8, 8)).save(Path(d, "a.png"), pnginfo=i); Image.new("RGB", (8, 8)).save(Path(d, "b.png"))
            segs = [{"id": "s1", "type": "panel", "data": {"image": "a.png"}}, {"id": "s2", "type": "panel", "data": {"image": "b.png"}}]
            self.assertEqual([x.split(":")[0] for x in longform.draft_stills(Path(d), segs)], ["s1"])


class LtxLane(unittest.TestCase):
    """LTX-2.5 beside Wan 2.2 on Colab (owner's pick, 2026-11-28): the same jobs, a licence check before any GPU."""
    CLI = Path(__file__).resolve().parent.parent / "assets" / "colab" / "cli"

    def test_wan_job_becomes_the_same_shot(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("remote_ltx_render", self.CLI / "remote_ltx_render.py")
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)       # no torch needed: main() isn't run
        a = m.ltx_job({"id": "a", "image": "a.png", "motion": "rain falls", "lightning": True, "w": 832, "h": 480, "seed": 7})
        self.assertEqual((a["w"], a["h"], a["frames"], a["seed"]), (832, 480, 73, 7))   # 49 frames at 16 fps = 3.06 s -> 73 at 24
        self.assertEqual(a["frames"] % 8, 1); self.assertTrue(a["prompt"].endswith("rain falls"))
        b = m.ltx_job({"id": "b", "image": "b.png", "motion": "x", "ltx_steps": 12})
        self.assertEqual((b["w"], b["h"], b["frames"], b["steps"]), (1280, 704, 121, 12))
        self.assertNotIn("guidance", b)

    def fake_bin(self, d, curl_code):
        b = Path(d, "bin"); b.mkdir()
        (b / "curl").write_text(f"#!/bin/sh\nprintf {curl_code}\n"); (b / "curl").chmod(0o755)
        (b / "colab").write_text(f"#!/bin/sh\necho called >> {d}/colab-called\nexit 1\n"); (b / "colab").chmod(0o755)
        return b

    def batch(self, d):
        i = Path(d, "in"); i.mkdir()
        (i / "jobs.json").write_text(json.dumps([{"id": "s1", "image": "s1.png", "motion": "an empty road, rain falls", "seed": s}
                                                 for s in (1,)]))
        return i

    def test_refuses_before_any_gpu_without_access(self):
        with tempfile.TemporaryDirectory() as d:
            i = self.batch(d); b = self.fake_bin(d, 403)
            env = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", WAN_LINT="off", HF_TOKEN_FILE=str(Path(d, "none")))
            r = subprocess.run(["bash", str(self.CLI / "run_ab.sh"), str(i), str(Path(d, "out"))], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2); self.assertIn("no Hugging Face token", r.stdout)
            Path(d, "tok").write_text("hf_x")
            env["HF_TOKEN_FILE"] = str(Path(d, "tok"))
            r = subprocess.run(["bash", str(self.CLI / "run_ab.sh"), str(i), str(Path(d, "out"))], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2); self.assertIn("accept the terms at https://huggingface.co/Lightricks/LTX-2.5-Diffusers", r.stdout)
            self.assertFalse(Path(d, "colab-called").exists())

    def test_two_lanes_and_side_by_side(self):
        with tempfile.TemporaryDirectory() as d:
            i = self.batch(d); b = self.fake_bin(d, 200); Path(d, "tok").write_text("hf_x")
            runner = Path(d, "runner.sh")          # stands in for run_colab.sh: records its lane, writes a clip
            runner.write_text(f"""#!/bin/bash
echo "$COLAB_GPUS ${{SETUP:-wan}} ${{RENDER:-wan}}" >> {d}/lanes
fps=16; case "${{RENDER:-}}" in *ltx*) fps=24;; esac
ffmpeg -v error -y -f lavfi -i color=c=gray:s=320x180:r=$fps:d=1 -pix_fmt yuv420p "$2/s1.mp4"
""")
            env = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", WAN_LINT="off", HF_TOKEN_FILE=str(Path(d, "tok")), RUNNER=str(runner))
            env.pop("SETUP", None); env.pop("RENDER", None)
            r = subprocess.run(["bash", str(self.CLI / "run_ab.sh"), str(i), str(Path(d, "out"))], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(sorted(Path(d, "lanes").read_text().split("\n")[:2]),
                             ["A100 remote_ltx_setup.py remote_ltx_render.py", "L4 wan wan"])
            ab = Path(d, "out", "ab", "s1.mp4"); self.assertTrue(ab.exists(), r.stdout)
            w = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(ab)],
                               capture_output=True, text=True).stdout.strip()
            self.assertEqual(w, "1708,480")      # two 16:9 clips at 480 px high (854 each), side by side


class PaceProfile(unittest.TestCase):
    def test_numbers(self):
        import longform
        # new things at 0, 0.2 (merges into 0), 1, 3; shots at 0 and 4; 20 words over 5 s of voice; 4 sounds in 10 s
        p = longform.pace_profile([0, 0.2, 1, 3], 9, 10, 20, 5.0, [1, 2, 3, 4, 11], 0, 10, [0, 4])
        self.assertAlmostEqual(p["moving"], 0.9)
        self.assertEqual(p["new_every"], 2)            # gaps 1, 2, 7
        self.assertEqual(p["new_every_p90"], 7)
        self.assertEqual(p["shot_every"], 5.0)          # gaps 4, 6
        self.assertEqual(p["wps"], 4.0)
        self.assertEqual(p["sfx_10s"], 4.0)
        q = longform.pace_profile([], 0, 0, 0, 0, None, 0, 10)
        self.assertIsNone(q["sfx_10s"]); self.assertIsNone(q["wps"]); self.assertIn("run mix first", longform.pace_line(q))


class CodexStills(unittest.TestCase):
    """The ChatGPT-image route through the Codex CLI, against a fake codex: aspect and face re-rolls, crop, provenance."""
    FAKE = r"""
import os, sys, time
from PIL import Image
st = os.environ["FAKE_STATE"]; n = int(open(st).read()) if os.path.exists(st) else 0
open(st, "w").write(str(n + 1))
open(st + ".prompts", "a").write(sys.argv[-1] + "\n")
open(st + ".argv", "a").write(" ".join(sys.argv[1:-1]) + "\n")
w, h = [tuple(map(int, x.split("x"))) for x in os.environ["FAKE_SIZES"].split()][n]
d = os.path.join(os.environ["CODEX_IMAGES"], "sess%d" % n); os.makedirs(d, exist_ok=True)
Image.new("RGB", (w, h), (200, 150, 90)).save(os.path.join(d, "ig_%d.png" % n))
"""
    JUDGE = r"""
import os
st = os.environ["JUDGE_STATE"]; n = int(open(st).read()) if os.path.exists(st) else 0
open(st, "w").write(str(n + 1)); print("Looking.\n" + os.environ["JUDGE_SAYS"].split()[n])
"""

    def run_it(self, d, sizes, says, *extra, ok=True, shots=None, env_extra=None):
        import json, os
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("PIL not installed")
        Path(d, "fake.py").write_text(self.FAKE); Path(d, "judge.py").write_text(self.JUDGE)
        Path(d, "shots.json").write_text(json.dumps(shots or {"style": "ink", "faceless": True, "shots": [
            {"id": "a", "prompt": "a yard"}, {"id": "b", "prompt": "a truck", "faceless": False}]}))
        env = dict(os.environ, CODEX_CMD=f"python3 {d}/fake.py", CODEX_ARGS="", CODEX_IMAGES=f"{d}/gen",
                   FAKE_STATE=f"{d}/n", FAKE_SIZES=sizes, JUDGE_STATE=f"{d}/j", JUDGE_SAYS=says,
                   FACE_CHECK_CMD=f"python3 {d}/judge.py {{path}}", ANATOMY_CHECK_CMD="off")
        env.update(env_extra or {})
        env.pop("CODEX_STILLS_OK", None)
        return subprocess.run(["python3", str(Path(__file__).with_name("codex_stills.py")), f"{d}/shots.json", f"{d}/out",
                               *(["--allow-codex"] if ok else []), *extra], capture_output=True, text=True, env=env)

    def test_portrait(self):
        # cel style test, 2026-11-28: a vertical Short needs a portrait still, not a 576x1024 crop of a landscape one
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            shots = {"style": "ink", "aspect": "portrait", "shots": [{"id": "v", "prompt": "a yard"}]}
            r = self.run_it(d, "1536x1024 1024x1536", "", shots=shots)           # a landscape result is re-rolled
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("is not portrait", r.stdout)
            self.assertEqual(Image.open(f"{d}/out/v.png").size, (864, 1536))      # 9:16
            self.assertEqual(Image.open(f"{d}/out/originals/v.png").size, (1024, 1536))
            self.assertIn("portrait, 1024x1536", Path(d, "n.prompts").read_text())
            bad = {"style": "ink", "shots": [{"id": "w", "prompt": "a yard", "aspect": "square"}]}
            r = self.run_it(d, "1536x1024", "", "--check", ok=False, shots=bad)
            self.assertIn('"aspect" is "square"', r.stdout)

    def test_usage_limit_stops_the_run(self):
        # cel test, 2026-11-28: a limit answer still spent a second try on every shot (4 calls, 0 images)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "limit.py").write_text("import os, sys\nst = os.environ['FAKE_STATE']\n"
                                           "n = int(open(st).read()) if os.path.exists(st) else 0\nopen(st, 'w').write(str(n + 1))\n"
                                           "sys.stderr.write(\"ERROR: You've hit your usage limit. Try again at 3:14 PM.\\n\"); sys.exit(1)\n")
            r = self.run_it(d, "1536x1024", "", env_extra={"CODEX_CMD": f"python3 {d}/limit.py"})
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(Path(d, "n").read_text(), "1")                      # one call, no retry, no second shot
            self.assertIn("Try again at 3:14 PM", r.stderr)
            rv = Path(d, "out", "review.tsv").read_text()
            self.assertIn("a\tnot run: Codex usage limit", rv); self.assertIn("b\tnot run: Codex usage limit", rv)

    def test_limit_on_exit_0_and_the_reason_for_no_image(self):
        # cel test, 2026-11-28: the limit text as Codex prints it (curly apostrophe), and a shot that drew nothing twice
        # with no reason in the log
        with tempfile.TemporaryDirectory() as d:
            Path(d, "limit.py").write_text("import os, sys\nst = os.environ['FAKE_STATE']\n"
                                           "n = int(open(st).read()) if os.path.exists(st) else 0\nopen(st, 'w').write(str(n + 1))\n"
                                           "print(\"ERROR: You\u2019ve hit your usage limit. Upgrade to Pro, or try again at 8:13 PM.)\")\n")
            r = self.run_it(d, "1536x1024", "", env_extra={"CODEX_CMD": f"python3 {d}/limit.py"})
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(Path(d, "n").read_text(), "1"); self.assertIn("try again at 8:13 PM", r.stderr)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "talk.py").write_text("print('I made a plan for the picture but stopped before drawing it.')\n")
            r = self.run_it(d, "1536x1024", "", "--tries", "2", "--only", "a", env_extra={"CODEX_CMD": f"python3 {d}/talk.py"})
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                 # nothing landed: FAILED, not PARTIAL
            self.assertIn("Codex said: I made a plan for the picture", r.stdout)
            self.assertIn("(last: Codex said:", Path(d, "out", "review.tsv").read_text())

    def test_unreadable_image_is_a_failed_try(self):
        # Survive Year 1 cel, 2026-11-28: a corrupt image.png from Codex raised UnidentifiedImageError and ended a 25-shot run
        with tempfile.TemporaryDirectory() as d:
            Path(d, "bad.py").write_text(
                "import os\nfrom PIL import Image\nst = os.environ['FAKE_STATE']\n"
                "n = int(open(st).read()) if os.path.exists(st) else 0\nopen(st, 'w').write(str(n + 1))\n"
                "d = os.path.join(os.environ['CODEX_IMAGES'], 's%d' % n); os.makedirs(d, exist_ok=True)\n"
                "if n == 0: open(os.path.join(d, 'ig.png'), 'wb').write(b'\\x89PNG not really')\n"
                "else: Image.new('RGB', (1536, 1024), (200, 150, 90)).save(os.path.join(d, 'ig.png'))\n")
            r = self.run_it(d, "1536x1024", "", "--only", "a", env_extra={"CODEX_CMD": f"python3 {d}/bad.py", "FACE_CHECK_CMD": "off"})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("unreadable image", r.stdout); self.assertTrue(Path(d, "out", "a.png").exists())

    def test_dropped_image_is_sent_again(self):
        # cel test, 2026-11-28: Codex dropped the --image on 6 of 24 calls and asked for it again, exiting 0
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (1536, 1024), (90, 90, 90)).save(f"{d}/photo.png")
            Path(d, "drop.py").write_text(
                "import os, sys\nfrom PIL import Image\nst = os.environ['FAKE_STATE']\n"
                "n = int(open(st).read()) if os.path.exists(st) else 0\nopen(st, 'w').write(str(n + 1))\n"
                "if n < 2: print(\"The character sheet isn't available here. Could you attach it again?\"); sys.exit(0)\n"
                "d = os.path.join(os.environ['CODEX_IMAGES'], 's%d' % n); os.makedirs(d, exist_ok=True)\n"
                "Image.new('RGB', (1536, 1024), (200, 150, 90)).save(os.path.join(d, 'ig.png'))\n")
            shots = {"style": "ink", "shots": [{"id": "p", "prompt": "a yard", "photo": f"{d}/photo.png", "photo_licence": "own"}]}
            r = self.run_it(d, "1536x1024", "", "--tries", "1", shots=shots, env_extra={"CODEX_CMD": f"python3 {d}/drop.py"})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)                 # landed on its one try
            self.assertEqual(Path(d, "n").read_text(), "3")                        # two re-sends, then the picture
            self.assertIn("didn't get the image", r.stdout); self.assertIn("-> 16:9", r.stdout)

    def test_check_is_a_dry_run(self):
        # 2026-11-27: the one-change rule refused a 39-shot job only after it was queued; --check fails it in seconds
        with tempfile.TemporaryDirectory() as d:
            bad = {"style": "ink", "faceless": True, "shots": [{"id": "a", "prompt": "a yard"},
                   {"id": "b", "change": "Move the truck left. Make the sky grey.", "edit_from": f"{d}/x.png"}]}
            r = self.run_it(d, "1536x1024", "NOFACE", "--check", ok=False, shots=bad)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("STOP b: one change per edit", r.stdout)
            self.assertFalse(Path(d, "n").exists())                  # no Codex call
            self.assertFalse(Path(d, "out").exists())                # no files
            r = self.run_it(d, "1536x1024", "NOFACE", "--check", ok=False)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("2 shot(s) to draw: 0 problem(s)", r.stdout)

    def test_rerolls_crops_and_stamps(self):
        import longform
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            # a: portrait (re-roll), then a face (re-roll), then good; b: not faceless, so no judge call
            r = self.run_it(d, "1024x1536 1536x1024 1536x1024 1536x1024", "FACE NOFACE")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(Path(d, "n").read_text(), "4")
            self.assertEqual(Path(d, "j").read_text(), "2")
            self.assertEqual(Image.open(f"{d}/out/a.png").size, (1536, 864))
            self.assertEqual(Image.open(f"{d}/out/originals/a.png").size, (1536, 1024))
            t = longform.png_text(Path(d, "out", "a.png"))
            self.assertEqual(t["motion-studio-model"], "chatgpt-image via codex")
            self.assertEqual(t["motion-studio-original"], "originals/a.png")
            self.assertNotIn("motion-studio-draft", t)
            self.assertIn("4 codex calls", Path(d, "out", "usage.log").read_text())
            # a rerun spends nothing
            self.assertEqual(self.run_it(d, "", "").returncode, 0)
            self.assertEqual(Path(d, "n").read_text(), "4")

    def test_sized_shots_get_the_scale_sentence_and_a_marking_page(self):
        import json
        sizes = {"man": {"h": 1.78, "source": "CDC"}, "booth": {"h": 2.31, "source": "spec sheet"}}
        shots = {"style": "ink.", "sizes": sizes, "shots": [
            {"id": "a", "prompt": "A man beside a booth.", "char_in_frame": ["man"], "props": ["booth"]},
            {"id": "b", "prompt": "A truck."}]}
        with tempfile.TemporaryDirectory() as d:
            r = self.run_it(d, "1536x1024 1536x1024", "", shots=shots)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            asked = Path(d, "n.prompts").read_text().splitlines()
            self.assertIn("about 1.3 times the man's height", asked[0])
            self.assertLess(asked[0].index("Scale:"), asked[0].index("ink."))     # before the style ending
            self.assertNotIn("Scale:", asked[1])
            lst = json.loads(Path(d, "out", "scale-list.json").read_text())
            self.assertEqual([p["image"] for p in lst["panels"]], ["a.png"])
            self.assertTrue(Path(d, "out", "scale", "index.html").exists())
            self.assertIn("a\tscale: mark it", Path(d, "out", "review.tsv").read_text())
        with tempfile.TemporaryDirectory() as d:
            bad = dict(shots, sizes={"man": {"h": 1.78, "source": "CDC"}})     # booth has no size
            r = self.run_it(d, "1536x1024", "", shots=bad)
            self.assertNotEqual(r.returncode, 0); self.assertIn("booth", r.stderr)
            self.assertFalse(Path(d, "n").exists())                                # no Codex call spent

    def test_needs_permission_and_reports_give_ups(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_it(d, "1536x1024", "NOFACE", ok=False)
            self.assertNotEqual(r.returncode, 0); self.assertFalse(Path(d, "n").exists())
        with tempfile.TemporaryDirectory() as d:
            # a: three faces, gives up; b: fine. An unclear judge is kept and listed.
            r = self.run_it(d, "1536x1024 1536x1024 1536x1024 1536x1024", "FACE FACE FACE", "--tries", "3")
            self.assertEqual(r.returncode, 3)                                  # PARTIAL: b landed, a didn't
            self.assertIn("PARTIAL: 1 of 2", r.stdout)
            self.assertFalse(Path(d, "out", "a.png").exists()); self.assertTrue(Path(d, "out", "b.png").exists())
            rv = Path(d, "out", "review.tsv").read_text()
            self.assertIn("a\tno usable image in 3 tries", rv); self.assertTrue(rv.startswith("# run "))
            self.assertIn("originals/a.try<n>.png", rv)                         # the rejected tries are kept
            self.assertTrue(all(Path(d, "out", "originals", f"a.try{k}.png").exists() for k in (1, 2, 3)))
        with tempfile.TemporaryDirectory() as d:
            r = self.run_it(d, "1536x1024 1536x1024", "hmm", "--only", "a")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("face check unclear", Path(d, "out", "review.tsv").read_text())


if __name__ == "__main__":
    unittest.main()


class Set3D(unittest.TestCase):
    SEG = {"id": "a", "type": "set3d", "t0": 0.3, "t1": 4.0,
           "words": [["Ada", 0.5, 0.8], ["walks", 0.9, 1.2], ["in.", 1.3, 1.6]],
           "data": {"set": "room", "cast": [{"id": "ada", "look": "ada", "at": [-1, 0], "talks": True,
                                             "keys": [{"t": 0.9, "to": [0.5, 0]}, {"t": 2.5, "pose": "cheer"}]},
                                            {"id": "eli", "look": "eli", "back": True, "at": [1.5, 1]}],
                    "camera": [{"shot": "wide"}, {"t": 2.4, "shot": "close", "on": "ada", "cut": True}]}}

    def test_cast_and_stamp(self):
        import copy, longform
        segs = [self.SEG, copy.deepcopy(self.SEG)]
        self.assertEqual([c["id"] for c in longform.set3d_cast(segs)], ["ada", "eli"])
        s0 = longform.cast_stamp(segs, {})
        segs[1]["data"]["cast"][0]["look"] = "bo"          # a changed look is a new design: the sheet is stale
        self.assertNotEqual(longform.cast_stamp(segs, {}), s0)
        self.assertNotEqual(longform.cast_stamp([self.SEG], {"ink": "#000000"}), longform.cast_stamp([self.SEG], {}))

    def test_engine_knows_set3d(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            probs, _ = longform.engine_drift(film, [self.SEG])
            self.assertTrue(probs)                          # no set3d.js or three.min.js beside the page: unknown
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            self.assertEqual(longform.engine_drift(film, [self.SEG]), ([], []))

    def test_old_page_with_hinted_text_is_stopped(self):
        # federal film, 2026-12-05: panel lettering wiggled under a push because the page hinted its text to pixels
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "film.html").write_text(longform.TEMPLATE.read_text().replace("text-rendering: geometricPrecision;", ""))
            panel = {"id": "p", "type": "panel", "data": {"image": "a.png"}}
            probs, _ = longform.engine_drift(film, [panel])
            self.assertTrue(any("pixel hinting" in p for p in probs), probs)
            self.assertFalse([p for p in longform.engine_drift(film, [{"id": "s", "type": "statement"}])[0] if "hinting" in p])
            shutil.copy(longform.TEMPLATE, film / "film.html")
            self.assertEqual(longform.engine_drift(film, [panel])[0], [])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_text_keeps_its_outlines(self):
        import json, longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 3, "data": {"text": "Forty units"}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 3, "segments": segs}) + ";\n")
            with render.Film(film) as f:
                f.seek(1.0)
                modes = f.page.evaluate("[...document.querySelectorAll('#svg text')].map(e => getComputedStyle(e).textRendering)")
        self.assertTrue(modes); self.assertEqual(set(modes), {"geometricprecision"})

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_renders_and_moves(self):
        import json, longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4.0, "segments": [self.SEG]}) + ";\n")
            with render.Film(film) as f:
                shots = []
                for t in (1.0, 2.0, 3.0):
                    f.seek(t)
                    shots.append(f.page.evaluate("[...document.querySelectorAll('[data-proxy] rect')].map(r => [r.getAttribute('x'), r.getAttribute('class')])"))
                self.assertFalse(f.errors)
            self.assertEqual(len(shots[0]), 3)              # the set's anchor and one box per cutout
            self.assertNotEqual(shots[0], shots[1])         # the walk and the camera move the proxies
            self.assertIn("cheer r", [c for _, c in shots[2]])

    def test_camera_keys_are_shots(self):
        import longform
        self.assertEqual(longform.shot_starts([self.SEG, {"id": "b", "type": "stat", "t0": 4.0, "t1": 6.0}]), [0.3, 2.4, 4.0])

    def test_one_worker_for_set3d_on_a_mac(self):
        import longform
        tl3, tl2 = {"segments": [self.SEG]}, {"segments": [{"id": "b", "type": "stat"}]}
        self.assertEqual(longform.render_workers(tl3, "darwin"), 1)
        self.assertEqual(longform.render_workers(tl3, "linux"), 4)
        self.assertEqual(longform.render_workers(tl2, "darwin"), 4)

    @staticmethod
    def _write_box_glb(path):
        import json, struct
        # 8 corners of a 0.8x1.2x0.6 box (offset at y in [2.0, 3.2] to also verify base-centre alignment)
        pts = [(-0.4, 2.0, -0.3), (0.4, 2.0, -0.3), (0.4, 3.2, -0.3), (-0.4, 3.2, -0.3),
               (-0.4, 2.0,  0.3), (0.4, 2.0,  0.3), (0.4, 3.2,  0.3), (-0.4, 3.2,  0.3)]
        idx = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4,
               2, 3, 7, 2, 7, 6, 1, 2, 6, 1, 6, 5, 3, 0, 4, 3, 4, 7]
        pos_b = b"".join(struct.pack("<fff", *p) for p in pts)
        idx_b = b"".join(struct.pack("<H", i) for i in idx)
        bin_b = pos_b + idx_b
        bin_b += b"\x00" * ((4 - len(bin_b) % 4) % 4)
        gltf = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": "crate"}],
            "materials": [{"name": "crate", "pbrMetallicRoughness": {"baseColorFactor": [0.85, 0.34, 0.23, 1.0]}}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                 "min": [-0.4, 2.0, -0.3], "max": [0.4, 3.2, 0.3]},
                {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"},
            ],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b)},
                {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(idx_b)},
            ],
            "buffers": [{"byteLength": len(bin_b)}],
        }
        jb = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        jb += b" " * ((4 - len(jb) % 4) % 4)
        total = 12 + 8 + len(jb) + 8 + len(bin_b)
        glb = struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(jb), 0x4E4F534A) + jb + struct.pack("<II", len(bin_b), 0x004E4942) + bin_b
        Path(path).write_bytes(glb)

    def test_glb_piece_helpers_and_validation(self):
        import io, json, longform
        from types import SimpleNamespace
        from contextlib import redirect_stdout
        d = {"pieces": [{"shape": "box", "at": [0, 0, 0]}, {"shape": "glb", "src": "props/a.glb"},
                        {"glb": "props/b.glb"}, {"shape": "glb", "src": "props/a.glb"}]}
        self.assertEqual(longform.set3d_glbs(d), ["props/a.glb", "props/b.glb"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            film, short = root / "long", root / "short"
            longform.cmd_init(SimpleNamespace(film=str(film)))
            (film / "script.json").write_text(json.dumps({
                "title": "T", "segments": [
                    {"id": "s1", "type": "set3d", "hold": 2.0,
                     "data": {"set": "none", "pieces": [{"glb": "props/crate.glb", "at": [0, 0, 0]}],
                              "cast": [{"id": "ada", "look": "ada", "at": [-1, 0]}],
                              "camera": [{"shot": "wide"}]}}
                ]
            }))
            buf = io.StringIO()
            with redirect_stdout(buf):
                longform.cmd_timeline(SimpleNamespace(film=str(film), pad=0.45, lead=0.3, tail=1.5, transition_hold=0.0))
            self.assertIn("PROBLEM: s1: set3d glb missing: props/crate.glb", buf.getvalue())
            (film / "props").mkdir()
            self._write_box_glb(film / "props" / "crate.glb")
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                longform.cmd_timeline(SimpleNamespace(film=str(film), pad=0.45, lead=0.3, tail=1.5, transition_hold=0.0))
            self.assertNotIn("PROBLEM:", buf2.getvalue())
            longform.cmd_short(SimpleNamespace(film=str(film), dest=str(short), first="s1", last="s1", title=None))
            self.assertTrue((short / "props" / "crate.glb").is_file())

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_renders_glb_prop_in_chrome(self):
        import io, json, longform, render
        from PIL import Image
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "props").mkdir()
            self._write_box_glb(film / "props" / "crate.glb")
            base_seg = {"id": "a", "type": "set3d", "t0": 0.0, "t1": 3.0,
                        "data": {"set": "room", "cast": [{"id": "ada", "look": "ada", "at": [-1.4, 0]}],
                                 "camera": [{"pos": [0, 1.4, 4.5], "look": [0, 0.9, 0]}]}}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 3.0, "segments": [base_seg]}) + ";\n")
            with render.Film(film) as f:
                png_empty = f.shot(0.5)
                self.assertFalse(f.errors)
            prop_seg = {"id": "a", "type": "set3d", "t0": 0.0, "t1": 3.0,
                        "data": {"set": "room",
                                 "pieces": [{"shape": "glb", "src": "props/crate.glb", "at": [0.3, 0, 0], "height": 1.6}],
                                 "cast": [{"id": "ada", "look": "ada", "at": [-1.4, 0]}],
                                 "camera": [{"pos": [0, 1.4, 4.5], "look": [0, 0.9, 0]}]}}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 3.0, "segments": [prop_seg]}) + ";\n")
            with render.Film(film) as f:
                self.assertFalse(f.studio.get("warnings"))
                png_a = f.shot(0.5)
                png_b = f.shot(0.5)
                self.assertFalse(f.errors)
            self.assertEqual(png_a, png_b)
            im0 = np.asarray(Image.open(io.BytesIO(png_empty)).convert("RGB"), dtype=np.int16)
            im1 = np.asarray(Image.open(io.BytesIO(png_a)).convert("RGB"), dtype=np.int16)
            diff_ratio = np.mean(np.abs(im1 - im0).max(axis=2) > 20)
            self.assertGreater(diff_ratio, 0.02)


class Flipbook(unittest.TestCase):
    def seg(self, **d):
        return {"id": "p", "type": "panel", "t0": 1.0, "t1": 3.0, "data": dict({"frames": ["a.png", "b.png", "c.png"]}, **d)}

    def test_cycles_at_4fps_and_loops(self):
        import longform
        flips, probs = longform.panel_flips(self.seg())
        self.assertFalse(probs)
        self.assertEqual(flips[:5], [[1.0, 0], [1.2667, 1], [1.5, 2], [1.7333, 0], [2.0, 1]])   # 7.5 frames a drawing, rounded to whole frames
        self.assertEqual(len(flips), 8)
        self.assertTrue(all(abs(t * 30 - round(t * 30)) < 0.003 for t, _ in flips))   # on whole video frames (4 decimals)

    def test_hold_last_and_fps(self):
        import longform
        flips, _ = longform.panel_flips(self.seg(hold_last=True, fps=2))
        self.assertEqual(flips, [[1.0, 0], [1.5, 1], [2.0, 2]])
        flips, _ = longform.panel_flips(self.seg(fps=6))
        self.assertEqual(flips[1], [1.1667, 1])                                           # 1 + 1/6 s, on frame 35

    def test_cued_frames(self):
        import longform
        s = self.seg(frames=["a.png", {"image": "b.png", "at": "lifts", "t": 1.7}, {"image": "c.png", "at": "light", "t": 2.4}])
        self.assertEqual(longform.panel_flips(s), ([[1.0, 0], [1.7, 1], [2.4, 2]], []))
        s["data"]["frames"][2] = "c.png"
        self.assertTrue(longform.panel_flips(s)[1])                                       # a cued flipbook needs every cue
        self.assertEqual(longform.flip_frames([dict(self.seg(), data={"flips": [[1.0, 0], [1.7, 1], [2.4, 2]]})]), {51, 72})

    def test_images(self):
        import longform
        self.assertEqual(longform.panel_images({"frames": ["a.png", {"image": "b.png", "at": "x"}]}), ["a.png", "b.png"])
        self.assertEqual(longform.panel_images({"image": "a.png"}), ["a.png"])
        self.assertEqual(longform.panel_images({}), [])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_page_flips_on_schedule(self):
        import io, json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            for name, c in (("a", (200, 30, 30)), ("b", (30, 200, 30)), ("c", (30, 30, 200))):
                Image.new("RGB", (1920, 1080), c).save(film / "panels" / f"{name}.png")
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            seg = {"id": "p", "type": "panel", "t0": 0.0, "t1": 3.0, "data": {"camera": "hold", "image": "panels/a.png",
                   "frames": ["panels/a.png", {"image": "panels/b.png", "t": 1.0}, {"image": "panels/c.png", "t": 2.0}]}}
            seg["data"]["flips"], probs = longform.panel_flips(seg)
            self.assertFalse(probs)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 3.0, "segments": [seg], "grade": {"vignette": 0}}) + ";\n")
            got = []
            with render.Film(film) as f:
                for t in (0.5, 29 / 30, 1.0, 2.5):
                    f.seek(t)
                    px = Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").getpixel((960, 540))
                    got.append(max(range(3), key=lambda i: px[i]))
                self.assertFalse(f.errors)
            self.assertEqual(got, [0, 0, 1, 2])                    # red, still red one frame before the cue, green, blue


class CodexEdit(unittest.TestCase):
    """codex_stills edit mode: flipbook frames edited from a base still, against the same fake codex."""
    FAKE, JUDGE, run_it = CodexStills.FAKE, CodexStills.JUDGE, CodexStills.run_it

    def test_edit_from_locks_the_base(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            shots = {"style": "ink.", "shots": [
                {"id": "a", "prompt": "A woman holds a flashlight."},
                {"id": "a2", "edit_from": "a", "change": "the flashlight is raised to her shoulder"},
                {"id": "z", "edit_from": "nope", "change": "anything"}]}
            # a2 comes back at the base's shape but half the size: resized to the base
            r = self.run_it(d, "1536x1024 768x512", "", shots=shots)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)          # z has no base; a and a2 landed (PARTIAL)
            argv = Path(d, "n.argv").read_text().splitlines()
            self.assertNotIn("--image", argv[0])
            # the image is one --image=<path> argument, never a bare -i, which takes every argument after it as a file
            # and swallowed the prompt on the real CLI
            self.assertEqual(argv[1].split()[-1], f"--image={d}/out/originals/a.png")
            self.assertNotIn("-i", argv[1].split())
            prompts = Path(d, "n.prompts").read_text().splitlines()
            self.assertIn("Change only this: the flashlight is raised to her shoulder.", prompts[1])
            self.assertNotIn("ink.", prompts[1])                             # the style isn't asked for again
            self.assertEqual(Image.open(f"{d}/out/a2.png").size, Image.open(f"{d}/out/a.png").size)
            rv = Path(d, "out", "review.tsv").read_text()
            self.assertIn("a2\tresized 768x512", rv); self.assertIn("z\tedit base nope not found", rv)


    def test_edit_refs_attach_after_the_base(self):
        # lawn care Shorts, 2026-11-30: no way to show the long-form's mower when editing a Short's still, so its
        # continuity came from words alone and took two redraw rounds
        with tempfile.TemporaryDirectory() as d:
            from PIL import Image
            Image.new("RGB", (64, 36), "red").save(f"{d}/mower.png")
            shots = {"style": "ink.", "shots": [
                {"id": "a", "prompt": "A yard."},
                {"id": "a2", "edit_from": "a", "change": "a mower sits on the lawn",
                 "refs": [{"image": f"{d}/mower.png", "what": "the zero-turn mower"}, "a"]},
                {"id": "a3", "edit_from": "a", "change": "rain", "refs": ["nope"]}]}
            r = self.run_it(d, "1536x1024 1536x1024", "", shots=shots)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)          # a3's ref is missing; a and a2 landed
            argv = Path(d, "n.argv").read_text().splitlines()[1].split()
            imgs = [x for x in argv if x.startswith("--image=")]
            self.assertEqual(imgs, [f"--image={d}/out/originals/a.png", f"--image={d}/mower.png", f"--image={d}/out/a.png"])
            pr = Path(d, "n.prompts").read_text().splitlines()[1]
            self.assertIn("Edit image 1.", pr)
            self.assertIn("Image 2 is a reference for the zero-turn mower only", pr)
            self.assertIn("Image 3 is a reference for the object it shows only", pr)
            self.assertIn("a3\treference nope not found", Path(d, "out", "review.tsv").read_text())
        import codex_stills
        probs = codex_stills.shot_problems([{"id": "n", "prompt": "x", "refs": ["a"]},
                                            {"id": "m", "edit_from": "a", "change": "x", "refs": "a"},
                                            {"id": "k", "edit_from": "a", "change": "x", "refs": ["a"] * 5},
                                            {"id": "ok", "edit_from": "a", "change": "x", "refs": ["a"] * 4}], {})
        self.assertEqual([x.split(":")[0] for x in probs], ["n", "m", "k"], probs)

    def test_paste_keeps_the_base_outside_the_change(self):
        # lawn care round 5, 2026-11-30: a Codex edit redraws the whole texture, so the cut between states jittered
        import numpy as np, codex_stills, alt_paste
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            rng = np.random.default_rng(1)
            base = rng.integers(90, 160, (90, 160, 3), dtype=np.uint8)
            edit = (base.astype(int) + rng.integers(-12, 13, base.shape)).clip(0, 255).astype(np.uint8)   # texture drift
            edit[30:50, 100:130] = 10                                                                       # the change
            edit[5:15, 5:20] = 250                                                                          # outside the box
            Image.fromarray(base).save(f"{d}/base.png"); Image.fromarray(edit).save(f"{d}/edit.png")
            share = alt_paste.paste(f"{d}/base.png", f"{d}/edit.png", f"{d}/out.png", (0.5, 0.2, 1, 0.8), masks=f"{d}/m")
            out = np.asarray(Image.open(f"{d}/out.png"))
            self.assertTrue((out[:, :70] == base[:, :70]).all())          # outside the box: the base, byte for byte
            self.assertTrue((out[35:45, 105:125] < 40).all())             # the change came over
            self.assertTrue((out[70:85, 140:155] == base[70:85, 140:155]).all())   # drift under the threshold stayed off
            self.assertTrue(0 < share < 0.5, share); self.assertTrue(Path(d, "m", "out-mask.png").exists())
            # codex_stills: "paste" on an edit pastes after the crop, keeps the PNG text and says how much it took
            Image.fromarray(edit).save(f"{d}/dst.png", pnginfo=__import__("PIL.PngImagePlugin", fromlist=["x"]).PngInfo())
            codex_stills.stamp(f"{d}/dst.png", "motion-studio-original", "originals/a2.png")
            note = codex_stills.paste_change({"id": "a2", "change": "x", "paste": [0.5, 0.2, 1, 0.8]}, f"{d}/dst.png", f"{d}/base.png", d)
            self.assertIn("pasted the change", note)
            self.assertTrue(Path(d, "edits", "dst.png").exists())         # the raw edit, to redo the paste for free
            im = Image.open(f"{d}/dst.png")
            self.assertEqual(im.text["motion-studio-original"], "originals/a2.png"); self.assertEqual(im.text["motion-studio-paste"], "0.5,0.2,1,0.8")
            self.assertIsNone(codex_stills.paste_change({"id": "a3", "change": "x"}, f"{d}/dst.png", f"{d}/base.png", d))
            probs = codex_stills.shot_problems([{"id": "p1", "prompt": "a", "paste": True},
                                                {"id": "p2", "edit_from": "a", "change": "b", "paste": [0.6, 0, 0.4, 1]},
                                                {"id": "p3", "edit_from": "a", "change": "b", "paste": True}], {})
            self.assertEqual([x.split(":")[0] for x in probs], ["p1", "p2"], probs)

    def test_paste_has_no_box_edge_and_flags_cutoffs(self):
        # federal v3, 2026-12-05: the feathered mask was cut by the box, so edits landed as rectangles, and things drawn
        # past the box (a cap, a booklet, gloves) were cut off
        import numpy as np, alt_paste
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            base = np.full((200, 200, 3), 120, np.uint8)
            edit = base.copy(); edit[80:120, 30:90] = 10                  # a dark object across the box's left side at x=50
            Image.fromarray(base).save(f"{d}/b.png"); Image.fromarray(edit).save(f"{d}/e.png")
            rep = {}
            alt_paste.paste(f"{d}/b.png", f"{d}/e.png", f"{d}/o.png", (0.25, 0.25, 0.75, 0.75), report=rep)
            out = np.asarray(Image.open(f"{d}/o.png")).astype(int)
            self.assertTrue((out[80:120, 50] == 120).all())               # at the box side: the base, no hard step
            self.assertLess(abs(out[100, 51:53].mean() - 120), 70)          # and it ramps in from there
            self.assertLess(out[100, 70].max(), 40)                         # well inside the box the change is whole
            self.assertGreater(rep["crossing"], alt_paste.CROSS); self.assertTrue(any("cut off" in p for p in rep["problems"]))
            rep = {}                                                        # a small change well inside: no problems
            edit = base.copy(); edit[90:110, 90:110] = 10; Image.fromarray(edit).save(f"{d}/e.png")
            alt_paste.paste(f"{d}/b.png", f"{d}/e.png", f"{d}/o.png", (0.25, 0.25, 0.75, 0.75), report=rep)
            self.assertEqual(rep["problems"], [])
            rep = {}                                                        # the whole box redrawn: a patch
            edit = base.copy(); edit[50:150, 50:150] = 60; Image.fromarray(edit).save(f"{d}/e.png")
            alt_paste.paste(f"{d}/b.png", f"{d}/e.png", f"{d}/o.png", (0.25, 0.25, 0.75, 0.75), report=rep)
            self.assertTrue(any("pasted patch" in p for p in rep["problems"]), rep)

    def test_cast_and_props_in_every_prompt(self):
        # Survive Year 1, 2026-11-28: edits without the lead's description came back with strangers and a blue truck
        with tempfile.TemporaryDirectory() as d:
            shots = {"style": "ink.", "cast": {"the owner": "a woman in her 40s, short grey hair, navy work jacket"},
                     "props": {"the truck": "white box truck with a blue stripe", "the unit": "green plastic porta-potty"},
                     "shots": [{"id": "a", "prompt": "The owner by the truck.", "char_in_frame": ["owner"]},
                               {"id": "a2", "edit_from": "a", "change": "the owner opens the truck door"}]}
            r = self.run_it(d, "1536x1024 1536x1024", "", shots=shots)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            prompts = Path(d, "n.prompts").read_text().splitlines()
            for pr in prompts:
                self.assertIn("the owner: a woman in her 40s, short grey hair, navy work jacket", pr)
                self.assertIn("the truck: white box truck with a blue stripe", pr)
                self.assertIn("and nobody else", pr)
            bad = dict(shots, cast=["the owner"])
            r = self.run_it(d, "1536x1024", "", "--check", ok=False, shots=bad)
            self.assertIn('"cast" at the file level', r.stdout + r.stderr)

    def test_cast_only_for_who_is_in_frame(self):
        # lawn care, 2026-11-29: the whole cast in every prompt put both men into 14 of 41 stills meant to be empty or
        # to hold one of them
        import codex_stills
        cfg = {"cast": {"Andrew": "a lean man in a green cap", "You": "a stocky man in a grey hoodie"},
               "props": {"the mower": "a red zero-turn mower", "the trailer": "a black open trailer"},
               "shots": [{"id": "empty", "prompt": "An empty lawn at dawn.", "char_in_frame": []},
                         {"id": "one", "prompt": "Andrew on the mower.", "char_in_frame": ["Andrew"]},
                         {"id": "one2", "edit_from": "one", "change": "his cap is off"},
                         {"id": "loose", "prompt": "Andrew waves at you."}]}
        sh = {x["id"]: x for x in cfg["shots"]}
        empty = codex_stills.cast_sentence(cfg, sh["empty"])
        self.assertIn("Nobody is in this picture", empty); self.assertNotIn("Andrew", empty); self.assertNotIn("mower", empty)
        one = codex_stills.cast_sentence(cfg, sh["one"])
        self.assertIn("Andrew: a lean man", one); self.assertNotIn("grey hoodie", one)
        self.assertIn("the mower: a red", one); self.assertNotIn("trailer", one)          # the words name the mower only
        edit = codex_stills.cast_sentence(cfg, sh["one2"])
        self.assertIn("Andrew: a lean man", edit); self.assertNotIn("grey hoodie", edit)   # inherits its base's people
        self.assertIn("the trailer", edit)                                                # an edit keeps every thing
        probs = codex_stills.cast_problems(cfg["shots"] + [{"id": "odd", "prompt": "You mow while Andrew watches.", "char_in_frame": ["You"]}], cfg)
        self.assertEqual(len(probs), 2, probs)
        self.assertIn('loose: say who is in the picture', probs[0]); self.assertIn('odd: the words name "Andrew"', probs[1])
        self.assertEqual(codex_stills.cast_problems(cfg["shots"][:3], {"shots": cfg["shots"]}), [])   # no cast, no rule

    def test_props_named_in_the_plural(self):
        # federal, 2026-12-05: "two commercial mowers" missed the "commercial mower" prop and came back red, not cobalt
        import codex_stills
        cfg = {"props": {"commercial mower": "a cobalt-blue zero-turn mower", "box": "a brown carton",
                         "battery": "a black cell", "truck": "a white pickup"},
               "shots": [{"id": "a", "prompt": "Two commercial mowers, three boxes and spare batteries on the lot."}]}
        s = codex_stills.cast_sentence(cfg, cfg["shots"][0])
        for d in ("cobalt-blue", "brown carton", "black cell"):
            self.assertIn(d, s)
        self.assertNotIn("white pickup", s)                                   # "truckload" doesn't name the truck either
        self.assertFalse(codex_stills.named("truck", "a truckload of mulch"))
        self.assertTrue(codex_stills.named("truck", "Trucks idle."))

    def test_unnamed_extras(self):
        # federal, 2026-12-05: shots meant to show a laborer, a crew or an official's hands came back empty, since
        # "char_in_frame": [] told the model nobody was there (g024, g026, g028)
        import codex_stills
        cfg = {"cast": {"Dana": "a woman in a navy jacket"},
               "shots": [{"id": "crew", "prompt": "A road crew pours asphalt.", "char_in_frame": [],
                          "extras": ["a road crew of four in hi-vis vests"]},
                         {"id": "crew2", "edit_from": "crew", "change": "the asphalt is dark and done"},
                         {"id": "mix", "prompt": "Dana watches the crew.", "char_in_frame": ["Dana"], "extras": "a road crew"},
                         {"id": "empty", "prompt": "An empty lot with no workers and a hand truck.", "char_in_frame": []},
                         {"id": "gone", "edit_from": "empty", "change": "remove the crew from the lot"},
                         {"id": "ok", "prompt": "An official's hands sign a form.", "char_in_frame": [], "extras": []}]}
        sh = {x["id"]: x for x in cfg["shots"]}
        crew = codex_stills.cast_sentence(cfg, sh["crew"])
        self.assertNotIn("Nobody is in this picture", crew); self.assertIn("a road crew of four in hi-vis vests", crew)
        self.assertIn("No named person", crew); self.assertNotIn("Dana", crew)
        self.assertIn("a road crew of four", codex_stills.cast_sentence(cfg, sh["crew2"]))   # an edit keeps its base's
        mix = codex_stills.cast_sentence(cfg, sh["mix"])
        self.assertIn("Dana: a woman", mix); self.assertIn("a road crew", mix); self.assertNotIn("nobody else: Dana", mix)
        self.assertIn("The named people", mix)
        self.assertEqual(codex_stills.cast_problems(cfg["shots"], cfg), [])   # negated, removed, hand truck, checked []
        bad = [{"id": "g024", "prompt": "A laborer digs a trench.", "char_in_frame": []},
               {"id": "g028", "prompt": "An official's hands stamp the bid.", "char_in_frame": []}]
        probs = codex_stills.cast_problems(bad, cfg)
        self.assertEqual(len(probs), 2, probs)
        self.assertIn('g024: the words name "laborer"', probs[0]); self.assertIn('g028: the words name "official"', probs[1])

    def test_vehicle_interior_needs_viewpoint_and_photo(self):
        # lawn care, 2026-11-29: a truck cab drawn with a bench seat in front of the dash
        import panelqa
        P = lambda p, **k: panelqa.interior_problems(dict(prompt=p, **k))
        bad = P("Inside the truck cab, Andrew grips the steering wheel.")
        self.assertTrue(bad); self.assertIn("say where the camera sits", bad[0]); self.assertIn("reference photo", bad[0])
        self.assertIn("reference photo", P("From the driver's seat looking forward, the dashboard and the road.")[0])
        self.assertNotIn("reference photo", (P("The dashboard, from the driver's seat.", photo="cab.jpg") or ["ok"])[0])
        self.assertEqual(P("A view of the dashboard, over the driver's shoulder.", photo="cab.jpg"), [])
        for fine in ("A mower loaded inside the truck bed.", "The truck parked by the lawn."):
            self.assertEqual(P(fine), [], fine)
        self.assertEqual(panelqa.interior_problems({"change": "the dashboard light is on"}), [])    # an edit keeps its base
        self.assertTrue(any("REFUSED a vehicle interior" in w for _, ws in panelqa.lint([{"id": "c", "prompt": "Inside the van, a man at the steering wheel."}], route="codex") for w in ws))

    def test_frame_snaps_to_its_base_frame(self):
        # episode thread, 2026-11-27: a 1672x940 base came back cropped to 1671x940 and timeline stopped on
        # "flipbook frames differ in size"
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (1672, 940), (90, 90, 90)).save(f"{d}/base.png")
            shots = {"style": "ink.", "shots": [{"id": "b2", "edit_from": f"{d}/base.png", "change": "the lid is open"}]}
            r = self.run_it(d, "1672x940", "", shots=shots)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            im = Image.open(f"{d}/out/b2.png")
            self.assertEqual(im.size, (1672, 940))
            self.assertTrue(im.text.get("motion-studio-original"))                # its PNG text survives the snap
            self.assertIn("b2\tsnapped 1671x940 to its base frame's 1672x940", Path(d, "out", "review.tsv").read_text())

class PanelFx(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_effects_draw_and_never_flash(self):
        import io, json, longform, render
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (60, 60, 70)).save(film / "panels" / "a.png")
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            fx = [{"type": "rain"}, {"type": "snow", "area": [0, 0, 0.5, 1]}, {"type": "beam", "from": [0.3, 0.5], "aim": [0.7, 0.7]},
                  {"type": "flicker", "amount": 1.0}, {"type": "flicker", "pos": [0.5, 0.3], "radius": 0.9, "amount": 1.0},
                  {"type": "steam", "pos": [0.5, 0.8]}, {"type": "highlight", "pos": [0.6, 0.4], "r": 0.9, "zoom": 1.2, "t": 0.5},
                  {"type": "fog"}]
            seg = {"id": "p", "type": "panel", "t0": 0.0, "t1": 2.0, "data": {"image": "panels/a.png", "camera": "hold", "fx": fx}}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 2.0, "segments": [seg], "grade": {"vignette": 0}}) + ";\n")
            frames = []
            with render.Film(film) as f:
                self.assertTrue(any('"fog"' in w for w in f.studio.get("warnings", [])))   # an unknown effect is named
                for i in range(60):
                    f.seek(i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                self.assertFalse(f.errors)
            self.assertGreater(float(np.abs(frames[30].astype(int) - frames[29]).mean()), 0.5)   # rain and snow move every frame
            self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])                 # the flickers stay under the flash limit


class ReviewNotes1126(unittest.TestCase):
    """Engine fixes from the owner's 51-note review of Survive Year 1 (2026-11-26)."""

    def test_config_keeps_nested_tool_settings(self):
        import studio
        with tempfile.TemporaryDirectory() as d:
            home = Path(d); (home / ".motion-studio.json").write_text(json.dumps({"root": "~/films", "mflux": {"bin": "/x"}}))
            old = os.environ.get("HOME"); os.environ["HOME"] = str(home)
            try:
                cfg = studio.config()
            finally:
                os.environ["HOME"] = old
        self.assertEqual(cfg["mflux"], {"bin": "/x"})
        self.assertEqual(cfg["root"], home / "films")

    def test_refused_words_and_faceless_hero(self):
        import panelqa
        self.assertTrue(panelqa.refused("a row of porta-potties with blank doors"))
        self.assertTrue(panelqa.refused("one featureless plastic door"))
        self.assertFalse(panelqa.refused("doors with a gray pull handle and a red/green occupancy dot"))
        self.assertEqual(panelqa.lint([{"id": 1, "prompt": "The hero from behind, face hidden in black shadow."}], route="codex"), [])
        self.assertTrue(panelqa.lint([{"id": 1, "prompt": "A tank hidden under the floor."}], route="codex"))

    def test_lint_false_positives_from_the_cel_test(self):
        import panelqa, anatomy
        lint = lambda t: " ".join(map(str, panelqa.lint([{"id": 1, "prompt": t}], route="codex")))
        self.assertNotIn("touch", lint("A huge lumpy head with tiny features."))              # "huge" is not "hug"
        self.assertTrue(lint("Two men hug by the truck."))
        self.assertNotIn("tipped", lint("A foreman, hard hat tipped far back, grins."))       # worn, not knocked over
        self.assertIn("tipped", lint("A porta-potty tipped over in the mud."))
        self.assertNotIn("money", lint("A yard at dawn. No money or coins anywhere."))
        self.assertIn("money", lint("A stack of cash on the desk."))
        with tempfile.TemporaryDirectory() as d:                                # "sheet": true tells the judge about detached heads
            cmd = f"echo \"{{faceless_rule}} sheet={{sheet}}\" > {d}/said; echo PASS"
            self.assertEqual(anatomy.judge(f"{d}/x.png", sheet=True, cmd=cmd)[0], "PASS")
            said = Path(d, "said").read_text()
            self.assertIn("model sheet", said); self.assertIn("sheet=yes", said)
            anatomy.judge(f"{d}/x.png", cmd=cmd)
            self.assertNotIn("model sheet", Path(d, "said").read_text())

    def test_strong_push_flagged(self):
        import longform
        strong = {"id": "a", "type": "panel", "data": {"camera": {"from": {"x": 0.3, "y": 0.4, "z": 1.32}, "to": {"x": 0.3, "y": 0.4, "z": 1.75}}}}
        self.assertEqual(longform.strong_pushes([strong, {"id": "b", "type": "panel", "data": {"camera": "slow-push"}}]), [("a", 1.75)])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_caption_card_under_tag_and_source_plate(self):
        import longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (40, 40, 44)).save(film / "panels" / "a.png")
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            seg = {"id": "p", "type": "panel", "t0": 0.0, "t1": 3.0, "source": "County records, 2025", "tag": {"text": "Day 1"},
                   "data": {"image": "panels/a.png", "camera": "slow-push", "caption_card": "Twelve units, one crew"}}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 3.0, "segments": [seg]}) + ";\n")
            with render.Film(film) as f:
                f.seek(1.5)
                boxes = f.page.evaluate("""() => {
                  const r = el => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
                  const tag = [...document.querySelectorAll('rect')].find(x => x.getAttribute('fill') === '#F1EDE4' && x.closest('g') && x.getBBox().x < 200 && x.getBBox().width > 0);
                  const card = [...document.querySelectorAll('rect')].find(x => x.getAttribute('stroke-opacity') === '0.35');
                  const src = [...document.querySelectorAll('text')].find(x => x.textContent.startsWith('Source:'));
                  const plate = src.previousElementSibling;
                  return {tag: r(tag), card: r(card), src: r(src), plate: r(plate), op: +plate.getAttribute('opacity'), fill: src.getAttribute('fill')};
                }""")
                self.assertFalse(f.errors)
        self.assertGreaterEqual(boxes["card"][1], boxes["tag"][3])          # the caption card starts below the tag card
        self.assertGreater(boxes["op"], 0.5)                                  # the plate is up on a panel
        p, t = boxes["plate"], boxes["src"]
        self.assertTrue(p[0] <= t[0] and p[1] <= t[1] and p[2] >= t[2] and p[3] >= t[3])   # and covers the line
        self.assertNotEqual(boxes["fill"].lower(), "#969691")


class RepairRoute(unittest.TestCase):
    """Owner's rule (2026-11-26, picture-truth.md rule 15): local image models are drafts only; repair goes to ChatGPT."""
    FAKE = r"""
import os, sys
from PIL import Image
args = sys.argv[1:-1]
open(os.environ["FAKE_LOG"], "a").write(" ".join(args) + "\n" + sys.argv[-1] + "\n")
base = Image.open([a.split("=", 1)[1] for a in args if a.startswith("--image=")][0]).convert("RGB")
n = len(open(os.environ["FAKE_LOG"]).read().splitlines()) // 2
if n == 1:
    Image.new("RGB", (1536, 1024)).save("image.png")      # first answer not square: asked again
else:
    base.paste((20, 20, 20), (0, 0, base.size[0], base.size[1] // 2)); base.save("image.png")
"""

    def film(self, d):
        from PIL import Image
        from PIL.PngImagePlugin import PngInfo
        film = Path(d) / "film"; (film / "panels").mkdir(parents=True)
        i = PngInfo(); i.add_text("motion-studio-model", "chatgpt-image via codex")
        Image.new("RGB", (1600, 900), (230, 220, 200)).save(film / "panels" / "p1.png", pnginfo=i)
        return film

    def env(self, d):
        Path(d, "fake.py").write_text(self.FAKE)
        return {"CODEX_CMD": f"python3 {d}/fake.py", "CODEX_ARGS": "", "CODEX_IMAGES": f"{d}/none", "FAKE_LOG": f"{d}/log"}

    def test_default_is_chatgpt_with_the_crop_as_base(self):
        import panelqa, longform
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            with unittest.mock.patch.dict(os.environ, self.env(d)):
                os.environ.pop("CODEX_STILLS_OK", None)
                with self.assertRaises(SystemExit) as no:
                    panelqa.repair(film, "panels/p1.png", "600,300,200,200", "Redraw the hand with five fingers")
                self.assertIn("--allow-codex", str(no.exception))
                rdir, made, secs, e = panelqa.repair(film, "panels/p1.png", "600,300,200,200", "Redraw the hand with five fingers",
                                                     seeds=[1], allow_codex=True)
            log = Path(d, "log").read_text().splitlines()
            self.assertEqual(len(log), 4)                                   # one re-ask for the non-square answer
            self.assertIn(f"--image={rdir / 'crop.png'}", log[0])          # the crop is the edit base
            self.assertIn("Change only this: Redraw the hand with five fingers.", log[1])
            self.assertEqual((e["model"], e["draft"], made), ("chatgpt", False, [1]))
            panelqa.accept(film, e["id"])
            t = longform.png_text(film / "panels" / "p1.png")
            self.assertEqual(t.get("motion-studio-model"), "chatgpt-image via codex")   # stamps survive the paste
            self.assertNotIn("motion-studio-draft", t)
            self.assertEqual(panelqa.draft_repairs(film), {})

    def test_codex_gets_no_stdin_from_an_open_pipe(self):
        # codex exec reads stdin when it is a pipe: from an agent's background shell every call hung to the timeout
        with tempfile.TemporaryDirectory() as d:
            Path(d, "fake.py").write_text("import sys\nsys.stdin.read()\nfrom PIL import Image\nImage.new('RGB', (64, 64)).save('image.png')\n")
            Path(d, "base.png").write_bytes(b"")
            child = ("import sys; sys.path.insert(0, %r); import codex_stills; "
                     "print(codex_stills.edit_image('p', [], %r))") % (str(Path(__file__).parent), f"{d}/out.png")
            env = dict(os.environ, CODEX_CMD=f"python3 {d}/fake.py", CODEX_ARGS="", CODEX_IMAGES=f"{d}/none", CODEX_TIMEOUT="5")
            p = subprocess.Popen(["python3", "-c", child], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
            try:
                out = p.stdout.readline()          # the pipe into the child stays open, as in a background shell
                p.wait(timeout=20)
            finally:
                p.stdin.close(); p.kill()
            self.assertEqual(out.strip(), "None")
            self.assertTrue(Path(d, "out.png").exists())
        for f in ("codex_stills.py", "anatomy.py"):     # every agent CLI call closes stdin
            calls = [x for x in Path(__file__).with_name(f).read_text().split("subprocess.run(")[1:] if not x.startswith('["ffmpeg"')]
            self.assertTrue(calls and all("stdin=subprocess.DEVNULL" in x.split("\n", 2)[0] + x.split("\n", 2)[1] for x in calls), f)

    def test_markup_route_and_edit_ab(self):
        # the markup route sends the whole panel with the region outlined plus the clean panel; the fake answers with the
        # clean panel darkened in the box, at ChatGPT's 3:2 shape, with a stray change far outside it
        fake = r"""
import os, sys
from PIL import Image, ImageDraw
args = sys.argv[1:-1]; prompt = sys.argv[-1]
open(os.environ["FAKE_LOG"], "a").write(" ".join(args) + "\n")
ims = [a.split("=", 1)[1] for a in args if a.startswith("--image=")]
im = Image.open(ims[0]).convert("RGB")
W, H = im.size
d = ImageDraw.Draw(im)
if W == H:                                  # the crop route: darken the middle
    d.rectangle((W // 3, H // 3, 2 * W // 3, 2 * H // 3), fill=(30, 30, 30))
else:
    d.rectangle((600, 300, 800, 500), fill=(30, 30, 30)); d.rectangle((0, 0, 120, 120), fill=(0, 90, 0))
    im = im.resize((1536, 1024)) if "red rectangle" in prompt else im
im.save("image.png")
"""
        import panelqa, longform
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            im = Image.open(film / "panels" / "p1.png"); dr = ImageDraw.Draw(im)
            for i in range(0, 1600, 80):
                dr.line((i, 0, i + 300, 900), fill=(90, 70, 50), width=5)          # texture, so likeness means something
            im.save(film / "panels" / "p1.png")
            Path(d, "fake.py").write_text(fake)
            env = dict(self.env(d), EDITAB_JUDGE_CMD="echo 'A: FIXED CLEAN'; echo 'B: NOT SEAM'")
            with unittest.mock.patch.dict(os.environ, env):
                rdir, made, secs, e = panelqa.repair(film, "panels/p1.png", "600,300,200,200", "darken it", seeds=[1],
                                                     allow_codex=True, method="markup")
                self.assertEqual(made, [1])
                self.assertEqual(e["full"]["1"]["fit"], "stretched")             # 3:2 answer mapped onto 16:9
                self.assertLess(e["full"]["1"]["outside_likeness"], 1.0)
                self.assertEqual(e["full"]["1"]["red_left"], 0.0)
                mk = np.asarray(Image.open(rdir / "markup.png").convert("RGB"))
                self.assertEqual(tuple(mk[300 - 32 - 3, 700]), (255, 0, 0))         # outline just outside the paste
                cand = np.asarray(Image.open(rdir / "candidate_1.png").convert("RGB")).astype(int)
                orig = np.asarray(Image.open(film / "panels" / "p1.png").convert("RGB")).astype(int)
                self.assertEqual(int(np.abs(cand[:200, :200] - orig[:200, :200]).max()), 0)   # the stray change is not pasted
                self.assertGreater(np.abs(cand[350:450, 650:750] - orig[350:450, 650:750]).mean(), 40)
                with self.assertRaises(SystemExit):
                    panelqa.repair(film, "panels/p1.png", "600,300,200,200", "x", model="qwen", draft=True, method="markup")
                r = subprocess.run(["python3", str(Path(__file__).with_name("editab.py")), str(film), "--image", "panels/p1.png",
                                    "--box", "600,300,200,200", "--change", "darken it", "--allow-codex", "--seed", "3"],
                                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            ab = film / "repairs" / "ab" / "panels" / "p1" / "01"
            res = json.loads((ab / "results.json").read_text())
            self.assertEqual([x["method"] for x in res["rows"]], ["crop", "markup", "whole"])
            key = json.loads((ab / "key.json").read_text())
            self.assertEqual(len(key), 4)                                           # crop, markup, whole raw, whole pasted
            self.assertEqual(res["blind"], {key["A"]: {"fixed": True, "clean": True}, key["B"]: {"fixed": False, "clean": False}})
            whole = [x for x in res["rows"] if x["method"] == "whole"][0]
            self.assertLess(whole["outside_likeness"], 1.0)
            wl = json.loads((film / "repairs" / "log.json").read_text())[-1]
            self.assertEqual((wl["method"], wl["margin"], wl["feather"]), ("whole", 64, 48))   # the wider blend
            self.assertEqual(json.loads((film / "repairs" / "log.json").read_text())[0]["feather"], 16)
            for f in ("report.md", "blind.png", "compare.png"):
                self.assertTrue((ab / f).exists(), f)

    def test_default_runs_markup_and_whole_and_sharpens_soft_redraws(self):
        import panelqa
        fake = r"""
import os, sys
from PIL import Image, ImageFilter
args = sys.argv[1:-1]
open(os.environ["FAKE_LOG"], "a").write(" ".join(args) + "\n")
im = Image.open([a.split("=", 1)[1] for a in args if a.startswith("--image=")][0]).convert("RGB")
im.filter(ImageFilter.GaussianBlur(0.7)).save("image.png")        # a soft answer, as ChatGPT's were
"""
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            im = Image.open(film / "panels" / "p1.png"); dr = ImageDraw.Draw(im)
            for i in range(0, 1600, 24):
                dr.line((i, 0, i + 200, 900), fill=(40, 30, 20), width=2)
            im.save(film / "panels" / "p1.png")
            env = dict(os.environ, **self.env(d)); env.pop("CODEX_STILLS_OK", None)
            Path(d, "fake.py").write_text(fake)
            r = subprocess.run(["python3", str(Path(__file__).with_name("longform.py")), "repair", str(film), "--image", "panels/p1.png",
                                "--box", "600,300,200,200", "--prompt", "fix the hand", "--allow-codex", "--min-change", "0"],
                               capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            log = json.loads((film / "repairs" / "log.json").read_text())
            self.assertEqual([(e["method"], e["seeds"]) for e in log], [("markup", [1]), ("whole", [1])])   # 2 Codex images
            self.assertEqual(len(Path(d, "log").read_text().splitlines()), 2, Path(d, "log").read_text())
            for e in log:
                c = e["checks"]["1"]
                self.assertGreater(c["sharpen"], 0)                        # the soft redraw was sharpened
                self.assertGreater(c["sharpness"], 0.7, c)                 # to near the panel's detail
            # accept pastes the same sharpened redraw the candidate showed
            panelqa.accept(film, log[1]["id"])
            a = np.asarray(Image.open(film / "panels" / "p1.png").convert("RGB")).astype(int)
            b = np.asarray(Image.open(film / "repairs" / "panels" / "p1" / "r02" / "candidate_1.png").convert("RGB")).astype(int)
            self.assertLessEqual(int(np.abs(a - b).max()), 1)

    def test_local_models_are_drafts_only_and_render_refuses_them(self):
        import panelqa, longform
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            for m in ("qwen", "klein"):
                with self.assertRaises(SystemExit) as no:
                    panelqa.repair(film, "panels/p1.png", "600,300,200,200", "fix", model=m)
                self.assertIn("drafts only", str(no.exception))
            self.assertFalse((film / "repairs").exists())                  # refused before anything ran
            (film / "repairs").mkdir()
            (film / "repairs" / "log.json").write_text(json.dumps([{"id": "panels/p1/r01", "image": "panels/p1.png",
                                                                     "model": "qwen", "status": "accepted"}]))
            segs = [{"id": "s1", "type": "panel", "data": {"image": "panels-hd/panels/p1.png"}}]
            flags = longform.draft_stills(film, segs)
            self.assertEqual(len(flags), 1); self.assertIn("qwen repair", flags[0])
        src = Path(longform.__file__).read_text()
        self.assertIn('p.add_argument("--model", choices=panelqa.ROUTES,', src)    # no local default on the CLI
        self.assertEqual(panelqa.repair.__kwdefaults__["model"], "chatgpt")


class RedrawRules(unittest.TestCase):
    """picture-truth.md rule 16 (owner, 2026-11-27): photo first, one flaw one spot, blockout then style pass, gate."""

    def test_shot_problems(self):
        import codex_stills
        with tempfile.TemporaryDirectory() as d:
            ph = Path(d, "p.jpg"); ph.write_bytes(b"x")
            bad = codex_stills.shot_problems([
                {"id": "a", "prompt": "yard", "photo": str(ph)},                                   # no licence
                {"id": "b", "edit_from": "a", "change": "raise the gate", "note": 12},             # a note's fix
                {"id": "c", "edit_from": "a", "change": "raise the gate. Move the truck left."},   # two changes
                {"id": "d", "prompt": "yard", "photo": str(ph), "photo_licence": "own", "style_refs": ["1", "2", "3", "4", "5"]},
                {"id": "e", "prompt": "yard", "blockout": f"{d}/missing.png"},
            ], {})
            got = {x.split(":")[0] for x in bad}
            self.assertEqual(got, {"a", "b", "c", "d", "e"}, bad)
            self.assertEqual(codex_stills.shot_problems([{"id": "f", "prompt": "yard", "photo": str(ph), "photo_licence": "own"},
                                                         {"id": "g", "edit_from": "f", "change": "the gate is raised"}], {}), [])

    def test_photo_and_blockout_routes(self):
        from PIL import Image
        fake = r"""
import os, sys
from PIL import Image
open(os.environ["FAKE_LOG"], "a").write(repr(sys.argv[1:]) + "\n")
Image.new("RGB", (1536, 1024), (120, 110, 100)).save("image.png")
"""
        with tempfile.TemporaryDirectory() as d:
            Path(d, "fake.py").write_text(fake)
            for f in ("photo.jpg", "block.png", "style.png"):
                Image.new("RGB", (900, 600)).save(Path(d, f))
            Path(d, "shots.json").write_text(json.dumps({"style": "ink on cream", "style_refs": [f"{d}/style.png"], "shots": [
                {"id": "a", "prompt": "a wedding trailer", "photo": f"{d}/photo.jpg", "photo_licence": "own"},
                {"id": "b", "prompt": "a gate by a fence", "blockout": f"{d}/block.png"},
                {"id": "c", "prompt": "a truck at dawn"}]}))                   # plain: the style ref is its only image
            env = dict(os.environ, CODEX_CMD=f"python3 {d}/fake.py", CODEX_ARGS="", CODEX_IMAGES=f"{d}/none",
                       FAKE_LOG=f"{d}/log", FACE_CHECK_CMD="off", ANATOMY_CHECK_CMD="off")
            r = subprocess.run(["python3", str(Path(__file__).with_name("codex_stills.py")), f"{d}/shots.json", f"{d}/out",
                                "--allow-codex"], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            calls = [eval(x) for x in Path(d, "log").read_text().splitlines()]
            self.assertEqual(len(calls), 4)                                     # the photo, blockout + style pass, plain
            self.assertEqual(calls[0][:2], [f"--image={d}/photo.jpg", f"--image={d}/style.png"])   # the photo is image 1
            self.assertIn("Image 1 is a reference photo", calls[0][-1]); self.assertIn("Image 2 is a style reference", calls[0][-1])
            self.assertEqual(calls[1][0], f"--image={d}/block.png"); self.assertIn("blockout", calls[1][-1])
            self.assertIn("Repaint only the surfaces", calls[2][-1])
            self.assertIn("ink on cream", calls[2][-1])
            self.assertEqual(calls[3][0], f"--image={d}/style.png")                 # cel test: refs were dropped here
            self.assertTrue(calls[3][-1].startswith("Image 1 is a style reference only"))
            self.assertIn("4 codex calls", Path(d, "out", "usage.log").read_text())

    def test_gate_holds_new_takes_and_ruler(self):
        import gate, preview
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            Image.new("RGB", (800, 450), (230, 220, 200)).save(film / "t.png")
            m = round((film / "t.png").stat().st_mtime, 3)
            self.assertEqual(gate.status(film, "t.png", m), "unchecked")
            self.assertEqual(gate.status(film, "t.png", gate.SINCE - 10), "old")      # made before the rule
            with self.assertRaises(SystemExit):
                gate.record(film, "t.png", "", True)                                  # the note's own question is required
            out = gate.ruler(film, "t.png", 400, 400, 120, 7)                         # a 7 ft door from y 400 to 120
            px = np.asarray(Image.open(out).convert("RGB"))
            self.assertEqual(tuple(px[400 - 140, 400 + 5]), (255, 255, 0))           # 40 px a foot: the 3.5 ft tick
            self.assertEqual(tuple(px[400 - 140, 400 + 15]), (230, 220, 200))        # a half-foot tick is short
            self.assertEqual(tuple(px[400 - 160, 400 + 15]), (255, 255, 0))          # a whole-foot one is long
            gate.record(film, "t.png", "Is the handle at 3.5 ft?", True, ruler_args=[400, 400, 120, 7])
            self.assertEqual(gate.status(film, "t.png", m), "pass")
            os.utime(film / "t.png", (m + 5, m + 5))                                  # redrawn under the same name
            self.assertEqual(gate.status(film, "t.png", m + 5), "unchecked")
            self.assertIn("gwait", Path(preview.__file__).with_name("preview.html").read_text())


class HudDelta(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_change_chip_pops_holds_fades_and_can_be_hidden(self):
        import io, longform, render, readcheck
        from PIL import Image
        segs = [{"id": "a", "type": "title", "t0": 0.0, "t1": 3.0, "data": {"text": "Month one"},
                 "counter": {"value": "−$25,375", "label": "Cash"}},
                {"id": "b", "type": "title", "t0": 3.0, "t1": 7.0, "data": {"text": "Month two"},
                 "counter": {"value": "−$24,302", "delta_label": "this month", "hero": False}},   # the corner chip itself (CounterHero covers the hero)
                {"id": "c", "type": "title", "t0": 7.0, "t1": 10.0, "data": {"text": "Reset"},
                 "counter": {"value": "−$28,227", "delta": False}}]
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 10.0, "segments": segs}) + ";\n")
            chip = "() => { const g = document.querySelector('#hud'); const r = [...g.querySelectorAll('rect[rx=\"10\"]')][0]; " \
                   "const p = r.parentNode; return [p.style.display !== 'none' && p.getAttribute('display') !== 'none' ? " \
                   "+(p.getAttribute('opacity') || 1) : 0, r.getAttribute('fill'), p.querySelector('text').textContent, " \
                   "p.querySelectorAll('text')[1].textContent]; }"
            with render.Film(film) as f:
                got = {}
                for t in (1.0, 3.05, 3.6, 5.0, 5.8, 7.6):
                    f.seek(t); got[t] = f.page.evaluate(chip)
                frames = []
                for i in range(90):
                    f.seek(2.9 + i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                self.assertFalse(f.errors)
        self.assertEqual(got[1.0][0], 0)                                    # no chip on the first value
        self.assertGreater(got[3.6][0], 0.99)                               # popped in as the count starts
        self.assertEqual(got[3.6][2:], ["+$1,073", "THIS MONTH"])
        self.assertEqual(got[3.6][1].lower(), "#276e2c")                    # POS green for a rise (5.4:1 on the paper)
        self.assertGreater(got[5.0][0], 0.99)                               # held about 2 s
        self.assertEqual(got[5.8][0], 0)                                    # then gone
        self.assertEqual(got[7.6][0], 0)                                    # "delta": false on a reset
        self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])


class PanelScreen(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_text_maps_into_the_screen_types_on_cue_and_reads(self):
        import io, longform, render, readcheck
        from PIL import Image, ImageDraw
        quad = [(700, 260), (1290, 300), (1270, 640), (690, 660)]
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            im = Image.new("RGB", (1920, 1080), (226, 214, 190)); ImageDraw.Draw(im).polygon(quad, fill=(30, 40, 50))
            im.save(film / "panels" / "lap.png")
            sc = {"quad": [[x / 1920, y / 1080] for x, y in quad],
                  "lines": [{"text": "Units owned: 40"}, {"text": "Rented: 31 a week"}, {"text": "Cash: +$4,860", "t": 3.0}]}
            segs = [{"id": "v01a", "type": "panel", "t0": 0, "t1": 6, "data": {"image": "panels/lap.png", "shot": "MED", "screen": sc}},
                    {"id": "bad", "type": "panel", "t0": 6, "t1": 7, "data": {"image": "panels/lap.png", "screen": {"quad": [[0, 0]], "lines": ["x"]}}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 7, "segments": segs}) + ";\n")
            words = """() => [...document.querySelectorAll('[data-screen=v01a] text')].filter(e => e.style.display !== 'none')
                         .map(e => { const r = e.getBoundingClientRect(); return [e.textContent, (r.left + r.right) / 2, (r.top + r.bottom) / 2]; })"""
            with render.Film(film) as f:
                f.seek(2.0); early = f.page.evaluate(words)
                f.seek(5.9); late = f.page.evaluate(words); sizes = f.page.evaluate(longform.MEASURE_TEXT)
                quadNow = f.page.evaluate("""() => { const p = document.querySelector('#scrv01a polygon'), m = p.getScreenCTM();
                    return p.getAttribute('points').split(' ').map(s => s.split(',').map(Number)).map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]); }""")
                frames = []
                for i in range(60):
                    f.seek(2.6 + i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                warns = f.page.evaluate("window.STUDIO.warnings || []"); labels = f.page.evaluate("window.STUDIO.text.filter(x => x.where === 'screen').map(x => x.text)")
                self.assertFalse(f.errors)
        self.assertNotIn("+$4,860", [w[0] for w in early])                  # line 3 waits for its cue
        self.assertEqual([w[0] for w in late][-1], "+$4,860")
        def inside(x, y):                    # convex quad, clockwise on screen: every edge has the point on its right
            q = quadNow
            return all((q[(i + 1) % 4][0] - q[i][0]) * (y - q[i][1]) - (q[(i + 1) % 4][1] - q[i][1]) * (x - q[i][0]) > 0 for i in range(4))
        self.assertTrue(all(inside(x, y) for _, x, y in late), (late, quadNow))   # every word on the screen
        ys = [y for w, _, y in late if w in ("Units", "owned:", "40")]
        self.assertLess(max(ys) - min(ys), 40)                               # a line stays on its line
        self.assertGreater(min(sz for w, sz, aux in sizes if w in ("Units", "owned:", "Rented:", "Cash:", "+$4,860")), 50)
        self.assertEqual(labels, ["Units owned: 40", "Rented: 31 a week", "Cash: +$4,860"])
        self.assertTrue(any("bad: screen needs a quad" in w for w in warns), warns)
        self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])


class PanelCallouts(unittest.TestCase):
    def test_candidates_and_room_and_flags(self):
        import deadspace, longform
        c = deadspace.candidates('According to the U.S. Census Bureau there are 1,200 porta-potty companies. One rented forty units '
                                 'at $125 a week, and 62% of jobs are events. He said "you will hate February".')
        self.assertEqual([(x["kind"], x.get("value") or x.get("text")) for x in c],
                         [("source", "U.S. Census Bureau"), ("stat", "1,200 porta-potty companies"), ("stat", "forty units"),
                          ("stat", "$125 a week"), ("bar", "62%"), ("note", "“you will hate February”")])
        seg = {"counter": {"value": "$125 a week"}, "data": {"screen": {"lines": ["Units: 1200"]}}}
        self.assertTrue(deadspace.covered({"value": "$125 a week"}, seg))
        self.assertTrue(deadspace.covered({"value": "1,200 porta-potty companies"}, seg))   # the number is on the screen
        self.assertFalse(deadspace.covered({"value": "62%"}, seg))
        import numpy as np
        ok = np.zeros((6, 8), bool); ok[1:4, 2:7] = True; ok[5, :] = True
        self.assertEqual(deadspace.max_rect(ok), (15, 1, 2, 3, 5))
        row = {"id": "b1", "t0": 0, "opt_out": None, "region": {"pos": [0.7, 0.3], "box": [0.5, 0.1, 0.4, 0.4], "px": [700, 400]},
               "candidates": [dict(c[4], shown=False)]}
        self.assertEqual(len(longform.deadspace_flags([row])), 1)
        self.assertEqual(longform.deadspace_flags([dict(row, opt_out="the empty sky is the point")]), [])
        self.assertEqual(longform.deadspace_flags([dict(row, region=dict(row["region"], px=[300, 120]))]), [])
        # one key figure per shot (2026-12-05): counts and percentages go, the first money amount stays unless one shows
        sh = [dict(x, shown=False) for x in c]
        self.assertEqual([x.get("value") or x.get("text") for x in longform.one_figure(sh)],
                         ["U.S. Census Bureau", "$125 a week", "“you will hate February”"])
        sh[3]["shown"] = True
        self.assertEqual([x["kind"] for x in longform.one_figure(sh)], ["source", "note"])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_cards_go_in_quiet_room_ride_the_camera_and_read(self):
        import io, longform, render, readcheck, deadspace
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            rng = np.random.default_rng(3)
            a = (np.full((1080, 1920, 3), (226, 214, 190)) + rng.normal(0, 5, (1080, 1920, 1))).clip(0, 255).astype("uint8")
            im = Image.fromarray(a); dr = ImageDraw.Draw(im)
            for i in range(48):                                  # dense ink over the left third (the subject)
                dr.line((i * 12, 0, i * 12 + 50, 1080), fill=(40, 30, 20), width=4)
            dr.rectangle((1560, 820, 1760, 1000), outline=(60, 50, 40), width=8)   # an object in the quiet part
            im.save(film / "panels" / "yard.png")
            busy = Image.new("RGB", (1920, 1080)); bd = ImageDraw.Draw(busy)
            for i in range(0, 1920, 18):
                bd.line((i, 0, i + 40, 1080), fill=(255, 255, 255), width=3)
            busy.save(film / "panels" / "busy.png")
            q = deadspace.quiet_map(film / "panels" / "yard.png")
            calls = [{"kind": "stat", "value": "+$4,860", "text": "cash by month 3", "t": 1.0},
                     {"kind": "source", "text": "U.S. Census Bureau", "value": "2022", "t": 1.6},
                     {"kind": "bar", "value": "62%", "text": "of jobs are events", "t": 2.2},
                     {"kind": "icon", "icon": "truck", "text": "one truck", "t": 2.6, "hold": 2.0}]
            segs = [{"id": "y1", "type": "panel", "t0": 0, "t1": 7, "counter": {"value": "$4,860", "label": "CASH", "t": 0.5},
                     "data": {"image": "panels/yard.png", "focus": [0.3, 0.5], "camera": "pan-right", "callouts": calls, "quiet": q}},
                    {"id": "y2", "type": "panel", "t0": 7, "t1": 9, "data": {"image": "panels/busy.png", "quiet": deadspace.quiet_map(film / "panels" / "busy.png"),
                     "callouts": [{"kind": "note", "text": "a long note that has nowhere quiet to go in this picture", "t": 7.3}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 9, "segments": segs}) + ";\n")
            boxes = """() => [...document.querySelectorAll('[data-callout=y1]')].filter(e => e.style.display !== 'none')
                         .map(e => { const r = e.getBoundingClientRect(); return [e.querySelector('text:not([data-aux])').textContent, r.left, r.top, r.right, r.bottom]; })"""
            hud = """() => { const r = [...document.querySelectorAll('#hud rect')].filter(e => e.getBoundingClientRect().width > 0).map(e => e.getBoundingClientRect());
                         return r.length ? [Math.min(...r.map(b => b.left)), Math.min(...r.map(b => b.top)), Math.max(...r.map(b => b.right)), Math.max(...r.map(b => b.bottom))] : null; }"""
            with render.Film(film) as f:
                f.seek(0.9); early = f.page.evaluate(boxes)
                f.seek(3.0); mid = f.page.evaluate(boxes); hudbox = f.page.evaluate(hud)
                sizes = f.page.evaluate(longform.MEASURE_TEXT); over = f.page.evaluate(longform.OVERLAP)
                f.seek(6.5); late = f.page.evaluate(boxes)
                placed = f.page.evaluate("window.STUDIO.callouts")
                want = f.page.evaluate("""() => window.STUDIO.callouts.filter(c => c.seg === 'y1').map(c => [3.0, 6.5].map(t => {
                    const cam = window.STUDIO.panelCam.y1.at(t); return [(c.pos[0] * 1920 - cam.cx) * cam.z + 960, (c.pos[1] * 1080 - cam.cy) * cam.z + 540]; }))""")
                warns = f.page.evaluate("window.STUDIO.warnings || []")
                labels = f.page.evaluate("window.STUDIO.text.filter(x => x.where === 'callout').map(x => x.text)")
                frames = []
                for i in range(60):
                    f.seek(0.8 + i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                self.assertFalse(f.errors)
        self.assertEqual(early, [])                                           # nothing before its cue
        self.assertEqual([m[0] for m in mid], ["+$4,860", "U.S. Census Bureau ·", "62%", "one truck"])   # the source wraps
        self.assertEqual([m[0] for m in late], ["+$4,860", "U.S. Census Bureau ·", "62%"])   # the icon's hold ended
        y1 = [c for c in placed if c["seg"] == "y1"]
        self.assertTrue(all(c["busy"] == 0 and c["pos"][0] > 0.35 for c in y1), y1)   # in the quiet part, off the object
        def hit(a, b):
            return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
        self.assertTrue(hudbox)
        self.assertFalse([m for m in mid if hit(m[1:], hudbox)], (mid, hudbox))            # clear of the counter card
        self.assertFalse([(a, b) for i, a in enumerate(mid) for b in mid[i + 1:] if hit(a[1:], b[1:])])   # clear of each other
        for (name, *box), (at3, at65), box65 in zip(mid, want, late + [None]):
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            self.assertLess(abs(cx - at3[0]) + abs(cy - at3[1]), 12, name)                # where the camera puts its anchor
            if box65:
                self.assertGreater(abs((box65[1] + box65[3]) / 2 - cx), 5, name)          # and it rode the pan
        self.assertGreater(min(px for w, px, aux in sizes if w in ("+$4,860", "cash by month 3", "62%", "one truck") and not aux), 50)
        self.assertFalse([o for o in over if o[0] in ("+$4,860", "cash by month 3", "62%", "one truck", "U.S. Census Bureau ·", "2022")], over)
        self.assertIn("cash by month 3", labels); self.assertIn("2022", labels)
        self.assertTrue(any("y2:" in w and "no quiet region big enough" in w for w in warns), warns)
        self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])


class ChartMarksAndHold(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_marks_pop_when_drawn_past_and_a_drawn_chart_holds_without_a_blink(self):
        import io, longform, render, readcheck
        from PIL import Image
        yrs = list(range(0, 61, 6))
        ys = {"Baseline": [-25 + 1.1 * x for x in yrs], "Dense town": [-25 + 2.2 * x for x in yrs], "Heavy competition": [-25 + 0.6 * x for x in yrs]}
        series = [{"label": k, "points": [[x, round(y * 1000)] for x, y in zip(yrs, v)], "t": 0.5 + 0.5 * i} for i, (k, v) in enumerate(ys.items())]
        marks = [{"series": "Baseline", "x": 23, "text": "paid back ~2 yrs"}, {"series": 1, "x": 11, "text": "paid back ~1 yr"},
                 {"series": "Heavy competition", "x": 42, "text": "paid back 3.5 yrs"}]
        base = {"title": "Five years, three ways", "series": series, "x": {"label": "Months"}, "y": {"label": "Cash", "format": "money"}}
        segs = [{"id": "c1", "type": "chart", "t0": 0.0, "t1": 5.0, "counter": None, "data": dict(base, marks=marks)},
                {"id": "c2", "type": "chart", "t0": 5.0, "t1": 9.0, "counter": None, "data": dict(base, marks=marks, drawn=True)}]
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 9.0, "segments": segs}) + ";\n")
            plates = """(id) => { const st = document.querySelector('#stage').getBoundingClientRect();
              return [...document.querySelectorAll(`[data-seg=${id}] rect[rx="6"]`)].filter(r => +(r.getAttribute('opacity') ?? 1) > 0.5)
                .map(r => { const b = r.getBoundingClientRect(); return [b.left - st.left, b.top - st.top, b.right - st.left, b.bottom - st.top]; }); }"""
            marksOn = """(id) => [...document.querySelectorAll(`[data-seg=${id}] text`)].filter(e => /paid back/.test(e.textContent) && +e.getAttribute('opacity') > 0.5).map(e => e.textContent)"""
            zoom = "(id) => { const m = document.querySelector(`#scenes > [data-seg=${id}]`).getCTM(); return m.a; }"
            with render.Film(film) as f:
                f.seek(1.0); early = f.page.evaluate(marksOn, "c1")
                f.seek(4.9); full = f.page.evaluate(marksOn, "c1"); boxes = f.page.evaluate(plates, "c1"); sizes = f.page.evaluate(longform.MEASURE_TEXT)
                z1 = f.page.evaluate(zoom, "c1")
                f.seek(5.03); held = f.page.evaluate(marksOn, "c2"); z2 = f.page.evaluate(zoom, "c2")
                lines2 = f.page.evaluate("[...document.querySelectorAll('[data-seg=c2] path[stroke-linecap=round]')].map(p => [+p.getAttribute('opacity'), +p.getAttribute('stroke-dashoffset')])")
                frames = []
                for i in range(30):
                    f.seek(4.6 + i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                warns = f.page.evaluate("window.STUDIO.warnings || []")
                self.assertFalse(f.errors)                                    # two "counter": null in a row no longer throw
        self.assertEqual(early, [])                                           # no line has drawn past its mark yet
        self.assertEqual(sorted(full), sorted(m["text"] for m in marks))
        self.assertEqual(sorted(held), sorted(full))                         # the held chart starts with its marks
        self.assertTrue(all(o == 1 and off < 1 for o, off in lines2), lines2)   # and its lines already drawn
        self.assertLess(abs(z2 - z1), 0.004)                                  # one push across both: no zoom jump at the join
        self.assertEqual(len(boxes), 6)                                       # three end labels, three marks
        for i, a in enumerate(boxes):
            self.assertTrue(a[0] >= 0 and a[1] >= 0 and a[2] <= 1920 and a[3] <= 1080, a)
            for b in boxes[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (a, b))
        self.assertGreater(min(px for w, px, aux in sizes if "paid" in w or "back" in w), 50)
        self.assertEqual(warns, [])
        self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])


class ChartScene(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_lines_draw_on_cue_labels_fit_and_no_flash(self):
        import io, longform, render
        from PIL import Image
        yrs = [0, 1, 2, 3, 4, 5]
        ys = {"Baseline": [-25e3, -12e3, 4e3, 22e3, 41e3, 62e3], "Dense town": [-25e3, -6e3, 21e3, 55e3, 96e3, 140e3],
              "Heavy competition": [-25e3, -18e3, -9e3, 1e3, 9e3, 16e3], "More on ads": [-32e3, -15e3, 8e3, 36e3, 70e3, 108e3]}
        series = [{"label": k, "points": [list(p) for p in zip(yrs, v)], "t": 0.8 + 1.8 * i} for i, (k, v) in enumerate(ys.items())]
        seg = {"id": "c", "type": "chart", "t0": 0.0, "t1": 10.0, "data": {"title": "Five years, four ways it can go", "series": series,
               "x": {"label": "Years in business", "ticks": [[0, "Start"]] + [[k, f"Yr {k}"] for k in range(1, 6)]},
               "y": {"label": "Cash position", "format": "money"}, "zero_line": True, "note": "our model, illustrative"}}
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 10.0, "segments": [seg]}) + ";\n")
            with render.Film(film) as f:
                f.seek(1.0)
                drawn = f.page.evaluate("[...document.querySelectorAll('path[stroke-linecap=round]')].map(p => +p.getAttribute('opacity'))")
                self.assertEqual(drawn, [1, 0, 0, 0])                       # only the first line has reached its cue
                frames = []
                for i in range(60):
                    f.seek(i / 30)
                    frames.append(np.asarray(Image.open(io.BytesIO(f.page.locator("#stage").screenshot())).convert("RGB").resize((320, 180))))
                f.seek(9.99)
                boxes = f.page.evaluate("""() => { const st = document.querySelector('#stage').getBoundingClientRect();
                  return [...document.querySelectorAll('rect[rx="6"]')].map(r => { const b = r.getBoundingClientRect();
                    return [b.left - st.left, b.top - st.top, b.right - st.left, b.bottom - st.top, st.width, st.height]; }); }""")
                ticks = f.page.evaluate("[...document.querySelectorAll('text')].filter(x => /\\$/.test(x.textContent)).map(x => [x.textContent, x.getAttribute('fill')])")
                self.assertFalse(f.errors)
        self.assertEqual(readcheck.flash_frames(frames, 30, 320, 180), [])
        self.assertEqual(len(boxes), 4)
        for b in boxes:                                                       # every label plate inside the frame at the deepest zoom
            self.assertTrue(b[0] >= 0 and b[1] >= 0 and b[2] <= b[4] and b[3] <= b[5], b)
        for i, a in enumerate(boxes):                                         # and no two plates touch
            for b2 in boxes[i + 1:]:
                self.assertFalse(a[0] < b2[2] and b2[0] < a[2] and a[1] < b2[3] and b2[1] < a[3])
        cols = dict(ticks)
        self.assertNotEqual(cols["−$50k"], cols["$100k"])                    # red below zero, green above


class StatScene(unittest.TestCase):
    """A stat scene's count-up steps on purpose and its long hold drifts (Survive Year 1, cut 4, 2026-11-25)."""
    SEG = {"id": "s", "type": "stat", "t0": 0.0, "t1": 7.5, "data": {"prefix": "$", "value": 4.3, "decimals": 1, "suffix": "M",
                                                                     "label": "a month to rent one unit", "t": 1.0}}

    def test_ticks(self):
        import longform
        ticks = sorted(longform.stat_ticks([self.SEG]))
        self.assertTrue(28 <= ticks[0] <= 31 and ticks[-1] <= 30 + 2.0 * 30 + 1)
        self.assertGreater(ticks[-1] - ticks[-2], 3)   # the eased tail holds, then steps: the steps final allows

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_ticks_match_the_page_and_drift_clears_the_floor(self):
        import json, longform, render
        for drift, want in ((False, False), (True, True)):
            with tempfile.TemporaryDirectory() as d:
                film = Path(d)
                shutil.copy(longform.TEMPLATE, film / "film.html")
                for f in longform.ENGINE_FILES:
                    shutil.copy(longform.HERE / f, film / f)
                (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(
                    {"duration": 7.5, "segments": [self.SEG], "grade": {"vignette": 0.35}, "stat_drift": drift}) + ";\n")
                est = longform.stat_motion(film, [self.SEG])
                _, low = longform.motion_flags(est, floor=0.2)
                self.assertEqual(not low, want, (drift, est))
                if drift:                   # the frames final allows are exactly the frames where the page's number changes
                    shown, changed = None, set()
                    with render.Film(film) as f:
                        for k in range(20, 100):
                            f.seek(k / 30)
                            v = f.page.evaluate("[...document.querySelectorAll('text')].map(x => x.textContent).find(x => x.startsWith('$'))")
                            if shown is not None and v != shown:
                                changed.add(k)
                            shown = v
                        self.assertFalse(f.errors)
                    self.assertEqual(changed, {k for k in longform.stat_ticks([self.SEG]) if 21 <= k < 100})


    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_long_hold_keeps_its_speed_and_stays_clear_of_the_hud(self):
        # an 18 s stat with drift on measured 0.03-0.17 (its speed fell with the hold: travel was capped at 12% of the
        # frame); segment-level "drift" was not copied into the timeline (Survive Year 1, 2026-11-27)
        import json, longform, render
        seg = {"id": "v35f", "type": "stat", "t0": 0.0, "t1": 18.0, "drift": 14, "counter": {"value": "$4,860", "label": "CASH", "t": 0.2},
               "data": {"prefix": "$", "value": 4860, "label": "cash after the first season", "t": 0.5}}
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 18.0, "segments": [seg], "grade": {"vignette": 0.35}}) + ";\n")
            est = longform.stat_motion(film, [seg])
            with render.Film(film) as f:
                f.seek(17.9)
                hits = f.page.evaluate(longform.OVERLAP) + f.page.evaluate(longform.EDGE)
                self.assertFalse(f.errors)
        _, low = longform.motion_flags(est, floor=0.2)
        self.assertEqual(low, [], est)
        self.assertEqual(hits, [])
        self.assertFalse(longform.STAT_STILL["v35f stat"])
        px, secs = longform.STAT_TRAVEL["v35f stat"]
        self.assertGreater(px / secs, 10, (px, secs))      # the page holds its speed over a long hold
        # a number cued to a late word: the scene drifts from its own start, not from the count (an 18 s stat cued 15 s in
        # measured 0.037 whatever its drift, Survive Year 1, 2026-11-27)
        late = dict(seg, drift=24, data=dict(seg["data"], t=15.0))
        late.pop("counter")
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 18.0, "segments": [late],
                "palette": {"BG": "#E6DAC3", "INK": "#1D1C20", "GREY": "#4a4740", "ACCENT": "#9A6614"}}) + ";\n")
            est = longform.stat_motion(film, [late])
        self.assertEqual(longform.motion_flags(est, floor=0.2)[1], [], est)
        # a film whose own film.html predates stat drift: check must say so rather than tell it to raise "drift"
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            html = longform.TEMPLATE.read_text()
            old = html.replace("g.__cam = dx || dy ? { cx: W / 2 - dx, cy: H / 2 - dy, z: 1, frac: 1 } : null;", "g.__cam = null;")
            self.assertNotEqual(old, html)
            (film / "film.html").write_text(old)
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 18.0, "segments": [seg]}) + ";\n")
            longform.stat_motion(film, [seg])
        self.assertTrue(longform.STAT_STILL["v35f stat"])


class PaletteAndFades(unittest.TestCase):
    """A pale accent on a warm ground is caught when the timeline is written, and the contrast sampler leaves out moments
    when text is mid-fade (Survive Year 1, 2026-11-27: stat numbers at 2.0:1, chart labels flagged on their exit)."""
    def test_palette_lint(self):
        import longform
        w = longform.palette_warnings({"BG": "#E6DAC3", "INK": "#2a231c", "ACCENT": "#C8922E", "GREY": "#6b6257"})
        self.assertEqual(len(w), 1, w)
        self.assertIn("ACCENT", w[0])
        fix = w[0].split("; ")[-1].split()[0]
        self.assertGreaterEqual(longform._wcag(longform._hex_rgb(fix), longform._hex_rgb("#E6DAC3")), 3.5)
        self.assertEqual(longform.palette_warnings({"BG": "#E6DAC3", "INK": "#2a231c", "ACCENT": "#9A6614", "GREY": "#6b6257"}), [])
        # a light ground that leaves GREY to the house value (made for a dark ground) is caught too
        self.assertIn("GREY", " ".join(longform.palette_warnings({"BG": "#E6DAC3", "INK": "#2a231c", "ACCENT": "#9A6614"})))
        self.assertEqual(longform.palette_warnings({}), [])                   # the house colours pass
        self.assertEqual(longform.palette_warnings({"BG": "url(#paper)"}), [])  # not a plain colour: not judged

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_sampler_skips_fade_frames(self):
        import json, longform
        seg = {"id": "s", "type": "statement", "t0": 0.0, "t1": 4.0, "data": {"lines": ["Forty units a week"]}}
        for fade, want in ((0.4, None), (1.0, None)):
            with tempfile.TemporaryDirectory() as d:
                film = Path(d)
                html = longform.TEMPLATE.read_text()
                # the scene's group fades to `fade` from 3 s, as a chart label or a map tag does on its way out
                hook = ("<script>{const S = window.seek; window.seek = t => { S(t); "
                        "document.querySelector('#scenes > [data-seg=s]').setAttribute('opacity', t > 3 ? %s : 1); };}</script>" % fade)
                (film / "film.html").write_text(html.replace("</body>", hook + "</body>"))
                for f in longform.ENGINE_FILES:
                    shutil.copy(longform.HERE / f, film / f)
                (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4.0, "segments": [seg]}) + ";\n")
                sheet = longform.text_contrast(film, [{"seg": "s", "lines": ["Forty units a week"], "t": 1.5, "hold": 2.4}], 3.0)
                b = sheet[0]
                if fade < 1:
                    self.assertEqual(b["faded_skipped"], 1, b)
                    self.assertLess(b["contrast_t"], 3.0, b)
                else:
                    self.assertEqual(b["faded_skipped"], 0, b)
                self.assertGreater(b["contrast"], 3.0, b)
                self.assertAlmostEqual(b["readable"], 2.4, places=3)
        # never fully opaque: still measured, at its most opaque moment
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            hook = ("<script>{const S = window.seek; window.seek = t => { S(t); "
                    "document.querySelector('#scenes > [data-seg=s]').setAttribute('opacity', 0.2); };}</script>")
            (film / "film.html").write_text(longform.TEMPLATE.read_text().replace("</body>", hook + "</body>"))
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4.0, "segments": [seg]}) + ";\n")
            b = longform.text_contrast(film, [{"seg": "s", "lines": ["Forty units a week"], "t": 1.5, "hold": 2.4}], 3.0)[0]
            self.assertIsNotNone(b["contrast"])
            self.assertLess(b["contrast"], 3.0, b)


class IntroRules(unittest.TestCase):
    """The intro runs 45 s at most and its first 5 s name the subject with the sound off (owner's intro rules, 2026-11-27)."""
    def film(self, d, segs, chapters, sc):
        import json, longform
        from PIL import Image
        film = Path(d); (film / "panels").mkdir()
        Image.new("RGB", (1920, 1080), (120, 140, 160)).save(film / "panels" / "yard.png")
        shutil.copy(longform.TEMPLATE, film / "film.html")
        for f in longform.ENGINE_FILES:
            shutil.copy(longform.HERE / f, film / f)
        dur = segs[-1]["t1"]
        tl = {"duration": dur, "segments": segs, "chapters": chapters, "format": "16x9"}
        (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
        (film / "script.json").write_text(json.dumps(dict(sc, title="t", segments=[{"id": x["id"]} for x in segs])))
        return film, tl

    def test_span(self):
        import longform
        segs = [{"id": "a", "t0": 0, "t1": 30}, {"id": "b", "t0": 30, "t1": 50, "intro": True}]
        self.assertEqual(longform.intro_span(segs, [])[:2], (30, 50))
        self.assertEqual(longform.intro_span(segs[:1], [{"title": "Cold open", "t0": 0, "t1": 30}])[:2], (0, 30))
        self.assertIsNone(longform.intro_span(segs[:1], [{"title": "All of it", "t0": 0, "t1": 30}]))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_length_and_mute_test(self):
        import longform
        chapters = [{"title": "Intro", "t0": 0, "t1": 50}, {"title": "Year one", "t0": 50, "t1": 60}]
        words = [{"id": "w", "type": "statement", "t0": 0, "t1": 50, "data": {"text": "Nobody tells you this"}},
                 {"id": "z", "type": "statement", "t0": 50, "t1": 60, "data": {"text": "Next"}}]
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d, words, chapters, {"subject": ["porta-potty", "portable toilet"]})
            _, fl = longform.intro_flags(film, tl, longform.load_script(film))
            self.assertTrue((film / "review" / "mute-0-5s.jpg").exists())
        joined = " | ".join(fl)
        self.assertIn("intro runs 50.0 s", joined)
        self.assertIn("words on a background", joined)
        self.assertIn("names the subject", joined)
        # a picture that says what it shows, in a 40 s intro: clean
        pic = [{"id": "p", "type": "panel", "t0": 0, "t1": 40, "shows": "a row of blue porta potties at a fair",
                "data": {"image": "panels/yard.png", "camera": "slow-push"}},
               {"id": "z", "type": "statement", "t0": 40, "t1": 50, "data": {"text": "Next"}}]
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d, pic, [{"title": "Intro", "t0": 0, "t1": 40}, {"title": "Year one", "t0": 40, "t1": 50}],
                                 {"subject": ["porta-potty"]})
            r, fl = longform.intro_flags(film, tl, longform.load_script(film))
            self.assertEqual(fl, [], r)
            # no subject set: say so rather than pass
            (film / "script.json").write_text('{"title": "t", "segments": []}')
            _, fl = longform.intro_flags(film, tl, longform.load_script(film))
            self.assertIn("no \"subject\"", " ".join(fl))


class WordTiming(unittest.TestCase):
    """Whisper word times matched to the script, and estimated times failing check (owner's out-of-sync notes, 2026-11-27)."""
    def test_match_words(self):
        import align
        toks = align.tokens("We made $4,860 in the first season, mostly from forty porta-potties.")
        heard = [("We", 0, .2), (" made", .2, .5), (" $4,860", .5, 1.6), (" in", 1.6, 1.7), (" the", 1.7, 1.8),
                 (" first", 1.8, 2.1), (" season,", 2.1, 2.6), (" mostly", 2.8, 3.2), (" from", 3.2, 3.4),
                 (" 40", 3.4, 3.8), (" porta", 3.8, 4.1), (" potties.", 4.1, 4.6)]
        ws = align.match_words(toks, heard, 5.0)
        self.assertEqual([w["w"] for w in ws], [t["w"] for t in toks])          # the script's words, Whisper's times
        self.assertEqual((ws[2]["t0"], ws[2]["t1"]), (0.5, 1.6))
        self.assertEqual((ws[9]["t0"], ws[9]["t1"]), (3.4, 3.8))
        # a word Whisper misheard shares the gap between its neighbours
        miss = [h if h[0] != " mostly" else (" Most", 2.8, 3.2) for h in heard]
        ws = align.match_words(toks, miss, 5.0)
        self.assertTrue(2.6 <= ws[7]["t0"] < ws[7]["t1"] <= 3.2, ws[7])
        with self.assertRaises(RuntimeError):                                   # the wrong clip
            align.match_words(toks, [("Something", 0, 1), (" else", 1, 2)], 2.0)

    def test_check_flags_spread(self):
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "narration").mkdir()
            sc = {"segments": [{"id": "a", "narration": "One."}, {"id": "b", "narration": "Two."}, {"id": "c"}]}
            (film / "narration" / "words.json").write_text(json.dumps({"a": {"method": "whisper"}, "b": {"method": "spread"}}))
            line, fl = longform.alignment_flags(film, sc)
            self.assertIn("spread 1", line); self.assertIn("whisper 1", line)
            self.assertEqual(len(fl), 1); self.assertIn("(b)", fl[0])
            (film / "narration" / "words.json").write_text(json.dumps({"a": {"method": "whisper"}, "b": {"method": "align"}}))
            self.assertEqual(longform.alignment_flags(film, sc)[1], [])


class CounterHero(unittest.TestCase):
    """A counter change lands big at the centre, then flies into the card (owner's note on the cash card, 2026-11-27)."""
    SEGS = [{"id": "a", "type": "statement", "chapter": "One", "t0": 0, "t1": 3, "data": {"text": "The first season"}, "counter": {"value": "$1,000", "label": "CASH", "t": 0.3}},
            {"id": "b", "type": "statement", "chapter": "One", "t0": 3, "t1": 8, "data": {"text": "Then the fair paid out"}, "counter": {"value": "$2,073", "t": 3.5}},
            {"id": "c", "type": "statement", "chapter": "One", "t0": 8, "t1": 11, "data": {"text": "And a repair"}, "counter": {"value": "$1,500", "t": 8.5}}]

    def where(self, segs):
        import io, json, longform, render
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 11, "segments": segs, "chapters": [{"title": "One", "t0": 0, "t1": 11}]}) + ";\n")
            pos = """(v) => [...document.querySelectorAll('#hud text')].filter(e => e.textContent === v && getComputedStyle(e.parentNode).display !== 'none'
                       && +(e.parentNode.getAttribute('opacity') || 1) > 0.5).map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width]; })"""
            out, bad = {}, []
            with render.Film(film) as f:
                for t, v in ((4.5, "$2,073"), (6.5, "$2,073"), (9.5, "$1,500")):
                    f.seek(t); out[t] = f.page.evaluate(pos, v)
                for k in range(90, 240, 3):
                    f.seek(k / 30)
                    h = f.page.evaluate(longform.OVERLAP) + f.page.evaluate(longform.EDGE)
                    if h: bad.append((k / 30, h[0]))
                g = lambda: np.asarray(Image.open(io.BytesIO(f.page.screenshot())).convert("L"))
                f.seek(5.3); a = g(); f.seek(9.0); f.seek(5.3); b = g()
                self.assertFalse(f.errors)
            return out, bad, bool((a != b).any())

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_hero(self):
        out, bad, differs = self.where(self.SEGS)
        self.assertEqual(bad, [])
        self.assertFalse(differs)                       # a pure function of t: the same frame however it is reached
        (x, y, w), = out[4.5]
        self.assertTrue(700 < x + w / 2 < 1220 and 250 < y < 600 and w > 300, out[4.5])   # big, near the centre
        (x, y, w), = out[6.5]
        self.assertTrue(x > 1500 and y < 200, out[6.5])  # landed in the corner card
        (x, y, w), = out[9.5]
        self.assertTrue(x > 1500 and y < 200, out[9.5])  # a second change in the chapter goes straight to the card
        segs = [dict(s) for s in self.SEGS]
        segs[1] = dict(segs[1], counter=dict(segs[1]["counter"], hero=False))
        out, _, _ = self.where(segs)
        (x, y, w), = out[4.5]
        self.assertTrue(x > 1500 and y < 200, out[4.5])  # "hero": false keeps it in the corner

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_hero_and_card_read_as_one(self):
        # federal v3, 2026-12-05: "$7,800" read as a new figure when the hero landed in the card, 0.1 s short of 3 s before
        # a chapter cut. The hero's number and the card's are one reading, from when the count settles at the centre
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 11, "segments": self.SEGS, "chapters": [{"title": "One", "t0": 0, "t1": 11}]}) + ";\n")
            samples, _ = longform.sample_film(film, 11, 0.1, pace=False)
        sheet = longform.text_holds(samples, 11, [8.0], 0.1)
        fig = [b for b in sheet if b["text"] == "$2,073"]
        chip = [b for b in sheet if b["text"] == "+$1,073"]
        self.assertEqual(len(fig), 1, fig)
        self.assertEqual(len(chip), 1, chip)
        self.assertLess(fig[0]["t"], 4.5)                       # from the hero's settle, not the landing (about 5.7 s)
        self.assertGreaterEqual(fig[0]["hold"], 3.0)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_hero_clears_callouts_and_signs(self):
        """v31a: a hero landed on a callout and check's overlap test never sampled it. v39a: counting from −$25,000 up to
        "+$30,410" drew "−+$12,000"."""
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (200, 190, 170)).save(film / "panels" / "yard.png")
            segs = [{"id": "a", "type": "statement", "chapter": "One", "t0": 0, "t1": 3, "data": {"text": "The first season"}, "counter": {"value": "−$25,000", "label": "CASH", "t": 0.3}},
                    {"id": "b", "type": "panel", "chapter": "Two", "t0": 3, "t1": 9, "counter": {"value": "+$30,410", "t": 4.0},
                     "data": {"image": "panels/yard.png", "callouts": [{"kind": "stat", "value": "$1,000/mo", "text": "rent", "t": 3.2, "pos": [0.5, 0.42]}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 9, "segments": segs, "chapters": [{"title": "One", "t0": 0, "t1": 3}, {"title": "Two", "t0": 3, "t1": 9}]}) + ";\n")
            shown = set()
            with render.Film(film) as f:
                heroes = f.page.evaluate("window.STUDIO.heroes")
                self.assertEqual([h["value"] for h in heroes], ["+$30,410"])
                for t in (4.45, 4.75, 5.2):
                    f.seek(t); self.assertEqual(f.page.evaluate(longform.OVERLAP), [], t)
                for k in range(120, 270):
                    f.seek(k / 30)
                    shown |= set(f.page.evaluate("() => [...document.querySelectorAll('#hud text')].map(e => e.textContent).filter(s => /\\d/.test(s))"))
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
            self.assertFalse([v for v in shown if "−+" in v or "++" in v or "+−" in v], shown)
            self.assertTrue(any(v.startswith("−$") for v in shown) and any(v.startswith("+$") and v != "+$30,410" for v in shown))  # counts across zero
            self.assertIn("+$55,410", shown)                   # the change chip
            self.assertEqual(longform.overlaps(film, segs, 0), {})   # check samples the hero's hold, and it is clear


class BlankProps(unittest.TestCase):
    """Blank props (references/styles/cel.md): the still asks for an empty writing area, and the panel letters it with one
    or more screens, cued like any other reveal."""

    def test_write_on_prompt(self):
        import codex_stills
        one = codex_stills.cast_sentence({}, {"write_on": ["the price tag"]})
        self.assertIn("The price tag has a clean, empty writing area", one)
        self.assertNotIn("blank", one.lower())                     # rule 14: say what it has
        two = codex_stills.cast_sentence({"cast": {"Owner": "a man in an ochre cap"}}, {"write_on": ["the tag", "the receipt"]})
        self.assertIn("Owner: a man in an ochre cap", two); self.assertIn("The tag and the receipt each have", two)
        self.assertEqual(codex_stills.cast_sentence({}, {}), "")

    def test_screen_lines_are_reveals(self):
        import pace
        seg = {"id": "p", "type": "panel", "data": {"screen": [{"quad": [[0, 0], [1, 0], [1, 1], [0, 1]], "lines": ["RENT", {"text": "$950/mo", "at": "nine"}]},
                                                             {"quad": [[0, 0], [1, 0], [1, 1], [0, 1]], "lines": [{"text": "$1,200"}]}]}}
        paths = [p for p, _, _ in pace.sites(seg)]
        self.assertEqual(paths, [("screen", 0, "lines", 0), ("screen", 0, "lines", 1), ("screen", 1, "lines", 0)])
        self.assertEqual(pace.label(paths[2]), "screen[1].lines[0]")
        self.assertTrue(pace.set_at(seg["data"], list(paths[0]), "rent"))      # a plain string line becomes {text, at}
        self.assertEqual(seg["data"]["screen"][0]["lines"][0], {"text": "RENT", "at": "rent"})
        self.assertFalse(pace.set_at(seg["data"], paths[1], "x"))              # already cued
        one = {"id": "q", "data": {"screen": {"quad": [], "lines": ["A"]}}}
        self.assertEqual([p for p, _, _ in pace.sites(one)], [("screen", "lines", 0)])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_two_screens_in_a_house_face(self):
        import io, json, longform, mapart, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mapart.cmd_fonts(film)
            except Exception as e:
                self.skipTest(f"fonts not reachable: {e}")
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "yard.png")
            q1, q2 = [[0.1, 0.1], [0.4, 0.12], [0.4, 0.3], [0.1, 0.28]], [[0.6, 0.5], [0.9, 0.5], [0.9, 0.7], [0.6, 0.7]]
            segs = [{"id": "p", "type": "panel", "t0": 0, "t1": 4,
                     "data": {"image": "panels/yard.png", "screen": [{"quad": q1, "bg": False, "ink": "#2a1710", "font": "marker", "lines": [{"text": "$1,200", "t": 0.5}]},
                                                                     {"quad": q2, "bg": False, "font": "elite", "lines": [{"text": "RENT", "t": 1.0}]}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            with render.Film(film) as f:
                f.seek(0.3)
                self.assertEqual(f.page.evaluate("[...document.querySelectorAll('[data-screen] text')].filter(e => getComputedStyle(e).display !== 'none').length"), 0)
                f.seek(2.0)
                got = f.page.evaluate("""[...document.querySelectorAll('[data-screen] text')].filter(e => getComputedStyle(e).display !== 'none')
                                          .map(e => [e.textContent, e.getAttribute('font-family')])""")
                self.assertEqual(sorted(t for t, _ in got), ["$1,200", "RENT"])
                self.assertIn("MS Marker", dict(got)["$1,200"]); self.assertIn("MS Elite", dict(got)["RENT"])
                self.assertTrue(f.page.evaluate("document.fonts.check('40px \\'MS Marker\\'')"))
                self.assertEqual(f.page.evaluate("document.querySelectorAll('[data-screen] polygon').length"), 0)   # bg false: the still shows
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)


    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_screen_pre_blur_and_line_ink(self):
        # Survive Year 1 review, 2026-11-28: a prop's writing sits blurred before its word, then sharpens; per-line ink
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "yard.png")
            q = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.4], [0.1, 0.4]]
            segs = [{"id": "p", "type": "panel", "t0": 0, "t1": 4,
                     "data": {"image": "panels/yard.png", "screen": {"quad": q, "bg": False, "pre": "blur", "ink": "#222222",
                                                                    "lines": [{"text": "LOSS", "t": 1.0, "ink": "#C8402F"},
                                                                              {"text": "GAIN", "t": 2.0, "pre": False}]}}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            vis = """[...document.querySelectorAll('[data-screen] text')].filter(e => getComputedStyle(e).display !== 'none')
                     .map(e => [e.textContent, e.hasAttribute('data-aux') ? 1 : 0, e.getAttribute('fill'), +(e.getAttribute('opacity') || 1)])"""
            with render.Film(film) as f:
                f.seek(0.5)
                self.assertEqual([(t, a) for t, a, _, _ in f.page.evaluate(vis)], [("LOSS", 1)])   # blurred copy only; GAIN (pre false) blank
                self.assertEqual(f.page.evaluate(longform.TEXT_STATE), [])                          # checks don't read the blur
                self.assertEqual(f.page.evaluate(longform.VISIBLE_TEXT), [])     # nor does the number check (it read them as early)
                f.seek(2.5)
                got = f.page.evaluate(vis)
                self.assertEqual(sorted((t, a, c) for t, a, c, _ in got), [("GAIN", 0, "#222222"), ("LOSS", 0, "#C8402F")])
                self.assertTrue(all(o > 0.99 for *_, o in got))
                self.assertEqual(sorted(r[2] for r in f.page.evaluate(longform.TEXT_STATE)), ["GAIN", "LOSS"])
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
            segs[0]["data"]["screen"]["pre"] = "fog"
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            with render.Film(film) as f:
                self.assertIn('"pre" is "blur" or false', " ".join(f.page.evaluate("window.STUDIO.warnings || []")))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_screen_line_size_and_count(self):
        # Survive Year 1 notes, 2026-11-28: a big figure over a small caption on one cheque; a total that ticks up
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "yard.png")
            q1, q2 = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.4], [0.1, 0.4]], [[0.55, 0.5], [0.9, 0.5], [0.9, 0.7], [0.55, 0.7]]
            segs = [{"id": "p", "type": "panel", "t0": 0, "t1": 4,
                     "data": {"image": "panels/yard.png", "screen": [
                         {"quad": q1, "bg": False, "lines": [{"text": "$4,300,000", "t": 0.5, "size": 0.55}, {"text": "in sales", "t": 0.5, "size": 0.18}]},
                         {"quad": q2, "bg": False, "lines": [{"text": "+$62,179", "t": 1.0, "count": {"from": 0}}]}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            def write(): (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            write()
            vis = """[...document.querySelectorAll('[data-screen] text')].filter(e => getComputedStyle(e).display !== 'none')
                     .map(e => [e.textContent, +e.getAttribute('font-size')])"""
            with render.Film(film) as f:
                f.seek(0.9)
                sz = dict(f.page.evaluate(vis))
                self.assertGreater(sz["$4,300,000"], 2.2 * sz["sales"])          # the figure big, the caption small
                f.seek(1.2)
                mid = [t for t, _ in f.page.evaluate(vis) if t.startswith("+$")]
                self.assertEqual(len(mid), 1)
                self.assertLess(0, float(mid[0][2:].replace(",", "")), msg=mid)
                self.assertLess(float(mid[0][2:].replace(",", "")), 62179)       # still counting
                f.seek(1.65)
                self.assertIn("+$62,179", [t for t, _ in f.page.evaluate(vis)])  # landed inside the number check's window
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertFalse(f.errors)
            segs[0]["data"]["screen"][1]["lines"][0]["count"] = {"dur": 1.2}
            segs[0]["data"]["screen"][0]["lines"][0]["count"] = True
            segs[0]["data"]["screen"][0]["lines"][1]["count"] = True
            write()
            with render.Film(film) as f:
                w = " ".join(f.page.evaluate("window.STUDIO.warnings || []"))
                self.assertIn("counts for 1.2 s", w); self.assertIn('"in sales" has "count" but no number', w)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_screen_weight(self):
        # note #63, 2026-11-28: one-weight Special Elite made bolder with a stroke in its own ink
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "yard.png")
            q = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.4], [0.1, 0.4]]
            segs = [{"id": "p", "type": "panel", "t0": 0, "t1": 4,
                     "data": {"image": "panels/yard.png", "screen": {"quad": q, "bg": False, "weight": "bold", "ink": "#2a1710", "pre": "blur",
                                                                    "lines": [{"text": "RENT", "t": 0.5}, {"text": "$950", "t": 0.5, "weight": "heavy"},
                                                                              {"text": "due", "t": 0.5, "weight": "regular"}]}}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            def write(): (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            write()
            js = """[...document.querySelectorAll('[data-screen] text')].filter(e => e.textContent && !e.hasAttribute('data-aux'))
                    .map(e => [e.textContent, +(e.getAttribute('stroke-width') || 0) / +e.getAttribute('font-size'), e.getAttribute('stroke')])"""
            with render.Film(film) as f:
                f.seek(1.0)
                got = {t: (round(k, 3), c) for t, k, c in f.page.evaluate(js)}
                self.assertEqual(got, {"RENT": (0.04, "#2a1710"), "$950": (0.06, "#2a1710"), "due": (0, None)})
                self.assertEqual(f.page.evaluate("[...document.querySelectorAll('[data-screen] text[data-aux]')].filter(e => e.getAttribute('stroke-width')).length"), 2)
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []"))
            segs[0]["data"]["screen"]["weight"] = "black"
            write()
            with render.Film(film) as f:
                self.assertIn('"weight" is "regular", "bold" or "heavy"', " ".join(f.page.evaluate("window.STUDIO.warnings || []")))

    def test_screen_on_one_frame_and_until(self):
        # Survive Year 1 cel, 2026-11-28: writing on drawing 1 stayed up over drawings 2 and 3
        import longform
        q = [[0.1, 0.1], [0.4, 0.1], [0.4, 0.3], [0.1, 0.3]]
        seg = {"id": "p", "type": "panel", "t0": 0, "t1": 6,
               "data": {"frames": ["a.png", {"image": "b.png", "t": 2.0}, {"image": "c.png", "t": 4.0}],
                        "flips": [[0, 0], [2.0, 1], [4.0, 2]],
                        "screen": [{"quad": q, "frame": 1, "lines": [{"text": "$1,200", "at": "twelve", "t": 1.2}]},
                                   {"quad": q, "frame": 2, "until": {"at": "gone", "t": 5.0}, "lines": [{"text": "RENT", "at": "rent", "t": 4.5}]},
                                   {"quad": q, "lines": ["A"]}]}}
        cues = [{"seg": "p", "at": "twelve", "t": 1.2}, {"seg": "p", "at": "rent", "t": 4.5}]
        self.assertEqual(longform.screen_spans(seg, cues), [])
        a, b, c = seg["data"]["screen"]
        self.assertEqual(a["spans"], [[2.0, 4.0]]); self.assertEqual(b["spans"], [[4.0, 5.0]]); self.assertEqual(c["spans"], [[0, 6]])
        self.assertEqual((a["lines"][0]["t"], a["lines"][0]["t_word"]), (2.0, 1.2))     # said before its frame: lands on the flip
        self.assertEqual(cues[0]["t"], 2.0); self.assertEqual(b["lines"][0]["t"], 4.5)
        bad = {"id": "q", "type": "panel", "t0": 0, "t1": 2, "data": {"image": "a.png", "screen": {"quad": q, "frame": 1, "lines": ["x"]}}}
        self.assertIn("no flipbook", longform.screen_spans(bad, [])[0])
        bad = {"id": "q", "type": "panel", "t0": 0, "t1": 2, "data": {"frames": ["a.png", "b.png"], "flips": [[0, 0], [1, 1]],
                                                                    "screen": {"quad": q, "frame": 5, "lines": ["x"]}}}
        self.assertIn("from 0 to 1", longform.screen_spans(bad, [])[0])

    def test_screen_across_several_frames(self):
        # Survive Year 1 lawn r5, 2026-11-30: lettering re-landed with a fade on every cut between two states of one still
        import longform
        q = [[0.1, 0.1], [0.4, 0.1], [0.4, 0.3], [0.1, 0.3]]
        seg = {"id": "p", "type": "panel", "t0": 0, "t1": 6,
               "data": {"frames": ["a.png", {"image": "b.png", "t": 2.0}, {"image": "c.png", "t": 4.0}],
                        "flips": [[0, 0], [2.0, 1], [4.0, 2]],
                        "screen": [{"quad": q, "frame": [1, 2], "lines": [{"text": "$1,200", "at": "twelve", "t": 3.0}]}]}}
        self.assertEqual(longform.screen_spans(seg, []), [])
        self.assertEqual(seg["data"]["screen"][0]["spans"], [[2.0, 6]])
        seg["data"]["screen"][0]["frame"] = [0, 2]
        self.assertEqual(longform.screen_spans(seg, []), [])
        self.assertEqual(seg["data"]["screen"][0]["spans"], [[0, 2.0], [4.0, 6]])
        seg["data"]["screen"][0]["frame"] = [1, 7]
        self.assertIn("or a list of them", longform.screen_spans(seg, [])[0])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_frame_screen_camera_and_whip_in_the_page(self):
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            for n, c in (("a", (226, 214, 190)), ("b", (200, 190, 170))):
                Image.new("RGB", (1920, 1080), c).save(film / "panels" / f"{n}.png")
            q = [[0.1, 0.1], [0.4, 0.12], [0.4, 0.3], [0.1, 0.28]]
            segs = [{"id": "p", "type": "panel", "t0": 0, "t1": 4,
                     "data": {"image": "panels/a.png", "camera": "hold",
                              "frames": ["panels/a.png", {"image": "panels/b.png", "t": 2.0, "enter": "whip",
                                                          "camera": {"from": {"x": 0.3, "y": 0.4, "z": 1.3}, "to": {"x": 0.32, "y": 0.4, "z": 1.35}}}],
                              "flips": [[0, 0], [2.0, 1]],
                              "screen": [{"quad": q, "bg": False, "frame": 0, "spans": [[0, 2.0]], "lines": [{"text": "$1,200", "t": 0.5}]},
                                         {"quad": q, "bg": False, "frame": 1, "spans": [[2.0, 4]], "lines": [{"text": "RENT", "t": 1.0}]}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4, "segments": segs}) + ";\n")
            vis = "[...document.querySelectorAll('[data-screen] text')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.textContent)"
            cam = "(() => { const c = window.STUDIO.panelCam.p.at(%s); return [c.z, c.cx, c.blur || 0]; })()"
            with render.Film(film) as f:
                f.seek(1.5); self.assertEqual(f.page.evaluate(vis), ["$1,200"])
                f.seek(2.6); self.assertEqual(f.page.evaluate(vis), ["RENT"])          # gone with its frame; RENT cued early waits for its own
                z0, z1 = f.page.evaluate(cam % "1.0")[0], f.page.evaluate(cam % "3.0")[0]
                self.assertLess(z0, 1.1); self.assertGreater(z1, 1.29)          # the frame's own camera reframes on the cut
                self.assertGreater(f.page.evaluate(cam % "1.95")[2], 0.5)                # mid-whip: blurred
                self.assertEqual(f.page.evaluate(cam % "2.5")[2], 0)
                f.seek(1.95); self.assertTrue(f.page.evaluate("!!document.querySelector('[filter^=\"url(#pw\"]')"))
                f.seek(2.5); self.assertFalse(f.page.evaluate("!!document.querySelector('[filter^=\"url(#pw\"]')"))
                self.assertFalse(f.page.evaluate("window.STUDIO.warnings || []")); self.assertFalse(f.errors)


    def test_spoken_numbers_as_words_times_and_compounds(self):
        # Survive Year 1 cel, 2026-11-28: four inked numbers counted as missing ("1 of 6")
        import numbersync as ns
        W = lambda t: [[w, i * 0.3, i * 0.3 + 0.2] for i, w in enumerate(t.split())]
        got = lambda t: [(r["text"], r["value"]) for r in ns.spoken(W(t))]
        self.assertEqual(got("the bill was four point three million"), [("four point three million", 4300000.0)])
        self.assertEqual([v for _, v in got("we lost twenty-five thousand three hundred seventy-five.")], [25375.0])
        self.assertEqual(got("open at five-thirty every day"), [("five-thirty", 5.5)])
        self.assertEqual(got("a sixty-day wait"), [("sixty-day", 60.0)]); self.assertEqual(got("a 60-day wait"), [("60-day", 60.0)])
        self.assertEqual(got("two of them"), []); self.assertEqual(got("one-day sale"), []); self.assertEqual(got("twenty-five dollars"), [("twenty-five dollars", 25.0)])
        shown = ns.on_screen(["5:30", "$4,300,000", "\u2212$25,375", "60 DAYS"])
        self.assertEqual(shown, {5.5, 4300000.0, 25375.0, 60.0})               # a clock is one value, not a 5 and a 30

    def test_round_speech_matches_an_exact_figure(self):
        import numbersync as ns
        self.assertTrue(ns.matches(25000, {25375}))           # "twenty-five thousand dollars" against an inked -$25,375
        self.assertTrue(ns.matches(25375, {25000}))           # and a "$25k" card against the exact figure said
        self.assertTrue(ns.matches(4300000, {4286000}))
        self.assertFalse(ns.matches(30000, {25375}))          # two significant figures: thirty thousand is not 25,375
        self.assertFalse(ns.matches(4800, {4860})); self.assertFalse(ns.matches(60, {64}))



class LocalImports(unittest.TestCase):
    """A module imported only inside one branch of a function is local to the whole function, so a run that skips the
    branch dies with UnboundLocalError where it is used outside it. check crashed this way twice (the listen step, then
    the motion floor on a film with a map, 2026-11-28). This walks every engine script for the pattern."""

    @staticmethod
    def unbound(src):
        import ast
        out = []
        for fn in [n for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            parent = {c: n for n in ast.walk(fn) for c in ast.iter_child_nodes(n)}
            imps = [(st, (a.asname or a.name).split(".")[0]) for st in ast.walk(fn)
                    if isinstance(st, (ast.Import, ast.ImportFrom)) for a in st.names]
            names = {nm for _, nm in imps}

            def covered(use, nm):       # an import of nm comes earlier in a block that encloses the use
                n = use
                while n in parent and n is not fn:
                    p = parent[n]
                    for field in ("body", "orelse", "finalbody"):
                        seq = getattr(p, field, None)
                        if isinstance(seq, list) and n in seq:
                            for st in seq[:seq.index(n)]:
                                if any(inm == nm and (st is i or (isinstance(st, ast.Try) and i in st.body)) for i, inm in imps):
                                    return True
                    n = p
                return False
            out += [(fn.name, u.id, u.lineno) for u in ast.walk(fn)
                    if isinstance(u, ast.Name) and isinstance(u.ctx, ast.Load) and u.id in names and not covered(u, u.id)]
        return out

    def test_no_branch_only_imports(self):
        bad = [(f.name,) + r for f in sorted(Path(__file__).parent.glob("*.py")) for r in self.unbound(f.read_text())]
        self.assertEqual(bad, [])
        self.assertEqual(self.unbound("def f(a):\n    if a:\n        import json\n        json.dumps(1)\n    return json.loads('1')\n"),
                         [("f", "json", 5)])


class PopDiag(unittest.TestCase):
    def test_reads_exact_frames_and_scores_a_pop(self):
        import popdiag
        with tempfile.TemporaryDirectory() as d:
            v = Path(d, "v.mp4")       # grey, with frame 5 alone white: a one-frame pop
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=30:d=0.4",
                            "-vf", "drawbox=x=0:y=0:w=320:h=180:color=white:t=fill:enable='eq(n,5)'", "-pix_fmt", "yuv420p", str(v)], check=True)
            fr = popdiag.video_frames(v, [4, 5, 6, 8], 160, 90)
            self.assertEqual(sorted(fr), [4, 5, 6, 8])
            a, b, c = popdiag.pop_row(fr, 5)
            self.assertGreater(min(a, b), 50); self.assertLess(c, 1)
            self.assertEqual(len(popdiag.video_frames(v, [-1], 160, 90)), 1)    # the last frame, by count

    def test_jpeg_and_png_frames_encode_alike_and_joins_hold(self):
        # JPEG frames (#186) went through the scale filter's guess at a JPEG's range: 1-2 levels darker than PNG frames
        import io, popdiag
        import numpy as np
        from PIL import Image
        base = np.zeros((180, 320, 3), np.uint8); base[:] = np.linspace(60, 200, 320).astype(np.uint8)[None, :, None]
        base[40:120, 60:140] = (200, 120, 60); base[90:160, 180:260] = (40, 90, 170)     # flat panels, like a cel frame
        rng = np.random.default_rng(3)                       # and the cel finish's grain, new every frame: chunks that
        grain = lambda: rng.normal(0, 9, base.shape[:2])[..., None]   # were each a lossy encode stepped at their starts
        def enc(im, fmt):
            b = io.BytesIO(); Image.fromarray(im).save(b, fmt, **({"quality": 100, "subsampling": 0} if fmt == "JPEG" else {})); return b.getvalue()
        frames = [np.clip(np.roll(base, i, axis=1) + grain(), 0, 255).astype(np.uint8) for i in range(12)]
        with tempfile.TemporaryDirectory() as d:
            got = {}
            for fmt in ("JPEG", "PNG"):
                src = [enc(f, fmt) for f in frames]
                whole, cut = popdiag.encode_test(src, 6, 320, 180, Path(d))
                self.assertLess(abs(cut - whole), 0.05, fmt)                   # a chunk join adds no step
                got[fmt] = popdiag.video_frames(Path(d, "whole.mp4"), [2], 320, 180)[2]
            self.assertLess(abs(popdiag.level(got["JPEG"], got["PNG"])), 0.3)

class VideoFrames(unittest.TestCase):
    """Frames for the encoder come as JPEG q100 (6x faster than Chromium's PNG); stills and checks stay PNG."""

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_formats(self):
        import io, json, longform, render
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 2, "data": {"text": "The first season"}, "counter": {"value": "$1,000", "label": "CASH", "t": 0.3}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 2, "segments": segs}) + ";\n")
            with render.Film(film) as f:
                png = f.shot(1.0)
            with render.Film(film, video=True) as f:
                jpg = f.shot(1.0)
                done, raw = f.frame(1.0, 30)
            self.assertTrue(png.startswith(b"\x89PNG")); self.assertTrue(jpg.startswith(b"\xff\xd8")); self.assertTrue(done.startswith(b"\xff\xd8"))
            a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), float); b = np.asarray(Image.open(io.BytesIO(jpg)).convert("RGB"), float)
            self.assertGreater(10 * np.log10(255 ** 2 / max(1e-9, ((a - b) ** 2).mean())), 38)   # visually the same frame


class CollageStyle(unittest.TestCase):
    """"style": "collage": tags slap on their word on twos, ink and paint draw on stills, the HUD, source and chart take the
    map's paper and fonts, and every frame is a pure function of t (owner, 2026-11-27: "utilize them over the stills too")."""

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_collage(self):
        import io, longform, mapart, render
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mapart.cmd_fonts(film)
            except Exception as e:
                self.skipTest(f"fonts not reachable: {e}")
            im = Image.new("RGB", (1920, 1080), (226, 214, 190)); dr = ImageDraw.Draw(im)
            for i in range(40):
                dr.line((i * 12, 0, i * 12 + 50, 1080), fill=(40, 30, 20), width=4)
            im.save(film / "panels" / "yard.png")
            segs = [{"id": "y1", "type": "panel", "t0": 0, "t1": 6, "source": "U.S. Census Bureau", "tag": {"text": "Month 0", "t": 0.1},
                     "counter": {"value": "−$1,000", "label": "Your cash", "t": 0.1},
                     "data": {"image": "panels/yard.png", "focus": [0.15, 0.5],
                              "callouts": [{"kind": "stat", "value": "$16,000", "text": "vacuum tank", "t": 1.0, "point": [0.2, 0.6], "pos": [0.55, 0.5]}],
                              "ink": [{"kind": "paint", "box": [0.1, 0.7, 0.3, 0.8], "t": 0.6}, {"kind": "circle", "place": [0.6, 0.75], "r": 0.05, "t": 0.8},
                                      {"kind": "arrow", "from": [0.4, 0.9], "to": [0.5, 0.75], "t": 0.8}, {"kind": "spiral", "t": 0.8}]}},
                    {"id": "c1", "type": "chart", "t0": 6, "t1": 10, "counter": None, "tag": None,
                     "data": {"y": {"label": "Cash position", "format": "money"}, "series": [{"label": "One", "points": [[0, -10], [10, 50]], "t": 6.2}]}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 10, "segments": segs, "style": "collage", "paper_grain": True}) + ";\n")
            scale = """() => { const g = document.querySelector('[data-callout=y1]'); if (!g || g.style.display === 'none') return null;
                         return +g.firstChild.getAttribute('transform').match(/scale\\(([\\d.]+)\\)/)[1]; }"""
            fam = """() => [...document.querySelectorAll('text')].filter(e => ['$16,000', 'VACUUM TANK', 'Source: U.S. Census Bureau', 'MONTH 0', 'Cash position'].includes(e.textContent))
                         .map(e => [e.textContent, e.getAttribute('font-family') || ''])"""
            with render.Film(film) as f:
                got = []
                for k in range(27, 34):            # the cue lands 0.05 s before its word: frame 28
                    f.seek(k / 30); got.append(f.page.evaluate(scale))
                fonts = f.page.evaluate("['MS Caslon', 'MS Elite', 'MS Marker'].map(n => document.fonts.check('40px \"' + n + '\"'))")
                f.seek(2.0); fams = f.page.evaluate(fam)
                ink = f.page.evaluate("() => [...document.querySelectorAll('[data-ink=y1] path')].map(p => (p.getAttribute('d') || '').length)")
                over = f.page.evaluate(longform.OVERLAP)
                warns = f.page.evaluate("window.STUDIO.warnings || []")
                f.seek(8.0); fams += f.page.evaluate(fam)
                g = lambda: np.asarray(Image.open(io.BytesIO(f.page.screenshot())).convert("L"))
                f.seek(1.1); a = g(); f.seek(5.0); f.seek(1.1); b = g()
                self.assertFalse(f.errors)
        self.assertEqual(got, [None, 1.1, 1.1, 0.98, 0.98, 1, 1])       # on its word, on twos, never a fade
        self.assertEqual(fonts, [True, True, True])
        fd = dict(fams)
        self.assertIn("MS Caslon", fd["$16,000"]); self.assertIn("MS Elite", fd["VACUUM TANK"])
        self.assertIn("MS Elite", fd["Source: U.S. Census Bureau"]); self.assertIn("MS Elite", fd["MONTH 0"]); self.assertIn("MS Caslon", fd["Cash position"])
        self.assertTrue(all(n > 20 for n in ink), ink)                    # paint, circle (stroke and crayon), arrow all drawn
        self.assertFalse([o for o in over if o[0] in ("$16,000", "VACUUM TANK")], over)
        self.assertTrue(any('ink kind "spiral"' in w for w in warns), warns)
        self.assertFalse((a != b).any())                                  # the same frame however it is reached


class NapkinMath(unittest.TestCase):
    """Napkin math (owner's pick, 2026-11-27): a price tag tied to its object, a tally that adds a line per cost on its
    word, a cash card that ticks by each "cash" item, and a total that sums the lines."""

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_napkin(self):
        import io, longform, mapart, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    mapart.cmd_fonts(film)
            except Exception as e:
                self.skipTest(f"fonts not reachable: {e}")
            Image.new("RGB", (1920, 1080), (226, 214, 190)).save(film / "panels" / "yard.png")
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 6, "counter": {"value": "−$1,000", "label": "Your cash", "t": 0.1},
                     "tally": {"title": "Startup", "items": [{"label": "Truck", "value": "$1,000", "t": 0.5},
                                                             {"label": "Tank", "value": "$500", "t": 2.0, "cash": True}], "total": {"label": "Total", "t": 3.5}},
                     "data": {"image": "panels/yard.png", "callouts": [{"kind": "price", "value": "$500", "text": "tank", "point": [0.7, 0.6], "t": 2.0}]}},
                    {"id": "b", "type": "panel", "t0": 6, "t1": 8, "tally": None, "data": {"image": "panels/yard.png"}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": segs, "style": "collage"}) + ";\n")
            with render.Film(film) as f:
                seen = {}
                for t in (0.3, 1.0, 2.5, 4.5, 7.5):
                    f.seek(t); seen[t] = set(f.page.evaluate(longform.VISIBLE_TEXT))
                f.seek(4.5)
                string = f.page.evaluate("() => (document.querySelector('[data-callout=a] > path[stroke=\"#f3ecd9\"]') || {getAttribute: () => ''}).getAttribute('d') || ''")
                over = f.page.evaluate(longform.OVERLAP)
                self.assertFalse(f.errors)
        flat = lambda t: " | ".join(sorted(x if isinstance(x, str) else str(x[0]) for x in seen[t]))
        self.assertNotIn("Truck", flat(0.3)); self.assertIn("Truck", flat(1.0)); self.assertNotIn("Tank", flat(1.0))
        self.assertIn("−$1,000", flat(1.0)); self.assertIn("−$1,500", flat(4.5))      # the card ticked by the tank
        self.assertIn("$1,500", flat(4.5)); self.assertIn("Total", flat(4.5))           # the total sums the lines
        self.assertNotIn("Truck", flat(7.5))                                            # "tally": null clears it
        self.assertGreater(len(string), 40)                                             # the price tag's string
        self.assertFalse([o for o in over if o[0] in ("Truck", "Tank", "Total", "$1,000", "$500", "$1,500", "STARTUP")], over)


class BeatSync(unittest.TestCase):
    """Something new lands on a word every few seconds while the voice runs, and reveals land on their words (owner,
    2026-11-27: "pace what is on screen/the beats with the voiced lines to make sure it is in sync")."""
    WORDS = [["The", 0.2, 0.3], ["truck", 0.3, 0.6], ["costs", 0.6, 0.9], ["nine", 0.9, 1.1], ["thousand", 1.1, 1.4], ["dollars.", 1.4, 1.8],
             ["Then", 2.5, 2.7], ["you", 2.7, 2.8], ["wait", 2.8, 3.1], ["for", 3.1, 3.2], ["customers", 3.2, 3.8], ["while", 4.5, 4.7],
             ["the", 4.7, 4.8], ["phone", 4.8, 5.1], ["stays", 5.1, 5.4], ["quiet", 5.4, 5.8], ["for", 6.4, 6.5], ["twelve", 6.5, 6.9], ["weeks.", 6.9, 7.4]]

    def seg(self, **kw):
        d = {"id": "a", "type": "panel", "t0": 0, "t1": 8, "words": self.WORDS,
             "data": {"image": "x.png", "callouts": [{"kind": "stat", "value": "$9,000", "text": "the truck", "at": "nine", "t": 0.9},
                                                     {"kind": "stat", "value": "12 weeks", "text": "of quiet"}]}}
        d.update(kw)
        return d

    def test_gaps_and_uncued(self):
        import pace
        s = self.seg()
        self.assertEqual(pace.events(s), [0, 0.9])
        g = pace.gaps(s)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["t0"], g[0]["t1"]), (0.9, 7.4))
        self.assertEqual(g[0]["suggest"], "twelve")                     # a number said in the gap first
        u = pace.uncued(s)
        self.assertEqual([(x["key"], x["index"], x["match"]) for x in u], [("callouts", 1, "twelve weeks")])     # the number as said, with its unit
        s2 = self.seg(); s2["data"]["callouts"][1].update(at="twelve", t=6.5)
        self.assertEqual(len(pace.gaps(s2)), 1)                         # 0.9 -> 6.5 is 5.6 s: still a gap

    def test_gap_closes_with_a_landing_and_clips_skip(self):
        import pace
        s = self.seg(); s["data"]["callouts"][1].update(at="twelve", t=6.5)
        s["data"]["ink"] = [{"kind": "circle", "place": [0.5, 0.5], "at": "customers", "t": 3.2}]
        self.assertEqual(pace.gaps(s), [])
        self.assertEqual(pace.gaps(self.seg(data={"clip": "a.mp4"})), [])  # moving footage is new all the time
        med, near = pace.rhythm([s])
        self.assertTrue(med and near > 0.9, (med, near))

    def test_apply_writes_at(self):
        import io, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            sc = {"title": "t", "segments": [{"id": "a", "type": "panel", "narration": "x", "data": {"image": "x.png", "callouts": [
                  {"kind": "stat", "value": "$9,000", "text": "the truck", "at": "nine"}, {"kind": "stat", "value": "12 weeks", "text": "of quiet"}]}}]}
            (film / "script.json").write_text(json.dumps(sc))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": [self.seg()]}) + ";\n")
            with contextlib.redirect_stdout(io.StringIO()):
                longform.cmd_pace(type("A", (), {"film": str(film), "gap": 4.0, "apply": True})())
            got = json.loads((film / "script.json").read_text())["segments"][0]["data"]["callouts"][1]
            self.assertEqual(got.get("at"), "twelve weeks")
            self.assertTrue((film / "script.json.bak").exists())
            self.assertIn("twelve", (film / "review" / "pace.md").read_text())


    def test_numbers_read_raw_and_more_sites(self):
        import pace
        w = [[x, 0.5 + 0.3 * i, 0.75 + 0.3 * i] for i, x in enumerate(
            "Rent runs twelve hundred dollars a month and the units are fifteen to twenty-five dollars each".split())]
        s = {"id": "p", "type": "panel", "t0": 0, "t1": 6, "words": w, "data": {"image": "x.png",
             "caption_card": "Rent: $1,200/mo", "callouts": [{"kind": "stat", "value": "$15–25", "text": "per unit"}]}}
        got = {pace.label(u["path"]): u["match"] for u in pace.uncued(s)}
        self.assertEqual(got["caption_card"], "twelve hundred dollars")          # "$1,200/mo" was read as 1 before
        self.assertEqual(got["callouts[0]"], "fifteen")                         # "$15–25": a range cues on its first end
        st = {"id": "s", "type": "stat", "t0": 0, "t1": 6, "words": w, "data": {"prefix": "$", "value": 1200, "label": "a month in rent"}}
        self.assertEqual([(u["path"], u["match"]) for u in pace.uncued(st)], [([], "twelve hundred dollars")])
        st["data"]["label"] = "rent each month"                                  # a stat cues on its number only, never its label
        st["words"] = [["Rent", 0.5, 0.8], ["each", 0.8, 1.0], ["month", 1.0, 1.3]]
        self.assertEqual([u["match"] for u in pace.uncued(st)], [None])
        data = {"caption_card": "Rent: $1,200/mo"}
        self.assertTrue(pace.set_at(data, ["caption_card"], "twelve hundred dollars"))
        self.assertEqual(data["caption_card"], {"text": "Rent: $1,200/mo", "at": "twelve hundred dollars"})
        self.assertFalse(pace.set_at(data, ["caption_card"], "rent"))           # a cue already set is left alone

    def test_cued_early(self):
        import pace
        s = self.seg(); s["data"]["callouts"][0].update(at="truck", t=0.3)        # $9,000 lands on "truck", said at 0.9
        self.assertEqual(pace.cued_early(s), [])                                 # 0.6 s early: within the window
        s["data"]["callouts"][0].update(at="The", t=0.0)
        s["words"] = [["The", 0.0, 0.1]] + self.WORDS[1:]
        e = pace.cued_early(s)
        self.assertEqual([(x["label"], x["cue"], x["number"]) for x in e], [("callouts[0]", "The", "nine thousand dollars")])

    def test_range_cued_on_first_end(self):
        import pace, numbersync as n
        w = [[x, 0.5 + 0.4 * i, 0.8 + 0.4 * i] for i, x in enumerate("Payment takes forty-five to sixty days and costs thirty-five to forty thousand".split())]
        self.assertEqual([(a["value"], a.get("range_of")) for a in n.spoken(w)], [(45, None), (60, 45), (35000, None), (40000, 35000)])
        self.assertEqual(n.on_screen(["$35–40k"]), {35000.0, 40000.0})
        s = {"id": "r", "type": "panel", "t0": 0, "t1": 6, "words": w, "data": {"image": "x.png", "callouts": [
            {"kind": "stat", "value": "45–60 days", "at": "forty-five", "t": 1.7},
            {"kind": "stat", "value": "$35–40k", "at": "thirty-five", "t": 3.7},
            {"kind": "stat", "value": "1 per 40", "text": "toilets", "at": "Payment", "t": 0.5}]}}
        self.assertEqual([e["label"] for e in pace.cued_early(s)], [])          # ranges on their first end are right
        w2 = w + [["one", 5.0, 5.1], ["per", 5.1, 5.2], ["forty", 5.2, 5.4], ["people", 5.4, 5.7]]
        s["words"] = w2
        self.assertEqual([e["label"] for e in pace.cued_early(s)], ["callouts[2]"])   # "1 per 40" on a word before "forty"
        self.assertEqual([a["value"] for a in n.spoken([[x, i, i] for i, x in enumerate("two of them broke".split())])], [])

    def test_apply_with_nothing_to_cue(self):
        import io, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            (film / "script.json").write_text(json.dumps({"title": "t", "segments": [{"id": "a", "type": "panel", "narration": "x", "data": {}}]}))
            seg = self.seg(); seg["data"]["callouts"] = seg["data"]["callouts"][:1]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": [seg]}) + ";\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                longform.cmd_pace(type("A", (), {"film": str(film), "gap": 4.0, "apply": True})())
            self.assertIn("nothing to cue", buf.getvalue())
            self.assertNotIn("script.json.bak", buf.getvalue())
            self.assertFalse((film / "script.json.bak").exists())

    def test_stale_timeline_refused(self):
        # episode thread, 2026-11-27: timeline stopped, left the last timeline.js, and check counted an old cut
        import io, time, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            (film / "script.json").write_text(json.dumps({"title": "t", "segments": []}))
            tl = {"duration": 8, "segments": [self.seg()], "script_sha": longform.script_sha(film)}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            self.assertIsNone(longform.stale_timeline(film))
            args = type("A", (), {"film": str(film), "gap": 4.0, "apply": False})()
            with contextlib.redirect_stdout(io.StringIO()):
                longform.cmd_pace(args)
            (film / "script.json").write_text(json.dumps({"title": "t2", "segments": []}))
            self.assertIn("changed since", longform.stale_timeline(film))
            with self.assertRaises(SystemExit) as e:
                longform.cmd_pace(args)
            self.assertIn("pace refused", str(e.exception))
            tl.pop("script_sha")                                         # an old timeline.js: file times decide
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            os.utime(film / "script.json", (time.time() + 60, time.time() + 60))
            self.assertIn("newer than", longform.stale_timeline(film))


class ReleaseNotes(unittest.TestCase):
    """2026-12-05, federal episode: 22 notes fixed in earlier versions were still open on the dashboard. A release closes
    what it fixed, with a reply each, and refuses while any open note is unaccounted for."""
    def test_release_closes_and_refuses(self):
        import longform, preview
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "f").mkdir()
            film, _ = SoundMatchesCut.film(None, Path(d) / "f")
            (film / "film.html").write_text("<p>cut</p>")
            longform.write_mix_stamp(film)
            mk = lambda i, txt: {"id": i, "t": float(i), "where": "", "text": txt, "status": "open", "created": "2026-12-05 10:00:00"}
            preview.save_notes(film, {"notes": [mk(1, "push too fast"), mk(2, "label too small"), mk(3, "wrong year")]})
            plan = {"changes": ["slowed the push at 1 s", "bigger label"], "fixed": {"1": "slowed the push to 0.7x", "2": "label 64 px"}}
            with self.assertRaises(SystemExit) as e:
                preview.release(film, "v1", plan)
            self.assertIn("note #3", str(e.exception))                    # an open note left out of the plan
            self.assertEqual([n["status"] for n in preview.load_notes(film)["notes"]], ["open"] * 3)   # nothing changed
            self.assertFalse(preview.snap_dirs(film))
            plan["kept"] = {"3": "checking the year against the filing"}
            v = preview.release(film, "v1", plan)
            notes = {n["id"]: n for n in preview.load_notes(film)["notes"]}
            self.assertEqual(notes[1]["status"], "done"); self.assertEqual(notes[1]["reply"], "v1: slowed the push to 0.7x")
            self.assertEqual(notes[1]["closed_in"], "v1")
            self.assertEqual(notes[3]["status"], "open"); self.assertEqual(notes[3]["ack"]["version"], "v1")
            self.assertEqual(preview.info(film)["version"], "v1")           # the dashboard names the version it shows
            self.assertEqual(v["changes"], plan["changes"])
            self.assertIn("| 1 | 1.0 | push too fast | done | v1 |", (film / "review" / "notes-ledger.md").read_text())
            self.assertEqual(preview.audit_notes(film), [])
            with self.assertRaises(SystemExit):
                preview.release(film, "v1", plan)                           # a version name is used once
            with self.assertRaises(SystemExit) as e:
                preview.release(film, "v2", {"changes": ["x"], "fixed": {}})
            self.assertIn("note #3", str(e.exception))                     # kept last time still has to be listed

class SoundMatchesCut(unittest.TestCase):
    """The sound under the picture is the cut's own (2026-11-28: the dashboard played a Nov 25 mix under a Nov 27 cut
    for weeks, and every sync complaint came from that)."""
    def film(self, d, dur=3.0):
        import longform
        film = Path(d); (film / "out").mkdir()
        (film / "script.json").write_text(json.dumps({"title": "t", "segments": []}))
        tl = {"duration": dur, "segments": [], "script_sha": longform.script_sha(film)}
        (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
        for n, sec in (("narration.wav", dur), ("mix.wav", dur)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=220:d={sec}", "-ar", "48000",
                            str(film / "out" / n)], check=True)
        return film, tl

    def test_stamp_and_refusals(self):
        import longform, preview
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d)
            longform.write_mix_stamp(film)
            self.assertIsNone(longform.stale_mix(film))
            self.assertEqual(preview.sound(film, "/w/f/")["mix"], "/w/f/out/mix.wav")
            longform.require_fresh_mix(film, "check")                       # no refusal
            # a new cut: the script and the timeline's length change, the mix stays
            (film / "script.json").write_text(json.dumps({"title": "t2", "segments": []}))
            tl.update(duration=4.0, script_sha=longform.script_sha(film))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            self.assertIn("another version of script.json", longform.stale_mix(film))
            with self.assertRaises(SystemExit) as e:
                longform.require_fresh_mix(film, "final")
            self.assertIn("final refused", str(e.exception))
            snd = preview.sound(film, "/w/f/")
            self.assertEqual(snd["mix"], "/w/f/out/narration.wav")    # the voice alone, never the old mix
            self.assertIn("playing the voice alone", snd["mix_stale"])

    def test_stale_mix_rebuilds_itself(self):
        # 2026-12-04: the owner met "Sound is not this cut's" after a timeline edit with no `mix`; a mix made by `mix`
        # records its options, and timeline and the dashboard rebuild it with them
        import argparse, longform, preview
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d)
            longform.write_mix_stamp(film)                                   # an older stamp: no options recorded
            (film / "script.json").write_text(json.dumps({"title": "t2", "segments": []}))
            tl.update(duration=4.0, script_sha=longform.script_sha(film))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            state, why = longform.remix_if_stale(film, log=lambda *_: None)
            self.assertEqual(state, "manual"); self.assertIn("options weren't recorded", why)
            preview.REMIX.update(running=False, why=None, **{"for": None})
            snd = preview.sound(film, "/w/f/")
            self.assertIn("options weren't recorded", snd["mix_stale"]); self.assertFalse(preview.REMIX["running"])
            # a mix made by `mix` (its options recorded): rebuilt for the new cut, with those options
            with contextlib.redirect_stdout(io.StringIO()):
                longform.cmd_mix(argparse.Namespace(film=str(film), plan=False, music=None, whoosh="", bed_db=None, bed_gap=None,
                                                    bed_profile="auto", bed_dip=0, bed_exempt=None, sfx=False, sfx_drawn=False,
                                                    sfx_db=-12, remix=False))
            self.assertEqual(json.loads((film / "out" / "mix.json").read_text())["args"], ["--no-whoosh", "--no-sfx"])
            self.assertIsNone(longform.stale_mix(film))
            (film / "script.json").write_text(json.dumps({"title": "t3", "segments": []}))
            tl.update(script_sha=longform.script_sha(film))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            self.assertIn("another version", longform.stale_mix(film))
            preview.REMIX.update(running=False, why=None, **{"for": None})
            snd = preview.sound(film, "/w/f/")
            self.assertIn("rebuilding this cut's sound", snd["mix_stale"])
            for _ in range(600):
                if not preview.REMIX["running"]: break
                time.sleep(0.1)
            self.assertIsNone(longform.stale_mix(film), preview.REMIX)       # the dashboard rebuilt it
            self.assertEqual(preview.sound(film, "/w/f/")["mix"], "/w/f/out/mix.wav")
            self.assertEqual(json.loads((film / "out" / "mix.json").read_text())["args"], ["--no-whoosh", "--no-sfx"])

    def test_dashboard_keeps_its_cut_while_files_change(self):
        # 2026-12-05: the owner played a mix.wav while `mix` rewrote it (a black frame, "41.0 s, not 597.417 s") and
        # couldn't review while a thread edited ("I can't use the dashboard when you're working"). The page shows a
        # snapshot folder beside the film; nothing written to the film reaches it, and note stills are drawn from it.
        import longform, preview, atomicfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "f").mkdir()
            film, tl = self.film(Path(d) / "f")
            (film / "film.html").write_text("<p>cut one</p>")
            (film / "stills").mkdir(); (film / "stills" / "a.png").write_bytes(b"first drawing")
            (film / "review").mkdir(); (film / "review" / "big.txt").write_text("not served")
            longform.write_mix_stamp(film)
            preview.SEEN.clear()
            inf = preview.info(film)
            snap = Path(d) / inf["snap"]
            self.assertEqual(snap.parent, film.parent)                 # a sibling: the page's ../ links resolve the same
            self.assertEqual(inf["url"], f"/w/{snap.name}/film.html"); self.assertEqual(inf["mix"], f"/w/{snap.name}/out/mix.wav")
            self.assertFalse((snap / "review").exists()); self.assertFalse((snap / "notes.json").exists())
            before = (snap / "out" / "mix.wav").read_bytes()
            self.assertEqual(preview.info(film)["snap"], snap.name)    # nothing changed: the same snapshot
            # a thread edits: a still rewritten in place, the page edited, the mix swapped in by rename, the script changed
            (film / "stills" / "a.png").write_bytes(b"second drawing")
            (film / "film.html").write_text("<p>cut two</p>")
            with atomicfile.atomic(film / "out" / "mix.wav") as tmp:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=3", "-ar", "48000", str(tmp)], check=True)
            (film / "script.json").write_text(json.dumps({"title": "t9", "segments": []}))
            st = preview.state(film)
            self.assertFalse(st["ready"]); self.assertIn("script.json has changed", st["why"])
            self.assertEqual((snap / "stills" / "a.png").read_bytes(), b"first drawing")
            self.assertEqual((snap / "film.html").read_text(), "<p>cut one</p>")
            self.assertEqual((snap / "out" / "mix.wav").read_bytes(), before)
            self.assertEqual(preview.info(film)["snap"], snap.name)    # mid-edit: a new page still gets the last whole cut
            # a note written on the cut he is watching records it, is marked when the disk has moved on, and its still is
            # drawn from his snapshot
            import http.client, threading as th
            drawn = []
            real, preview.take_still = preview.take_still, lambda *a: drawn.append(a)
            srv = preview.Server(("127.0.0.1", 0), preview.make_handler(film, None))
            th.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
                c.request("POST", "/api/notes", json.dumps({"t": 1.0, "text": "cut here", "cut": {"sha": "old", "duration": 3.0},
                                                            "snap": snap.name}), {"Content-Type": "application/json"})
                note = json.loads(c.getresponse().read())
                c.request("GET", f"/w/{snap.name}/film.html")
                self.assertEqual(c.getresponse().read(), b"<p>cut one</p>")
            finally:
                srv.shutdown(); preview.take_still = real
            self.assertEqual(note["cut"], {"sha": "old", "duration": 3.0}); self.assertTrue(note["older_cut"])
            for _ in range(50):
                if drawn: break
                time.sleep(0.05)
            self.assertEqual(drawn[0][4], snap)
            # the thread finishes (timeline and mix for the new script): the next load gets a new snapshot of it
            tl.update(script_sha=longform.script_sha(film))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            longform.write_mix_stamp(film)
            self.assertTrue(preview.state(film)["ready"])
            new = Path(d) / preview.info(film)["snap"]
            self.assertNotEqual(new, snap)
            self.assertEqual((new / "film.html").read_text(), "<p>cut two</p>")
            self.assertEqual((new / "stills" / "a.png").read_bytes(), b"second drawing")
            # old snapshots go once SNAP_KEEP newer ones exist, unless a page still shows one
            preview.SEEN.clear(); preview.SEEN[snap.name] = time.time()     # his page polls the first one; nobody shows the rest
            for i in range(preview.SNAP_KEEP + 1):
                (film / "film.html").write_text(f"<p>cut {i + 3}</p>")
                preview.SEEN.pop(preview.info(film)["snap"])
            names = [p.name for p in preview.snap_dirs(film)]
            self.assertIn(snap.name, names); self.assertNotIn(new.name, names)
            self.assertEqual(len(names), preview.SNAP_KEEP + 1)

    def test_unstamped_mix_by_length(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=1.5", "-ar", "48000",
                            str(film / "out" / "mix.wav")], check=True)
            os.utime(film / "timeline.js", (time.time() - 5, time.time() - 5))
            self.assertIn("is 1.5 s and the cut is 3.0 s", longform.stale_mix(film))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_check_listens_end_to_end(self):
        # 2026-11-28: check crashed at the listen step (a later local named `listen` shadowed the function); only the
        # function was tested, never check itself
        import io, sys, longform, align
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d, dur=14.0)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            (film / "script.json").write_text(json.dumps({"title": "t", "segments": [{"id": "a", "type": "statement", "narration": "x", "data": {"text": "Rent"}}]}))
            words = [[w, 0.3 + 0.3 * i, 0.55 + 0.3 * i] for i, w in enumerate(("rent is due on the first of every month " * 4).split())]
            tl.update(segments=[{"id": "a", "type": "statement", "t0": 0, "t1": 14, "data": {"text": "Rent"}, "words": words}],
                      script_sha=longform.script_sha(film))
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            longform.write_mix_stamp(film)
            real = align._whisper_python, align.whisper_words, sys.argv
            align._whisper_python, align.whisper_words = (lambda: "python3"), (lambda wav: [("rent", 0.1, 0.3)])
            sys.argv = ["longform.py", "check", str(film)]
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    try:
                        longform.main()
                    except SystemExit:
                        pass
            finally:
                align._whisper_python, align.whisper_words, sys.argv = real
            out = buf.getvalue()
            self.assertIn("listen: ", out)
            self.assertIn("the sound is from another cut", out)                 # the fake heard one word: flagged
            self.assertNotIn("4-16 s", out)                                     # windows stay inside the film

    def test_listen_without_whisper_says_so(self):
        import longform, align
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d)
            tl["segments"] = [{"id": "a", "t0": 0, "t1": 3, "words": [["hello", 0.2, 0.5]]}]
            real = align._whisper_python
            align._whisper_python = lambda: (_ for _ in ()).throw(RuntimeError("no whisper here"))
            try:
                line, flags = longform.listen_mix(film, tl)
            finally:
                align._whisper_python = real
            self.assertIn("not run (no whisper here)", line); self.assertEqual(flags, [])

    def test_listen_flags_another_cut(self):
        import longform, align
        with tempfile.TemporaryDirectory() as d:
            film, tl = self.film(d, dur=40.0)
            text = "the porta potty business pays well when you plan the routes and keep the trucks full every single week".split()
            tl["segments"] = [{"id": "a", "t0": 0, "t1": 40, "words": [[w, 0.4 * i, 0.4 * i + 0.3] for i, w in enumerate(text * 5)]}]
            real_py, real_ww = align._whisper_python, align.whisper_words
            align._whisper_python = lambda: "python3"
            try:
                align.whisper_words = lambda wav: [("Completely", 0.1, 0.4), ("different", 0.5, 0.9), ("words", 1.0, 1.3)] * 4
                line, flags = longform.listen_mix(film, tl)
                self.assertEqual(len(flags), 3, line)
                self.assertIn("another cut", flags[0])
            finally:
                align._whisper_python, align.whisper_words = real_py, real_ww


class CelFinish(unittest.TestCase):
    """The cel finish (finish.py) on the composed picture, under crisp burned captions (cel style test, 2026-11-28)."""
    def test_pure_and_slow(self):
        import finish
        rgb = np.full((360, 640, 3), 128, np.uint8)
        a, b = finish.cel(rgb, 10), finish.cel(rgb, 10)
        self.assertTrue(np.array_equal(a, b))                                    # a pure function of frame and seed
        step = lambda i, j: np.abs(finish.cel(rgb, i).astype(int) - finish.cel(rgb, j).astype(int)).mean()
        self.assertLess(step(10, 11), 0.5)                     # grain on twos: frames 10 and 11 share it, the mottle drifts
        self.assertGreater(step(11, 12), 1.0)                  # a new grain field on frame 12
        self.assertLess(step(11, 12), 6)                       # fine grain, not a flash
        black = finish.cel(np.zeros((360, 640, 3), np.uint8), 0)[160:200, 300:340].reshape(-1, 3).mean(0)
        self.assertTrue(black[0] > black[2] and black[0] > 10, black)            # blacks lifted toward warm brown
        with self.assertRaises(ValueError):
            finish.apply("sepia", rgb, 0)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_frames_finish_under_captions(self):
        import io, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            words = [[w, 0.3 + 0.3 * i, 0.55 + 0.3 * i] for i, w in enumerate("Rent is due on the first".split())]
            seg = {"id": "a", "type": "statement", "t0": 0, "t1": 3, "data": {"text": "Rent"}, "words": words}
            tl = {"duration": 3, "segments": [seg], "captions": True, "finish": "cel"}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            with render.Film(film) as f:
                done, raw = f.frame(1.0)
                plain = f.shot(1.0)
                f.page.evaluate("document.getElementById('caps').style.display = 'none'")
                bare = f.page.locator("#stage").screenshot(type="png")
                self.assertFalse(f.errors)
            A, B, P, N = (np.asarray(Image.open(io.BytesIO(x)).convert("RGB")).astype(int) for x in (raw, done, plain, bare))
            self.assertLess(np.abs(A - P).mean(), 0.5)                           # raw is the page as it is
            self.assertGreater(np.abs(B - A).mean(), 2)                          # the finish changed the picture
            # the caption's solid letters come through untouched: they go on after the finish
            m = np.abs(P - N).sum(-1) > 300
            self.assertGreater(m.sum(), 50)
            self.assertLess(np.abs(B[m] - P[m]).mean(), 4)
            # a render chunk writes the finished frames and the unfinished copy final's motion check reads
            dest = film / "parts" / "p0000000-0000006.mp4"; dest.parent.mkdir()
            longform._render_chunk((str(film), 0, 6, str(dest), 0.5))
            self.assertTrue(dest.exists()); self.assertTrue(dest.with_suffix(".raw.mp4").exists())
            # final's frame-0 reference is the finished frame 0, like the video's (first cel render, 2026-11-28)
            with render.Film(film) as f:
                fin0 = np.asarray(Image.open(io.BytesIO(f.frame(0, 30)[0])).convert("RGB")).astype(int)
                raw0 = np.asarray(Image.open(io.BytesIO(f.shot(0))).convert("RGB")).astype(int)
            ref = longform.film_frame0(film).astype(int)
            self.assertLess(np.abs(ref - fin0).mean(), 1.0); self.assertGreater(np.abs(ref - raw0).mean(), 2)
            # every chunk draws one frame and throws it away before its first kept frame
            calls, real = [], render.Film.frame
            def spy(self_, t, fps=30):
                calls.append(round(t * 30)); return real(self_, t, fps)
            render.Film.frame = spy
            try:
                d2 = film / "parts" / "p0000010-0000012.mp4"
                longform._render_chunk((str(film), 10, 12, str(d2), 0.5))
            finally:
                render.Film.frame = real
            self.assertEqual(calls, [9, 10, 11])


class ChunkCaptions(unittest.TestCase):
    """Shorts captions in chunks of 1 to 3 words (cel style test, 2026-11-28)."""
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_chunks(self):
        import longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f_ in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f_, film / f_)
            text = "Rent is due on the first, every month. Extraordinarily-expensive-portapotties cost more"
            words = [[w, round(0.2 + 0.3 * i, 3), round(0.45 + 0.3 * i, 3)] for i, w in enumerate(text.split())]
            seg = {"id": "a", "type": "statement", "t0": 0, "t1": 4.5, "data": {"text": "Rent"}, "words": words}
            tl = {"duration": 4.5, "segments": [seg], "captions": True, "caption_style": "chunk", "format": "9x16"}
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
            with render.Film(film) as f:
                pages = [x["text"] for x in f.page.evaluate("window.STUDIO.text") if x["where"] == "caption"]
                f.seek(0.2 + 1 / 30)                             # one frame into the first chunk: dim
                dim = f.page.evaluate("[...document.querySelectorAll('#caps > div')].filter(b => b.style.visibility === 'visible').map(b => +b.style.opacity)")
                f.seek(0.5)
                full = f.page.evaluate("""[...document.querySelectorAll('#caps > div')].filter(b => b.style.visibility === 'visible')
                    .map(b => [+b.style.opacity, getComputedStyle(b).fontWeight, getComputedStyle(b).color, b.scrollWidth <= b.clientWidth + 1])""")
                f.seek(3.9)
                fit = f.page.evaluate("""[...document.querySelectorAll('#caps > div')].filter(b => b.style.visibility === 'visible')
                    .map(b => [[...b.querySelectorAll('span')].reduce((a, s) => a + s.getBoundingClientRect().width, 0), b.clientWidth])""")
                self.assertFalse(f.errors)
        self.assertTrue(all(1 <= len(p.split()) <= 3 for p in pages), pages)
        self.assertIn("Rent is due", pages); self.assertIn("on the first,", pages)       # breaks at the comma
        self.assertEqual(dim, [0.55]); self.assertEqual(full[0][:3], [1, "900", "rgb(255, 226, 26)"])
        self.assertTrue(fit and fit[0][0] <= fit[0][1] + 1, fit)                         # the long word shrinks to fit

class SpokenNumbers(unittest.TestCase):
    """Every spoken amount is on screen at its word (editing-quality study, 2026-11-27: 6 of 83 were)."""
    def test_parse(self):
        import numbersync as n
        w = [[x, i * 0.3, 0] for i, x in enumerate("In 2024 we made $4,860 from forty porta-potties, two of them broke, "
                                                    "one day it hit $4.3M and 62% over three months".split())]
        self.assertEqual([(a["text"].strip(","), a["value"]) for a in n.spoken(w)],
                         [("$4,860", 4860.0), ("forty porta-potties", 40.0), ("$4.3M", 4.3e6), ("62%", 62.0), ("three months", 3.0)])
        self.assertTrue(n.matches(-3925, n.on_screen(["−$3,925"])))
        self.assertTrue(n.matches(4.3e6, n.on_screen(["$4.3M"])))
        self.assertFalse(n.matches(4800, n.on_screen(["$4,860"])))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_check(self):
        import json, longform
        def words(text, t0):
            return [[x, round(t0 + 0.3 * i, 3), round(t0 + 0.3 * i + 0.25, 3)] for i, x in enumerate(text.split())]
        segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 4, "data": {"text": "Cash after season one"},
                 "words": words("We made $4,860 this season", 0.5), "counter": {"value": "$4,860", "label": "Cash", "t": 1.05}},
                {"id": "b", "type": "statement", "t0": 4, "t1": 8, "data": {"text": "Then the fair"},
                 "words": words("We bought forty porta-potties", 4.5)},
                {"id": "c", "type": "statement", "t0": 8, "t1": 12, "data": {"text": "About $900 a month"},
                 "words": words("And then it costs about $900 a month", 8.5)},
                {"id": "d", "type": "statement", "t0": 12, "t1": 15, "data": {"text": "Roughly"},
                 "words": words("Roughly ten trucks", 12.5), "unshown": "a rough count", "counter": {"value": "$5,000"}},
                {"id": "e", "type": "statement", "t0": 15, "t1": 19, "data": {"text": "Then the repairs"},
                 "words": words("It cost $3,000 and then $500 more", 15.5)}]
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 19, "segments": segs}) + ";\n")
            rows = [(r["seg"], r["state"]) for r in longform.number_sync(film, segs)]
            line, fl = longform.number_flags(film, segs, "all")
            line1, fl1 = longform.number_flags(film, segs)           # the default since 2026-12-05: one key figure per shot
        self.assertEqual(rows, [("a", "ok"), ("b", "missing"), ("c", "early"), ("d", "opted out"), ("e", "missing"), ("e", "missing")])
        self.assertIn("1 of 5", line)
        self.assertTrue(any(x.startswith("d: the counter card changes at the segment's start") for x in fl), fl)
        # owner's pick 2026-12-05 ("One figure per shot"): the forty porta-potties are the picture's job, and shot e needs
        # one of its two amounts, not both
        self.assertIn("2 of 3 shot(s)", line1); self.assertIn("1 count(s) left to the picture", line1)
        self.assertIn("1 further amount(s) not needed", line1)
        self.assertFalse(any(x.startswith("b:") for x in fl1), fl1)
        e = [x for x in fl1 if x.startswith("e:")]
        self.assertEqual(len(e), 1); self.assertIn("\"$3,000\"", e[0]); self.assertIn("'$500'", e[0])
        self.assertTrue(any(x.startswith("c:") and "before it's said" for x in fl1), fl1)      # early still counts

    def test_money_and_one_figure(self):
        import numbersync as n, longform
        w = [[x, 0, 0] for x in "We paid twenty-five thousand dollars for forty trucks and forty bucks for $12 of gas".split()]
        got = [(a["text"], n.is_money(w, a)) for a in n.spoken(w)]
        self.assertEqual([m for _, m in got], [True, False, True, True], got)
        rows = [{"seg": "s", "state": "missing", "money": True, "text": "$1"}, {"seg": "s", "state": "missing", "money": True, "text": "$2"},
                {"seg": "s", "state": "missing", "money": False, "text": "7 bids"},
                {"seg": "t", "state": "ok", "money": True, "text": "$3"}, {"seg": "t", "state": "missing", "money": True, "text": "$4"}]
        self.assertEqual([r["state"] for r in longform.key_figures(rows)], ["missing", "beyond one", "count", "ok", "beyond one"])
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            self.assertEqual(longform.figures_mode(film, {}), "one")
            (film / "engine.json").write_text(json.dumps({"figures": "all"}))
            self.assertEqual(longform.figures_mode(film, {}), "all")
            self.assertEqual(longform.figures_mode(film, {"figures": "one"}), "one")
            with self.assertRaises(SystemExit):
                longform.figures_mode(film, {"figures": "two"})


class SameStillRun(unittest.TestCase):
    """Adjacent panels on one still are one camera move, not a cut back to the same picture (owner's note, 2026-11-27)."""
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_one_move(self):
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (120, 140, 160)).save(film / "panels" / "yard.png")
            Image.new("RGB", (1920, 1080), (160, 140, 120)).save(film / "panels" / "lot.png")
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 3, "data": {"image": "panels/yard.png", "camera": "slow-push"}},
                    {"id": "b", "type": "panel", "t0": 3, "t1": 6, "data": {"image": "panels/yard.png", "camera": "pan-left"}},
                    {"id": "c", "type": "panel", "t0": 6, "t1": 9, "data": {"image": "panels/lot.png", "camera": "slow-push"}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 9, "segments": segs}) + ";\n")
            at = "([id, t]) => { const q = window.STUDIO.panelCam[id].at(t); return [q.z, q.cx, q.cy]; }"
            with render.Film(film) as f:
                f.seek(1.0)
                a_end, b_start = f.page.evaluate(at, ["a", 2.99]), f.page.evaluate(at, ["b", 3.0])
                b_end, c_start = f.page.evaluate(at, ["b", 6.0]), f.page.evaluate(at, ["c", 6.0])
                self.assertFalse(f.errors)
        for x, y in zip(a_end, b_start):
            self.assertAlmostEqual(x, y, delta=0.01 * max(1, abs(x)))          # the cut is invisible: one move
        self.assertAlmostEqual(a_end[0], 1.0 + 0.14 * 0.5, delta=0.02)         # halfway through a push over both panels
        self.assertAlmostEqual(b_end[0], 1.14, places=3)                         # the push ends at the run's end
        self.assertAlmostEqual(c_start[0], 1.0, places=3)                        # a new still starts its own move


class FlipbookRun(unittest.TestCase):
    """Federal v3, 2026-12-05: a continue-join panel on a flipbook's last still started from its own default framing
    instead of carrying the flipbook's move, so the picture jumped at the cut."""
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_carries_on(self):
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            for n, c in (("board1", (120, 140, 160)), ("board2", (160, 140, 120)), ("lot", (90, 90, 90))):
                Image.new("RGB", (1920, 1080), c).save(film / "panels" / f"{n}.png")
            fc = {"from": {"x": 0.615, "y": 0.45, "z": 1.1}, "to": {"x": 0.615, "y": 0.45, "z": 1.18}}
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 4, "data": {"frames": ["panels/board1.png",
                     {"image": "panels/board2.png", "camera": fc}], "flips": [[0, 0], [2, 1]], "camera": "slow-push"}},
                    {"id": "b", "type": "panel", "t0": 4, "t1": 6, "data": {"image": "panels/board2.png"}},
                    {"id": "c", "type": "panel", "t0": 6, "t1": 8, "data": {"frames": ["panels/lot.png", "panels/board1.png"],
                     "flips": [[6, 0], [7, 1]], "camera": "slow-push"}},
                    {"id": "e", "type": "panel", "t0": 8, "t1": 10, "data": {"image": "panels/board1.png"}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 10, "segments": segs, "panel_ease": "linear"}) + ";\n")
            at = "([id, t]) => { const q = window.STUDIO.panelCam[id].at(t); return [q.z, q.cx, q.cy]; }"
            with render.Film(film) as f:
                f.seek(1.0)
                q = {k: f.page.evaluate(at, k) for k in (["a", 3.99], ["b", 4.0], ["b", 6.0], ["c", 7.99], ["e", 8.0], ["e", 10.0])
                     for k in [tuple(k)]}
                self.assertFalse(f.errors)
        for x, y in zip(q[("a", 3.99)], q[("b", 4.0)]):
            self.assertAlmostEqual(x, y, delta=0.01 * max(1, abs(x)))       # the frame's camera carries on across the cut
        self.assertAlmostEqual(q[("a", 3.99)][0], 1.1 + 0.08 * 0.5, delta=0.01)   # halfway: the move spans both segments
        self.assertAlmostEqual(q[("b", 6.0)][0], 1.18, places=3)             # and ends at the run's end
        for x, y in zip(q[("c", 7.99)], q[("e", 8.0)]):
            self.assertAlmostEqual(x, y, delta=0.01 * max(1, abs(x)))       # no frame camera: the flipbook's own move goes on
        self.assertAlmostEqual(q[("e", 10.0)][0], 1.14, places=3)

    def test_timeline_warns(self):
        import longform
        p = {"id": "a", "type": "panel", "data": {"frames": ["x.png", "y.png"], "flips": [[0, 0], [1, 1]]}}
        q = {"id": "b", "type": "panel", "data": {"image": "y.png", "camera": {"from": {}, "to": {}}}}
        self.assertEqual(longform.panel_ends(p), ("x.png", "y.png"))

class BoardStates(unittest.TestCase):
    """Federal v3, 2026-12-05: a state cut onto an altered copy of the same still (another PNG) opened at the board's
    default framing and retyped its lettering. Altered copies are one board: the camera and the lettering carry on."""
    @staticmethod
    def stills(film):
        from PIL import Image, ImageDraw
        (film / "panels").mkdir()
        im = Image.new("RGB", (1920, 1080), (60, 70, 60))
        dr = ImageDraw.Draw(im)
        for k in range(0, 1920, 120):
            dr.rectangle([k, 600, k + 60, 1080], fill=(140 + k % 90, 120, 90))
        im.save(film / "panels" / "board.png")
        ImageDraw.Draw(im).rectangle([1300, 650, 1700, 950], fill=(230, 230, 210))          # one patch changed
        im.save(film / "panels" / "board_b.png")
        Image.new("RGB", (1920, 1080), (200, 90, 40)).save(film / "panels" / "yard.png")

    def test_assign(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); self.stills(film)
            P = lambda i, im, **k: {"id": i, "type": "panel", "t0": 0, "t1": 1, "data": dict({"image": f"panels/{im}.png"}, **k)}
            segs = [P("a", "board"), P("b", "board_b"), P("c", "yard"), P("e", "board"), P("f", "board_b", board=False)]
            longform.assign_boards(film, segs)
            ends = [tuple(s_["data"]["ends_board"]) for s_ in segs]
            self.assertEqual(ends[1], ends[0])                            # an altered copy is the same board
            self.assertNotEqual(ends[2], ends[1])                         # another picture is not
            self.assertNotEqual(ends[4], ends[3])                         # "board": false starts a new one
            fb = {"id": "g", "type": "panel", "t0": 0, "t1": 2, "data": {"frames": ["panels/board.png", "panels/board_b.png"], "flips": [[0, 0], [1, 1]]}}
            longform.assign_boards(film, [fb])
            self.assertTrue(fb["data"]["one_board"])                       # a flipbook of states is one board

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_camera_and_lettering_carry(self):
        import json, longform, render
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); self.stills(film)
            q = [[0.378, 0.1], [0.618, 0.1], [0.618, 0.37], [0.378, 0.37]]
            scr = {"quad": q, "bg": False, "lines": [{"text": "our model"}]}
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 4, "data": {"image": "panels/board.png", "camera": "slow-push", "screen": scr}},
                    {"id": "b", "type": "panel", "t0": 4, "t1": 8, "data": {"image": "panels/board_b.png", "screen": scr}}]
            longform.assign_boards(film, segs)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": segs, "panel_ease": "linear"}) + ";\n")
            at = "([id, t]) => { const q = window.STUDIO.panelCam[id].at(t); return [q.z, q.cx, q.cy]; }"
            js = """() => [...document.querySelectorAll('[data-screen="b"] text')].filter(e => !e.hasAttribute('data-aux') && /model/.test(e.textContent))
                      .map(e => getComputedStyle(e).display === 'none' ? 0 : +(e.getAttribute('opacity') || 1))"""
            with render.Film(film) as f:
                f.seek(4.02)
                a_end, b_start, b_end, kept = f.page.evaluate(at, ["a", 3.99]), f.page.evaluate(at, ["b", 4.0]), f.page.evaluate(at, ["b", 8.0]), f.page.evaluate(js)
                self.assertFalse(f.errors)
        for x, y in zip(a_end, b_start):
            self.assertAlmostEqual(x, y, delta=0.01 * max(1, abs(x)))
        self.assertAlmostEqual(b_end[0], 1.14, places=3)
        self.assertEqual(kept, [1])

class SameBoardCameras(unittest.TestCase):
    """Federal v3, 2026-12-05: per-state cameras reset the framing at same-board cuts (about 50 small zoom pops), and
    lettering retyped at a state flip inside one flipbook."""
    def film(self, d, segs):
        import json, longform
        film = Path(d); BoardStates.stills(film)
        longform.assign_boards(film, segs)
        shutil.copy(longform.TEMPLATE, film / "film.html")
        for f in longform.ENGINE_FILES:
            shutil.copy(longform.HERE / f, film / f)
        (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": segs, "panel_ease": "linear"}) + ";\n")
        return film

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_own_cameras_carry_on(self):
        import render
        cz = lambda a, b: {"from": {"x": 0.5, "y": 0.5, "z": a}, "to": {"x": 0.5, "y": 0.5, "z": b}}
        segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 3, "data": {"image": "panels/board.png", "camera": cz(1.0, 1.04)}},
                {"id": "b", "type": "panel", "t0": 3, "t1": 6, "data": {"image": "panels/board_b.png", "camera": cz(1.0, 1.1)}},
                {"id": "c", "type": "panel", "t0": 6, "t1": 8, "data": {"frames": [{"image": "panels/board.png", "camera": cz(1.0, 1.05)},
                 {"image": "panels/board_b.png", "camera": cz(1.0, 1.2)}], "flips": [[6, 0], [7, 1]]}}]
        at = "([id, t]) => window.STUDIO.panelCam[id].at(t).z"
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d, segs)
            with render.Film(film) as f:
                f.seek(1.0)
                z = {k: f.page.evaluate(at, list(k)) for k in (("a", 2.999), ("b", 3.0), ("b", 6.0), ("c", 6.0), ("c", 6.999), ("c", 7.0), ("c", 8.0))}
                self.assertFalse(f.errors)
        self.assertAlmostEqual(z[("a", 2.999)], z[("b", 3.0)], places=3)      # no reset to 1.0 at the state cut
        self.assertAlmostEqual(z[("b", 6.0)], 1.1, places=3)                   # and it still ends on its own "to"
        self.assertAlmostEqual(z[("c", 6.0)], 1.1, places=3)                   # a flipbook frame's camera too
        self.assertAlmostEqual(z[("c", 6.999)], z[("c", 7.0)], places=3)
        self.assertAlmostEqual(z[("c", 8.0)], 1.2, places=3)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_next_panel_takes_the_framing_on_screen(self):
        # federal v3 after #239: s009's last frame (same file, own camera) started from the framing at its flip; s010
        # took the authored camera and the chalkboard jumped. A frame's "board": false keeps a deliberate reframe
        import render
        cam = lambda x0, x1, z0, z1: {"from": {"x": x0, "y": 0.45, "z": z0}, "to": {"x": x1, "y": 0.45, "z": z1}}
        segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 4, "data": {"camera": "slow-push", "frames": ["panels/board.png",
                 {"image": "panels/board.png", "camera": cam(0.385, 0.615, 1.1, 1.18)}], "flips": [[0, 0], [2, 1]]}},
                {"id": "b", "type": "panel", "t0": 4, "t1": 6, "data": {"image": "panels/board.png"}},
                {"id": "c", "type": "panel", "t0": 6, "t1": 8, "data": {"image": "panels/yard.png", "camera": "slow-push", "frames": ["panels/yard.png",
                 {"image": "panels/yard.png", "camera": cam(0.5, 0.5, 2.0, 2.1), "board": False}], "flips": [[6, 0], [7, 1]]}}]
        at = "([id, t]) => { const q = window.STUDIO.panelCam[id].at(t); return [q.z, q.cx, q.cy]; }"
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d, segs)
            with render.Film(film) as f:
                f.seek(1.0)
                q = {k: f.page.evaluate(at, list(k)) for k in (("a", 3.999), ("b", 4.0), ("b", 6.0), ("c", 7.0))}
                self.assertFalse(f.errors)
        for x, y in zip(q[("a", 3.999)], q[("b", 4.0)]):
            self.assertAlmostEqual(x, y, delta=0.01 * max(1, abs(x)))       # the framing on screen carries on
        self.assertAlmostEqual(q[("b", 6.0)][0], 1.18, places=3)            # to the frame camera's own "to" at the run's end
        self.assertAlmostEqual(q[("c", 7.0)][0], 2.0, places=3)             # "board": false on a frame: its own "from"

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_lettering_holds_at_a_state_flip(self):
        import render
        q = [[0.378, 0.1], [0.618, 0.1], [0.618, 0.37], [0.378, 0.37]]
        line = [{"text": "$16,404,490"}]
        segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 8, "data": {"frames": ["panels/board.png", "panels/board_b.png"], "flips": [[0, 0], [4, 1]],
                 "screen": [{"quad": q, "bg": False, "lines": line, "frame": 0, "spans": [[0, 4]]},
                            {"quad": q, "bg": False, "lines": line, "frame": 1, "spans": [[4, 8]]}]}}]
        js = """() => [...document.querySelectorAll('[data-screen="a"] text')].filter(e => !e.hasAttribute('data-aux') && /16,404/.test(e.textContent)
                  && getComputedStyle(e).display !== 'none').map(e => +(e.getAttribute('opacity') || 1))"""
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d, segs)
            with render.Film(film) as f:
                f.seek(4.02); got = f.page.evaluate(js)
                self.assertFalse(f.errors)
        self.assertEqual(got, [1])

class CarriedLettering(unittest.TestCase):
    """Federal v3, 2026-12-05: lettering on a still carried into the next paragraph typed itself in again at the cut."""
    def shown(self, quad_b):
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (60, 70, 60)).save(film / "panels" / "board.png")
            qa = [[0.378, 0.1], [0.618, 0.1], [0.618, 0.37], [0.378, 0.37]]
            scr = lambda q: {"quad": q, "bg": False, "lines": [{"text": "our model"}]}
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 4, "data": {"image": "panels/board.png", "screen": scr(qa)}},
                    {"id": "b", "type": "panel", "t0": 4, "t1": 8, "data": {"image": "panels/board.png", "screen": scr(quad_b or qa)}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": segs}) + ";\n")
            js = """() => [...document.querySelectorAll('[data-screen="b"] text')].filter(e => !e.hasAttribute('data-aux') && /model/.test(e.textContent))
                      .map(e => getComputedStyle(e).display === 'none' ? 0 : +(e.getAttribute('opacity') || 1))"""
            with render.Film(film) as f:
                f.seek(4.02); got = f.page.evaluate(js)
                self.assertFalse(f.errors)
        return got

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_kept_not_retyped(self):
        self.assertEqual(self.shown(None), [1])                       # already up: it stays up through the cut
        moved = [[0.1, 0.5], [0.3, 0.5], [0.3, 0.7], [0.1, 0.7]]
        self.assertEqual(self.shown(moved), [0])                      # lettering somewhere else still types on

class PanelEase(unittest.TestCase):
    """Lawn care final, 2026-12-04: the in-out ease opened 8 shots from a standstill, under final's motion floor."""
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_linear_opens_moving(self):
        import json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "panels").mkdir()
            Image.new("RGB", (1920, 1080), (120, 140, 160)).save(film / "panels" / "yard.png")
            Image.new("RGB", (1920, 1080), (160, 140, 120)).save(film / "panels" / "lot.png")
            segs = [{"id": "a", "type": "panel", "t0": 0, "t1": 4, "data": {"image": "panels/yard.png", "camera": "slow-push"}},
                    {"id": "b", "type": "panel", "t0": 4, "t1": 8, "data": {"image": "panels/lot.png", "camera": "slow-push", "ease": "inout"}},
                    {"id": "c", "type": "panel", "t0": 8, "t1": 12, "data": {"image": "panels/yard.png", "camera": "slow-push", "freeze": True}}]
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 12, "segments": segs, "panel_ease": "linear"}) + ";\n")
            z = "([id, t]) => window.STUDIO.panelCam[id].at(t).z"
            with render.Film(film) as f:
                f.seek(1.0)
                za = [f.page.evaluate(z, ["a", t]) for t in (0, 0.5, 2, 2.5)]
                zb = [f.page.evaluate(z, ["b", t]) for t in (4, 4.5)]
                zc = [f.page.evaluate(z, ["c", t]) for t in (11.3, 11.4, 11.5)]
                self.assertFalse(f.errors)
        import math
        first, mid = math.log(za[1] / za[0]), math.log(za[3] / za[2])
        self.assertAlmostEqual(first, mid, delta=mid * 0.02)              # the same speed in its first half second as mid-shot
        self.assertGreater(first, math.log(1.14) / 8 * 0.95)
        self.assertLess(math.log(zb[1] / zb[0]), first * 0.1)               # a panel's own "inout" still starts at rest
        self.assertAlmostEqual(zc[1], zc[2], places=4)                     # a freeze still settles: held after it
        self.assertAlmostEqual(zc[0], zc[1], places=4)

    def test_linear_is_the_default_for_new_films(self):
        import longform
        self.assertEqual(longform.ENGINE_DEFAULTS["panel_ease"], "linear")
        self.assertIn("linear", longform.PANEL_EASES)


class TSheetAndHudOverlap(unittest.TestCase):
    def test_tsheet_marks_numbers(self):
        import argparse, json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            (film / "script.json").write_text(json.dumps({"title": "T", "segments": [
                {"id": "a", "chapter": "Intro", "type": "panel", "narration": "Forty porta-potties made $4,860.",
                 "counter": {"value": "$4,860", "at": "$4,860"}, "data": {"image": "x.png"}},
                {"id": "b", "chapter": "Year one", "type": "statement", "narration": "It costs $900 over three months.", "data": {"text": "Costs"}}]}))
            longform.cmd_tsheet(argparse.Namespace(film=d, all=True))
            one = (film / "review" / "tsheet.md").read_text()
            (film / "engine.json").write_text(json.dumps({"figures": "all"}))
            longform.cmd_tsheet(argparse.Namespace(film=d, all=True))
            out = (film / "review" / "tsheet.md").read_text()
        self.assertIn("It costs **$900** over **three months**. (not on screen: $900, three months)", out)
        self.assertIn("counter: **$4,860** at", out)
        self.assertIn("3 spoken number(s) with nothing on screen", out)
        # one key figure per shot (default): forty porta-potties is the picture's job; b says money and shows none
        self.assertIn("It costs **$900** over **three months**. (not on screen: $900) |", one)
        self.assertIn("made **$4,860**. |", one)
        self.assertIn("1 shot(s) that say money and show none", one)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_hud_over_chart_text_is_caught(self):
        # the HUD cards sit over every scene; the overlap check must see them covering a chart's own text (note #96)
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            hook = ("<script>{const S = window.seek; window.seek = t => { S(t); const g = document.querySelector('#scenes > [data-seg=a]');"
                    " if (!g.querySelector('#probe')) { const e = document.createElementNS('http://www.w3.org/2000/svg', 'text');"
                    " e.id = 'probe'; e.setAttribute('x', 1600); e.setAttribute('y', 110); e.setAttribute('font-size', 40);"
                    " e.setAttribute('fill', '#000'); e.setAttribute('data-aux', 1); e.textContent = 'Month 6 label'; g.appendChild(e); } };}</script>")
            (film / "film.html").write_text(longform.TEMPLATE.read_text().replace("</body>", hook + "</body>"))
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            segs = [{"id": "a", "type": "chart", "t0": 0, "t1": 5, "data": {"series": [{"name": "x", "points": [[0, 1], [1, 2], [2, 3]]}]},
                     "counter": {"value": "$1,000", "label": "Cash", "t": 0.3}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 5, "segments": segs}) + ";\n")
            hits = longform.overlaps(film, segs, 0.25)
        self.assertIn(("a", "Month 6 label", 'covered by the shape holding "CASH"'), hits)


class GlyphOverlap(unittest.TestCase):
    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_label_tight_above_a_tall_figure_passes(self):
        # lawn care r8, 2026-12-04: "CASH" set tight above its value flagged on the value's empty ascent (9 false flags)
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            add = lambda i, x, y, size, txt: (f"if (!g.querySelector('#{i}')) {{ const e = document.createElementNS('http://www.w3.org/2000/svg', 'text');"
                    f" e.id = '{i}'; e.setAttribute('x', {x}); e.setAttribute('y', {y}); e.setAttribute('font-size', {size});"
                    f" e.setAttribute('font-family', 'Anton'); e.setAttribute('fill', '#000'); e.textContent = '{txt}'; g.appendChild(e); }}")
            hook = ("<script>{const S = window.seek; window.seek = t => { S(t); const g = document.querySelector('#scenes > [data-seg=a]');"
                    + add("lab", 700, 600, 30, "CASH") + add("val", 700, 695, 120, "11,250")
                    + add("w1", 300, 900, 60, "WORDS") + add("w2", 320, 930, 60, "CLASH") + " };}</script>")
            (film / "film.html").write_text(longform.TEMPLATE.read_text().replace("</body>", hook + "</body>"))
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 5, "data": {"text": "x"}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 5, "segments": segs}) + ";\n")
            hits = longform.overlaps(film, segs, 0.25)
        self.assertFalse([h for h in hits if h[1] in ("CASH", "11,250")], hits)        # box overlap, a gap between the letters
        self.assertIn(("a", "WORDS", 'covered by text "CLASH"'), hits)                 # letters on letters still fail

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_tracker_label_over_its_count_passes(self):
        # federal film, 2026-12-04: the tracker card is turned -0.8 degrees, so its texts fell back to their boxes and
        # "WINS" read as overlapping "/ 7" in 5 segments
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 4, "data": {"text": "x"},
                     "tracker": {"value": "0", "label": "Wins", "of": 7, "t": 0.2}},
                    {"id": "b", "type": "statement", "t0": 4, "t1": 8, "data": {"text": "y"}, "tracker": {"value": "1", "t": 4.2}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 8, "segments": segs}) + ";\n")
            hits = longform.overlaps(film, segs, 0.25)
        self.assertFalse([h for h in hits if h[1] in ("WINS", "0", "1", "/ 7")], hits)

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_turned_card_keeps_its_ink_band(self):
        # the same label-over-figure layout on a card turned -0.8 degrees (the tracker's tilt) passes too
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d)
            add = lambda i, x, y, size, txt: (f"if (!h.querySelector('#{i}')) {{ const e = document.createElementNS('http://www.w3.org/2000/svg', 'text');"
                    f" e.id = '{i}'; e.setAttribute('x', {x}); e.setAttribute('y', {y}); e.setAttribute('font-size', {size});"
                    f" e.setAttribute('font-family', 'Anton'); e.setAttribute('fill', '#000'); e.textContent = '{txt}'; h.appendChild(e); }}")
            hook = ("<script>{const S = window.seek; window.seek = t => { S(t); const g = document.querySelector('#scenes > [data-seg=a]');"
                    " let h = g.querySelector('#turn'); if (!h) { h = document.createElementNS('http://www.w3.org/2000/svg', 'g'); h.id = 'turn';"
                    " h.setAttribute('transform', 'rotate(-0.8 700 600)'); g.appendChild(h); }"
                    + add("lab", 700, 600, 30, "CASH") + add("val", 700, 695, 120, "11,250")
                    + add("w1", 300, 900, 60, "WORDS") + add("w2", 320, 930, 60, "CLASH") + " };}</script>")
            (film / "film.html").write_text(longform.TEMPLATE.read_text().replace("</body>", hook + "</body>"))
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            segs = [{"id": "a", "type": "statement", "t0": 0, "t1": 5, "data": {"text": "x"}}]
            (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 5, "segments": segs}) + ";\n")
            hits = longform.overlaps(film, segs, 0.25)
        self.assertFalse([h for h in hits if h[1] in ("CASH", "11,250")], hits)
        self.assertIn(("a", "WORDS", 'covered by text "CLASH"'), hits)

    def test_many_frames_stream_decode(self):
        # lawn care r8 render --plan, 2026-12-04: a select naming 1,586 frames failed to build in ffmpeg 9.1
        import numpy as np, popdiag
        with tempfile.TemporaryDirectory() as d:
            v = f"{d}/v.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x36:rate=30:duration=10",
                            "-pix_fmt", "yuv420p", v], check=True)
            many = list(range(0, 300, 1))
            fs = popdiag.video_frames(v, many, 32, 18)
            self.assertEqual(sorted(fs), many)
            few = popdiag.video_frames(v, [5, 150, 299], 32, 18)            # the select path, for comparison
            for k in few:
                self.assertLess(np.abs(fs[k].astype(int) - few[k].astype(int)).mean(), 1.0)


class AlignRevoice(unittest.TestCase):
    def test_new_audio_same_text_is_aligned_again(self):
        # theoardley thread, 2026-12-04: a re-voice at another speed kept 26.6 s word times on a 20.6 s clip
        import argparse, json, longform, align
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "narration").mkdir()
            (film / "script.json").write_text(json.dumps({"title": "T", "segments": [{"id": "a", "narration": "Dig the pond."}]}))
            clip = film / "narration" / "a.mp3"; clip.write_bytes(b"first voice")
            calls = []
            fake = lambda c, text, work=None, say_map=None: (calls.append(c) or [["Dig", 0, 0.3]], "whisper")
            with unittest.mock.patch.object(align, "align_clip", fake), contextlib.redirect_stdout(io.StringIO()):
                ns = argparse.Namespace(film=d, redo=False)
                longform.cmd_align(ns); longform.cmd_align(ns)            # unchanged: aligned once
                self.assertEqual(len(calls), 1)
                clip.write_bytes(b"second voice, faster")
                longform.cmd_align(ns)                                     # same text, new audio: aligned again
                self.assertEqual(len(calls), 2)
                w = json.loads((film / "narration" / "words.json").read_text())["a"]
                w.pop("sha1"); (film / "narration" / "words.json").write_text(json.dumps({"a": w}))
                longform.cmd_align(ns)                                     # an older words.json without a hash is kept
                self.assertEqual(len(calls), 2)


class ClipPanel(unittest.TestCase):
    """A video clip in a panel: frames drawn exactly per render frame (Survive Year 1 intro, Wan clips, 2026-11-25)."""
    def seg(self, **kw):
        return {"id": "p", "type": "panel", "t0": 0.0, "t1": 4.0, "data": dict({"clip": "clips/c1.mp4", "camera": "hold"}, **kw)}

    def test_schedule(self):
        import longform
        sch = lambda **kw: longform.clip_schedule(self.seg(**kw), 49, 16.0)
        h = sch()
        self.assertEqual(len(h), 121)
        self.assertEqual(h[0], [0, 1, 0]); self.assertEqual(h[-1][0], 48)           # plays once and holds the last frame
        self.assertEqual(h[15], [8, 9, 0])                                           # 0.5 s at 16 fps: frame 8 exactly
        self.assertAlmostEqual(h[1][2], 16 / 30, places=3)                           # blended between frames
        hold = sch(clip_retime="hold")
        self.assertTrue(all(w == 0 for _, _, w in hold))
        steps = longform.clip_steps([dict(self.seg(clip_retime="hold"), data=dict(self.seg(clip_retime="hold")["data"], clip_sched=hold))])
        self.assertEqual(len(steps), 48)                                             # every frame step, then the hold
        self.assertTrue(all(b[0] >= a_[0] for a_, b in zip(h, h[1:])))             # never steps back
        self.assertEqual(longform.clip_backwards([dict(self.seg(), data=dict(self.seg()["data"], clip_sched=h))]), [])
        # the owner's rule: no ping-pong, no loop, no reversed speed; and a timeline made before it is still caught
        for kw in ({"clip_mode": "pingpong"}, {"clip_mode": "loop"}, {"clip_speed": -1}):
            probs = []
            longform.clip_prepare(Path("/nonexistent"), self.seg(**kw), "16x9", probs)
            self.assertTrue(probs and "forbids" in probs[0], (kw, probs))
        old = [[0, 1, 0], [5, 6, 0], [48, 48, 0], [40, 41, 0]]
        self.assertEqual(longform.clip_backwards([dict(self.seg(), data=dict(self.seg()["data"], clip_sched=old))]), ["p"])

    def test_wan_lint(self):
        sys_path = str(Path(__file__).resolve().parent.parent / "assets" / "colab" / "cli")
        import sys
        sys.path.insert(0, sys_path)
        import wan_lint
        jobs = [{"id": f"a_s{k}", "image": "a.png", "motion": "Wide shot, the hero walks across the yard"} for k in (1, 2, 3)]
        self.assertEqual(wan_lint.problems(jobs), [])
        bad = [{"id": "b_s1", "image": "b.png", "motion": "Close-up of a laptop on a desk"},
               {"id": "c_s1", "image": "c.png", "motion": "A padlock on the gate", "wan_ok": "wide exterior"}]
        p = wan_lint.problems(bad)
        self.assertTrue(any("b_s1" in x and "close-up" in x for x in p))
        self.assertFalse(any("c_s1" in x for x in p))
        self.assertTrue(any("b.png: 1 take" in x for x in p))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_clip_fit_lands_the_last_frame_on_the_cut(self):
        # Survive Year 1, 2026-11-27: slow a short clip to fill its beat (floor 0.45x), play a long clip's end at 0.75x;
        # no engine rain over a clip
        import longform
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "clips").mkdir()
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:size=832x480:rate=16", "-frames:v", "49",
                            "-pix_fmt", "yuv420p", str(film / "clips" / "c1.mp4")], check=True)     # 3.0 s to its last frame
            def fit(beat, **kw):
                seg, probs = {"id": "p", "type": "panel", "t0": 0.0, "t1": beat, "data": dict({"clip": "clips/c1.mp4", "clip_fit": True}, **kw)}, []
                longform.clip_prepare(film, seg, "16x9", probs)
                return seg["data"], probs
            dd, probs = fit(4.0)
            self.assertEqual((dd["clip_speed"], dd["clip_start"], probs), (0.75, 0.0, []))
            sch = dd["clip_sched"]
            self.assertEqual(sch[-1][0], 48); self.assertLess(sch[-3][0], 48)                # the last frame arrives at the cut
            dd, probs = fit(2.0)
            self.assertEqual((dd["clip_speed"], dd["clip_start"]), (0.75, 1.5))               # a long clip plays its end
            self.assertEqual(dd["clip_sched"][-1][0], 48); self.assertLess(dd["clip_sched"][-3][0], 48)
            self.assertEqual(dd["clip_sched"][0][0], 24)
            dd, probs = fit(8.0)
            self.assertEqual(dd["clip_speed"], 0.45)
            self.assertTrue(any("ends 1.3 s early" in p for p in probs), probs)              # under the floor: said, and holds
            dd, probs = fit(4.0, clip_speed=0.5)
            self.assertTrue(any("drop one or the other" in p for p in probs))
            dd, probs = fit(4.0, fx=[{"type": "rain"}])
            self.assertTrue(any("rain over a clip" in p for p in probs))
            dd, probs = fit(4.0, fx=[{"type": "rain", "over_clip": True}])
            self.assertEqual(probs, [])

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_every_frame_shows_its_clip_frame(self):
        import io, json, longform, render
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            film = Path(d); (film / "clips").mkdir()
            # each clip frame a different flat grey, so a frame drawn stale or blank shows in its mean level
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:size=832x480:rate=16,format=yuv444p,"
                            "geq=lum='20+N*4':cb=128:cr=128", "-frames:v", "49", "-pix_fmt", "yuv420p", "-crf", "1",
                            str(film / "clips" / "c1.mp4")], check=True)
            shutil.copy(longform.TEMPLATE, film / "film.html")
            for f in longform.ENGINE_FILES:
                shutil.copy(longform.HERE / f, film / f)
            for kw in ({}, {"clip_retime": "hold"}):
                seg, probs = self.seg(**kw), []
                longform.clip_prepare(film, seg, "16x9", probs)
                self.assertEqual(probs, [])
                cf, cs = seg["data"]["clip_frames"], seg["data"]["clip_sched"]
                self.assertEqual((cf["n"], cf["fps"]), (49, 16.0))
                lv = [float(np.asarray(Image.open(film / cf["dir"] / f"{i:04d}.jpg").convert("L")).mean()) for i in range(cf["n"])]
                (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps({"duration": 4.0, "segments": [seg], "grade": {"vignette": 0}}) + ";\n")
                bad = []
                with render.Film(film) as f:
                    for k in range(0, 120, 3):
                        f.seek(k / 30)
                        got = float(np.asarray(Image.open(io.BytesIO(f.page.screenshot(type="jpeg", quality=95))).convert("L")).mean())
                        a_, b_, w = cs[k]
                        if abs(got - (lv[a_] * (1 - w) + lv[b_] * w)) > 1.5:
                            bad.append((k, round(got, 1)))
                    self.assertFalse(f.errors)
                self.assertEqual(bad, [], kw)


class ReviewDashboard(unittest.TestCase):
    def test_lan_server_takes_a_burst_of_connections(self):
        # A page load opens a dozen connections at once; past the listen backlog macOS resets them over Wi-Fi and the
        # phone got a black page (2026-11-26). Connect 30 before the server accepts any: all must queue, then answer.
        import preview, socket as so, threading
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            srv = preview.Server(("0.0.0.0", 0), preview.make_handler(film, "K"))
            port, socks, t = srv.server_address[1], [], None
            try:
                for _ in range(30):
                    c = so.socket(); c.settimeout(2)
                    c.connect(("127.0.0.1", port)); socks.append(c)
                t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
                for c in socks:
                    c.sendall(b"GET /?k=K HTTP/1.0\r\nHost: x\r\n\r\n")
                codes = [c.recv(64).split(b" ")[1] for c in socks]
            finally:
                for c in socks:
                    c.close()
                if t:
                    srv.shutdown()
                srv.server_close()
        self.assertEqual(codes, [b"200"] * 30)

    def test_lan_urls_use_bonjour_name_and_ip(self):
        import preview
        answers = {("scutil", "--get", "LocalHostName"): "Studio-Mac", ("ipconfig", "getifaddr", "en0"): "192.168.1.23"}
        orig = preview._run
        preview._run = lambda *c: answers.get(c, "")
        try:
            urls = [u for _, u in preview.lan_urls(4173, "K")]
        finally:
            preview._run = orig
        self.assertEqual(urls, ["http://Studio-Mac.local:4173/?k=K", "http://192.168.1.23:4173/?k=K"])
        answers[("tailscale", "ip", "-4")] = "100.64.0.7\n"
        preview._run = lambda *c: answers.get(c, "")
        try:
            urls = [u for _, u in preview.lan_urls(4173, "K")]
        finally:
            preview._run = orig
        self.assertEqual(urls[0], "http://100.64.0.7:4173/?k=K")

    def test_dashboard_has_phone_viewport(self):
        # Without it Android Chrome lays the page out 980 px wide, the phone layout never applies and the film is a
        # thumbnail (2026-11-26).
        html = (Path(__file__).parent / "preview.html").read_text()
        self.assertRegex(html, r'<meta name="viewport" content="width=device-width, initial-scale=1">')

    """The owner picks among takes and locks sections in the studio dashboard; agents never do (2026-11-26)."""
    def film(self, d):
        import json, longform
        from PIL import Image
        film = Path(d) / "ep"; (film / "panels").mkdir(parents=True)
        for seed, c in ((7, (200, 60, 60)), (19, (60, 200, 60))):
            Image.new("RGB", (1920, 1080), c).save(film / "panels" / f"m1c_s{seed}.png")
        Image.new("RGB", (1920, 1080), (90, 90, 90)).save(film / "panels" / "solo.png")
        segs = [{"id": "a", "type": "panel", "chapter": "Cold open", "data": {"image": "panels/m1c_s7.png", "camera": "hold"}},
                {"id": "b", "type": "panel", "chapter": "Month one", "data": {"image": "panels/solo.png", "camera": "hold"}}]
        (film / "script.json").write_text(json.dumps({"title": "t", "segments": segs}))
        tl = {"duration": 4.0, "grade": {"vignette": 0}, "chapters": [{"title": "Cold open", "t0": 0.0, "t1": 2.0}, {"title": "Month one", "t0": 2.0, "t1": 4.0}],
              "segments": [dict(segs[0], t0=0.0, t1=2.0), dict(segs[1], t0=2.0, t1=4.0)]}
        (film / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
        shutil.copy(longform.TEMPLATE, film / "film.html")
        for f in longform.ENGINE_FILES:
            shutil.copy(longform.HERE / f, film / f)
        return film

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_takes_view_filters_sort_new_posters_and_ack(self):
        import json, threading, time as tm, urllib.request, preview
        from http.server import ThreadingHTTPServer
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d); (film / "clips").mkdir()
            for seed in (1, 2):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c={'red' if seed == 1 else 'blue'}:s=320x180:d=1",
                                "-pix_fmt", "yuv420p", str(film / "clips" / f"m2_s{seed}.mp4")], check=True)
            sc = json.loads((film / "script.json").read_text())
            sc["segments"][0]["data"]["shot"] = "CU"
            sc["segments"][1]["data"]["clip"] = "clips/m2_s1.mp4"
            (film / "script.json").write_text(json.dumps(sc))
            os.utime(film / "panels" / "m1c_s7.png", (1e9, 1e9)); os.utime(film / "panels" / "m1c_s19.png", (1e9, 1e9))   # the stills are old
            import gate
            for seed in (1, 2):                 # new takes reach the view once checked (rule 16.4)
                gate.record(film, f"clips/m2_s{seed}.mp4", "Does the clip hold one shot?", True)
            r = preview.review(film)
            g = {x["key"]: x for x in r["groups"]}
            self.assertEqual((g["m1c"]["framing"], g["m2"]["kind"]), ("CU", "clip"))
            self.assertGreater(g["m2"]["updated"], g["m1c"]["updated"])
            self.assertTrue(preview.poster(film, "clips/m2_s2.mp4").read_bytes()[:2] == b"\xff\xd8")   # a JPEG of the first frame
            self.assertIsNone(preview.poster(film, "../outside.mp4"))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), preview.make_handler(film, None))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{srv.server_address[1]}"
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path=os.environ["MS_CHROMIUM"])
                pg = b.new_page(viewport={"width": 1280, "height": 800})
                pg.goto(url); pg.wait_for_selector("#takesBtn:not([hidden])")
                self.assertIn("4 new", pg.inner_text("#takesBtn"))
                pg.click("#takesBtn")
                self.assertEqual(pg.locator(".grp h3 b, .grp h3").first.inner_text().split()[0], "m2")      # newest first
                self.assertTrue(pg.locator("video").first.get_attribute("poster").startswith("/api/poster"))
                self.assertIn("?v=", pg.locator(".take img").first.get_attribute("src"))
                pg.select_option("#tkKind", "image")
                self.assertEqual(pg.locator(".grp").count(), 1); self.assertIn("1 of 2", pg.inner_text(".tcount"))
                pg.select_option("#tkKind", "all"); pg.select_option("#tkSort", "film")
                self.assertTrue(pg.locator(".grp h3").first.inner_text().startswith("m1c"))
                pg.click("#takesSeen")
                self.assertEqual(pg.locator(".newb").count(), 0)
                pg.reload(); pg.wait_for_selector("#takesBtn:not([hidden])")
                self.assertNotIn("new", pg.inner_text("#takesBtn"))                          # seen is remembered
                pg.click("#takesBtn"); self.assertEqual(pg.input_value("#tkSort"), "film")    # and so is the sort
                # a comment, then an agent picks it up: the card says so while the note stays open
                pg.locator(".take").first.locator("textarea").fill("hand truck floats")
                pg.locator(".take").first.locator("textarea").press("Enter")
                pg.wait_for_selector(".take .tnote")
                nid = json.loads((film / "notes.json").read_text())["notes"][-1]["id"]
                preview.ack_note(film, nid, "redrawing as seed 5")
                pg.wait_for_selector(".take .tnote.prog .tans", timeout=8000)
                self.assertEqual(pg.inner_text(".take .tnote.prog .tans"), "seen · redrawing as seed 5")
                b.close()
            srv.shutdown()
            self.assertEqual(json.loads((film / "notes.json").read_text())["notes"][-1]["status"], "open")

    def test_upscale_covers_every_take(self):
        # the script names one take; a pick of another needs its upscale too (timeline stopped on each pick, 2026-11-26)
        import json, longform
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            segs = json.loads((film / "script.json").read_text())["segments"]
            self.assertEqual(longform.upscale_list(film, segs), ["panels/m1c_s19.png", "panels/m1c_s7.png", "panels/solo.png"])

    def test_groups_states_picks_and_lock(self):
        import json, review_state
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            sc = json.loads((film / "script.json").read_text())
            g = review_state.take_groups(film, sc)
            self.assertEqual([(x["key"], [t["seed"] for t in x["takes"]], x["pick"]) for x in g], [("m1c", [7, 19], None)])
            st = {x["title"]: x["state"] for x in review_state.sections(film)}
            self.assertEqual(st, {"Cold open": "takes", "Month one": "ready"})
            self.assertEqual(review_state.sections(film, [{"t": 2.5, "status": "open"}])[1]["state"], "review")
            review_state.save_picks(film, {"m1c": 19})
            data, probs = dict(sc["segments"][0]["data"]), []
            review_state.apply_picks(film, data, review_state.load_picks(film), probs, "a")
            self.assertEqual((data["image"], probs), ("panels/m1c_s19.png", []))
            self.assertEqual(review_state.sections(film)[0]["state"], "ready")
            review_state.set_lock(film, "Cold open", True)
            self.assertEqual(review_state.sections(film)[0]["state"], "locked")
            review_state.save_picks(film, {"m1c": 7})                    # a change after his lock shows
            self.assertTrue(review_state.sections(film)[0].get("stale"))

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_note_marker_click_goes_there_and_opens_it(self):
        # owner, 2026-11-28: "clicking on tagged moments in the timeline should take you to that point in the timeline
        # + open the associated comment(s)"
        import json, threading, preview
        from http.server import ThreadingHTTPServer
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            (film / "notes.json").write_text(json.dumps({"notes": [
                {"id": 1, "t": 1.0, "text": "one", "status": "open"}, {"id": 2, "t": 1.01, "text": "same spot", "status": "open"},
                {"id": 3, "t": 3.2, "text": "later", "status": "open"}]}))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), preview.make_handler(film, None))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{srv.server_address[1]}"
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path=os.environ["MS_CHROMIUM"])
                for vp in ({"width": 1280, "height": 800}, {"width": 390, "height": 844}):
                    pg = b.new_page(viewport=vp, has_touch=vp["width"] < 800)
                    pg.goto(url); pg.wait_for_selector(".note")
                    pg.wait_for_function("DUR > 1.5")      # the film page has loaded: until then the bars span a 1 s stand-in
                    box = pg.locator("#timeline").bounding_box()
                    x = box["x"] + box["width"] * 3.2 / 4.0
                    pg.mouse.click(x + 4, box["y"] + 80)                    # beside the marker, in its row
                    self.assertAlmostEqual(pg.evaluate("t"), 3.2, places=3)
                    self.assertEqual(pg.eval_on_selector_all(".note.sel", "es => es.map(e => +e.dataset.id)"), [3])
                    self.assertTrue(pg.locator('.note[data-id="3"]').is_visible())
                    pg.mouse.click(box["x"] + box["width"] * 1.0 / 4.0, box["y"] + 90)   # two notes on one spot: both open
                    self.assertAlmostEqual(pg.evaluate("t"), 1.0, places=3)
                    self.assertEqual(sorted(pg.eval_on_selector_all(".note.sel", "es => es.map(e => +e.dataset.id)")), [1, 2])
                    pg.mouse.click(box["x"] + box["width"] * 0.6, box["y"] + 20)        # the bars still scrub
                    self.assertAlmostEqual(pg.evaluate("t"), 2.4, delta=0.05)
                    pg.wait_for_function("document.querySelectorAll('.note.sel').length === 0", timeout=3000)   # and leaving lets go
                    pg.close()
                b.close()
            srv.shutdown()

    #
    @unittest.skipUnless(os.environ.get("MS_CHROMIUM"), "needs a browser (MS_CHROMIUM)")
    def test_dashboard_clicks_and_lan_key(self):
        import json, threading, urllib.request, urllib.error, preview
        from http.server import ThreadingHTTPServer
        from playwright.sync_api import sync_playwright
        import gate
        with tempfile.TemporaryDirectory() as d:
            film = self.film(d)
            takes = [t for g in preview.review(film)["groups"] for t in g["takes"]]
            self.assertTrue(takes and all(t["gate"] == "unchecked" for t in takes))      # new takes wait for the check
            for t in takes:
                gate.record(film, t["path"], "Does it answer the note?", True)
            self.assertTrue(all(t["gate"] == "pass" for g in preview.review(film)["groups"] for t in g["takes"]))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), preview.make_handler(film, "sekret"))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{srv.server_address[1]}"
            with self.assertRaises(urllib.error.HTTPError) as e:          # no key, no film
                urllib.request.urlopen(url + "/api/review")
            self.assertEqual(e.exception.code, 403)
            self.assertNotIn("sekret", str(e.exception.headers))
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path=os.environ["MS_CHROMIUM"])
                pg = b.new_page(viewport={"width": 1280, "height": 800})
                pg.goto(url + "/?k=sekret")
                pg.wait_for_selector("#takesBtn:not([hidden])")
                self.assertIn("1 to pick", pg.inner_text("#takesBtn"))
                pg.click("#takesBtn")
                pg.locator(".take").nth(1).locator("button.use").click()
                pg.wait_for_function("document.querySelector('#takesBtn').textContent.includes('all picked')")
                self.assertEqual(json.loads((film / "picks.json").read_text()), {"m1c": 19})
                # a comment on the second take, typed in its card while the view polls and rebuilds
                box = pg.locator(".take").nth(1).locator("textarea")
                box.click(); box.type("the hand truck is floating")
                pg.evaluate("window.__mark = document.querySelector('.take')")   # the view as built now
                urllib.request.urlopen(urllib.request.Request(url + "/api/notes?k=sekret", data=json.dumps({"t": 0.5, "text": "elsewhere"}).encode(),
                                                              headers={"Content-Type": "application/json"}))
                pg.wait_for_function("document.querySelector('.take') !== window.__mark", timeout=8000)   # rebuilt by the poll
                ta = pg.locator(".take").nth(1).locator("textarea")
                self.assertEqual(ta.input_value(), "the hand truck is floating")
                self.assertTrue(ta.evaluate("el => el === document.activeElement"))
                pg.locator(".take").nth(1).locator("textarea").press("Enter")
                pg.wait_for_selector(".take .tnote")
                note = json.loads((film / "notes.json").read_text())["notes"][-1]
                self.assertEqual((note["take"]["label"], note["take"]["seed"], note["still"]), ("m1c · take 2", 19, "panels/m1c_s19.png"))
                self.assertIn("m1c · take 2", pg.inner_text("#notes"))
                pg.click("#takesClose")
                pg.wait_for_selector("#lockBtn")
                pg.click("#lockBtn")
                pg.wait_for_function("document.querySelector('#section .st').textContent.includes('locked')")
                self.assertIn("Cold open", json.loads((film / "review" / "state.json").read_text())["locked"])
                b.close()
            req = urllib.request.Request(url + "/api/notes?k=sekret", data=json.dumps({"text": "x", "take": {"key": "m1c", "seed": 3}}).encode(),
                                         headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:          # a seed the group doesn't have
                urllib.request.urlopen(req)
            self.assertEqual(e.exception.code, 400)
            srv.shutdown()
            import contextlib, io
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                preview.list_notes(film)
            self.assertIn("on m1c · take 2 (seed 19", out.getvalue())          # agents read which take it is


class BeatLandings(unittest.TestCase):
    """cuecheck: beats timed on the finished video (render-layer test, 2026-11-28)."""

    def film(self, d, box_at, cue_at, sound_delay_ms=0):
        # a grey 4 s film where a white box appears at each time in box_at; timeline cues sit at cue_at
        f = Path(d, "f"); (f / "out").mkdir(parents=True)
        draw = ",".join(f"drawbox=x={40 + 300 * k}:y=40:w=200:h=160:color=white:t=fill:enable='gte(t,{t})'" for k, t in enumerate(box_at))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=30:d=4",
                        "-vf", draw, "-pix_fmt", "yuv420p", str(f / "out" / "silent.mp4")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=4:r=48000:seed=7",
                        str(f / "out" / "mix.wav")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f / "out" / "silent.mp4"), "-i", str(f / "out" / "mix.wav"),
                        "-af", f"adelay={sound_delay_ms}", "-c:v", "copy", "-shortest", str(f / "out" / "f.mp4")], check=True)
        tl = {"duration": 4, "segments": [{"id": "a", "type": "panel", "t0": 0, "t1": 4}],
              "cues": [{"seg": "a", "at": f"w{k}", "t": t} for k, t in enumerate(cue_at)]}
        (f / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";")
        return f

    def test_on_time_late_and_sound(self):
        import cuecheck
        with tempfile.TemporaryDirectory() as d:
            lines, probs = cuecheck.run(self.film(d, [1.0, 2.5], [1.0, 2.5]))
            self.assertEqual(probs, [], lines)
            self.assertIn("2 measured", lines[0])
        with tempfile.TemporaryDirectory() as d:
            lines, probs = cuecheck.run(self.film(d, [1.4, 2.5], [1.0, 2.5]))        # the first box lands 0.4 s late
            self.assertEqual(len(probs), 1, probs); self.assertIn("after its word", probs[0]); self.assertIn("\"w0\"", probs[0])
        with tempfile.TemporaryDirectory() as d:
            lines, probs = cuecheck.run(self.film(d, [1.0, 2.5], [1.0, 2.5], sound_delay_ms=120))
            self.assertEqual(len(probs), 1, probs); self.assertIn("sound is 120 ms late", probs[0])
        with tempfile.TemporaryDirectory() as d:                                       # nothing changes near a cue
            lines, probs = cuecheck.run(self.film(d, [1.0], [1.0, 3.0]))
            self.assertEqual(probs, []); self.assertIn("1 with no clear change", lines[0])

    def test_small_first_mark_and_motion_on_twos(self):
        # Survive Year 1 cel: a chart's start dot on the word then the line drawing 0.3 s later was called 257 ms late,
        # and lettering on its word in a scene moving on twos was called 312 ms early
        import cuecheck
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "f"); (f / "out").mkdir(parents=True)
            vf = ",".join([
                "drawbox=x=0:y=0:w=640:h=60:color=white:t=fill:enable='lt(mod(n\\,4)\\,2)'",        # motion on twos, all along
                "drawbox=x=300:y=200:w=10:h=10:color=black:t=fill:enable='gte(t,1.0)'",           # the dot, on the word at 1.0
                "drawbox=x=100:y=150:w=400:h=4:color=black:t=fill:enable='gte(t,1.3)'",           # the line, longer, 0.3 s on
                "drawbox=x=40:y=300:w=14:h=14:color=black:t=fill:enable='gte(t,2.6)'"])          # a small mark on 2.6
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=30:d=4", "-vf", vf,
                            "-pix_fmt", "yuv420p", str(f / "out" / "silent.mp4")], check=True)
            tl = {"duration": 4, "segments": [{"id": "a", "type": "panel", "t0": 0, "t1": 4}],
                  "cues": [{"seg": "a", "at": "people", "t": 1.0}, {"seg": "a", "at": "two", "t": 2.6}]}
            (f / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";")
            lines, probs = cuecheck.run(f)
            self.assertEqual(probs, [], lines)
            self.assertIn("2 measured", lines[0])

    def test_steady_motion_is_not_a_landing(self):
        # #199/#200 read every cue of the first cel film 0.3 s early: over hundreds of blocks of a moving scene, some
        # block always stepped past a fixed level at the window's first frame
        import cuecheck
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "f"); (f / "out").mkdir(parents=True)
            # a detailed still on a slow push-in, through the proxy's crf 23 veryfast: every block changes a little,
            # differently each frame, as the cel stills do
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "cellauto=s=1280x720:rule=30:rate=1", "-frames:v", "1",
                            str(Path(d, "still.png"))], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(Path(d, "still.png")), "-vf",
                            "gblur=sigma=1,zoompan=z='1+0.0015*on':d=1:s=640x360:fps=30:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2',"
                            "drawbox=x=280:y=150:w=60:h=40:color=white:t=fill:enable='gte(t,1.0)'", "-t", "4",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", str(f / "out" / "silent.mp4")], check=True)
            tl = {"duration": 4, "segments": [{"id": "a", "type": "panel", "t0": 0, "t1": 4}],
                  "cues": [{"seg": "a", "at": "mark", "t": 1.0}]}
            (f / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";")
            lines, probs = cuecheck.run(f)
            self.assertEqual(probs, [], lines); self.assertIn("1 measured", lines[0])

    def test_gradual_cues_are_counted_not_timed(self):
        # a chart line drawing from its word, or a map camera easing in, has no one landing frame (first cel film)
        import cuecheck, longform
        cues = []
        seg = {"id": "c", "t0": 0, "words": [["people", 1.0, 1.3], ["county", 2.0, 2.3], ["Portland", 3.0, 3.4]]}
        longform.resolve_cues({"series": [{"label": "a", "at": "people"}], "camera": [{"lon": 1, "at": "Portland"}],
                               "marks": [{"text": "x", "at": "county"}]}, seg["words"], seg, [], cues)
        self.assertEqual({c["at"]: c.get("kind") for c in cues}, {"people": "series", "Portland": "camera", "county": "marks"})
        tl = {"segments": [{"id": "c", "t0": 0}], "cues": cues}
        self.assertEqual([lab for _, lab in cuecheck.cues(tl)], ['"county" in c'])
        with tempfile.TemporaryDirectory() as d:
            f = self.film(d, [2.0], [2.0])
            tl = json.loads((f / "timeline.js").read_text().split("=", 1)[1].rstrip(";"))
            tl["cues"].append({"seg": "a", "at": "draw", "t": 3.0, "kind": "series"})
            (f / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";")
            lines, probs = cuecheck.run(f)
            self.assertEqual(probs, []); self.assertIn("1 camera move(s) and line draw(s) not timed here", lines[0])

    def test_change_on_the_next_cue_belongs_to_it(self):
        # a cut at 1.0 into the same picture, whose first mark lands on its first word at 1.4: the cut isn't late
        import cuecheck
        with tempfile.TemporaryDirectory() as d:
            f = self.film(d, [1.4], [1.4])
            tl = json.loads((f / "timeline.js").read_text().split("=", 1)[1].rstrip(";"))
            tl["segments"] = [{"id": "a", "type": "panel", "t0": 0, "t1": 1.0}, {"id": "b", "type": "panel", "t0": 1.0, "t1": 4}]
            (f / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";")
            lines, probs = cuecheck.run(f)
            self.assertEqual(probs, [], lines); self.assertIn("1 measured", lines[0])
        with tempfile.TemporaryDirectory() as d:                    # with no later cue, a late change is still late
            lines, probs = cuecheck.run(self.film(d, [1.4], [1.0]))
            self.assertEqual(len(probs), 1, probs)


class StillReviewRules(unittest.TestCase):
    """The owner's review of the first 85 ChatGPT stills (picture-truth.md, rule 12), as lint and prompt defaults."""
    def lint(self, p, shot="MED"):
        import panelqa
        return [w for _, ws in panelqa.lint([{"id": 1, "prompt": p, "shot": shot}], route="codex") for w in ws]

    def test_lint(self):
        self.assertIn("money", self.lint("A man counts cash at a folding table.")[0])
        self.assertTrue(self.lint("Close-up of his hands unlatching the door.", "CU"))
        self.assertFalse(self.lint("Waist-up from behind, his hands unlatching the door.", "CU"))
        self.assertTrue(self.lint("A porta-potty tipped on its side in the mud."))
        self.assertFalse(self.lint("A porta-potty tipped on its side, door shut and latched."))
        self.assertTrue(self.lint("The tank hidden under the floor."))
        self.assertFalse(self.lint("The tank hidden under the floor shows as a faint see-through outline."))
        # the open models' limits aren't the codex route's
        self.assertFalse(self.lint("A yard with no trucks. " + "word " * 120))

    ANAT = r"""
import os
st = os.environ["ANAT_STATE"]; n = int(open(st).read()) if os.path.exists(st) else 0
open(st, "w").write(str(n + 1)); print("Looking.\n" + os.environ["ANAT_SAYS"].split("|")[n])
"""

    def test_prompt_default(self):
        import codex_stills
        p = codex_stills.ask({"prompt": "A man at a gate."}, "ink.", True)
        self.assertIn(codex_stills.HANDS, p); self.assertIn("no impossible twist", p); self.assertNotIn("hands only", p)

    def test_anatomy_fail_rerolls_and_logs(self):
        import longform
        with tempfile.TemporaryDirectory() as d:
            Path(d, "anat.py").write_text(self.ANAT)
            shots = {"style": "ink.", "shots": [{"id": "a", "prompt": "A man counts cash."}, {"id": "b", "prompt": "An empty yard."}]}
            env = {"ANATOMY_CHECK_CMD": f"python3 {d}/anat.py {{path}}", "ANAT_STATE": f"{d}/an",
                   "ANAT_SAYS": "FAIL: head turned past the shoulder|PASS"}
            r = CodexEdit.run_it(self, d, "1536x1024 1536x1024 1536x1024", "", shots=shots, env_extra=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(Path(d, "n").read_text(), "3")              # a twice (one anatomy re-roll), b once
            self.assertEqual(Path(d, "an").read_text(), "2")             # b has no people: not judged
            log = [x.split("\t")[1:4] for x in Path(d, "out", "judge.tsv").read_text().splitlines()]
            self.assertEqual(log, [["a", "1", "FAIL"], ["a", "2", "PASS"]])
            self.assertEqual(longform.png_text(Path(d, "out", "a.png"))["motion-studio-anatomy"], "PASS")
            self.assertIn("a\tlint: money in the picture", Path(d, "out", "review.tsv").read_text())

    def test_anatomy_budget_and_last_try_keep(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "anat.py").write_text(self.ANAT)
            shots = {"style": "ink.", "shots": [{"id": "a", "prompt": "A man waves."}]}
            env = {"ANATOMY_CHECK_CMD": f"python3 {d}/anat.py {{path}}", "ANAT_STATE": f"{d}/an", "ANAT_SAYS": "FAIL: three hands|FAIL: bent knee"}
            r = CodexEdit.run_it(self, d, "1536x1024 1536x1024", "", "--anatomy-rerolls", "1", shots=shots, env_extra=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(Path(d, "n").read_text(), "2")              # the budget of 1 re-roll, then kept
            self.assertTrue(Path(d, "out", "a.png").exists())
            self.assertIn("a\tanatomy FAIL on its last try (bent knee)", Path(d, "out", "review.tsv").read_text())
            self.assertIn("\ta\t2\tKEPT\tbent knee", Path(d, "out", "judge.tsv").read_text())

    def test_colab_route_fix_moves_the_seed(self):
        import json
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            Path(d, "anat.py").write_text(self.ANAT); st = Path(d, "stills"); st.mkdir()
            for i in ("s1", "s2", "s3"):
                Image.new("RGB", (8, 8)).save(st / f"{i}.png")
            jobs = Path(d, "jobs.json")
            jobs.write_text(json.dumps([{"id": "s1", "prompt": "A woman lifts a lid.", "seed": 7},
                                        {"id": "s2", "prompt": "A truck at dawn.", "seed": 7},
                                        {"id": "s3", "prompt": "His hands on a hose.", "seed": 9}]))
            env = dict(os.environ, ANATOMY_CHECK_CMD=f"python3 {d}/anat.py {{path}}", ANAT_STATE=f"{d}/an", ANAT_SAYS="FAIL: fused fingers|PASS")
            r = subprocess.run(["python3", str(Path(__file__).with_name("anatomy.py")), str(st), "--jobs", str(jobs), "--fix"],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertFalse((st / "s1.png").exists()); self.assertTrue((st / "s3.png").exists())
            self.assertEqual([j["seed"] for j in json.loads(jobs.read_text())], [1007, 7, 9])
            self.assertEqual(Path(d, "an").read_text(), "2")              # the truck has no people

    def test_wan_clips_judged_on_their_last_frame(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            Path(d, "anat.py").write_text(self.ANAT); st = Path(d, "clips"); st.mkdir()
            for i in ("w1", "w2"):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x48:rate=16", "-frames:v", "8",
                                "-pix_fmt", "yuv420p", str(st / f"{i}.mp4")], check=True)
            jobs = Path(d, "jobs.json")
            jobs.write_text(json.dumps([{"id": "w1", "image": "a.png", "motion": "an empty yard", "seed": 1},
                                        {"id": "w2", "image": "a.png", "motion": "an empty yard", "seed": 2}]))
            env = dict(os.environ, ANATOMY_CLIP_CMD=f"python3 {d}/anat.py {{first}} {{path}}", ANAT_STATE=f"{d}/an",
                       ANAT_SAYS="FAIL: a face behind the fence|PASS")
            r = subprocess.run(["python3", str(Path(__file__).with_name("anatomy.py")), str(st), "--jobs", str(jobs), "--fix"],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertFalse((st / "w1.mp4").exists()); self.assertTrue((st / "w2.mp4").exists())
            self.assertTrue((st / ".judge" / "w2_last.png").exists())
            self.assertEqual([j["seed"] for j in json.loads(jobs.read_text())], [1001, 2])
            self.assertIn("a face behind the fence", (st / "judge.tsv").read_text())

    FAKE, JUDGE = CodexStills.FAKE, CodexStills.JUDGE
