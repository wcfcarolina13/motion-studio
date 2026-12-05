"""The studio preview: a localhost server for scrubbing, playing and annotating a film.

Serves preview.html at "/" (the Browser pane only accepts an origin), the film's folder tree under /w/,
and a small API:
  GET  /api/info            film name, the review snapshot shown (publish(): a frozen copy of the last whole cut, so edits
                            on disk never reach a loaded page), its film URL, sound URL (out/mix.wav when it is this cut's,
                            else out/narration.wav) and why
  GET  /api/state[?snap=]   newest source time, whether the files on disk are a whole cut ("ready") and why not, and the cut
                            (the page polls it and offers a reload; it never reloads by itself, so the owner can keep
                            watching and noting while a thread edits)
  GET  /api/mtime           newest mtime of the film's sources and mix (older pages)
  GET  /api/notes           notes.json
  POST /api/notes/<id>/done|open   the owner ticks a note done, or reopens it
  POST /api/notes           {"t": 12.3, "text": "hard cut here", "region"?: {"x","y","w","h"} in film pixels}
                            -> appends an open note, then saves a still of that exact frame (the region circled on it)
                            to review/notes/note-<id>.png in the background and records it as the note's "still"
                            With "take": {"key": "m0c", "seed": 2} the note is on that take (from the takes view): its t is the
                            shot's start, its still is the take's own file, and it carries take {key, seed, n, kind, path, label}
  GET  /api/poster?p=<clip>  a clip take's first frame as a JPEG (made once, kept in review/posters/)
  GET  /api/review          a long-form film's take groups (review_state.take_groups) and section states
  POST /api/picks           {"key": "m1c", "seed": 7 | null}: the owner's pick among a shot's takes, saved to picks.json
  POST /api/lock            {"title": "<chapter>", "locked": true | false}: the owner locks a section (review/state.json)
Picks and locks are the owner's clicks; agents never post them (review_state.py).
With --lan the server listens on the local network (for the owner's phone on home wifi) and every request needs the
link's key (?k=..., then a cookie), since anyone on that network could otherwise read and write the film.
Files are served with byte ranges, so the audio element can seek (python's http.server cannot).
"""
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
WATCH = ("*.html", "*.js", "*.css", "*.json", "*.svg", "*.png", "*.jpg")


LOCK = threading.Lock()       # notes.json is written by request threads and still threads



REMIX = {"running": False, "why": None, "for": None}      # the dashboard's own rebuild of a stale mix (one at a time)


def _remix(film, why):
    try:
        import longform
        state, err = longform.remix_if_stale(film, log=lambda *_: None)
        REMIX["why"] = None if state in ("fresh", "rebuilt") else err
    except BaseException as e:
        REMIX["why"] = f"rebuilding the mix failed ({str(e)[:200]})"
    finally:
        REMIX["running"] = False


def start_remix(film, why):
    """Rebuild a stale mix in the background with its last options (longform.remix_if_stale), once per stale state: the
    owner should never have to run `mix` by hand to hear this cut (2026-12-04). True while it runs."""
    if REMIX["running"]:
        return True
    if REMIX["for"] == why:                 # this stale state was tried already and failed or needs a hand: don't loop
        return False
    import longform
    _, block = longform.remix_blocker(film, why)
    if block:                               # no recorded options (an older mix) or a Short: say what to run instead
        REMIX.update(why=block, **{"for": why})
        return False
    REMIX.update(running=True, why=None, **{"for": why})
    threading.Thread(target=_remix, args=(film, why), daemon=True).start()
    return True


SNAP_KEEP = 3            # snapshots kept besides any a page has polled in the last SNAP_HELD seconds
SNAP_HELD = 120
SNAP_COPY = 2 << 20      # files up to this size are copied; larger ones (stills, clips, sound) are hard-linked
SNAP_LOCK = threading.Lock()
SEEN = {}                # snapshot folder name -> last time a page said it was showing it (/api/state?snap=)


def snap_dirs(film):
    """This film's review snapshots, oldest first."""
    pat = re.compile(re.escape(f".{film.name}-review-") + r"(\d+)$")
    found = [(int(m.group(1)), p) for p in film.parent.iterdir() if (m := pat.match(p.name)) and p.is_dir()]
    return [p for _, p in sorted(found)]


