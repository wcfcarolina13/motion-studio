#!/usr/bin/env python3
"""YouTube uploads for motion-studio films. Standard library only.

One-time setup (Google Cloud Console): enable "YouTube Data API v3", set the OAuth consent
screen to External + Testing with your Google account as a test user, create an OAuth client of
type "Desktop app", and save its JSON as ~/.motion-studio/youtube/client_secret.json (or set YT_SECRETS).

  youtube.py [--channel SLUG] <command> ...   one token per channel (several Brand Account channels, one OAuth client)

  youtube.py auth                       sign in on this machine (opens the browser, catches the redirect)
  youtube.py auth-url                   print a sign-in link to open anywhere; then:
  youtube.py exchange "<redirected URL>" paste the http://127.0.0.1... address the browser landed on
  youtube.py whoami                     the channel the token uploads to
  youtube.py upload FILE --title T [--description-file F] [--tags a,b] [--privacy private|unlisted|public]
                    [--category 27] [--thumbnail PNG] [--made-for-kids] [--synthetic]
                    [--language en] [--localizations titles.json]   {"es": {"title", "description"?}, "pt-BR": {...}}
                    [--pre-upload-check "CMD"] [--package DIR]   (or YT_PRE_UPLOAD_CHECK): CMD runs first, with DIR as its
                    last argument; a non-zero exit refuses the upload before any call to YouTube
  youtube.py set-privacy VIDEO_ID private|unlisted|public [--synthetic | --not-synthetic]
                    re-sends the AI disclosure every time (the channel's "synthetic" unless a flag says otherwise)
  youtube.py captions VIDEO_ID FILE.vtt [--language en] [--name English]   add a caption track (longform.py writes one)

Privacy defaults to private. Nothing here publishes publicly unless --privacy public is passed.
Tokens live next to the client secret: token.json, or token-<slug>.json with --channel (or YT_CHANNEL). Signing in
with --channel records which YouTube channel the token reaches in channels.json; every later command on that slug
checks the token still reaches it, so one show's video can't land on another show's channel. channels.json may also
hold, per slug: "disclosure" (a line appended word for word to the description and to every localized description,
so it reads the same in every language), "synthetic": true (declare altered or synthetic content on every upload;
off by default, since YouTube asks for it only on realistic content and the package's policy.json turns it on per video)
"language" (the default language of titles and audio) and "pre_upload_check" (a command, or a list of commands run
in order, every upload to that channel must pass first, each given --package as its last argument; see upload
--pre-upload-check).
While the consent screen is in Testing, Google expires the refresh token after 7 days; run `auth` again, or move the
app to In production for a lasting token.
"""
import argparse
import http.server
import json
import mimetypes
import os
import secrets
import shlex
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRETS = Path(os.environ.get("YT_SECRETS", Path.home() / ".motion-studio" / "youtube")).expanduser()
CLIENT = SECRETS / "client_secret.json"
CHANNELS = SECRETS / "channels.json"
SLUG = os.environ.get("YT_CHANNEL", "")       # set from --channel in main()
TOKEN = SECRETS / "token.json"


def channels():
    return json.loads(CHANNELS.read_text()) if CHANNELS.exists() else {}


def channel_cfg():
    return channels().get(SLUG, {}) if SLUG else {}


def mine():
    """(id, title) of the channel the current token reaches."""
    s, _, b = api("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true")
    items = json.loads(b).get("items", []) if s == 200 else []
    if s != 200:
        raise SystemExit(f"channels -> {s}: {b.decode()[:400]}")
    return (items[0]["id"], items[0]["snippet"]["title"]) if items else (None, None)


def check_channel():
    """With --channel, the token must still reach the channel recorded for the slug at sign-in."""
    want = channel_cfg().get("channel_id")
    if not want:
        return
    got, title = mine()
    if got != want:
        raise SystemExit(f"--channel {SLUG} is recorded as {want}, but this token reaches {got} ({title}); run `--channel {SLUG} auth` again")
# upload + readonly for videos; force-ssl is the scope captions.insert requires
SCOPES = ("https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly "
          "https://www.googleapis.com/auth/youtube.force-ssl")
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/"


