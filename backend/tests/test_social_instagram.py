"""Instagram: adapter (identity, image post, Reel, RubbleFront refusal), queue rules, captions, the Reel builder and
the queueing pipeline (LinkedIn companions, the Reel inbox, the gate, the daily cap, the channel scan). No network, no
keychain, no Chrome, no ffmpeg, no real queue."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from PIL import Image

from social_helpers import FakeHttp, env, jresp  # noqa: F401
from socialpost import config as cfgmod
from socialpost import engine, items, media
from socialpost.adapters.instagram import Instagram
from socialpost.errors import Ambiguous, Refused
from socialpost.http import Resp
from socialpost.instagram import caption as cap
from socialpost.instagram import pipeline as igp
from socialpost.instagram import render

MP4 = b"\x00\x00\x00\x20ftypisom" + b"\0" * 64
UTC = dt.timezone.utc
NOW = dt.datetime(2026, 10, 23, 15, 0, tzinfo=UTC)   # 11:00 US Eastern


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    # approve() checks staleness against items.now(); pin it to NOW so the fixed dates above never go stale.
    monkeypatch.setattr(items, "now", lambda: NOW)


def jpeg(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1080, 1350), (20, 10, 34)).save(path, "JPEG")
    return path


def mp4(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(MP4)
    return path


@pytest.fixture
def cfg(env):
    c = cfgmod.load()
    c["platforms"]["instagram"] = {"enabled": True, "expected": {"user_id": "1784", "username": "purplelink.llc"}}
    c["media"]["video"] = {"env_file": str(env.tmp / "r2.env"), "prefix": "purplelink-social/"}
    (env.tmp / "r2.env").write_text('export MEDIA_BUCKET="b"\nexport MEDIA_S3_ENDPOINT="https://s3.example"\n'
                                    'export MEDIA_PUBLIC_BASE="https://pub.example"\nexport MEDIA_S3_KEY="k"\n'
                                    'export MEDIA_S3_SECRET="s"\n')
    return c


def ig_item(env, **meta) -> items.Item:
    it = items.create("ig", ["instagram"], "https://purplelink.llc/guides/x/", "ig-test")
    it.sections = {"instagram": "A plain caption about the guide.\n\nLink in bio.\n\n#mac #macos {link}"}
    it.meta.update(meta)
    it.save()
    return it


# ---------------------------------------------------------------- adapter
def adapter(cfg, http, video_client=None):
    pc = dict(cfg["platforms"]["instagram"], _root=cfg)
    return Instagram(pc, http=http, secret=lambda p, f: "TOKEN", sleep=lambda s: None, video_client=video_client)


def me(username="purplelink.llc", uid="1784"):
    return jresp({"user_id": uid, "username": username, "account_type": "BUSINESS"})


def test_refuses_rubblefront_even_if_config_names_it(cfg):
    cfg["platforms"]["instagram"]["expected"] = {"user_id": "99", "username": "rubblefront"}
    h = FakeHttp([("GET", "/me?", me("rubblefront", "99"))])
    with pytest.raises(Refused, match="never posts there"):
        adapter(cfg, h).check_identity()


def test_refuses_unpinned_and_wrong_account(cfg):
    cfg["platforms"]["instagram"]["expected"] = {"user_id": "", "username": ""}
    with pytest.raises(Refused, match="nobody named"):
        adapter(cfg, FakeHttp([("GET", "/me?", me())])).check_identity()
    cfg["platforms"]["instagram"]["expected"] = {"user_id": "1784", "username": "purplelink.llc"}
    with pytest.raises(Refused, match="expected"):
        adapter(cfg, FakeHttp([("GET", "/me?", me("someone.else", "5"))])).check_identity()


def test_image_post_sends_alt_text_and_a_caption_without_link(env, cfg):
    img = jpeg(env.tmp / "card.jpg")
    it = ig_item(env, images=[{"path": str(img), "alt": "A card"}])
    h = FakeHttp([("GET", "/me?", me()), ("HEAD", "social-media", Resp(200, b"", {"Content-Type": "image/jpeg",
                                                                                  "Content-Length": str(img.stat().st_size)})),
                  ("POST", "/1784/media_publish", jresp({"id": "M1"})), ("POST", "/1784/media", jresp({"id": "C1"})),
                  ("GET", "/C1?", jresp({"status_code": "FINISHED"})),
                  ("GET", "/M1?fields=permalink", jresp({"permalink": "https://www.instagram.com/p/abc/"}))])
    r = adapter(cfg, h).post(it)
    assert r.url == "https://www.instagram.com/p/abc/" and r.id == "M1"
    form = h.posts_to("/1784/media")[0]["form"]
    assert form["alt_text"] == "A card" and form["image_url"].startswith("https://purplelink.llc/social-media/")
    assert "http" not in form["caption"] and "Link in bio." in form["caption"]
    assert all("TOKEN" not in c["url"] for c in h.calls)       # the token never travels in a URL
    assert all(c["headers"].get("Authorization") == "Bearer TOKEN" for c in h.calls if "graph.instagram" in c["url"])


class FakeS3:
    def __init__(self):
        self.up, self.deleted = [], []

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.up.append((bucket, key, ExtraArgs))

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)


def test_reel_post_hosts_the_video_and_deletes_it_after(env, cfg):
    v = mp4(env.tmp / "reel.mp4")
    it = ig_item(env, video={"path": str(v), "duration": 42.0, "width": 1080, "height": 1920, "alt": "Video: x."})
    s3 = FakeS3()
    h = FakeHttp([("GET", "/me?", me()), ("HEAD", "pub.example", Resp(200, b"", {"Content-Length": str(len(MP4))})),
                  ("POST", "/1784/media_publish", jresp({"id": "M2"})), ("POST", "/1784/media", jresp({"id": "C2"})),
                  ("GET", "/C2?", [jresp({"status_code": "IN_PROGRESS"}), jresp({"status_code": "FINISHED"})]),
                  ("GET", "permalink", jresp({"permalink": "https://www.instagram.com/reel/xyz/"}))])
    r = adapter(cfg, h, video_client=lambda env_: s3).post(it)
    form = h.posts_to("/1784/media")[0]["form"]
    assert form["media_type"] == "REELS" and form["video_url"].startswith("https://pub.example/purplelink-social/")
    assert form["share_to_feed"] == "true" and "alt_text" not in form
    assert s3.up[0][2] == {"ContentType": "video/mp4"} and s3.deleted == [s3.up[0][1]]
    assert r.url.endswith("/reel/xyz/")


def test_publish_5xx_is_ambiguous_and_video_still_deleted(env, cfg):
    v = mp4(env.tmp / "reel.mp4")
    it = ig_item(env, video={"path": str(v), "duration": 42.0, "width": 1080, "height": 1920, "alt": "Video: x."})
    s3 = FakeS3()
    h = FakeHttp([("GET", "/me?", me()), ("HEAD", "pub.example", Resp(200, b"", {})),
                  ("POST", "/1784/media_publish", Resp(502, b"")), ("POST", "/1784/media", jresp({"id": "C3"})),
                  ("GET", "/C3?", jresp({"status_code": "FINISHED"}))])
    with pytest.raises(Ambiguous):
        adapter(cfg, h, video_client=lambda env_: s3).post(it)
    assert len(s3.deleted) == 1


def test_registry_and_refresh_list_include_instagram():
    assert "instagram" in engine.registry() and "instagram" in engine.REFRESHED


# ---------------------------------------------------------------- queue rules
def test_validate_instagram_rules(env, cfg):
    it = ig_item(env)
    errs, _ = items.validate(it, cfg)
    assert any("needs an image, a carousel or a Reel" in e for e in errs)
    it.sections["instagram"] = "Text https://purplelink.llc/ #a #b #c #d #e #f"
    it.meta["images"] = [{"path": str(jpeg(env.tmp / "c.jpg")), "alt": "x"}]
    errs, _ = items.validate(it, cfg)
    assert any("6 hashtags" in e for e in errs) and any("not clickable" in e for e in errs)
    it.sections["instagram"] = "Text. Link in bio."
    it.meta["images"] = [{"path": str(mp4(env.tmp / "p.png")), "alt": "x"}]
    errs, _ = items.validate(it, cfg)
    assert any("takes .jpg" in e for e in errs)        # Instagram is JPEG only


def test_validate_reel_shape(env, cfg):
    v = mp4(env.tmp / "r.mp4")
    it = ig_item(env, video={"path": str(v), "duration": 200, "width": 1920, "height": 1080, "alt": ""})
    errs, _ = items.validate(it, cfg)
    assert any("3 to 180 s" in e for e in errs) and any("not 1080x1920" in e for e in errs)
    assert any("no description" in e for e in errs)
    it.meta["platforms"] = ["instagram", "bluesky"]
    errs, _ = items.validate(it, cfg)
    assert any("only platform is instagram or facebook" in e for e in errs)


def test_instagram_standing_approval_is_narrow(env, cfg):
    it = ig_item(env, images=[{"path": str(jpeg(env.tmp / "c.jpg")), "alt": "x"}], source="instagram-companion")
    items.approve_instagram_standing(it, cfg)
    assert items.Item.load(it.path).approval_valid() == (True, "")
    other = ig_item(env, images=[{"path": str(jpeg(env.tmp / "d.jpg")), "alt": "x"}], source="social-daily")
    with pytest.raises(ValueError):
        items.approve_instagram_standing(other, cfg)
    # the 2026-10-18 approval does not reach Instagram, and the new one does not reach LinkedIn
    items.approve(other, cfg, items.STANDING_BY)
    assert not items.Item.load(other.path).approval_valid()[0]
    li = items.create("li", ["linkedin"], "https://purplelink.llc/", "x-y")
    li.sections["default"] = "Hello. {link}"
    li.meta["source"] = "instagram-companion"
    li.save()
    with pytest.raises(ValueError):
        items.approve_instagram_standing(li, cfg)



def test_facebook_reels_get_the_page_approval(env, cfg, monkeypatch):
    seen = []
    monkeypatch.setattr(items, "approve", lambda item, cfg, who="ben": seen.append(who))
    fb = ig_item(env, source="instagram-reel", platforms=["facebook"])
    items.approve_instagram_standing(fb, cfg)
    ig = ig_item(env, source="instagram-reel")
    items.approve_instagram_standing(ig, cfg)
    assert seen == [items.FB_STANDING_BY, items.IG_STANDING_BY]
    # the Page approval covers Reels only; a mixed Instagram + Facebook item gets neither label
    with pytest.raises(ValueError):
        items.approve_instagram_standing(ig_item(env, source="instagram-companion", platforms=["facebook"]), cfg)
    with pytest.raises(ValueError):
        items.approve_instagram_standing(ig_item(env, source="instagram-reel", platforms=["instagram", "facebook"]),
                                         cfg)
    monkeypatch.undo()
    other = ig_item(env, images=[{"path": str(jpeg(env.tmp / "f.jpg")), "alt": "x"}], source="instagram-companion")
    items.approve(other, cfg, items.FB_STANDING_BY)
    assert not items.Item.load(other.path).approval_valid()[0]

# ---------------------------------------------------------------- captions
HOWTO_DESC = """Spotlight not finding files on an external drive? Spotlight skips some drives until you reindex them.