def _snap_files(film):
    """(relative path, stat) of everything a cut's page can load: the film folder minus review/, notes.json, dotfiles and
    out/'s subfolders (parts, scale, share: render and check output nothing in film.html reads)."""
    out = []
    for dp, dns, fns in os.walk(film):
        d = Path(dp)
        rel = d.relative_to(film)
        dns[:] = sorted(n for n in dns if not n.startswith(".") and not (rel == Path(".") and n == "review")
                        and rel != Path("out") and n != "__pycache__")
        for n in sorted(fns):
            if n.startswith(".") or (rel == Path(".") and n == "notes.json"):
                continue
            st = (d / n).stat()
            out.append((str(rel / n), st))
    return out


def _fingerprint(files):
    import hashlib
    h = hashlib.sha1()
    for rel, st in files:
        h.update(f"{rel}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def publish(film, force=False):
    """The review copy the page shows: a sibling folder .<film>-review-<n> holding this cut's files, so a thread editing
    the film can't change what the owner is watching (2026-12-05: "I can't use the dashboard when you're working").
    It sits beside the film so the page's ../ links (the engine's kit.js, three.min.js) resolve as they do for the film.
    Small files are copied; larger ones are hard-linked, which holds because every engine write of a still, clip or
    sound is a temp file swapped in by rename (atomicfile.py, codex_stills), so the link keeps the old bytes.
    Returns the newest snapshot when the disk matches it, or when the disk is mid-edit (state() not ready), so a page
    opened during an edit gets the last whole cut; a new one is made only from a whole cut (or when there is none yet,
    or with force). Old snapshots go once SNAP_KEEP newer ones exist and no page has polled them for SNAP_HELD s."""
    import shutil
    with SNAP_LOCK:
        snaps = snap_dirs(film)
        files = _snap_files(film)
        fp = _fingerprint(files)
        last = snaps[-1] if snaps else None
        if last is not None:
            try:
                if json.loads((last / ".snapshot.json").read_text()).get("fingerprint") == fp:
                    return last
            except (OSError, ValueError):
                pass
            if not force and not state(film, remix=False)["ready"]:
                return last
        n = 1 + max((int(p.name.rsplit("-", 1)[1]) for p in snaps), default=0)
        dst = film.parent / f".{film.name}-review-{n}"
        tmp = film.parent / f".{film.name}-review-{n}.part"
        shutil.rmtree(tmp, ignore_errors=True)
        for rel, st in files:
            src, to = film / rel, tmp / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            try:
                if st.st_size > SNAP_COPY:
                    os.link(src, to)
                else:
                    shutil.copy2(src, to)
            except FileNotFoundError:          # deleted mid-walk: the cut simply doesn't have it
                continue
            except OSError:
                shutil.copy2(src, to)
        (tmp / ".snapshot.json").write_text(json.dumps({"fingerprint": fp, "cut": cut_of(film),
                                                       "made": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
        os.replace(tmp, dst)
        shutil.rmtree(film / "review" / "dash", ignore_errors=True)     # the per-file sound copies this replaced
        now = time.time()
        olds = snap_dirs(film)[:-SNAP_KEEP]
        for p in olds:
            if now - SEEN.get(p.name, 0) > SNAP_HELD:
                shutil.rmtree(p, ignore_errors=True)
                SEEN.pop(p.name, None)
        return dst


def snapshot_of(film, name):
    """The snapshot folder a page names, if it is one of this film's and still there."""
    if not name:
        return None
    return next((p for p in snap_dirs(film) if p.name == name), None)


def info(film):
    """/api/info: the snapshot to show, its film page and sound, and its cut."""
    snap = publish(film)
    base = f"/w/{snap.name}/"
    SEEN[snap.name] = time.time()
    return dict({"film": film.name, "snap": snap.name, "version": version_of(film, snap.name), "url": base + "film.html",
                 "cut": cut_of(snap)}, **sound(film, base, snap))


def cut_of(film):
    """The cut timeline.js holds now: its script hash and length (notes record which cut they were written on)."""
    try:
        import longform
        tl = longform.load_timeline(film)
        return {"sha": tl.get("script_sha"), "duration": tl.get("duration")}
    except Exception:
        return {"sha": None, "duration": None}


def state(film, remix=True):
    """For the page's poll: the newest source time, and whether what is on disk now is a whole cut a reload can show
    (timeline.js matches script.json, and the mix is this cut's or there is none, and no rebuild is running). While a
    thread is mid-edit the page keeps the cut it has and says a new one is being made."""
    files = [p for pat in WATCH for p in film.glob(pat) if p.name != "notes.json"] + \
            [film / "out" / n for n in ("mix.wav", "mix.json", "narration.wav")]
    mtime = max((p.stat().st_mtime for p in files if p.exists()), default=0)
    why = None
    try:
        import longform
        why = longform.stale_timeline(film) or (longform.stale_mix(film) if not REMIX["running"] else "the sound is being rebuilt")
    except Exception as e:
        why = f"the film can't be read right now ({str(e)[:100]})"
    if remix and why and not REMIX["running"] and "mix" in why:
        sound(film, "")                     # a stale mix: start its rebuild (sound() does, once per stale state)
    return {"mtime": mtime, "ready": not why, "why": why, "cut": cut_of(film)}


def sound(film, base, src=None):
    """What the dashboard plays under the picture: out/mix.wav when it is this cut's sound, else out/narration.wav (the
    voice alone, which timeline makes with the cut) and the reason, which the page shows in a red bar. 2026-11-28: the
    dashboard served a Nov 25 mix under a Nov 27 cut for weeks, and every sync complaint came from that. src is the
    snapshot the page shows (publish()); its files are what is checked and served, and a stale mix is rebuilt in the
    live film, where the next snapshot picks it up."""
    src = src or film
    mix, narr = src / "out" / "mix.wav", src / "out" / "narration.wav"
    why = None
    if mix.exists():
        try:
            import longform
            why = longform.stale_mix(src)
        except Exception as e:                       # can't tell: say so rather than play it as if it were current
            why = f"could not check out/mix.wav ({str(e)[:120]})"
        if not why:
            return {"mix": base + "out/mix.wav", "mix_stale": None}
        live = longform.stale_mix(film) if src != film and not why.startswith("could not check") else why
        if live and not live.startswith("could not check") and start_remix(film, live):
            why = "rebuilding this cut's sound now (" + why + ")"
        elif REMIX["why"]:
            why = REMIX["why"]
    if narr.exists():
        return {"mix": base + "out/narration.wav", "mix_stale": (why + ": playing the voice alone (out/narration.wav)") if why else None}
    return {"mix": None, "mix_stale": (why + ": nothing played") if why else None}


def notes_path(film):
    return film / "notes.json"


def load_notes(film):
    p = notes_path(film)
    return json.loads(p.read_text()) if p.exists() else {"notes": []}


def save_notes(film, data):
    notes_path(film).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _update_note(film, note_id, **fields):
    with LOCK:
        data = load_notes(film)
        for n in data["notes"]:
            if n["id"] == note_id:
                n.update(fields)
        save_notes(film, data)


# The circle is drawn into the film's own page before the shot, so the still is the rendered frame, pixel for pixel,
# with the owner's mark on it (no image library needed).
MARK = """r => {
    const st = document.getElementById('stage');
    if (getComputedStyle(st).position === 'static') st.style.position = 'relative';
    const d = document.createElement('div');
    const pad = 6;
    Object.assign(d.style, { position: 'absolute', left: (r.x - pad) + 'px', top: (r.y - pad) + 'px',
        width: (r.w + 2 * pad) + 'px', height: (r.h + 2 * pad) + 'px', borderRadius: '50%', boxSizing: 'border-box',
        border: '6px solid #ff5a1f', boxShadow: '0 0 0 3px rgba(0,0,0,.65), inset 0 0 0 3px rgba(0,0,0,.65)',
        zIndex: 2147483647, pointerEvents: 'none' });
    st.appendChild(d);
}"""


def take_still(film: Path, note_id: int, t: float, region=None, src=None):
    """Save note <id>'s frame as review/notes/note-<id>.png, with its region circled, drawn from src (the snapshot the
    owner was watching when he wrote it) so it shows what he saw, not the cut a thread has on disk since. Runs in a
    background thread."""
    try:
        import render
        out = film / "review" / "notes" / f"note-{note_id}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        with render.Film(src if src and src.is_dir() else film) as f:
            f.seek(t)
            if region:
                f.page.evaluate(MARK, region)
            out.write_bytes(f.page.locator("#stage").screenshot(type="png", animations="disabled"))
        _update_note(film, note_id, still=str(out.relative_to(film)))
    except BaseException as e:      # SystemExit from render included: the note stands without a picture
        _update_note(film, note_id, still_error=str(e)[:300])


def _region(body):
    r = body.get("region")
    if not isinstance(r, dict):
        return None
    try:
        r = {k: round(float(r[k])) for k in ("x", "y", "w", "h")}
    except (KeyError, TypeError, ValueError):
        return None
    return r if r["w"] >= 4 and r["h"] >= 4 else None


def review(film: Path):
    """Take groups and section states for the dashboard ({} parts for a film that isn't long-form)."""
    import review_state
    try:
        script = json.loads((film / "script.json").read_text())
    except (OSError, ValueError):
        return {"groups": [], "sections": []}
    try:
        tl = json.loads((film / "timeline.js").read_text().split("=", 1)[1].rstrip().rstrip(";"))
    except (OSError, ValueError, IndexError):
        tl = None
    import gate
    notes = load_notes(film)["notes"]
    groups = review_state.take_groups(film, script, tl)
    gates = gate.load(film)
    for g in groups:
        for t in g["takes"]:    # rule 16.4: a new take reaches him only once it has passed the full-size check
            t["gate"] = gate.status(film, t["path"], t.get("mtime"), gates)
        # for the takes view's filters and its "last updated" sort: open comments on the group's takes, and the newest of
        # its take files and its comments
        mine = [n for n in notes if (n.get("take") or {}).get("key") == g["key"]]
        g["open_notes"] = sum(n["status"] == "open" for n in mine)
        g["updated"] = max([t["mtime"] for t in g["takes"]] + [_note_time(n) for n in mine] or [0])
    return {"groups": groups, "sections": review_state.sections(film, notes)}


def _note_time(n):
    try:
        return time.mktime(time.strptime(n.get("created", ""), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return 0


POSTERS = "review/posters"


def poster(film: Path, rel: str):
    """A clip take's first frame as a JPEG (review/posters/), made once per clip version: a <video> shows black until it
    plays, so the takes view gives every clip this as its poster."""
    src = (film / rel).resolve()
    if film.resolve() not in src.parents or src.suffix.lower() not in (".mp4", ".mov", ".webm") or not src.is_file():
        return None
    import hashlib
    st = src.stat()
    out = film / POSTERS / (hashlib.sha1(f"{rel}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16] + ".jpg")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part.jpg")
        import subprocess as sp
        r = sp.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "4", str(tmp)],
                   capture_output=True)
        if r.returncode or not tmp.exists():
            return None
        tmp.replace(out)
    return out


def make_handler(film: Path, key=None):
    root = film.parent            # films may reference siblings (e.g. ../sources/), so serve the parent tree

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _allowed(self):
            """With a key (--lan), a request carries it in ?k= (the link) or the cookie set from it."""
            if not key:
                return True
            q = re.search(r"[?&]k=([^&]+)", self.path)
            c = re.search(r"(?:^|;\s*)msk=([^;]+)", self.headers.get("Cookie", ""))
            ok = (q and secrets.compare_digest(q.group(1), key)) or (c and secrets.compare_digest(c.group(1), key))
            self._ok = bool(ok)
            if not ok:
                self.send_error(403, "open the link with its key")
            return bool(ok)

        def end_headers(self):
            if key and getattr(self, "_ok", False):      # the cookie only ever goes to a request that already had the key
                self.send_header("Set-Cookie", f"msk={key}; Path=/; SameSite=Strict; HttpOnly")
            super().end_headers()

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path: Path):
            if not path.is_file():
                return self.send_error(404)
            size = path.stat().st_size
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = size - int(m.group(2))
                end = min(end, size - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with open(path, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):   # the browser dropped a video load it no longer needs
                        return
                    left -= len(chunk)

        def do_GET(self):
            if not self._allowed():
                return
            path = self.path.split("?")[0]
            if path == "/":
                return self._file(HERE / "preview.html")
            if path == "/api/info":
                return self._json(info(film))
            if path == "/api/state":
                from urllib.parse import parse_qs, urlparse
                held = (parse_qs(urlparse(self.path).query).get("snap") or [""])[0]
                if snapshot_of(film, held):        # a page still shows it: keep it on disk
                    SEEN[held] = time.time()
                return self._json(state(film))
            if path == "/api/mtime":
                files = [p for pat in WATCH for p in film.glob(pat) if p.name != "notes.json"] + [film / "out" / n for n in ("mix.wav", "mix.json", "narration.wav")]   # notes must not reload the film
                return self._json({"mtime": max((p.stat().st_mtime for p in files if p.exists()), default=0)})
            if path == "/api/notes":
                return self._json(load_notes(film))
            if path == "/api/review":
                return self._json(review(film))
            if path == "/api/poster":
                from urllib.parse import parse_qs, urlparse
                rel = (parse_qs(urlparse(self.path).query).get("p") or [""])[0]
                out = poster(film, rel)
                return self._file(out) if out else self.send_error(404)
            if path.startswith("/w/"):
                target = (root / path[3:]).resolve()
                if root.resolve() not in target.parents and target != root.resolve():
                    return self.send_error(403)
                return self._file(target)
            self.send_error(404)

        def do_POST(self):
            if not self._allowed():
                return
            self.path = self.path.split("?")[0]
            if self.path in ("/api/picks", "/api/lock"):
                import review_state
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                with LOCK:
                    if self.path == "/api/picks":
                        k = str(body.get("key", ""))
                        groups = {g["key"]: g for g in review(film)["groups"]}
                        if k not in groups:
                            return self._json({"error": f"no take group {k!r}"}, 404)
                        picks = review_state.load_picks(film)
                        if body.get("seed") is None:
                            picks.pop(k, None)
                        elif int(body["seed"]) in [x["seed"] for x in groups[k]["takes"]]:
                            picks[k] = int(body["seed"])
                        else:
                            return self._json({"error": f"{k} has no take with seed {body['seed']}"}, 400)
                        review_state.save_picks(film, picks)
                        return self._json({"key": k, "pick": picks.get(k)})
                    try:
                        st = review_state.set_lock(film, str(body.get("title", "")), bool(body.get("locked")), load_notes(film)["notes"])
                    except KeyError:
                        return self._json({"error": "no such section"}, 404)
                    return self._json(st)
            m = re.fullmatch(r"/api/notes/(\d+)/(done|open)", self.path)
            if m:                       # the owner ticks a note done (or reopens it) from the page
                nid, status = int(m.group(1)), m.group(2)
                with LOCK:
                    data = load_notes(film)
                    for n in data["notes"]:
                        if n["id"] == nid:
                            n["status"] = status
                            if status == "done":
                                n["resolved"], n["closed_by"] = time.strftime("%Y-%m-%d %H:%M:%S"), "owner"
                            else:
                                for k in ("closed_by", "resolved", "reply", "ack"):
                                    n.pop(k, None)
                            save_notes(film, data)
                            return self._json(n)
                return self._json({"error": f"no note #{nid}"}, 404)
            if self.path != "/api/notes":
                return self.send_error(404)
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = str(body.get("text", "")).strip()
            if not text:
                return self._json({"error": "empty note"}, 400)
            region = _region(body)
            take = None
            if body.get("take"):        # a note on one take in the takes view: pinned to that take, not to the playhead
                take = take_ref(film, body["take"])
                if isinstance(take, str):
                    return self._json({"error": take}, 400)
            with LOCK:
                data = load_notes(film)
                note = {"id": 1 + max((n["id"] for n in data["notes"]), default=0), "t": round(float(body.get("t", 0)), 3),
                        "where": body.get("where", ""), "text": text, "status": "open", "created": time.strftime("%Y-%m-%d %H:%M:%S")}
                if isinstance(body.get("cut"), dict):   # the cut he was watching, which may be older than the one on disk
                    note["cut"] = {k: body["cut"].get(k) for k in ("sha", "duration")}
                    if note["cut"].get("sha") != cut_of(film).get("sha"):
                        note["older_cut"] = True      # its t and still are from an earlier cut: match by what he describes
                if take:
                    # the take's own file is its still: the rendered frame shows whichever take the film is built with
                    note.update(t=take.pop("t"), where=take.pop("where"), still=take["path"], take=take)
                elif region:
                    note["region"] = region
                data["notes"].append(note)
                save_notes(film, data)
            if not take:
                src = snapshot_of(film, str(body.get("snap") or ""))
                threading.Thread(target=take_still, args=(film, note["id"], note["t"], region, src), daemon=True).start()
            return self._json(note)

    return Handler


class Server(ThreadingHTTPServer):
    """The stdlib default listen backlog is 5. A film page asks for a dozen scripts and stills at once, and over Wi-Fi
    macOS resets every connection past the backlog, so a phone got a black page (three.min.js, set3d.js and
    timeline.js never loaded). Loopback hides it. Measured on the owner's Mac over the LAN IP, 30 parallel fetches:
    25 reset at 5, 30 of 30 at 128 (2026-11-26)."""
    request_queue_size = 128


def _run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def lan_urls(port, key):
    """[(label, url)] a phone can open: the Tailscale IP when the Mac is on a tailnet, then the Bonjour name, then the
    Wi-Fi IP as a fallback.
    The Bonjour name is macOS's LocalHostName (`scutil --get LocalHostName`), which is not the computer name that
    gethostname() returns: http://Mac.local did not resolve on the owner's network (2026-11-26)."""
    out, q = [], f":{port}/?k={key}"
    # Tailscale first: a Wi-Fi that isolates clients (the owner's building, 2026-11-26) blocks phone to Mac, and the
    # tailnet gets through it. Its traffic is encrypted end to end, unlike the plain-HTTP Wi-Fi links below.
    ts = (_run("tailscale", "ip", "-4") or _run("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "ip", "-4")).split()
    if ts:
        out.append(("over Tailscale (works on any network)", f"http://{ts[0]}{q}"))
    name = _run("scutil", "--get", "LocalHostName") or socket.gethostname().split(".")[0]
    if name:
        out.append(("by name", f"http://{name}.local{q}"))
    ip = _run("ipconfig", "getifaddr", "en0") or _run("ipconfig", "getifaddr", "en1")
    if not ip:
        try:  # the address of the interface that routes outward; a UDP connect sends no packet
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
                u.connect(("192.0.2.1", 9)); ip = u.getsockname()[0]
        except OSError:
            ip = ""
    if ip and not ip.startswith("127."):
        out.append(("by IP, if the name does not open", f"http://{ip}{q}"))
    return out


def serve(film: Path, port: int = 4173, lan: bool = False):
    """localhost only by default. lan=True listens on every interface so a phone on the same wifi can open it, behind
    a random key in the link (kept in review/.lan-key so the link stays the same across restarts)."""
    key = None
    if lan:
        kp = film / "review" / ".lan-key"
        kp.parent.mkdir(parents=True, exist_ok=True)
        key = kp.read_text().strip() if kp.exists() else secrets.token_urlsafe(18)
        kp.write_text(key + "\n"); os.chmod(kp, 0o600)
    server = Server(("0.0.0.0" if lan else "127.0.0.1", port), make_handler(film, key))
    print(f"motion-studio preview for {film.name}: http://localhost:{port}" + (f"/?k={key}" if key else ""), flush=True)
    if lan:
        for label, url in lan_urls(port, key):
            print(f"on the home network (phone), {label}: {url}", flush=True)
    server.serve_forever()


def take_ref(film: Path, ref):
    """{"key", "seed"} from the takes view -> {key, seed, n, kind, path, label, t, where}, or an error string. n counts the
    group's takes from 1 in seed order, as the takes view shows them; label reads "m0c · take 2"."""
    groups = {g["key"]: g for g in review(film)["groups"]}
    key = str((ref or {}).get("key", ""))
    if key not in groups:
        return f"no take group {key!r}"
    g = groups[key]
    try:
        seed = int(ref.get("seed"))
    except (TypeError, ValueError):
        return "a take note needs a seed"
    seeds = [x["seed"] for x in g["takes"]]
    if seed not in seeds:
        return f"{key} has no take with seed {seed}"
    n = seeds.index(seed) + 1
    return {"key": key, "seed": seed, "n": n, "kind": g["kind"], "path": g["takes"][n - 1]["path"],
            "label": f"{g['shot']}{' clip' if key.endswith(':clip') else ''} · take {n}",
            "t": round(float(g["t0"] or 0), 3), "where": ", ".join(g["segments"])}


def list_notes(film: Path, show_all=False):
    notes = load_notes(film)["notes"]
    for n in notes:
        if show_all or n["status"] == "open":
            reply = f"  -> {n['reply']}" if n.get("reply") else ""
            tk = n.get("take")
            on = f" on {tk['label']} (seed {tk['seed']}, {tk['path']})" if tk else ""
            st = "in progress" if n["status"] == "open" and n.get("ack") else n["status"]
            ack = f"  [seen: {n['ack']['text']}]" if n.get("ack") and n["status"] == "open" else ""
            print(f"#{n['id']} [{st}] t={n['t']:.2f}s {n.get('where', '')}{on}: {n['text']}{ack}{reply}")
            if tk:
                print(f"     take: {film / tk['path']}")
            elif n.get("still"):
                r = n.get("region")
                print(f"     still: {film / n['still']}" + (f"  (circled x={r['x']} y={r['y']} w={r['w']} h={r['h']} px)" if r else ""))
            elif n.get("still_error"):
                print(f"     still failed: {n['still_error']}")
    if not any(n["status"] == "open" for n in notes):
        print("no open notes")


def ack_note(film: Path, note_id: int, text: str):
    """Mark an open note as being worked on, with a short reply ("seen · redrawing as seed 5"). It stays open, so it still
    counts against its section; the dashboard shows it as in progress. The owner read a take comment with no sign it had
    been picked up as ignored (2026-11-26)."""
    with LOCK:
        data = load_notes(film)
        for n in data["notes"]:
            if n["id"] == note_id:
                if n["status"] != "open":
                    raise SystemExit(f"note #{note_id} is {n['status']}; reopen it in the dashboard first")
                n["ack"] = {"text": text, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
                save_notes(film, data)
                return n
    raise SystemExit(f"no note #{note_id}")


def resolve_note(film: Path, note_id: int, reply: str):
    data = load_notes(film)
    for n in data["notes"]:
        if n["id"] == note_id:
            n["status"], n["reply"], n["resolved"] = "done", reply, time.strftime("%Y-%m-%d %H:%M:%S")
            save_notes(film, data)
            return n
    raise SystemExit(f"no note #{note_id}")


# ── releases: each cut the owner is sent is a version (v1, v2, ...) with a list of what changed, and every note it fixed
# is closed on the dashboard with a one-line reply in the same step, so "hide done" clears them. 2026-12-05 (federal
# episode): 22 notes fixed in earlier versions were still open, and he asked to "deal with the notes cleanly".

def versions_path(film):
    return film / "review" / "versions.json"


def load_versions(film):
    p = versions_path(film)
    return json.loads(p.read_text()) if p.exists() else {"versions": []}


def version_of(film, snap_name):
    """The version label of the snapshot a page shows, or None for a cut that was never released."""
    return next((v["version"] for v in reversed(load_versions(film)["versions"]) if v.get("snap") == snap_name), None)


def release_problems(notes, plan):
    """Why a release plan can't go out: every open note must be listed as fixed (closed now, with what changed) or
    kept (stays open, with why or what's next), so no note is left open by oversight; a fixed id must be a note."""
    fixed = {int(k): str(v).strip() for k, v in (plan.get("fixed") or {}).items()}
    kept = {int(k): str(v).strip() for k, v in (plan.get("kept") or {}).items()}
    ids = {n["id"]: n for n in notes}
    out = [f"note #{i} is in both fixed and kept" for i in sorted(set(fixed) & set(kept))]
    out += [f"no note #{i}" for i in sorted((set(fixed) | set(kept)) - set(ids))]
    out += [f"note #{i}: give a one-line reply" for i, r in {**fixed, **kept}.items() if not r]
    left = [n for n in notes if n["status"] == "open" and n["id"] not in fixed and n["id"] not in kept]
    out += [f"note #{n['id']} ({n['t']:.1f} s: {n['text'][:60]}) is open and not in the plan: list it as fixed or kept" for n in left]
    if not [c for c in plan.get("changes") or [] if str(c).strip()]:
        out.append("the plan has no \"changes\": the list of what changed that goes out with the version")
    return out


def release(film: Path, version: str, plan: dict):
    """Publish a version: a fresh snapshot of the whole cut on disk (publish), every fixed note closed with its reply,
    every kept note marked in progress with why, review/versions.json and review/notes-ledger.md written. Refuses,
    changing nothing, when the plan leaves an open note out, the version name is taken, or the disk isn't a whole cut."""
    if not re.fullmatch(r"v\d+[a-z]?", version):
        raise SystemExit(f"version {version!r}: write it as v1, v2, ... (v12b for a patch)")
    vers = load_versions(film)
    if any(v["version"] == version for v in vers["versions"]):
        raise SystemExit(f"{version} is already released; use the next number")
    with LOCK:
        data = load_notes(film)
        bad = release_problems(data["notes"], plan)
        if bad:
            raise SystemExit("release refused:\n  " + "\n  ".join(bad))
        st = state(film, remix=False)
        if not st["ready"]:
            raise SystemExit(f"release refused: the files on disk are not a whole cut ({st['why']})")
        snap = publish(film, force=True)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        fixed = {int(k): str(v).strip() for k, v in (plan.get("fixed") or {}).items()}
        kept = {int(k): str(v).strip() for k, v in (plan.get("kept") or {}).items()}
        for n in data["notes"]:
            if n["id"] in fixed and n["status"] == "open":
                n.update(status="done", reply=f"{version}: {fixed[n['id']]}", resolved=now, closed_by="release", closed_in=version)
                n.pop("ack", None)
            elif n["id"] in kept:
                n["ack"] = {"text": f"{version}: {kept[n['id']]}", "at": now, "version": version}
        save_notes(film, data)
    vers["versions"].append({"version": version, "snap": snap.name, "made": now, "cut": cut_of(snap),
                             "changes": [str(c).strip() for c in plan["changes"] if str(c).strip()],
                             "closed": sorted(fixed), "kept": sorted(kept)})
    versions_path(film).parent.mkdir(parents=True, exist_ok=True)
    versions_path(film).write_text(json.dumps(vers, indent=2, ensure_ascii=False) + "\n")
    write_ledger(film, data["notes"], vers["versions"])
    return vers["versions"][-1]


def write_ledger(film, notes, versions):
    """review/notes-ledger.md: one row per note, with where it stands and the version that closed it."""
    esc = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    rows = ["| # | t | note | status | closed in | reply |", "|---|---|---|---|---|---|"]
    for n in sorted(notes, key=lambda n: n["id"]):
        st = "in progress" if n["status"] == "open" and n.get("ack") else n["status"]
        reply = n.get("reply") or (n.get("ack") or {}).get("text", "")
        rows.append(f"| {n['id']} | {n['t']:.1f} | {esc(n['text'])} | {st} | {n.get('closed_in', '')} | {esc(reply)} |")
    head = [f"# Notes ledger: {film.name}", "", "Versions: " + (", ".join(f"{v['version']} ({v['made']})" for v in versions) or "none"), ""]
    (film / "review" / "notes-ledger.md").write_text("\n".join(head + rows) + "\n")


def audit_notes(film):
    """Open notes written before the last release that it neither closed nor marked kept: each one is a fix that went
    out unannounced or a note that was dropped. [] when every note is accounted for."""
    vers = load_versions(film)["versions"]
    if not vers:
        return []
    last = vers[-1]
    return [n for n in load_notes(film)["notes"] if n["status"] == "open" and n.get("created", "") <= last["made"]
            and (n.get("ack") or {}).get("version") != last["version"]]