def client():
    if not CLIENT.exists():
        raise SystemExit(f"missing {CLIENT}: download the Desktop OAuth client JSON there (see the docstring)")
    data = json.loads(CLIENT.read_text())
    return data.get("installed") or data.get("web")


def post_form(url, fields):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{url} -> {e.code}: {e.read().decode()[:500]}")


def auth_url():
    c = client()
    state = secrets.token_urlsafe(16)
    SECRETS.mkdir(parents=True, exist_ok=True)
    (SECRETS / "state").write_text(state)
    q = {"client_id": c["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent", "state": state}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)


def exchange(redirected):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(redirected).query)
    if "error" in q:
        raise SystemExit(f"sign-in refused: {q['error'][0]}")
    state_file = SECRETS / "state"
    if state_file.exists() and q.get("state", [""])[0] != state_file.read_text():
        raise SystemExit("state mismatch: use the link from the latest auth-url")
    c = client()
    tok = post_form(c.get("token_uri", "https://oauth2.googleapis.com/token"),
                    {"code": q["code"][0], "client_id": c["client_id"], "client_secret": c["client_secret"],
                     "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    TOKEN.write_text(json.dumps(tok, indent=2))
    os.chmod(TOKEN, 0o600)
    print(f"token saved to {TOKEN}")
    if SLUG:            # record (or check) which channel this slot reaches; Google's picker lists every Brand Account
        cid, title = mine()
        all_ = channels()
        cfg = all_.setdefault(SLUG, {})
        if cfg.get("channel_id") and cfg["channel_id"] != cid:
            TOKEN.unlink()
            raise SystemExit(f"you picked {title} ({cid}), but {SLUG} is {cfg.get('title')} ({cfg['channel_id']}): token discarded, sign in again")
        if not cid:
            raise SystemExit("this Google account or Brand Account has no YouTube channel yet: create it at youtube.com first")
        cfg.update(channel_id=cid, title=title)
        CHANNELS.write_text(json.dumps(all_, indent=2, ensure_ascii=False) + "\n")
        print(f"{SLUG} -> {title} ({cid})")


def access_token():
    if not TOKEN.exists():
        raise SystemExit("no token: run `youtube.py auth` (or auth-url + exchange) first")
    tok = json.loads(TOKEN.read_text())
    if time.time() < tok.get("expires_at", 0):
        return tok["access_token"]
    c = client()
    new = post_form(c.get("token_uri", "https://oauth2.googleapis.com/token"),
                    {"refresh_token": tok["refresh_token"], "client_id": c["client_id"],
                     "client_secret": c["client_secret"], "grant_type": "refresh_token"})
    tok.update(new)
    tok["expires_at"] = time.time() + new.get("expires_in", 3600) - 60
    TOKEN.write_text(json.dumps(tok, indent=2))
    return tok["access_token"]


def api(method, url, body=None, headers=None, raw=None):
    h = {"Authorization": f"Bearer {access_token()}"}
    h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if body is not None and raw is None:
        h["Content-Type"] = "application/json; charset=UTF-8"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def cmd_auth(a):
    url = auth_url()
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got["url"] = REDIRECT.rstrip("/") + self.path
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Signed in. You can close this tab.")

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
    print("Opening the browser to sign in. If it doesn't open, visit:\n" + url)
    webbrowser.open(url)
    while "url" not in got:
        srv.handle_request()
    exchange(got["url"])


def cmd_whoami(a):
    if SLUG:
        print(f"{SLUG}: recorded {channel_cfg().get('title')} ({channel_cfg().get('channel_id')})")
    s, _, b = api("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet,status&mine=true")
    data = json.loads(b)
    if s != 200:
        raise SystemExit(f"{s}: {b.decode()[:400]}")
    for ch in data.get("items", []):
        print(ch["id"], ch["snippet"]["title"], ch["snippet"].get("customUrl", ""))
    if not data.get("items"):
        print("this Google account has no YouTube channel yet: create one at youtube.com first")


def with_disclosure(desc, line):
    """The channel's disclosure line, word for word, at the end of a description (once)."""
    if not line or line in desc:
        return desc
    return (desc.rstrip() + "\n\n" + line).lstrip()


def pre_upload_check(cmd, package=None):
    """Run the owner's pre-upload check, if one is set: `cmd` is split like a shell line (no pipes or &&; wrap those in
    sh -c '...') and run without a shell, with `package` appended as its last argument. A non-zero exit, or a command
    that can't be started, refuses the upload with the command's own output as the reason. Returns quietly when
    `cmd` is empty. A list of commands (a channel's checks in channels.json) runs each in order; the first to fail refuses."""
    if isinstance(cmd, (list, tuple)):
        cmds = [c for c in cmd if c]
        if not cmds:
            return pre_upload_check("", package)
        for c in cmds:
            pre_upload_check(c, package)
        return
    if not cmd:
        if package:
            raise SystemExit("--package is only passed to a pre-upload check: set --pre-upload-check or YT_PRE_UPLOAD_CHECK")
        return
    argv = shlex.split(cmd) + ([str(package)] if package else [])
    try:
        r = subprocess.run(argv, capture_output=True, text=True)
    except OSError as e:
        raise SystemExit(f"refusing upload: pre-upload check could not run ({argv[0]}: {e.strerror or e})")
    out = "\n".join(x.strip() for x in (r.stdout, r.stderr) if x.strip())
    if r.returncode != 0:
        raise SystemExit("refusing upload: " + (out or f"pre-upload check failed (exit {r.returncode})"))
    if out:
        print(out)
    print(f"pre-upload check passed: {shlex.join(argv)}")


def synthetic_for(a, cfg):
    """The altered-or-synthetic flag for an upload. YouTube asks for it only on content that looks real (14328491), and
    the owner asked that animated work stop being marked as AI (2026-11-25), so it is off unless --synthetic, the
    channel's "synthetic", or the package's policy.json (D1_realistic / D1_ai_disclosure, policycheck.py) says otherwise.
    A package that says something looks real always sets it, whatever the channel says."""
    import policycheck
    from_policy = policycheck.synthetic_from(a.package) if a.package else None
    return bool(a.synthetic or cfg.get("synthetic") or from_policy)


def tell_check(a, desc, lang):
    """AI tells (tells.py) in the title, description and English localizations stop the upload before anything is sent.
    The check is English-only; a phrase that must stay is passed with --allow-tell."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import tells
    allow, bad = a.allow_tell or [], []
    if str(lang).lower().startswith("en"):
        bad += tells.describe("title", a.title, allow) + tells.describe("description", desc, allow)
    if a.localizations:
        for code, v in json.loads(Path(a.localizations).read_text()).items():
            if str(code).lower().startswith("en"):
                bad += tells.describe(f"{code} title", v.get("title", ""), allow)
                bad += tells.describe(f"{code} description", v.get("description", ""), allow)
    if bad:
        raise SystemExit("upload stopped: AI tells in the words viewers will read (tells.py); rewrite them, or pass a phrase "
                         "that must stay with --allow-tell:\n  " + "\n  ".join(bad))


def cmd_upload(a):
    path = Path(a.file)
    size = path.stat().st_size
    if a.privacy == "public" and not a.yes_public:
        raise SystemExit("refusing public upload without --yes-public")
    # the flag, else the environment, else the channel's own "pre_upload_check" in channels.json, so a gate a channel
    # depends on (a translation check) stays on without anyone remembering to set it
    pre_upload_check(a.pre_upload_check or os.environ.get("YT_PRE_UPLOAD_CHECK", "") or channel_cfg().get("pre_upload_check", ""),
                     a.package)
    check_channel()
    cfg = channel_cfg()
    line = cfg.get("disclosure", "")
    desc = with_disclosure(Path(a.description_file).read_text() if a.description_file else (a.description or ""), line)
    lang = a.language or cfg.get("language", "en")
    tell_check(a, desc, lang)
    meta = {
        "snippet": {"title": a.title[:100], "description": desc[:5000], "categoryId": a.category,
                    "tags": [t.strip() for t in a.tags.split(",")] if a.tags else [],
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": {"privacyStatus": a.privacy, "selfDeclaredMadeForKids": a.made_for_kids,
                   "containsSyntheticMedia": synthetic_for(a, cfg)},
    }
    if a.publish_at:        # scheduled release: YouTube only accepts publishAt on a private upload, and flips it public then
        if a.privacy != "private": raise SystemExit("--publish-at needs --privacy private (YouTube makes it public at that time)")
        meta["status"]["publishAt"] = a.publish_at
    parts = "snippet,status"
    if a.localizations:     # titles (and descriptions) per language; the disclosure line stays the same in each
        loc = json.loads(Path(a.localizations).read_text())
        for code, v in loc.items():
            if len(v["title"]) > 100:
                raise SystemExit(f"{code} title is over 100 characters: {v['title']}")
            v["description"] = with_disclosure(v.get("description") or desc, line)[:5000]
        meta["localizations"] = loc
        parts += ",localizations"
    s, h, b = api("POST", f"https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part={parts}",
                  body=meta, headers={"X-Upload-Content-Length": str(size),
                                      "X-Upload-Content-Type": mimetypes.guess_type(path.name)[0] or "video/mp4"})
    if s != 200:
        raise SystemExit(f"start upload -> {s}: {b.decode()[:600]}")
    session = h.get("Location") or h.get("location")
    chunk, sent = 16 * 1024 * 1024, 0
    with open(path, "rb") as fh:
        while sent < size:
            fh.seek(sent)
            piece = fh.read(chunk)
            end = sent + len(piece) - 1
            for attempt in range(5):
                s, h, b = api("PUT", session, raw=piece, headers={"Content-Range": f"bytes {sent}-{end}/{size}",
                                                                  "Content-Type": "application/octet-stream"})
                if s in (200, 201, 308):
                    break
                if s in (500, 502, 503, 504):
                    time.sleep(2 ** attempt)
                    continue
                raise SystemExit(f"upload chunk -> {s}: {b.decode()[:600]}")
            if s == 308:
                rng = h.get("Range") or h.get("range")
                sent = int(rng.split("-")[1]) + 1 if rng else 0
                print(f"  {sent * 100 // size}%", flush=True)
            else:
                break
    video = json.loads(b)
    vid = video["id"]
    print(f"uploaded {vid} ({video['status']['privacyStatus']}): https://youtu.be/{vid}")
    print(f"studio: https://studio.youtube.com/video/{vid}/edit")
    if a.thumbnail:
        tp = Path(a.thumbnail)
        s, _, b = api("POST", f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                      raw=tp.read_bytes(), headers={"Content-Type": mimetypes.guess_type(tp.name)[0] or "image/png"})
        print("thumbnail:", "set" if s == 200 else f"{s} {b.decode()[:300]} (custom thumbnails need a phone-verified channel)")
    (path.parent / f"{path.stem}.youtube.json").write_text(json.dumps(video, indent=2))


# The writable fields of a video's status. A PUT of part=status replaces the whole part, so a field left out is reset
# to its default; videos.list does not return containsSyntheticMedia, so copying the fetched status back cleared the AI
# disclosure on both Trapdoor videos when they went public (2026-10-24).
STATUS_FIELDS = ("privacyStatus", "embeddable", "license", "publicStatsViewable", "publishAt", "selfDeclaredMadeForKids",
                 "containsSyntheticMedia")


def status_update(current, privacy, synthetic):
    """The status to PUT: the fetched one's writable fields, the new privacy, and containsSyntheticMedia set explicitly.
    synthetic: True/False from the flag or the channel config, None when neither says; then a disclosure the fetched
    status does carry is kept, and with nothing to go on the update is refused rather than clearing a disclosure."""
    st = {k: current[k] for k in STATUS_FIELDS if k in current}
    st["privacyStatus"] = privacy
    if privacy != "private":
        st.pop("publishAt", None)                     # a scheduled publish only applies to a private video
    if synthetic is None:
        synthetic = current.get("containsSyntheticMedia")
    if synthetic is None:
        raise SystemExit("this video's AI disclosure is unknown (YouTube does not return it): pass --synthetic or "
                         "--not-synthetic, or set \"synthetic\" for this channel in channels.json")
    st["containsSyntheticMedia"] = bool(synthetic)
    return st


def cmd_set_privacy(a):
    if a.privacy == "public" and not a.yes_public:
        raise SystemExit("refusing to make public without --yes-public")
    check_channel()
    s, _, b = api("GET", f"https://www.googleapis.com/youtube/v3/videos?part=status&id={a.video_id}")
    items = json.loads(b).get("items", [])
    if not items:
        raise SystemExit(f"no video {a.video_id} on this channel")
    cfg = channel_cfg()
    synthetic = True if a.synthetic else False if a.not_synthetic else (bool(cfg["synthetic"]) if "synthetic" in cfg else None)
    st = status_update(items[0]["status"], a.privacy, synthetic)
    s, _, b = api("PUT", "https://www.googleapis.com/youtube/v3/videos?part=status", body={"id": a.video_id, "status": st})
    got = json.loads(b).get("status") if s == 200 else None
    if got is None:
        raise SystemExit(f"set-privacy -> {s}: {b.decode()[:300]}")
    print(s, got)
    if got.get("containsSyntheticMedia", st["containsSyntheticMedia"]) != st["containsSyntheticMedia"]:
        raise SystemExit(f"YouTube answered containsSyntheticMedia={got.get('containsSyntheticMedia')}, not "
                         f"{st['containsSyntheticMedia']}: check the video's AI disclosure in Studio")


def cmd_captions(a):
    check_channel()
    meta = json.dumps({"snippet": {"videoId": a.video_id, "language": a.language, "name": a.name, "isDraft": False}})
    boundary = "ms" + secrets.token_hex(8)
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: text/vtt\r\n\r\n").encode() + Path(a.file).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    s, _, b = api("POST", "https://www.googleapis.com/upload/youtube/v3/captions?part=snippet&uploadType=multipart",
                  raw=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})
    if s != 200:
        raise SystemExit(f"captions -> {s}: {b.decode()[:500]} (a token from before the captions scope was added needs `auth` again)")
    print("caption track added:", json.loads(b)["id"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--channel", default=os.environ.get("YT_CHANNEL", ""), help="channel slug: its own token and checks")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("auth").set_defaults(fn=cmd_auth)
    sp.add_parser("auth-url").set_defaults(fn=lambda a: print(auth_url()))
    p = sp.add_parser("exchange"); p.add_argument("url"); p.set_defaults(fn=lambda a: exchange(a.url))
    sp.add_parser("whoami").set_defaults(fn=cmd_whoami)
    p = sp.add_parser("upload"); p.add_argument("file"); p.add_argument("--title", required=True)
    p.add_argument("--description"); p.add_argument("--description-file"); p.add_argument("--tags")
    p.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    p.add_argument("--yes-public", action="store_true"); p.add_argument("--category", default="27")
    p.add_argument("--thumbnail"); p.add_argument("--made-for-kids", action="store_true")
    p.add_argument("--synthetic", action="store_true", help="declare altered or synthetic content")
    p.add_argument("--publish-at", help="schedule the public release, ISO 8601 UTC, e.g. 2026-11-16T19:00:00Z (private upload only)")
    p.add_argument("--language", help="default language of title and audio (else the channel's, else en)")
    p.add_argument("--allow-tell", action="append", help="a phrase tells.py may let through (a quotation, a proper name); repeatable")
    p.add_argument("--localizations", help='JSON {"es": {"title", "description"?}, ...}; the disclosure line is added to each')
    p.add_argument("--pre-upload-check", help="command run before any upload call; a non-zero exit refuses the upload "
                                              "(default: $YT_PRE_UPLOAD_CHECK, else the channel's \"pre_upload_check\")")
    p.add_argument("--package", help="folder passed to the pre-upload check as its last argument")
    p.set_defaults(fn=cmd_upload)
    p = sp.add_parser("set-privacy"); p.add_argument("video_id"); p.add_argument("privacy", choices=["private", "unlisted", "public"])
    p.add_argument("--yes-public", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--synthetic", action="store_true", help="declare altered or synthetic content (default: the channel's \"synthetic\")")
    g.add_argument("--not-synthetic", action="store_true", help="declare it is not")
    p.set_defaults(fn=cmd_set_privacy)
    p = sp.add_parser("captions"); p.add_argument("video_id"); p.add_argument("file"); p.add_argument("--language", default="en")
    p.add_argument("--name", default="English"); p.set_defaults(fn=cmd_captions)
    a = ap.parse_args()
    global SLUG, TOKEN
    if a.channel:
        if not all(ch.isalnum() or ch in "-_" for ch in a.channel):
            raise SystemExit("--channel: letters, digits, - and _ only")
        SLUG, TOKEN = a.channel, SECRETS / f"token-{a.channel}.json"
    a.fn(a)


if __name__ == "__main__":
    main()