Spotlight keeps a separate index for each volume, and a drive added while indexing was off has none.

The fix, in Terminal:
mdutil -i on /Volumes/Drive
mdutil -E /Volumes/Drive

Summonly: https://purplelink.llc/summonly/?utm_source=youtube

Where this comes up:
https://discussions.apple.com/thread/1

#mac #macos #spotlight #shorts"""


def test_reel_caption_uses_only_the_description_prose():
    c = cap.reel_caption("Spotlight not finding files on an external drive on Mac", HOWTO_DESC)
    assert "http" not in c and "mdutil" not in c and "#shorts" not in c
    assert c.endswith("Link in bio.\n\n#mac #macos #spotlight")
    assert "Spotlight keeps a separate index for each volume" in c


# The stored YouTube description of the whisper-cli Short (entry.json of Reel mWBlwav-z44): a curl command, a URL and #shorts.
WHISPER_TITLE = "whisper-cli: model file not found? Download a model, pass -m"
WHISPER_DESC = """model file not found. You installed whisper-cli with Homebrew. It will not start.

mkdir -p ~/whisper-models
curl -L -o ~/whisper-models/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
whisper-cli -m ~/whisper-models/ggml-large-v3-turbo.bin -f interview.wav -np -nt

Full walkthrough: https://youtu.be/HhzwfbZfzjY

Tapefolio: https://purplelink.llc/tapefolio/?utm_source=youtube&utm_medium=short&utm_campaign=howto-link-test&utm_content=howto-whisper-cli-model-file-not-found-short

#mac #macos #transcription #shorts"""
# The same text with the URLs taken out of the command block: the builder must still drop the commands.
NO_URL_DESC = """It will not start. Homebrew installs the program but not a speech model.

mkdir -p ~/whisper-models
whisper-cli -m ~/whisper-models/ggml-large-v3-turbo.bin -f interview.wav

$ defaults write com.apple.finder AppleShowAllFiles true

The model is about 1.6 GB. #shorts

#mac #macos #shorts"""


