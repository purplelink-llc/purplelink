"""discover-twitch with fixtures only: a fake Helix, a temp state dir, no network."""
import datetime as dt
import time
import urllib.parse

import pytest

from rf_outreach import cli, config, discover, draft, enrich, filters, pipeline, store

TODAY = dt.date(2026, 12, 15)


class FakeAuth:
    def _headers(self):
        return {}


class FakeHelix:
    """Routes Helix URLs to canned data. Records every call."""

    def __init__(self, games=None, streams=None, videos=None, followers=None, pages=None):
        self.games = games or {"MENACE": ("1", "MENACE")}
        self.streams, self.videos = streams or {}, videos or {}
        self.users, self.channels, self.followers = {}, {}, followers
        self.pages = pages or {}
        self.calls = []

    def __call__(self, url, headers):
        u = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(u.query)
        path = u.path.replace("/helix/", "")
        self.calls.append((path, q))

        def one(k):
            return q.get(k, [""])[0]
        if path == "games":
            g = self.games.get(one("name"))
            return {"data": [{"id": g[0], "name": g[1]}] if g else []}, {}
        if path == "search/categories":
            return {"data": [{"id": i, "name": n} for i, n in self.pages.get("categories", [])]}, {}
        if path in ("streams", "videos"):
            src = (self.streams if path == "streams" else self.videos).get(one("game_id"), [])
            pg = self.pages.get(path, 100)
            start = int(one("after") or 0)
            nxt = start + pg
            return {"data": src[start:nxt], "pagination": {"cursor": str(nxt)} if nxt < len(src) else {}}, {}
        if path == "users":
            return {"data": [self.users[i] for i in q["id"] if i in self.users]}, {}
        if path == "channels":
            return {"data": [self.channels[i] for i in q["broadcaster_id"] if i in self.channels]}, {}
        if path == "channels/followers":
            if self.followers is None:
                raise discover.HelixError(401)
            return {"total": self.followers.get(one("broadcaster_id"), 0)}, {}
        raise AssertionError(path)

    def n(self, path):
        return sum(1 for c in self.calls if c[0] == path)


def stream(uid, login, viewers, lang="en"):
    return {"user_id": uid, "user_login": login, "user_name": login.title(), "viewer_count": viewers, "language": lang,
            "started_at": "2026-12-15T10:00:00Z"}


def vod(uid, login, vid, title="Run", date="2026-12-10", lang="en"):
    return {"user_id": uid, "user_login": login, "user_name": login.title(), "title": title, "language": lang,
            "created_at": date + "T10:00:00Z", "url": f"https://www.twitch.tv/videos/{vid}"}


def with_info(fake, *specs):
    """(user id, login, email or None, broadcaster language)"""
    for spec in specs:
        uid, login, email = spec[:3]
        lang = spec[3] if len(spec) > 3 else "en"
        fake.users[uid] = {"id": uid, "login": login, "display_name": login.title(),
                           "description": f"Business: {email}" if email else "tactics fan"}
        fake.channels[uid] = {"broadcaster_id": uid, "broadcaster_language": lang, "title": "MENACE night"}
    return fake


def run(fake, db=None, names=("MENACE",), budget=400):
    db = db or store.connect()
    h = discover.Helix(FakeAuth(), fetch=fake, budget=budget, sleep=lambda s: None)
    return db, discover.discover(db, h, TODAY, names=list(names))


def row(db, login):
    return db.execute("SELECT * FROM creator WHERE key=?", (f"twitch:{login}",)).fetchone()


def codes(db, r):
    return [c for c, _ in filters.static_reasons(db, r, TODAY, False, store)]


def test_game_ids_are_cached_in_the_state_db():
    db = store.connect()
    fake = FakeHelix(games={"MENACE": ("1", "MENACE")})
    h = discover.Helix(FakeAuth(), fetch=fake, sleep=lambda s: None)
    assert discover.resolve_games(db, h, ["MENACE", "Nope Game"], TODAY) == {"MENACE": [("1", "MENACE")]}
    assert h.used == 3   # games, then games and a category search for the miss
    h2 = discover.Helix(FakeAuth(), fetch=fake, sleep=lambda s: None)
    assert discover.resolve_games(db, h2, ["MENACE", "Nope Game"], TODAY + dt.timedelta(days=5)) == {"MENACE": [("1", "MENACE")]}
    assert h2.used == 0   # hits and the recent miss come from the cache
    h3 = discover.Helix(FakeAuth(), fetch=fake, sleep=lambda s: None)
    discover.resolve_games(db, h3, ["Nope Game"], TODAY + dt.timedelta(days=31))
    assert h3.used == 2   # a miss is retried after 30 days


def test_family_name_falls_back_to_category_search():
    db = store.connect()
    fake = FakeHelix(games={}, pages={"categories": [("7", "Fire Emblem: Three Houses"), ("8", "Fire Pro Wrestling")]})
    h = discover.Helix(FakeAuth(), fetch=fake, sleep=lambda s: None)
    assert discover.resolve_games(db, h, ["Fire Emblem"], TODAY) == {"Fire Emblem": [("7", "Fire Emblem: Three Houses")]}


