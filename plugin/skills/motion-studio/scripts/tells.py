"""AI tells in text we show or say: a failing check, not a style note (owner, 2026-11-29).

  tells.py FILE [FILE ...]      (or - for stdin)   exit 1 and list every hit; exit 0 when clean

The tacked-on clause: a comma, then a past participle and "by", hanging a fact off a noun ("his own books, published by
Jobber"). The owner's point: models lean on the "[Noun], [past participle] by [Noun]" cadence to pack in one more fact, which
reads overly tidy and formulaic, and the fact is often encyclopedic filler a person would drop or say plainly ("books
he published through Jobber"). The same family is caught: ", which was published by", ", founded in 1998", ", a
company based in Ohio". Rewrite the sentence; don't just swap the verb.

English only. Used by `longform.py lines` (narration, before any voice), `longform.py check` (everything on screen and
said; it stops and render waits), and `youtube.py upload` (title, description, English localizations). A phrase that
must stay (a quotation, a proper name) is let through by listing it exactly in script.json "allow_tells" or with
youtube.py --allow-tell; each one is a decision, so name it in the review.
"""
import re
import sys

# past participles that take "by" in this cadence; regular ones end in -ed
_IRREGULAR = ("written built made run held led sold known done given taken shown seen drawn driven grown thrown chosen "
              "spoken stolen broken frozen bought brought caught taught thought found kept left lost meant paid put read "
              "said sent set shot spent struck told understood won begun overseen undertaken").split()
_PART = r"(?:\w+ed|" + "|".join(_IRREGULAR) + r")"
_ADV = r"(?:(?:also|later|first|originally|now|then|once|recently|largely|mostly|partly|jointly|privately|self)[- ]\s*)?"
_FOUND = r"(?:founded|established|launched|published|released|built|opened|created|formed|incorporated|based|headquartered|started|located|set up)"

RULES = [
    ("tacked-on participle", re.compile(r",\s+" + _ADV + r"(" + _PART + r")\s+by\s+\S+", re.I),
     'a fact hung off the noun with ", <verb>ed by"; say it plainly or drop it ("books he published through Jobber", or "his own books")'),
    ("tacked-on relative clause", re.compile(r",\s+(?:which|who|that)\s+(?:was|were|is|are|has been|had been|have been)\s+" + _PART + r"\s+by\b", re.I),
     'the same fact as ", which was <verb>ed by"; make it its own plain sentence or drop it'),
    ("encyclopedic modifier", re.compile(r",\s+" + _ADV + r"(?!based on\b)" + _FOUND + r"\s+(?:in|on|at|out of)\s+\S+", re.I),
     'an encyclopedia detail tacked on (", founded in 1998", ", based in Ohio"); keep it only if the point needs it, as its own words'),
    ("appositive filler", re.compile(r",\s+an?\s+(?:[\w-]+\s+){0,3}?" + r"(?:" + _FOUND[3:-1] + r"|owned|run|backed|funded)\s+(?:in|by|out of)\b", re.I),
     'an appositive that files the noun ("Jobber, a publisher based in Ohio"); cut it or say why it matters'),
]


def find(text, allow=()):
    """[(rule, matched text, why)] for every tell in text, skipping any hit inside a phrase listed in allow."""
    text = str(text or "")
    keep = [a.lower() for a in allow if a]
    hits = []
    for name, rx, why in RULES:
        for m in rx.finditer(text):
            seen = text[max(0, m.start() - 40):m.end() + 10].lower()
            if any(a in seen or m.group(0).lower().strip(", ") in a for a in keep):
                continue
            hits.append((name, m.group(0).strip(", "), why))
    return hits


def describe(where, text, allow=()):
    """Report lines for one piece of text, each naming where it is."""
    out = []
    for name, hit, why in find(text, allow):
        i = str(text).find(hit)
        ctx = str(text)[max(0, i - 50):i + len(hit) + 10].replace("\n", " ").strip()
        out.append(f'{where}: AI tell ({name}): "...{ctx}..." - {why}')
    return out


def main(argv):
    if not argv:
        print(__doc__); return 2
    bad = []
    for p in argv:
        text = sys.stdin.read() if p == "-" else open(p, encoding="utf-8").read()
        for n, line in enumerate(text.splitlines(), 1):
            bad += describe(f"{p}:{n}", line)
    for b in bad:
        print(b)
    print(f"tells: {len(bad)} hit(s)" if bad else "tells: clean")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
