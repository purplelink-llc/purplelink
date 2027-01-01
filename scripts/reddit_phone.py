#!/usr/bin/env python3
"""Reddit phone hand-off: a private page per Reddit post or reply, and an ntfy push that opens it.

Ben posts everything on Reddit himself. This script never opens, calls or posts to Reddit. It stores the text, serves
a page on the tailnet with copy buttons, a Save video button and a link that opens Reddit, and records what Ben taps.

  reddit_phone.py serve [--port 8770]              the page server (127.0.0.1 only; Tailscale serve publishes it)
  reddit_phone.py replies DRAFTS.md [--no-push]    add and push each drafted reply once (reddit-reply-drafts layout)
  reddit_phone.py posts POSTS.md --subs A,B [--video FILE] [--product ID] [--dry-run]
                                                   add planned posts, in that order; nothing is pushed
  reddit_phone.py next [--dry-run]                 push the next planned post, at most one a day
  reddit_phone.py log                              add a change-log row for each posted post (next and replies do it too)
  reddit_phone.py shortcut                         build and sign the "Reddit Body" iPhone Shortcut the page offers
  reddit_phone.py status                           what is waiting, posted and skipped

Private data lives in ~/.purplelink/reddit/phone (REDDIT_PHONE_HOME overrides): config.json {"host": "machine.tailnet
.ts.net:8444", "login": "..."}, items/<id>.json. The ntfy topic is the reply job's own (~/.config/muscleonglp/ntfy-topic).

Access: every request needs the Host in config.json and the Tailscale-User-Login header that `tailscale serve` adds,
equal to "login". A Funnel request carries no such header, so it is refused.

On the iPhone the page is also an app: Safari, Share, Add to Home Screen, then "Turn on notifications". Pushes then go
straight to that app (Web Push, encrypted to the phone) and ntfy is only the fallback. Keys and the phone's address are
in push.json. Stdlib only, except the push encryption, which needs the cryptography package.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path(os.environ.get("REDDIT_PHONE_HOME") or Path.home() / ".purplelink/reddit/phone")
TOPIC_FILE = Path(os.environ.get("REDDIT_PHONE_TOPIC") or Path.home() / ".config/muscleonglp/ntfy-topic")
NTFY = os.environ.get("REDDIT_PHONE_NTFY") or "https://ntfy.sh"
CHANGELOG = Path.home() / ".purplelink/insights/changelog/log_change.py"
SHORTCUT = "Reddit Body.shortcut"
ICON = Path(__file__).with_name("reddit_phone_icon.png")
PUSH_HOSTS = (".push.apple.com",)  # the only place a push may be sent; the address comes from a web request
PUSH_SUBJECT = "mailto:push@example.com"  # the standard wants a contact; no real one is given away
REPLY_DAYS = 3  # a reply to an older thread is not worth posting; it leaves the list
BEST = "BEST ONE TODAY"  # how the reply job starts the note of its pick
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


def best_today(it: dict) -> bool:
    """The draft the reply job marked as the one to post today. Yesterday's mark no longer counts."""
    return it["kind"] == "reply" and it.get("note", "").startswith(BEST) and it["added"][:10] == now().date().isoformat()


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