def test_caption_lint_fails_on_a_raw_description_like_the_whisper_cli_entry():
    """The check itself: a caption made of the raw description has #shorts, a link and shell command lines."""
    raw = f"{WHISPER_TITLE}\n\n{WHISPER_DESC}\n\nLink in bio."
    bad = cap.caption_problems(raw)
    assert "#shorts" in bad and "a link" in bad
    assert any(b.startswith("a shell command line: mkdir") for b in bad)
    assert any(b.startswith("a shell command line: curl") for b in bad)
    assert any(b.startswith("a shell command line: whisper-cli") for b in bad)


def test_reel_caption_for_current_entries_has_no_hashtag_shorts_link_or_command():
    for title, desc in [(WHISPER_TITLE, WHISPER_DESC), ("Spotlight not finding files on an external drive on Mac", HOWTO_DESC),
                        (WHISPER_TITLE, NO_URL_DESC)]:
        c = cap.reel_caption(title, desc)
        assert cap.caption_problems(c) == [], c
        assert c.endswith(tuple(f"#{t}" for t in ("macos", "transcription", "spotlight", "mactips")))
        assert "\nmkdir" not in c and "curl" not in c and "$ " not in c


def test_reel_caption_drops_commands_without_a_url_and_a_shorts_tag_inside_prose():
    c = cap.reel_caption(WHISPER_TITLE, NO_URL_DESC)
    assert "mkdir" not in c and "defaults write" not in c and "#shorts" not in c
    assert "The model is about 1.6 GB." in c