def test_games_come_from_config_and_the_state_file():
    assert "Tactical Breach Wizards" in config.twitch_games() and len(config.twitch_games()) == 18
    config.ensure_state()
    (config.state_dir() / "twitch_games.txt").write_text("# mine\nMENACE\n\nWildfrost  # roguelike\n")
    assert config.twitch_games() == ["MENACE", "Wildfrost"]


def test_pagination_follows_the_cursor():
    fake = with_info(FakeHelix(streams={"1": [stream(str(i), f"s{i}", 100) for i in range(7)]}, pages={"streams": 3}),
                     *[(str(i), f"s{i}", f"s{i}@own-test.org") for i in range(7)])
    db, st = run(fake)
    assert fake.n("streams") == 3 and st["candidates"] == 7 and st["added"] == 7


def test_size_band_live_viewers():
    fake = with_info(FakeHelix(streams={"1": [stream("1", "tiny", 49), stream("2", "low", 50), stream("3", "top", 2000), stream("4", "big", 2001)]}),
                     ("1", "tiny", "a@own-test.org"), ("2", "low", "b@own-test.org"), ("3", "top", "c@own-test.org"), ("4", "big", "d@own-test.org"))
    db, st = run(fake)
    assert row(db, "tiny") is None and row(db, "big") is None and st["out_of_band"] == 2
    assert row(db, "low")["size"] == 50 and row(db, "top")["size_kind"] == "viewers"
    assert "size_band" not in codes(db, row(db, "low"))   # the viewer band, not the 500 follower floor


def test_max_viewers_seen_is_kept_and_vod_only_uses_follower_total():
    fake = with_info(FakeHelix(streams={"1": [stream("1", "live", 80), stream("1", "live", 300)]},
                               videos={"1": [vod("2", "vodonly", 11)]}, followers={"2": 1500}),
                     ("1", "live", "l@own-test.org"), ("2", "vodonly", "v@own-test.org"))
    db, st = run(fake)
    assert row(db, "live")["size"] == 300
    v = row(db, "vodonly")
    assert (v["size"], v["size_kind"], v["last_active"]) == (1500, "followers", "2026-12-10")


def test_followers_denied_keeps_rows_with_unknown_size_ranked_lower():
    fake = with_info(FakeHelix(videos={"1": [vod("2", "a", 11), vod("3", "b", 12)]}, followers=None),
                     ("2", "a", "a@own-test.org"), ("3", "b", "b@own-test.org"))
    db, st = run(fake)
    assert fake.n("channels/followers") == 1   # one refusal, then it stops asking
    assert row(db, "a")["size_kind"] == "unknown" and st["size_unknown"] == 2
    assert "size_band" not in codes(db, row(db, "a"))
    live = {"size_kind": "viewers", "size": 300, "list_fit": 3, "games": "MENACE"}
    unknown = {"size_kind": "unknown", "size": None, "list_fit": 3, "games": "MENACE"}
    assert filters.fit_score(live, []) > filters.fit_score(unknown, [])


def test_english_only():
    fake = with_info(FakeHelix(streams={"1": [stream("1", "en1", 100), stream("2", "de1", 100, lang="de")]},
                               videos={"1": [vod("3", "fr1", 5, lang="fr")]}),
                     ("1", "en1", "a@own-test.org"), ("2", "de1", "b@own-test.org"), ("3", "fr1", "c@own-test.org"))
    db, st = run(fake)
    assert row(db, "en1") and row(db, "de1") is None and row(db, "fr1") is None and st["not_english"] == 2
    # tagged en on the stream, but the channel's broadcaster_language says otherwise
    fake2 = with_info(FakeHelix(streams={"1": [stream("4", "chan", 100)]}), ("4", "chan", "c@own-test.org", "fr"))
    _, st2 = run(fake2, db=db)
    assert row(db, "chan") is None and st2["not_english"] == 1


@pytest.mark.parametrize("texts,want", [
    (["MENACE night", "Business: me@mystream-test.org"], "me@mystream-test.org"),
    (["Business: me [at] mystream-test.org"], "me@mystream-test.org"),
    (["", "Management: hello@bigtalent-test.com"], ""),                    # introduced by agency wording
    (["", "Contact hello@topagency-test.com"], ""),                        # agency domain
    (["", "Sponsorships: sponsors@mystream-test.org"], ""),                # sponsor desk local part
    (["", "Ads: ads@mystream-test.org, then biz@mystream-test.org"], "biz@mystream-test.org"),
    (["no email here"], ""),
])
def test_email_extraction_own_vs_agency(texts, want):
    assert discover.extract_email(texts) == want


def test_suppressed_domain_is_not_an_own_email():
    db = store.connect()
    store.add_suppression(db, "domain", "blocked-test.org", "no")
    assert discover.extract_email(["me@blocked-test.org"], db) == ""