def reply_shortcut(it: dict) -> str:
    """The "Reddit Reply" Shortcut already on the phone: copies the reply and opens the thread in one tap."""
    payload = json.dumps({"url": it["url"], "text": it["body"]}, ensure_ascii=False)
    return "shortcuts://run-shortcut?name=Reddit%20Reply&input=text&text=" + urllib.parse.quote(payload, safe="")


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def push_state() -> dict:
    """push.json: this server's signing key (made once) and the phones that asked for notifications."""
    from cryptography.hazmat.primitives.asymmetric import ec
    p = HOME / "push.json"
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    st = {"key": b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big")), "phones": []}
    save_push(st)
    return st


def save_push(st: dict) -> None:
    tmp = HOME / "push.tmp"
    tmp.touch(0o600)
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    tmp.replace(HOME / "push.json")


def key_pair(raw: str):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = ec.derive_private_key(int.from_bytes(unb64(raw), "big"), ec.SECP256R1())
    return key, key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def encrypt(text: bytes, phone: dict, sender: str | None = None, salt: bytes | None = None) -> bytes:
    """RFC 8291 (Web Push message encryption), one record. sender and salt are fixed only by the test vector."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    def hkdf(salt: bytes, secret: bytes, info: bytes, size: int) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=size, salt=salt, info=info).derive(secret)

    salt = salt or os.urandom(16)
    key, public = key_pair(sender or b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big")))
    theirs = unb64(phone["p256dh"])
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = hkdf(unb64(phone["auth"]), shared, b"WebPush: info\0" + theirs + public, 32)
    sealed = AESGCM(hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)).encrypt(
        hkdf(salt, secret, b"Content-Encoding: nonce\0", 12), text + b"\2", None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(public)]) + public + sealed


def signed(endpoint: str, raw: str) -> str:
    """The VAPID header (RFC 8292): says which server sends, so Apple accepts the push."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    key, public = key_pair(raw)
    claims = {"aud": "https://" + urllib.parse.urlsplit(endpoint).netloc, "exp": int(time.time()) + 12 * 3600, "sub": PUSH_SUBJECT}
    head = ".".join(b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(head.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(public)}"


def app_push(title: str, text: str, path: str) -> int:
    """Notify the app on each phone that asked for it. Returns how many pushes Apple took."""
    if not (HOME / "push.json").is_file():
        return 0
    st, n = push_state(), sum(waiting(i) for i in items())
    # Safari's declarative form: the phone shows it and opens "navigate" on a tap, even if the worker was cleared.
    message = json.dumps({"web_push": 8030, "app_badge": n, "notification": {
        "title": title, "body": text[:600], "navigate": f"https://{config()['host']}{path}", "app_badge": str(n)}},
        ensure_ascii=False).encode()
    sent, gone = 0, []
    for phone in st["phones"]:
        req = urllib.request.Request(phone["endpoint"], data=encrypt(message, phone), method="POST", headers={
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "43200", "Urgency": "high",
            "Authorization": signed(phone["endpoint"], st["key"])})
        try:
            with urllib.request.urlopen(req, timeout=30):
                sent += 1
        except urllib.error.HTTPError as e:
            print(f"app push refused ({e.code})")
            if e.code in (404, 410):  # the app was removed or notifications were turned off
                gone.append(phone["endpoint"])
        except OSError as e:
            print(f"app push failed ({type(e).__name__})")
    if gone:
        st = push_state()
        st["phones"] = [p for p in st["phones"] if p["endpoint"] not in gone]
        save_push(st)
    return sent


def add_phone(endpoint: str, p256dh: str, auth: str) -> bool | None:
    """True if new, False if known, None if it is not an iPhone push address."""
    u = urllib.parse.urlsplit(endpoint)
    try:
        ok = u.scheme == "https" and not u.port and "@" not in u.netloc and (u.hostname or "").endswith(PUSH_HOSTS)
        ok = ok and len(unb64(p256dh)) == 65 and len(unb64(auth)) == 16
    except ValueError:
        ok = False
    if not ok:
        return None
    st, phone = push_state(), {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}
    if any({**p, "added": ""} == {**phone, "added": ""} for p in st["phones"]):
        return False
    st["phones"] = [p for p in st["phones"] if p["endpoint"] != endpoint] + [{**phone, "added": now().isoformat()}]
    save_push(st)
    return True


def hello() -> int:
    n = sum(waiting(i) for i in items())
    return app_push("Notifications are on", f"{n} waiting." if n else "Nothing is waiting.", "/")


def push(it: dict, dry: bool) -> None:
    page = f"https://{config()['host']}/i/{it['id']}"
    what = "Post" if it["kind"] == "post" else "Reply"
    text = it["title"] if it["kind"] == "post" else it["body"]
    title = f"{what} in r/{it['sub']}" + (f" [{it['product']}]" if it.get("product") else "")
    body = {"title": title, "message": text[:900], "click": page, "tags": ["speech_balloon"],
            "actions": [{"action": "view", "label": "Open", "url": page}]}
    if it["kind"] == "reply":
        body["actions"].append({"action": "view", "label": "Copy and go", "url": reply_shortcut(it)})
    if dry:
        print(json.dumps(body, ensure_ascii=False))
        return
    if app_push(title, text, f"/i/{it['id']}"):
        print(f"sent to the app: {title}")
        it["pushed"] = now().isoformat()
        save(it)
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
    if not a.dry_run:
        cmd_log()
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
    if not a.dry_run:
        cmd_log()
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

def close(it: dict, state: str, url: str = "") -> None:
    if it["state"] != state:
        it["closed"] = now().isoformat()
    it["state"] = state
    if url:
        it["posted_url"] = url
    save(it)


def cmd_log(a=None) -> None:
    """One change-log row per posted post. Runs from the command line only, never from a web request."""
    for it in items():
        if it["kind"] != "post" or it["state"] != "posted" or it.get("logged"):
            continue
        tag = re.search(r"utm_content=([\w-]+)", it["body"])
        cmd = [sys.executable, str(CHANGELOG), "add", "--date", it["closed"][:10], "--area", "content",
               "--what", f"Reddit post in r/{it['sub']}: {it['title']}",
               "--affected", it.get("posted_url") or f"r/{it['sub']} (link not given)",
               "--metric", f"visits with utm_content={tag.group(1)}" if tag else "visits from reddit",
               "--source", "reddit", "--confidence", "exact"]
        if it.get("product"):
            cmd += ["--product", it["product"], "--title", f"Reddit post in r/{it['sub']}"]
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        it["logged"] = True
        save(it)
        print(f"logged: r/{it['sub']}")


def cmd_shortcut(a) -> None:
    """Fetch the open post's body, put it on the clipboard, say so. Run it from the Action Button inside Reddit."""
    uid = "6B0F6F0A-6E0B-4A4E-9B1B-0D3C1F0A7E11"
    out = {"Value": {"OutputUUID": uid, "Type": "ActionOutput", "OutputName": "Contents of URL"},
           "WFSerializationType": "WFTextTokenAttachment"}
    flow = {"WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 59511},
            "WFWorkflowTypes": [], "WFWorkflowInputContentItemClasses": [], "WFWorkflowImportQuestions": [],
            "WFWorkflowActions": [
                {"WFWorkflowActionIdentifier": "is.workflow.actions.downloadurl",
                 "WFWorkflowActionParameters": {"UUID": uid, "WFURL": f"https://{config()['host']}/clip"}},
                {"WFWorkflowActionIdentifier": "is.workflow.actions.setclipboard", "WFWorkflowActionParameters": {"WFInput": out}},
                {"WFWorkflowActionIdentifier": "is.workflow.actions.notification",
                 "WFWorkflowActionParameters": {"WFNotificationActionTitle": "Reddit", "WFNotificationActionBody": "Body copied. Paste it.",
                                                "WFNotificationActionSound": False}}]}
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "Reddit Body.shortcut"
        src.write_bytes(plistlib.dumps(flow, fmt=plistlib.FMT_BINARY))
        subprocess.run(["shortcuts", "sign", "--mode", "anyone", "--input", str(src), "--output", str(HOME / SHORTCUT)],
                       check=True, timeout=120)
    print(f"signed: {HOME / SHORTCUT}")


# ---- pages

CSS = """
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0 auto;max-width:640px;padding:20px 16px 48px;background:#121214;color:#ececf0;
font:17px/1.5 -apple-system,system-ui,sans-serif}
a{color:#a9b8ff}h1{font-size:22px;line-height:1.3;margin:4px 0 12px}h2{font-size:17px;margin:28px 0 8px}
.dim{color:#a6a6b0;font-size:15px}
.btn{display:block;width:100%;min-height:52px;margin:10px 0;padding:13px 16px;border:1px solid #45454f;border-radius:12px;
background:#232329;color:#ececf0;font:600 17px/1.4 -apple-system,system-ui,sans-serif;text-align:center;text-decoration:none}
.best{color:#ffd166}
.main{background:#4458d8;border-color:#4458d8;color:#fff}.btn:disabled{opacity:.6}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#1b1b20;border-radius:12px;padding:14px;
font:15px/1.5 -apple-system,system-ui,sans-serif}
input{width:100%;min-height:48px;padding:10px 12px;border:1px solid #45454f;border-radius:12px;background:#1b1b20;
color:#ececf0;font-size:16px}
video{width:100%;border-radius:12px;background:#000}ul{list-style:none;padding:0}li a{text-align:left}
[hidden]{display:none}
:focus-visible{outline:3px solid #a9b8ff;outline-offset:2px}
"""

JS = """
const say=(b,t)=>{b.dataset.was??=b.textContent;b.textContent=t;setTimeout(()=>{b.textContent=b.dataset.was},2500)};
// The copy starts inside the tap, before the new tab opens, so iPhone Safari allows it.
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',()=>{
  const t=document.getElementById(b.dataset.copy).textContent;
  navigator.clipboard.writeText(t).then(()=>say(b,'Copied'),()=>say(b,'Copy failed: hold the text below'));
}));
// The video is fetched while the page is read, so one tap copies the title and opens the share sheet with the file.
const v=document.getElementById('share');
if(v){let file=null;
  const load=async()=>{v.disabled=true;v.textContent='Getting the video';
    try{const r=await fetch(v.dataset.url);if(!r.ok)throw 0;
      file=new File([await r.blob()],'video.mp4',{type:'video/mp4'});v.textContent='Copy title and share the video'}
    catch{file=null;v.textContent='Try the video again'}
    v.disabled=false};
  v.addEventListener('click',()=>{
    if(!file)return load();
    navigator.clipboard.writeText(document.getElementById('title').textContent).catch(()=>{});
    if(navigator.canShare?.({files:[file]}))return void navigator.share({files:[file]}).catch(()=>{});
    const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download='video.mp4';a.click()});
  load();
}
// The app part: a worker for notifications, the number on the icon, and a fresh list on every return.
const list=document.getElementById('push');
if(list){
  const on=document.getElementById('on'),note=document.getElementById('note'),test=document.getElementById('test');
  navigator.setAppBadge?.(+list.dataset.waiting).catch(()=>{});
  let hid=false;
  document.addEventListener('visibilitychange',()=>{if(document.hidden)hid=true;else if(hid)location.reload()});
  const key=s=>Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0));
  const send=async s=>{const j=s.toJSON();const r=await fetch('/push',{method:'POST',body:new URLSearchParams(
    {endpoint:j.endpoint,p256dh:j.keys.p256dh,auth:j.keys.auth})});if(!r.ok)throw 0};
  const done=()=>{on.hidden=true;test.hidden=false;note.textContent='Notifications are on.'};
  (async()=>{
    if(!('serviceWorker' in navigator))return;
    const reg=await navigator.serviceWorker.register('/sw.js');
    if(!('pushManager' in reg)){note.textContent='To get notifications: tap Share, then Add to Home Screen, and open Reddit from there.';return}
    const old=await reg.pushManager.getSubscription();
    if(old&&Notification.permission==='granted'){await send(old);return done()}
    if(Notification.permission==='denied'){note.textContent='Notifications are blocked. Turn them on in Settings, Notifications, Reddit.';return}
    on.hidden=false;
    on.addEventListener('click',async()=>{on.disabled=true;
      try{if(await Notification.requestPermission()!=='granted')throw 0;
        const ready=await navigator.serviceWorker.ready;
        await send(await ready.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key(list.dataset.key)}));done()}
      catch{note.textContent='That did not work. Close the app, open it and try again.'}
      on.disabled=false});
  })().catch(()=>{note.textContent='Notifications could not be checked. Pull the app closed and open it again.'});
  test.addEventListener('click',async()=>{const r=await fetch('/push/test',{method:'POST'}).catch(()=>null);
    say(test,r?.ok?'Sent':'It did not go out')});
}
"""

# Older iPhones hand the push to this worker; newer ones show it themselves.
WORKER = """
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('push',e=>{const d=e.data.json(),n=d.notification;
  e.waitUntil(Promise.all([self.registration.showNotification(n.title,{body:n.body,data:n.navigate}),
    self.navigator.setAppBadge?.(d.app_badge)]))});
self.addEventListener('notificationclick',e=>{e.notification.close();const url=e.notification.data;
  e.waitUntil(self.clients.matchAll({type:'window'}).then(async([c])=>{
    if(c)try{await c.navigate(url);return await c.focus()}catch{}
    return self.clients.openWindow(url)}))});
"""
MANIFEST = json.dumps({"name": "Reddit replies", "short_name": "Reddit", "id": "/", "start_url": "/", "scope": "/",
                       "display": "standalone", "background_color": "#121214", "theme_color": "#121214",
                       "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]})


def pin(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


# The page's own style and script are allowed by hash, so injected ones would not run.
CSP = (f"default-src 'none'; style-src {pin(CSS)}; script-src {pin(JS)}; media-src 'self'; connect-src 'self'; "
       "img-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def shell(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            '<link rel="manifest" href="/app.webmanifest"><link rel="apple-touch-icon" href="/icon.png">'
            '<link rel="icon" href="/icon.png"><meta name="theme-color" content="#121214">'
            '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Reddit">'
            f'<style>{CSS}</style></head><body><main>{body}</main><script>{JS}</script></body></html>')


def list_page() -> str:
    live = [i for i in items() if waiting(i)]
    out = "<h1>Reddit, waiting for you</h1>"
    for kind, name in (("post", "Posts, one a day"), ("reply", "Replies")):
        rows = [i for i in live if i["kind"] == kind]
        rows = rows if kind == "post" else sorted(rows[::-1], key=best_today, reverse=True)  # the pick, then newest
        if rows:
            out += f"<h2>{name}</h2><ul>" + "".join(
                f'<li><a class="btn" href="/i/{esc(i["id"])}">'
                + ('<strong class="best">Best one today</strong><br>' if best_today(i) else "") +
                f'<span class="dim">r/{esc(i["sub"])}</span><br>'
                f'{esc(i["title"])}</a></li>' for i in rows) + "</ul>"
    if not live:
        out += "<p>Nothing is waiting.</p>"
    return shell("Reddit", out + (
        f'<section id="push" data-waiting="{len(live)}" data-key="{b64(key_pair(push_state()["key"])[1])}">'
        '<button class="btn main" id="on" hidden>Turn on notifications</button><p class="dim" id="note" role="status"></p>'
        '<button class="btn" id="test" hidden>Send a test notification</button></section>'))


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
        out += '<h2>1. Open Reddit with the title copied</h2>'
        if it.get("video"):
            out += (f'<video controls playsinline preload="metadata" src="/v/{e["id"]}"></video>'
                    f'<button class="btn main" id="share" data-url="/v/{e["id"]}">Getting the video</button>'
                    '<p class="dim">Pick Reddit in the list. If Reddit is missing or drops the video, pick Save Video, '
                    'then use the next button.</p>')
        out += (f'<a class="btn" data-copy="title" href="{e["url"]}" target="_blank" rel="noreferrer">'
                'Copy title and open Reddit</a>'
                f'<h2>2. In Reddit</h2><p>Pick r/{e["sub"]}' + (f' and the flair {e["flair"]}' if it.get("flair") else "") +
                '. Paste the title. Run the Reddit Body shortcut, paste the body, read it over and post.</p>'
                '<button class="btn" data-copy="body">Copy body here instead</button>')
        if (HOME / SHORTCUT).is_file():
            out += '<p class="dim"><a href="/shortcut">Add the Reddit Body shortcut</a> (once)</p>'
        out += f'<h2>The text</h2><pre id="title">{e["title"]}</pre>'
    else:
        out += (f'<p class="dim">{e["note"]}</p>'
                f'<a class="btn main" data-copy="body" href="{e["url"]}" target="_blank" rel="noreferrer">'
                'Copy reply and open the thread</a>'
                f'<a class="btn" href="{esc(reply_shortcut(it))}">Do both with the Reddit Reply shortcut</a>')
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
        if path == "/sw.js":
            return self.reply(200, WORKER, "text/javascript; charset=utf-8")
        if path == "/app.webmanifest":
            return self.reply(200, MANIFEST, "application/manifest+json")
        if path == "/icon.png":
            return self.reply(200, ICON.read_bytes(), "image/png")
        if path == "/clip":
            it = load(self.server.current) if self.server.current else None
            return self.reply(200 if it else 404, it["body"] if it else "Open the post on the Reddit page first, then run this again.", "text/plain; charset=utf-8")
        if path == "/shortcut" and (HOME / SHORTCUT).is_file():
            return self.reply(200, (HOME / SHORTCUT).read_bytes(), "application/octet-stream",
                              **{"Content-Disposition": f'attachment; filename="{SHORTCUT}"'})
        if path.startswith("/i/") and (it := self.find("/i/")):
            self.server.current = it["id"]  # what /clip hands to the Shortcut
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
        if path == "/push":
            new = add_phone(*(form.get(k, [""])[0] for k in ("endpoint", "p256dh", "auth")))
            if new is None:
                return self.reply(400, "Not a push address", "text/plain")
            if new:
                hello()
            return self.reply(204)
        if path == "/push/test":
            return self.reply(204 if hello() else 502)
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
    srv.config, srv.current = config(), None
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
    s.add_parser("log").set_defaults(fn=cmd_log)
    s.add_parser("shortcut").set_defaults(fn=cmd_shortcut)
    s.add_parser("status").set_defaults(fn=cmd_status)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