def test_reel_caption_raises_instead_of_building_a_leaky_caption(monkeypatch):
    monkeypatch.setattr(cap, "_prose_paragraphs", lambda d: ["Run it again. brew cleanup"], raising=True)
    monkeypatch.setattr(cap, "is_command_line", lambda s: False, raising=True)
    monkeypatch.setattr(cap.comp, "sentences", lambda p: ["Open https://example.com now."], raising=True)
    with pytest.raises(cap.CaptionError, match="a link"):
        cap.reel_caption("Test title", "anything")


def test_command_line_check_leaves_prose_and_titles_alone():
    for line in ["Open System Settings and click Desktop and Dock.", "model file not found. You installed whisper-cli.",
                 "Homebrew installs the program but not the speech model.", "Run it again with the model path."]:
        assert not cap.is_command_line(line), line
    # a title may open with a command word; only the paragraphs after the title are checked
    assert cap.caption_problems("brew cleanup frees almost nothing? Clear the Homebrew cache\n\nLink in bio.\n\n#mac") == []
    assert cap.is_command_line("brew cleanup --prune=all") and cap.is_command_line("$ ls -la")


def test_companion_caption_and_card_words():
    li = "New guide: How to cite a dataset in APA\n\nThe page shows the reference format for a dataset in APA 7.\n\n{link}"
    c = cap.companion_caption(li)
    assert "{link}" not in c and "http" not in c and "Link in bio." in c and "#academicwriting" in c
    w = cap.card_words(li)
    assert w == {"title": "How to cite a dataset in APA", "kicker": "Guide",
                 "sub": "The page shows the reference format for a dataset in APA 7.", "bg": "research"}
    assert cap.card_words("Panely 1.1.0 is out.\n\nWindows resize together.")["kicker"] == "Release"


# ---------------------------------------------------------------- reel builder
class FakeRun:
    """Answers ffprobe with a scripted stream and makes the output file for ffmpeg and Chrome."""

    def __init__(self, src_info, out_info=(1080, 1920)):
        self.src_info, self.out_info, self.cmds = src_info, out_info, []

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)

        class R:
            returncode, stderr, stdout = 0, "", ""
        r = R()
        if "ffprobe" in cmd[0]:
            w, h, d = self.src_info if "reel.mp4" not in cmd[-1] else (*self.out_info, min(self.src_info[2], 179.5))
            r.stdout = json.dumps({"format": {"duration": str(d)},
                                   "streams": [{"codec_type": "video", "width": w, "height": h}, {"codec_type": "audio"}]})
        elif "ffmpeg" in cmd[0]:
            Path(cmd[-1]).write_bytes(MP4)
        else:   # chrome
            png = next(a for a in cmd if a.startswith("--screenshot=")).split("=", 1)[1]
            Image.new("RGB", (1080, 1920)).save(png)
        return r


def test_vertical_short_is_scaled_not_framed(tmp_path):
    run = FakeRun((1080, 1920, 58.0))
    meta = render.reel(mp4(tmp_path / "s.mp4"), tmp_path / "o" / "reel.mp4", run=run)
    assert meta == {"duration": 58.0, "width": 1080, "height": 1920, "trimmed": False, "framed": False}
    assert not any("chrome" in c[0].lower() for c in run.cmds)


def test_long_landscape_video_is_framed_and_trimmed(tmp_path, monkeypatch):
    monkeypatch.setenv("PL_CHROME", "/fake/chrome")
    run = FakeRun((1920, 1080, 600.0))
    meta = render.reel(mp4(tmp_path / "l.mp4"), tmp_path / "o" / "reel.mp4", title="T", run=run)
    assert meta["framed"] and meta["trimmed"] and meta["duration"] <= 180
    ff = next(c for c in run.cmds if "ffmpeg" in c[0])
    assert "-filter_complex" in ff and "179.50" in ff and "+faststart" in ff


def test_too_short_video_is_refused(tmp_path):
    with pytest.raises(Exception, match="at least"):
        render.reel(mp4(tmp_path / "s.mp4"), tmp_path / "reel.mp4", run=FakeRun((1080, 1920, 1.0)))


# ---------------------------------------------------------------- pipeline
def posted_linkedin(env, text, posted_at=NOW - dt.timedelta(hours=1), iid="li"):
    it = items.create(iid, ["linkedin"], "https://purplelink.llc/guides/cite-dataset/", "daily-guide")
    it.sections = {"default": text}
    it.meta.update(status="posted", results={"linkedin": {"status": "posted", "posted_at": items.iso(posted_at)}})
    it.save()
    return it