def test_no_email_row_is_added_but_dropped_by_the_normal_filter():
    fake = with_info(FakeHelix(streams={"1": [stream("1", "noemail", 200)]}), ("1", "noemail", None))
    db, st = run(fake)
    r = row(db, "noemail")
    assert (r["contact_kind"], r["list_kind"]) == ("none", "twitch-discovered") and st["no_email"] == 1
    assert "no_contact_route" in codes(db, r)


def test_discovered_row_shape_passes_the_other_filters():
    fake = with_info(FakeHelix(streams={"1": [stream("1", "x1", 100)]}), ("1", "x1", "x@own-test.org"))
    db, _ = run(fake)
    r = row(db, "x1")
    assert (r["platform"], r["last_active_src"], r["language"], r["contact_route"]) == ("twitch", "api", "english", "x@own-test.org")
    assert codes(db, r) == []


def test_dedupe_by_login_email_and_suppression():
    db = store.connect()
    pipeline.ingest(db)   # the fixture lists hold one Twitch creator, thetatwitch
    db.execute("UPDATE creator SET contact_kind='email', contact_route='shared@own-test.org' WHERE key='twitch:thetatwitch'")
    store.add_suppression(db, "handle", "supp", "no")
    n = db.execute("SELECT COUNT(*) FROM creator").fetchone()[0]
    fake = with_info(FakeHelix(streams={"1": [stream("1", "thetatwitch", 100), stream("2", "other", 100), stream("3", "supp", 100)]}),
                     ("1", "thetatwitch", "x@own-test.org"), ("2", "other", "shared@own-test.org"), ("3", "supp", "s@own-test.org"))
    _, st = run(fake, db=db)
    assert db.execute("SELECT COUNT(*) FROM creator").fetchone()[0] == n
    assert (st["already_known"], st["email_known"], st["suppressed"]) == (1, 1, 1)
    # a second run updates a discovered row instead of duplicating it
    fake2 = with_info(FakeHelix(streams={"1": [stream("5", "newone", 100)]}), ("5", "newone", "n@own-test.org"))
    _, a = run(fake2, db=db)
    _, b = run(fake2, db=db)
    assert (a["added"], b["added"], b["updated"]) == (1, 0, 1)


def test_call_budget_is_a_hard_cap():
    fake = with_info(FakeHelix(streams={"1": [stream(str(i), f"s{i}", 100) for i in range(300)]}),
                     *[(str(i), f"s{i}", f"s{i}@own-test.org") for i in range(300)])
    db, st = run(fake, budget=6)
    assert len(fake.calls) <= 6 and st["calls"] <= 6 and st["stopped"]


def test_rate_limit_header_pauses_and_429_stops():
    slept = []

    class Slow(FakeHelix):
        def __call__(self, url, headers):
            data, _ = super().__call__(url, headers)
            return data, {"Ratelimit-Remaining": "1", "Ratelimit-Reset": str(time.time() + 5)}
    h = discover.Helix(FakeAuth(), fetch=Slow(), sleep=slept.append)
    h.get("games", {"name": "MENACE"})
    assert slept and 5 <= slept[0] <= 7

    def deny(url, headers):
        raise discover.HelixError(429)
    h2 = discover.Helix(FakeAuth(), fetch=deny, sleep=slept.append)
    for _ in range(2):
        with pytest.raises(discover.BudgetExhausted):
            h2.get("games", {})
    assert h2.used == 1   # no further calls after a 429


def test_vod_title_carries_the_game_so_pick_game_finds_it():
    fake = with_info(FakeHelix(games={"XCOM 2": ("9", "XCOM 2")},
                               videos={"9": [vod("1", "vv", 1, "Legend run ep 3", "2026-12-12"), vod("1", "vv", 2, "Legend run ep 2", "2026-12-09")]}),
                     ("1", "vv", "v@own-test.org"))
    db, _ = run(fake, names=["XCOM 2"])
    sig = [dict(s) for s in db.execute("SELECT * FROM signal WHERE creator_id=?", (row(db, "vv")["id"],))]
    assert {s["title"] for s in sig} == {"Legend run ep 3 | XCOM 2", "Legend run ep 2 | XCOM 2"}
    assert all(s["source"] == "twitch-api" and s["kind"] == "video" and s["url"] for s in sig)
    assert draft.pick_game(sig) == "XCOM"
    assert len(draft.pick_facts(sig)) == 2
    assert draft.game_subjects("Plain title | MENACE") == ["menace"]


def test_no_credentials_message_and_exit_zero(capsys):
    assert cli.main(["discover-twitch"]) == 0
    out = capsys.readouterr().out
    for needle in ("dev.twitch.tv/console", "http://localhost", "Application Integration", "twitch_client_id",
                   "twitch_client_secret", "RF_TWITCH_CLIENT_ID", "RF_TWITCH_CLIENT_SECRET", str(config.state_dir())):
        assert needle in out
    assert not enrich.credentials()["twitch"]
