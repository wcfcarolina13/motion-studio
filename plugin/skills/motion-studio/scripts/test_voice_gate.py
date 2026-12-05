"""Tests for the paid-voice gate: python3 -m unittest test_voice_gate (from scripts/)."""
import unittest

import longform


class PaidVoiceGate(unittest.TestCase):
    def test_free_engines_pass(self):
        for e in ("kokoro", "human", "piper"):
            self.assertIsNone(longform.paid_voice_block({}, {"engine": e}))

    def test_paid_engine_waits_for_sign_off(self):
        self.assertIn("paid voice", longform.paid_voice_block({}, {"engine": "elevenlabs"}))
        self.assertIn("paid voice", longform.paid_voice_block({"animation_signed_off": {"by": "owner"}}, {"engine": "ElevenLabs"}))
        self.assertIsNone(longform.paid_voice_block({"animation_signed_off": {"by": "owner", "on": "2026-11-24"}}, {"engine": "elevenlabs"}))


class KokoroBlend(unittest.TestCase):
    """A channel's draft voice may be a weighted blend of Kokoro voices (kokoro_blend.py, 2026-12-05)."""
    def test_parse_and_normal(self):
        import kokoro_blend as k
        self.assertEqual(k.parse("am_michael"), [("am_michael", 1.0)])
        self.assertEqual(k.normal("bm_george:40+am_michael:60"), "am_michael:60+bm_george:40")
        self.assertEqual(k.normal("am_adam:50 + am_michael:50"), "am_adam:50+am_michael:50")
        for bad in ("am_michael:60+bm_george:30", "am_michael:60+am_michael:40", "michael:100+x:0", "am_michael:100+bm_george:0"):
            with self.assertRaises(ValueError):
                k.parse(bad)
        self.assertEqual(k.accents("am_michael:60+bm_george:40"), ["a", "b"])

    def test_pack_is_the_weighted_sum(self):
        import numpy as np
        import kokoro_blend as k
        packs = {"am_michael": np.full((3, 4), 2.0), "bm_george": np.full((3, 4), 10.0)}
        got = k.pack("am_michael:75+bm_george:25", packs.__getitem__)
        self.assertTrue(np.allclose(got, 4.0))

    def test_show_voice_from_config(self):
        import json, os, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            home = os.environ.get("HOME")
            os.environ["HOME"] = d
            try:
                with self.assertRaises(SystemExit) as e:
                    longform.voice_for({"show": "demo"}, {})
                self.assertIn("draft_voices", str(e.exception))
                (Path(d) / ".motion-studio.json").write_text(json.dumps(
                    {"draft_voices": {"demo": {"engine": "kokoro", "pack": "v1.0", "name": "bm_george:40+am_michael:60", "speed": 1.0}}}))
                self.assertEqual(longform.voice_for({"show": "demo"}, {})["name"], "am_michael:60+bm_george:40")
                self.assertEqual(longform.voice_for({"show": "demo", "voice": {"name": "af_heart"}}, {})["name"], "af_heart")
                self.assertEqual(longform.voice_for({}, {})["name"], "am_michael")            # no show: the stock default
            finally:
                os.environ["HOME"] = home


if __name__ == "__main__":
    unittest.main()