def fake_card(path, title, kicker, sub, foot, bg):
    return jpeg(path)


OK_LINK = [("GET", "purplelink.llc/guides/", Resp(200, b"ok"))]


def run_ig(cfg, **kw):
    return igp.run(FakeHttp(OK_LINK), cfg, when=kw.pop("when", NOW), say=lambda s: None, render_card=fake_card, **kw)


def test_companion_is_queued_for_a_posted_linkedin_post(env, cfg):
    li = posted_linkedin(env, "New guide: How to cite a dataset in APA\n\nThe page shows the reference format for a "
                              "dataset in APA 7.\n\n{link}")
    res = run_ig(cfg)
    assert res["status"] == "ok" and len(res["queued"]) == 1
    it = items.find(res["queued"][0])
    assert it.platforms == ["instagram"] and it.meta["source"] == "instagram-companion"
    assert it.meta["approved_by"] == items.IG_STANDING_BY and it.approval_valid()[0]
    assert it.images_for("instagram")[0]["alt"].startswith("Purplelink card")
    assert items.parse_time(it.meta["scheduled_at"]) == NOW + dt.timedelta(minutes=2)
    assert run_ig(cfg)["queued"] == []            # never twice
    assert igp.read_state()["companions"][str(li.id)] == it.id


def test_one_dollar_posts_get_no_instagram_companion(env, cfg):
    for iid, camp in (("odl", "one-dollar-launch"), ("odd", "one-dollar-daily")):
        it = items.create(iid, ["linkedin"], "https://purplelink.llc/labs/one-dollar/", camp)
        it.sections = {"default": "Day 1 of trying to make a million dollars, one dollar at a time.\n\n{link}"}
        it.meta.update(status="posted", results={"linkedin": {"status": "posted", "posted_at": items.iso(NOW - dt.timedelta(hours=1))}})
        it.save()
    assert run_ig(cfg)["queued"] == []


def test_gate_blocks_hype_and_notifies(env, cfg):
    posted_linkedin(env, "New guide: The ultimate guide!\n\nIt is amazing.\n\n{link}")
    res = run_ig(cfg)
    assert res["queued"] == [] and res["skipped"] and env.notes
    assert "voice" in res["skipped"][0][1][0]


def test_old_or_unposted_linkedin_items_are_ignored(env, cfg):
    posted_linkedin(env, "New guide: Old one\n\nThe page shows the reference format.\n\n{link}",
                    posted_at=NOW - dt.timedelta(days=5), iid="old")
    draft = items.create("d", ["linkedin"], "https://purplelink.llc/", "x-y")
    draft.sections["default"] = "Draft. {link}"
    draft.save()
    assert run_ig(cfg)["queued"] == []


def test_reel_from_the_inbox_is_queued_and_the_daily_cap_holds(env, cfg):
    for n, vid in enumerate(["AAAAAAAAAA1", "AAAAAAAAAA2", "AAAAAAAAAA3", "AAAAAAAAAA4"]):
        d = igp.reels_dir() / vid
        mp4(d / "reel.mp4")
        (d / "entry.json").write_text(json.dumps({
            "youtube_id": vid, "also": [], "title": f"Spotlight fix part {n + 1}", "description": HOWTO_DESC,
            "link": "https://purplelink.llc/guides/x/", "added": items.iso(NOW), "duration": 50.0, "width": 1080,
            "height": 1920, "trimmed": False, "framed": False}))
    res = run_ig(cfg)
    assert len(res["queued"]) == 3                 # max_per_day
    times = sorted(items.parse_time(items.find(i).meta["scheduled_at"]) for i in res["queued"])
    assert times[1] - times[0] >= dt.timedelta(minutes=90)
    it = items.find(res["queued"][0])
    assert it.meta["source"] == "instagram-reel" and it.video()["alt"].startswith("Video: ")
    assert "Link in bio." in it.render("instagram") and it.approval_valid()[0]


def test_disabled_and_paused_queue_nothing(env, cfg):
    posted_linkedin(env, "New guide: How to cite a dataset in APA\n\nThe page shows the reference format.\n\n{link}")
    cfg["platforms"]["instagram"]["enabled"] = False
    assert run_ig(cfg)["status"] == "disabled"
    cfg["platforms"]["instagram"]["enabled"] = True
    env.home.mkdir(parents=True, exist_ok=True)
    (env.home / "PAUSE").touch()
    assert run_ig(cfg)["status"] == "paused"
    assert all("instagram" not in i.platforms for i in items.list_items())


