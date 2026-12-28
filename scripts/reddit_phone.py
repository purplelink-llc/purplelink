#!/usr/bin/env python3
"""Reddit phone hand-off: a private page per Reddit post or reply, and an ntfy push that opens it.

Ben posts everything on Reddit himself. This script never opens, calls or posts to Reddit. It stores the text, serves
a page on the tailnet with copy buttons, a Save video button and a link that opens Reddit, and records what Ben taps.

  reddit_phone.py serve [--port 8770]              the page server (127.0.0.1 only; Tailscale serve publishes it)
  reddit_phone.py replies DRAFTS.md [--no-push]    add and push each drafted reply once (reddit-reply-drafts layout)
  reddit_phone.py posts POSTS.md --subs A,B [--video FILE] [--product ID] [--dry-run]
                                                   add planned posts, in that order; nothing is pushed
  reddit_phone.py next [--dry-run]                 push the next planned post, at most one a day
  reddit_phone.py status                           what is waiting, posted and skipped

Private data lives in ~/.purplelink/reddit/phone (REDDIT_PHONE_HOME overrides): config.json {"host": "machine.tailnet
.ts.net:8444", "login": "..."}, items/<id>.json. The ntfy topic is the reply job's own (~/.config/muscleonglp/ntfy-topic).

Access: every request needs the Host in config.json and the Tailscale-User-Login header that `tailscale serve` adds,
equal to "login". A Funnel request carries no such header, so it is refused. Stdlib only.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path(os.environ.get("REDDIT_PHONE_HOME") or Path.home() / ".purplelink/reddit/phone")
TOPIC_FILE = Path(os.environ.get("REDDIT_PHONE_TOPIC") or Path.home() / ".config/muscleonglp/ntfy-topic")
NTFY = os.environ.get("REDDIT_PHONE_NTFY") or "https://ntfy.sh"
CHANGELOG = Path.home() / ".purplelink/insights/changelog/log_change.py"
REPLY_DAYS = 3  # a reply to an older thread is not worth posting; it leaves the list
ID = re.compile(r"[a-z0-9-]{1,80}")
THREAD = re.compile(r"https://(?:www\.|old\.)?reddit\.com/r/[A-Za-z0-9_]+/comments/[a-z0-9]+(?:/[^\s?#]*)?")
# What the Reddit app's Share button gives: a permalink, or a short /s/ link.
POSTED = re.compile(r"https://(?:www\.|old\.)?reddit\.com/(?:r|u|user)/[A-Za-z0-9_-]+/(?:comments|s)/[A-Za-z0-9]+[^\s\"<>]*")


# ---- store

def now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def item_path(item_id: str) -> Path:
    if not ID.fullmatch(item_id):
        raise ValueError(f"bad id: {item_id!r}")
    return HOME / "items" / f"{item_id}.json"


def load(item_id: str) -> dict | None:
    p = item_path(item_id)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def save(it: dict) -> None:
    p = item_path(it["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(it, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(p)


def items() -> list[dict]:
    d = HOME / "items"
    found = [json.loads(p.read_text(encoding="utf-8")) for p in d.glob("*.json")] if d.is_dir() else []
    return sorted(found, key=lambda i: (i["added"], i.get("order", 0), i["id"]))


def waiting(it: dict) -> bool:
    if it["state"] != "waiting":
        return False
    return it["kind"] == "post" or now() - dt.datetime.fromisoformat(it["added"]) < dt.timedelta(days=REPLY_DAYS)


def config() -> dict:
    c = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    if not c.get("host") or not c.get("login"):
        raise SystemExit("config.json needs host and login")
    return c


# ---- reading the drafts

def parse_replies(md: str) -> list[dict]:
    """The reddit-reply-drafts file: "## N. [Product] r/Sub: "Title"", the thread URL, "Paste:", a quoted block."""
    out = []
    for sec in re.split(r"(?m)^(?=## \d+\. )", md)[1:]:
        heading = sec.splitlines()[0][3:].strip()
        url = re.search(r"(?m)^(https://www\.reddit\.com/\S+)$", sec)
        quote = re.search(r"(?m)^Paste:\s*\n\n((?:^>.*\n?)+)", sec)
        sub = re.search(r"\br/([A-Za-z0-9_]+)", heading)
        if not (url and THREAD.fullmatch(url.group(1)) and quote and sub):
            raise SystemExit(f"Could not parse draft: {heading}")
        paras = re.sub(r"(?m)^> ?", "", quote.group(1)).strip().split("\n\n")
        product = re.search(r"\[([^\]]+)\]", heading)
        note = sec[url.end():quote.start()].strip()
        out.append({
            "id": "reply-" + hashlib.sha256(url.group(1).encode()).hexdigest()[:12], "kind": "reply",
            "sub": sub.group(1), "title": re.sub(r"^\d+\. (\[[^\]]+\] )?(r/\w+: )?", "", heading).strip('"'), "url": url.group(1),
            # The file wraps lines; Reddit wants one line per paragraph.
            "body": "\n\n".join(" ".join(p.split()) for p in paras),
            "product": product.group(1) if product else "", "note": " ".join(note.split()),
        })
    return out


def parse_posts(md: str) -> dict[str, dict]:
    """A posts.md: "## N. r/Sub, date", a line of notes, then **Title** and **Body** with one fenced block each."""
    out = {}
    for sec in re.split(r"(?m)^(?=## )", md)[1:]:
        head = re.match(r"## \d+\. r/([A-Za-z0-9_]+), (\S+)", sec)
        if not head:
            continue
        blocks = re.findall(r"(?ms)^```text\n(.*?)\n```$", sec)
        if len(blocks) != 2:
            raise SystemExit(f"r/{head.group(1)}: expected a title block and a body block, found {len(blocks)}")
        note = sec[head.end():sec.index("**Title**")].strip()
        flair = re.search(r"Flair: ([^.(]+)", note)
        out[head.group(1)] = {
            "id": f"post-{head.group(1).lower().replace('_', '-')}-{head.group(2)}", "kind": "post",
            "sub": head.group(1), "title": blocks[0].strip(), "body": blocks[1].strip(), "note": " ".join(note.split()),
            "flair": flair.group(1).strip() if flair else "",
            "url": f"https://www.reddit.com/r/{head.group(1)}/submit?" + urllib.parse.urlencode({"title": blocks[0].strip()}),
        }
    return out


# ---- push

def push(it: dict, dry: bool) -> None:
    page = f"https://{config()['host']}/i/{it['id']}"
    what = "Post" if it["kind"] == "post" else "Reply"
    text = it["title"] if it["kind"] == "post" else it["body"]
    title = f"{what} in r/{it['sub']}" + (f" [{it['product']}]" if it.get("product") else "")
    body = {"title": title, "message": text[:900], "click": page, "tags": ["speech_balloon"],
            "actions": [{"action": "view", "label": "Open", "url": page}]}
    if dry:
        print(json.dumps(body, ensure_ascii=False))
        return
    body["topic"] = TOPIC_FILE.read_text(encoding="utf-8").strip()
    req = urllib.request.Request(NTFY, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print(f"sent ({r.status}): {title}")
    it["pushed"] = now().isoformat()
    save(it)


def new_item(it: dict) -> dict:
    return {**it, "state": "waiting", "added": now().isoformat()}


def cmd_replies(a) -> None:
    drafts = parse_replies(Path(a.file).read_text(encoding="utf-8"))
    if not drafts:
        print("No drafts in file; nothing sent.")
    for d in drafts:
        it = load(d["id"])
        if it and it.get("pushed"):
            print(f"already sent, skipped: {d['title']}")
            continue
        it = it or new_item(d)
        if not a.dry_run:
            save(it)
        if a.no_push:
            print(f"listed: {d['title']}")
        else:
            push(it, a.dry_run)


def cmd_posts(a) -> None:
    plan = parse_posts(Path(a.file).read_text(encoding="utf-8"))
    subs = a.subs.split(",")
    missing = [s for s in subs if s not in plan]
    if missing:
        raise SystemExit("not in the file: " + ", ".join(missing))
    video = str(Path(a.video).resolve()) if a.video else ""
    if video and not Path(video).is_file():
        raise SystemExit(f"no such video: {video}")
    for n, s in enumerate(subs):
        if load(plan[s]["id"]):
            print(f"already added, skipped: r/{s}")
            continue
        it = {**new_item(plan[s]), "order": n, "video": video, "product": a.product}
        if not a.dry_run:
            save(it)
        print(f"{'would add' if a.dry_run else 'added'}: r/{s}  {it['title']}")


def cmd_next(a) -> None:
    """One post a day: nothing goes out on a day that already has a posted one. An unposted one is offered again."""
    posts = [i for i in items() if i["kind"] == "post"]
    today = now().date().isoformat()
    if any(i["state"] == "posted" and i["closed"][:10] == today for i in posts):
        print("a post already went up today; nothing sent")
        return
    left = [i for i in posts if waiting(i)]
    if not left:
        print("no posts left")
        return
    push(left[0], a.dry_run)
    print(f"{len(left)} left, this one included")


def cmd_status(a) -> None:
    for i in items():
        state = i["state"] if i["state"] != "waiting" or waiting(i) else "expired"
        print(f"{state:8} {i['kind']:5} r/{i['sub']}  {i['title'][:70]}  {i.get('posted_url', '')}")


# ---- what Ben taps

def close(it: dict, state: str, url: str = "") -> dict:
    """Record posted or skipped. A posted post also goes into the change log, once."""
    first = it["state"] != "posted"
    it.update(state=state, closed=it.get("closed") if state == "posted" and not first else now().isoformat())
    if url:
        it["posted_url"] = url
    save(it)
    if state == "posted" and it["kind"] == "post" and not it.get("logged"):
        tag = re.search(r"utm_content=([\w-]+)", it["body"])
        cmd = [sys.executable, str(CHANGELOG), "add", "--date", now().date().isoformat(), "--area", "content",
               "--what", f"Reddit post in r/{it['sub']}: {it['title']}",
               "--affected", url or f"r/{it['sub']} (link not given)",
               "--metric", f"visits with utm_content={tag.group(1)}" if tag else "visits from reddit",
               "--source", "reddit", "--confidence", "exact"]
        if it.get("product"):
            cmd += ["--product", it["product"], "--title", f"Reddit post in r/{it['sub']}"]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=30)
            it["logged"] = True
            save(it)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"change log failed for {it['id']}: {e}", file=sys.stderr)
    return it


# ---- pages

CSS = """
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0 auto;max-width:640px;padding:20px 16px 48px;background:#121214;color:#ececf0;
font:17px/1.5 -apple-system,system-ui,sans-serif}
a{color:#a9b8ff}h1{font-size:22px;line-height:1.3;margin:4px 0 12px}h2{font-size:17px;margin:28px 0 8px}
.dim{color:#a6a6b0;font-size:15px}
.btn{display:block;width:100%;min-height:52px;margin:10px 0;padding:13px 16px;border:1px solid #45454f;border-radius:12px;
background:#232329;color:#ececf0;font:600 17px/1.4 -apple-system,system-ui,sans-serif;text-align:center;text-decoration:none}
.main{background:#4458d8;border-color:#4458d8;color:#fff}.btn:disabled{opacity:.6}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#1b1b20;border-radius:12px;padding:14px;
font:15px/1.5 -apple-system,system-ui,sans-serif}
input{width:100%;min-height:48px;padding:10px 12px;border:1px solid #45454f;border-radius:12px;background:#1b1b20;
color:#ececf0;font-size:16px}
video{width:100%;border-radius:12px;background:#000}ul{list-style:none;padding:0}li a{text-align:left}
:focus-visible{outline:3px solid #a9b8ff;outline-offset:2px}
"""

JS = """
const say=(b,t)=>{b.dataset.was??=b.textContent;b.textContent=t;setTimeout(()=>{b.textContent=b.dataset.was},2500)};
// The copy starts inside the tap, before the new tab opens, so iPhone Safari allows it.
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',()=>{
  const t=document.getElementById(b.dataset.copy).textContent;
  navigator.clipboard.writeText(t).then(()=>say(b,'Copied'),()=>say(b,'Copy failed: hold the text below'));
}));
const v=document.getElementById('save');
if(v){let file=null,job=null;
  const load=()=>job??=fetch(v.dataset.url).then(r=>{if(!r.ok)throw 0;return r.blob()})
    .then(b=>file=new File([b],'video.mp4',{type:'video/mp4'})).catch(()=>{job=null;return null});
  const share=async f=>{
    if(navigator.canShare?.({files:[f]})){try{await navigator.share({files:[f]})}catch{}return}
    const a=document.createElement('a');a.href=URL.createObjectURL(f);a.download='video.mp4';a.click()};
  v.addEventListener('click',async()=>{
    if(file)return share(file);
    v.disabled=true;v.textContent='Getting the video';
    const f=await load();v.disabled=false;
    v.textContent=f?'Save video':'Try the video again';
    if(!f)return;
    if(navigator.userActivation?.isActive)share(f);else v.textContent='Ready: tap to save video';
  });
}
"""


def pin(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


# The page's own style and script are allowed by hash, so injected ones would not run.
CSP = (f"default-src 'none'; style-src {pin(CSS)}; script-src {pin(JS)}; media-src 'self'; connect-src 'self'; "
       "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def shell(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            f'<style>{CSS}</style></head><body><main>{body}</main><script>{JS}</script></body></html>')


def list_page() -> str:
    live = [i for i in items() if waiting(i)]
    out = "<h1>Reddit, waiting for you</h1>"
    for kind, name in (("post", "Posts, one a day"), ("reply", "Replies")):
        rows = [i for i in live if i["kind"] == kind]
        rows = rows if kind == "post" else rows[::-1]
        if rows:
            out += f"<h2>{name}</h2><ul>" + "".join(
                f'<li><a class="btn" href="/i/{esc(i["id"])}"><span class="dim">r/{esc(i["sub"])}</span><br>'
                f'{esc(i["title"])}</a></li>' for i in rows) + "</ul>"
    return shell("Reddit", out if live else out + "<p>Nothing is waiting.</p>")


def item_page(it: dict) -> str:
    e, post = {k: esc(v) for k, v in it.items()}, it["kind"] == "post"
    out = f'<p class="dim"><a href="/">All</a> · r/{e["sub"]} · {"post" if post else "reply"}</p><h1>{e["title"]}</h1>'
    if it["state"] != "waiting":
        out += f'<p>Marked {e["state"]}.</p>'
    if post:
        if it.get("flair"):
            out += f'<p>Flair: <strong>{e["flair"]}</strong></p>'
        if it.get("note"):
            out += f'<p class="dim">{e["note"]}</p>'
        if it.get("video"):
            out += (f'<h2>1. Save the video</h2><video controls playsinline preload="metadata" src="/v/{e["id"]}"></video>'
                    f'<button class="btn" id="save" data-url="/v/{e["id"]}">Save video</button>')
        out += ('<h2>2. Title</h2>'
                f'<a class="btn main" data-copy="title" href="{e["url"]}" target="_blank" rel="noreferrer">'
                'Copy title and open Reddit</a>'
                '<h2>3. Body</h2><p class="dim">Come back here for the body, then paste it in Reddit.</p>'
                '<button class="btn main" data-copy="body">Copy body</button>'
                f'<h2>The text</h2><pre id="title">{e["title"]}</pre>')
    else:
        out += (f'<p class="dim">{e["note"]}</p>'
                f'<a class="btn main" data-copy="body" href="{e["url"]}" target="_blank" rel="noreferrer">'
                'Copy reply and open the thread</a>')
    out += (f'<pre id="body">{e["body"]}</pre><h2>After posting</h2><form method="post" action="/i/{e["id"]}">'
            '<label for="u" class="dim">Link to it, if you have it handy (optional)</label>'
            f'<input id="u" name="url" inputmode="url" autocomplete="off" value="{esc(it.get("posted_url", ""))}">'
            '<button class="btn" name="state" value="posted">I posted it</button>'
            '<button class="btn" name="state" value="skipped">Skip this one</button></form>')
    return shell(f'r/{it["sub"]}', out)


# ---- server

class Handler(BaseHTTPRequestHandler):
    server_version = "desk"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, fmt, *args):
        print(now().isoformat(), self.command, self.path.split("?")[0], args[1] if len(args) > 1 else "", flush=True)

    def reply(self, code: int, body: bytes | str = b"", ctype="text/html; charset=utf-8", **extra) -> None:
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def allowed(self) -> bool:
        c = self.server.config
        ok = self.headers.get("Host") == c["host"] and self.headers.get("Tailscale-User-Login") == c["login"]
        if not ok:
            self.close_connection = True  # an unread body must not be taken for the next request
            self.reply(403, "Not allowed", "text/plain")
        return ok

    def find(self, prefix: str) -> dict | None:
        item_id = urllib.parse.urlsplit(self.path).path.removeprefix(prefix)
        return load(item_id) if ID.fullmatch(item_id) else None

    def do_GET(self):
        if not self.allowed():
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":
            return self.reply(200, list_page())
        if path.startswith("/i/") and (it := self.find("/i/")):
            return self.reply(200, item_page(it))
        if path.startswith("/v/") and (it := self.find("/v/")) and it.get("video") and Path(it["video"]).is_file():
            return self.video(Path(it["video"]))
        self.reply(404, "Not found", "text/plain")

    do_HEAD = do_GET

    def video(self, p: Path) -> None:
        """Safari plays a video only from a server that answers byte ranges."""
        data = p.read_bytes()
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not m:
            return self.reply(200, data, "video/mp4", **{"Accept-Ranges": "bytes"})
        start, end = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
        if start > end:
            return self.reply(416, b"", "video/mp4", **{"Content-Range": f"bytes */{len(data)}"})
        self.reply(206, data[start:end + 1], "video/mp4",
                   **{"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{len(data)}"})

    def do_POST(self):
        if not self.allowed():
            return
        size = self.headers.get("Content-Length") or ""
        if self.headers.get("Origin") != f"https://{self.server.config['host']}" or not size.isdigit() or int(size) > 4096:
            self.close_connection = True
            return self.reply(403, "Not allowed", "text/plain")
        form = urllib.parse.parse_qs(self.rfile.read(int(size)).decode("utf-8", "replace"))
        path = urllib.parse.urlsplit(self.path).path
        it = self.find("/i/") if path.startswith("/i/") else None
        state, url = form.get("state", [""])[0], form.get("url", [""])[0].strip()
        if not it or state not in ("posted", "skipped"):
            return self.reply(404, "Not found", "text/plain")
        if url and not POSTED.fullmatch(url):
            return self.reply(400, shell("Check the link", "<h1>That is not a Reddit post link</h1>"
                                         f'<p><a href="/i/{esc(it["id"])}">Go back</a> and paste it again, or leave it empty.</p>'))
        close(it, state, url)
        self.reply(303, b"", Location="/")


def cmd_serve(a) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.config = config()
    print(f"reddit phone page on 127.0.0.1:{a.port} for {srv.config['host']}", flush=True)
    srv.serve_forever()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("serve")
    c.add_argument("--port", type=int, default=8770)
    c.set_defaults(fn=cmd_serve)
    c = s.add_parser("replies")
    c.add_argument("file")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--no-push", action="store_true", help="put them on the page without a notification")
    c.set_defaults(fn=cmd_replies)
    c = s.add_parser("posts")
    c.add_argument("file")
    c.add_argument("--subs", required=True)
    c.add_argument("--video")
    c.add_argument("--product", default="")
    c.add_argument("--dry-run", action="store_true")
    c.set_defaults(fn=cmd_posts)
    c = s.add_parser("next")
    c.add_argument("--dry-run", action="store_true")
    c.set_defaults(fn=cmd_next)
    s.add_parser("status").set_defaults(fn=cmd_status)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
