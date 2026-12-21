"""Is a Lumina sound a recording, or partly drawn in code? (references/sound.md, Lumina)

Lumina's game-audio recipes are TypeScript files that trim, filter and layer recordings. Some add layers a computer makes
(noise, tones, "contact" and "brush" hits), and those sound drawn. `classify` reads a recipe from the user's own copy of
Lumina and says which it is. It knows a short list of helpers that only play recordings; a recipe that uses anything else
is "unclassified", never guessed to be clean. Nothing of Lumina's is kept in this repo: its licence allows the sounds in a
film and forbids passing them on as a set, and this repo is public.

Trade-offs: it reads the text, it doesn't run it, so a recipe that filters a recording in a way it doesn't know is reported
as unclassified and needs a look; and it says nothing about how good a clip is, which is still decided by ear.
"""
import json
import re
from pathlib import Path

RECORDED, COMPUTER, UNKNOWN = "recorded", "computer-made", "unclassified"
# helpers that only play or name a recording, each read in Lumina v1.5.0. editorContact (mouse and key clicks) also filters
# and saturates a copy of the recording to bring out the case; no other source goes in
PLAYS = {"renderRecording", "perform", "scene", "editorContact", "sustain", "sceneCredits", "performanceCredits"}
SHAPES = {"biquad", "clamp", "dbToGain", "layer", "mix", "closeLoop"}                         # they filter, set levels or place
MAKES = {"noise", "tone", "modal", "punch", "atmosphere"}                                     # they make sound from nothing
EVENTS = ("contact", "brush", "grains", "tone", "motor")                                     # scene() events that aren't a clip


def classify(text):
    """(kind, why) for a recipe's source text: "recorded", "computer-made" or "unclassified"."""
    code = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", text, flags=re.S)
    names, other = set(), []
    for what, src in re.findall(r"^\s*import\s+(.*?)\s+from\s+['\"]([^'\"]+)['\"]", code, re.M | re.S):
        if what.startswith("type ") or "_recordings/" in src:
            continue
        group = re.search(r"\{(.*)\}", what, re.S)
        got = [n.strip() for n in (group.group(1).split(",") if group else [what]) if n.strip()]
        # `a as b` renames a helper, so the name below would no longer say what it does
        other += [n for n in got if " as " in n] + ([what] if not group else [])
        names |= {n for n in got if " as " not in n and not n.startswith("type ")}
    body = re.sub(r"^\s*import\s.*?from\s+['\"][^'\"]+['\"];?", "", code, flags=re.M | re.S)
    body = re.sub(r"\b(tags|id|name|category|collection|label)\s*:\s*(\[[^\]]*\]|'[^']*'|\"[^\"]*\")", "", body)      # words, not sound
    made = sorted(names & MAKES)
    if "scene" in names:
        made += [e for e in EVENTS if re.search(r"(['\"`])" + e + r"\1", body)]
    if made:
        return COMPUTER, "layers made by the computer: " + ", ".join(made)
    other += sorted(names - PLAYS - SHAPES)
    if other:
        return UNKNOWN, "uses a helper this check doesn't know: " + ", ".join(other)
    if re.search(r"Math\.(sin|cos|random)\b|\brandom\(\)", body):
        return UNKNOWN, "computes a wave or noise of its own"
    if not names & {"renderRecording", "perform", "scene", "editorContact", "sustain"}:
        return UNKNOWN, "plays no recording this check can see"
    if "scene" in names and not re.search(r"(['\"`])clip\1", body):
        return UNKNOWN, "its layers can't be read"
    return RECORDED, "recordings only (trimmed, filtered, layered)"


def is_lumina(m):
    return "lumina" in " ".join(str(m.get(k) or "") for k in ("source", "upstream", "licence")).lower()


def inspect(m, checkout=None):
    """What import-sfx records for a manifest entry from Lumina: {"recipe", "layers", "why", "recordings"}. `checkout` is
    the user's copy of Lumina. Only a "recorded" entry may be used: every recording credited and CC0, nothing drawn."""
    rid = m.get("recipe") or ""
    out = {"recipe": rid, "layers": UNKNOWN, "why": "", "recordings": m.get("recording") or []}
    if isinstance(out["recordings"], dict):
        out["recordings"] = [out["recordings"]]
    if not rid:
        return dict(out, why='its manifest entry has no "recipe"')
    if not checkout:
        return dict(out, why="no copy of Lumina to read the recipe from (--lumina <folder>)")
    root = Path(checkout).expanduser()
    try:
        sound = next((s for s in json.loads((root / "catalog.json").read_text())["sounds"] if s["id"] == rid), None)
        if sound is None:
            return dict(out, why=f"{rid} is not in Lumina's catalog.json")
        text = (root / sound["file"]).read_text()
    except (OSError, ValueError, KeyError) as e:
        return dict(out, why=f"its recipe can't be read ({type(e).__name__})")
    out["recordings"] = [r for r in [sound.get("recording"), *(sound.get("additionalRecordings") or [])] if r]
    out["layers"], out["why"] = classify(text)
    if out["layers"] == RECORDED:
        bad = [r for r in out["recordings"] if not str(r.get("license") or "").upper().startswith("CC0") or not r.get("url")]
        if bad or not out["recordings"]:
            out.update(layers=UNKNOWN, why="a recording isn't credited as CC0 with its source" if bad else "no recording is credited")
    return out


def warning(key, e):
    """One line for a catalogued clip that must not be used as it is, or None."""
    L = (e or {}).get("lumina")
    if not L or L["layers"] == RECORDED:
        return None
    return f"{key}: {L['layers']}, {L['why']}. Don't use it in a film; pick a recording-only recipe or a library clip (sound.md)"