def test_dry_run_builds_but_writes_nothing(env, cfg):
    posted_linkedin(env, "New guide: How to cite a dataset in APA\n\nThe page shows the reference format.\n\n{link}")
    cfg["platforms"]["instagram"]["enabled"] = False
    res = run_ig(cfg, dry_run=True)
    assert res["status"] == "dry-run" and len(res["would_queue"]) == 1
    assert len(items.list_items()) == 1 and not igp.state_file().exists()


def test_scan_flags_uploads_without_a_reel_once(env, cfg):
    d = igp.reels_dir() / "SHORT000001"
    d.mkdir(parents=True)
    (d / "entry.json").write_text(json.dumps({"youtube_id": "SHORT000001", "also": [], "added": items.iso(NOW)}))
    feed = ("<feed>" + "".join(f"<entry><yt:videoId>{v}</yt:videoId><title>{t}</title><published>{p}</published></entry>"
                               for v, t, p in [("SHORT000001", "s", "2026-10-23T10:00:00+00:00"),
                                               ("LONG0000001", "long", "2026-10-23T10:00:00+00:00"),
                                               ("OTHER000001", "tour", "2026-10-22T10:00:00+00:00"),
                                               ("OLD00000001", "old", "2026-09-01T10:00:00+00:00")]) + "</feed>")
    h = FakeHttp([("GET", "feeds/videos.xml", Resp(200, feed.encode()))])
    ledger = [{"long_id": "LONG0000001", "short_id": "SHORT000001"}]
    miss = igp.scan(h, cfg, when=NOW, say=lambda s: None, ledger=ledger, cid="UCx")
    assert [v["id"] for v in miss] == ["OTHER000001"] and len(env.notes) == 1
    igp.scan(h, cfg, when=NOW, say=lambda s: None, ledger=ledger, cid="UCx")
    assert len(env.notes) == 1                     # once per video


def test_bio_links_list_posted_items_with_instagram_utm(env, cfg):
    ig_item(env, images=[{"path": str(jpeg(env.tmp / "c.jpg")), "alt": "x"}],
            instagram={"kind": "companion", "title": "How to cite a dataset"},
            results={"instagram": {"status": "posted", "posted_at": items.iso(NOW)}})
    rows = igp.links(cfg, 12)
    assert rows == [{"title": "How to cite a dataset", "kind": "companion", "date": "2026-10-23",
                     "url": "https://purplelink.llc/guides/x/?utm_source=instagram&utm_medium=social&utm_campaign=ig-test"}]
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return type("R", (), {"returncode": 0})()
    assert igp.sync_links(cfg, say=lambda s: None, run=run) is True
    assert calls[0][:4] == ["netlify", "blobs:set", "instagram-links", "latest.json"]
    assert igp.sync_links(cfg, say=lambda s: None, run=run) is False     # unchanged: no second upload


def test_video_env_file_is_read_without_printing(env, cfg, capsys):
    got = media.read_env_file(cfg["media"]["video"]["env_file"])
    assert set(got) == set(media.VIDEO_ENV_KEYS) and capsys.readouterr().out == ""


def test_reel_caption_adds_the_app_tag_and_skips_title_repeats():
    desc = ("BatteryMeter is a free battery meter for the Mac menu bar. It shows charge and the rate per hour.\n\n"
            "Download: https://purplelink.llc/batterymeter/")
    c = cap.reel_caption("BatteryMeter: a free battery meter for the Mac menu bar", desc,
                         extra_tags=cap.app_tags_for_link("https://purplelink.llc/batterymeter/"))
    assert c.count("free battery meter") == 1 and "It shows charge and the rate per hour." in c
    assert c.endswith("#macbattery #mac #macos")
    assert cap.app_tags_for_link("https://www.youtube.com/watch?v=x") == []


class FakeHub:
    """The two calls hub_tag makes, with a taken-tag set like the real hub's used_contents."""

    def __init__(self, taken=()):
        self.taken = set(taken)

    @staticmethod
    def site_path(url):
        return "/x/" if url.startswith("https://purplelink.llc/") else None

    @staticmethod
    def paths():
        return {}

    def make_utm(self, p, url, asset, channel, source="", campaign="", medium="", content=""):
        tag, n = content, 2
        while tag in self.taken:
            tag, n = f"{content}-{n}", n + 1
        self.taken.add(tag)
        return f"{url}?utm_source={source}&utm_medium={medium}&utm_campaign={campaign}&utm_content={tag}"


def test_each_reel_gets_its_own_tag_in_the_bio_link(env, cfg):
    hub = FakeHub(taken={"AAAAAAAAAA1-reel"})
    assert igp.hub_tag("https://purplelink.llc/guides/x/", "AAAAAAAAAA1", hub) == "AAAAAAAAAA1-reel-2"
    assert igp.hub_tag("https://www.youtube.com/watch?v=AAAAAAAAAA1", "AAAAAAAAAA1", hub) == ""
    entry = {"youtube_id": "AAAAAAAAAA2", "title": "Spotlight fix", "description": HOWTO_DESC, "duration": 50.0,
             "width": 1080, "height": 1920, "link": "https://purplelink.llc/guides/x/", "utm_content": "howto-x-reel"}
    it = igp.reel_item(entry, items.iso(NOW))
    assert it.meta["utm_content"] == "howto-x-reel"
    it.meta["results"] = {"instagram": {"status": "posted", "posted_at": items.iso(NOW)}}
    it.path.parent.mkdir(parents=True, exist_ok=True)
    it.save()
    url = igp.links(cfg, 12)[0]["url"]
    assert url.endswith("utm_campaign=ig-reel&utm_content=howto-x-reel")


def test_business_login_link_code_and_exchange():
    from socialpost import setup as st
    url = st.ig_authorize_url("123", "STATE")
    assert url.startswith("https://www.instagram.com/oauth/authorize?client_id=123&redirect_uri=")
    assert "scope=instagram_business_basic%2Cinstagram_business_content_publish" in url and "state=STATE" in url
    back = "https://purplelink.llc/instagram/?code=AQBabc&state=STATE#_"
    assert st.ig_code_from(back, "STATE") == "AQBabc"
    assert st.ig_code_from(back, "OTHER") is None             # a sign-in this run did not start
    assert st.ig_code_from("AQBabc#_", "STATE") == "AQBabc"   # the bare code works too
    h = FakeHttp([("POST", "api.instagram.com/oauth/access_token", jresp({"access_token": "SHORT", "user_id": 1}))])
    assert st.ig_exchange_code(h, "123", "SECRET", "AQBabc") == ("SHORT", "")
    assert h.calls[0]["form"]["redirect_uri"] == "https://purplelink.llc/instagram/" and "SECRET" not in h.calls[0]["url"]
    bad = FakeHttp([("POST", "oauth/access_token", jresp({"error_message": "code SECRET used"}, status=400))])
    tok, err = st.ig_exchange_code(bad, "123", "SECRET", "AQBabc")
    assert tok is None and "SECRET" not in err and "400" in err


def test_setup_stores_nothing_for_a_rejected_or_wrong_token(env, monkeypatch, capsys):
    from socialpost import setup as st, sysutil
    stored = []
    monkeypatch.setattr(sysutil, "keychain_set", lambda *a: stored.append(a))
    answers = iter(["not-a-token"])
    monkeypatch.setattr(st, "_ask_secret", lambda label, required=True: next(answers))
    assert st._setup_instagram(cfgmod.load()) == 1 and not stored
    assert "start with IG" in capsys.readouterr().out
    answers = iter(["IGAAbad", ""])
    monkeypatch.setattr(st, "_ask_secret", lambda label, required=True: next(answers))
    monkeypatch.setattr(st, "build_adapter", lambda cfg, p, secret=None: adapter(
        dict(cfg, platforms={"instagram": {"expected": {}}}), FakeHttp([("GET", "/me?", Resp(401, b"{}"))])))
    assert st._setup_instagram(cfgmod.load()) == 1 and not stored
    assert "Nothing stored" in capsys.readouterr().out


def test_app_tags_cover_latex_errors_and_tools():
    assert cap.app_tags_for_link("https://purplelink.llc/latex-errors/missing-dollar-inserted/") == ["latex"]
    assert cap.app_tags_for_link("https://purplelink.llc/tools/paper-review/") == ["academicwriting"]
    assert cap.app_tags_for_link("https://purplelink.llc/penpause/") == ["dataprivacy"]
    assert cap.app_tags_for_link("https://purplelink.llc/outbound-veil/") == ["dataprivacy"]   # posts from before the rename


# ---------------------------------------------------------------- carousels (comparison guides)
GUIDE_HTML = """<!doctype html><html><body><h1>Best PDF apps for Mac: 3 compared</h1>
<table><thead><tr><th>App</th><th>Price</th><th>Highlight</th><th>Academic extra</th><th>Main limit</th></tr></thead>
<tbody>
<tr><td>Preview</td><td>Free, built in</td><td>Yes</td><td>Redaction and combine</td><td>Cannot edit text</td></tr>
<tr><td>ModernPaper (mine)</td><td>$49 once</td><td>Yes</td><td>OCR and read-aloud</td><td>Cannot edit text</td></tr>
<tr><td>Skim</td><td>Free, open source</td><td>Yes</td><td>SyncTeX with LaTeX</td><td>Not stated</td></tr>
</tbody></table></body></html>"""


def guide_site(root: Path, slug="pdf-apps", html=GUIDE_HTML) -> Path:
    page = root / "site" / "guides" / slug / "index.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(html, encoding="utf-8")
    return root


def test_guide_table_puts_our_app_first_and_drops_empty_cells(tmp_path):
    t = igp.guide_table("https://purplelink.llc/guides/pdf-apps/", guide_site(tmp_path))
    assert t["kicker"] == "Best PDF apps for Mac"
    assert [a["name"] for a in t["apps"]] == ["ModernPaper", "Preview", "Skim"]   # ours first, "(mine)" stripped
    assert [a["ours"] for a in t["apps"]] == [True, False, False]
    labels = [l for l, _ in t["apps"][0]["rows"]]
    assert labels[0] == "Price" and labels[-1] == "Main limit"
    assert all(l != "Main limit" for l, _ in t["apps"][2]["rows"])          # "Not stated" is left off the slide


def test_guide_table_is_none_without_a_marked_app_or_off_site(tmp_path):
    guide_site(tmp_path, html=GUIDE_HTML.replace(" (mine)", ""))
    assert igp.guide_table("https://purplelink.llc/guides/pdf-apps/", tmp_path) is None
    assert igp.guide_table("https://example.com/guides/pdf-apps/", guide_site(tmp_path, "other")) is None
    assert igp.guide_table("https://purplelink.llc/guides/missing/", tmp_path) is None
    assert igp.guide_table("https://purplelink.llc/blog/pdf-apps/", tmp_path) is None


def test_real_pdf_guide_parses_with_modernpaper_first():
    t = igp.guide_table("https://purplelink.llc/guides/best-pdf-apps-for-mac/")
    if t is None:
        pytest.skip("guide not in this checkout")
    assert t["apps"][0]["name"] == "ModernPaper" and t["apps"][0]["ours"] and len(t["apps"]) >= 2
    src = igp.table_source(t)
    for i, a in enumerate(t["apps"], 1):
        assert not igp.vetmod.facts_problems(igp.slide_alt(a, i, len(t["apps"]), t["kicker"]), src)


def test_carousel_post_sends_children_in_order_then_one_parent(env, cfg):
    imgs = []
    for n in range(3):
        p = env.tmp / f"s{n}.jpg"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1080, 1350), (20 + n * 40, 10, 34)).save(p, "JPEG")
        imgs.append({"path": str(p), "alt": f"Slide {n + 1}"})
    it = ig_item(env, images=imgs)
    h = FakeHttp([("GET", "/me?", me()), ("HEAD", "social-media", Resp(200, b"", {"Content-Type": "image/jpeg"})),
                  ("POST", "/1784/media_publish", jresp({"id": "M9"})),
                  ("POST", "/1784/media", [jresp({"id": "K1"}), jresp({"id": "K2"}), jresp({"id": "K3"}),
                                           jresp({"id": "P1"})]),
                  ("GET", "status_code", jresp({"status_code": "FINISHED"})),
                  ("GET", "permalink", jresp({"permalink": "https://www.instagram.com/p/car/"}))])
    r = adapter(cfg, h).post(it)
    assert r.url.endswith("/p/car/")
    forms = [c["form"] for c in h.posts_to("/1784/media") if "media_publish" not in c["url"]]
    kids, parent = forms[:3], forms[3]
    assert [k["alt_text"] for k in kids] == ["Slide 1", "Slide 2", "Slide 3"]
    assert all(k["is_carousel_item"] == "true" and "caption" not in k for k in kids)
    assert len({k["image_url"] for k in kids}) == 3
    assert parent["media_type"] == "CAROUSEL" and parent["children"] == "K1,K2,K3" and "Link in bio." in parent["caption"]
    pubs = h.posts_to("/1784/media_publish")
    assert len(pubs) == 1 and pubs[0]["form"] == {"creation_id": "P1"}


def fake_slide(out, name, rows, kicker="", foot="", ours=False, ours_label="", bg=""):
    return jpeg(out)


def test_companion_of_a_comparison_guide_is_a_carousel(env, cfg, tmp_path, monkeypatch):
    root = guide_site(tmp_path / "repo")
    real = igp.guide_table
    monkeypatch.setattr(igp, "guide_table", lambda link, r=None: real(link, root))
    li = items.create("li", ["linkedin"], "https://purplelink.llc/guides/pdf-apps/", "daily-guide")
    li.sections = {"default": "New guide: Best PDF apps for Mac\n\nThe page compares 3 PDF apps for Mac on price "
                              "and limits.\n\n{link}"}
    li.meta.update(status="posted", results={"linkedin": {"status": "posted", "posted_at": items.iso(NOW)}})
    li.save()
    res = run_ig(cfg, render_slide=fake_slide)
    assert res["status"] == "ok" and len(res["queued"]) == 1, res
    it = items.find(res["queued"][0])
    imgs = it.images_for("instagram")
    assert len(imgs) == 3 and it.meta["instagram"]["carousel"] == 3
    assert imgs[0]["alt"].startswith("Slide 1 of 3 from Best PDF apps for Mac. ModernPaper (our app).")
    assert all(Path(i["path"]).exists() for i in imgs) and it.approval_valid()[0]
