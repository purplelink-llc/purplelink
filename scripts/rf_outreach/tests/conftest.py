import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

STUB_GUARD = '''
import csv, re, sys
cmd = sys.argv[1]
if cmd == "rows":
    rows = list(csv.DictReader(open(sys.argv[2], newline="")))
    nb = 0
    for r in rows:
        if "Blocked Person" in r["name"] or "georgia state" in r["notes"].lower():
            print(f"BLOCKED {r['name']} <{r['email']}>: matches known person (test)"); nb += 1
    print(f"checked {len(rows)}, blocked {nb}, review 0, pass {len(rows)-nb}")
    sys.exit(1 if nb else 0)
if cmd == "lint":
    t = open(sys.argv[2]).read(); bad = []
    if re.search(r"https?://|www\\\\.", t): bad.append("contains a link")
    if "8735 Dunwoody Place" not in t: bad.append("missing the postal address")
    if not re.search(r'reply\\s+"?no\\b', t): bad.append("missing opt-out")
    for b in bad: print("LINT " + b)
    sys.exit(1 if bad else 0)
'''

LIST = """# RubbleFront creator research list

Research date: 2026-10-11.

## Do not pitch (published no-AI policies)

| Name | URL | Size | Contact shown (do not use) | What the page says |
|---|---|---|---|---|
| NoAiChannel | https://www.youtube.com/@NoAiChannel | 5K | none | will not cover |

## Wave 1 (best 50)

| # | Name | Platform and URL | Size | Recent comparable coverage | Language | Submission route | Fit | AI-policy status | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Alpha Tactics | YouTube https://www.youtube.com/@AlphaTactics | 14.8K subscribers (header) | "Gridfall First Look", 2026-09-25, youtube.com/watch?v=AAAAAAAAAAA; "XCOM Night | Part 2", 2026-09-27, youtube.com/watch?v=BBBBBBBBBBB | English | Description: "Contact: alpha@example-test.org" | 5: tactics weekly | No policy found in About text read; not checked further. | notes |
| 2 | Beta Plays | YouTube https://www.youtube.com/@BetaPlays | 7K subscribers | Dog Soldiers (Into the Breach-style), 2026-10-08, youtube.com/watch?v=CCCCCCCCCCC; Wildfrost run, 2026-10-01, youtube.com/watch?v=DDDDDDDDDDD | English | Business: beta [at] example-test.org | 4: roguelikes | Not checked. | notes |
| 3 | Gamma Hostile | YouTube https://www.youtube.com/@GammaHostile | 9K subscribers | "Foo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEEE; "Bar", 2026-10-02, youtube.com/watch?v=FFFFFFFFFFF | English | gamma@example-test.org | 4 | Slice D reports this creator takes a critical line on AI art in general commentary | n |
| 4 | Delta Deutsch | YouTube https://www.youtube.com/@DeltaDeutsch | 9K subscribers | "Foo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEE1; "Bar", 2026-10-02, youtube.com/watch?v=FFFFFFFFFF1 | German | delta@example-test.org | 4 | Not checked. | n |
| 5 | Epsilon Huge | YouTube https://www.youtube.com/@EpsilonHuge | 135K subscribers | "Foo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEE2; "Bar", 2026-10-02, youtube.com/watch?v=FFFFFFFFFF2 | English | eps@example-test.org | 4 | Not checked. | n |
| 6 | Zeta Old | YouTube https://www.youtube.com/@ZetaOld | 9K subscribers | "Foo", 2026-05-01, youtube.com/watch?v=EEEEEEEEEE3; "Bar", 2026-05-02, youtube.com/watch?v=FFFFFFFFFF3 | English | zeta@example-test.org | 4 | Not checked. | n |
| 7 | Eta NoContact | YouTube https://www.youtube.com/@EtaNoContact | 9K subscribers | "Foo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEE4; "Bar", 2026-10-02, youtube.com/watch?v=FFFFFFFFFF4 | English | None found in the description | 4 | Not checked. | n |
| 8 | Blocked Person | YouTube https://www.youtube.com/@BlockedPerson | 9K subscribers | "Foo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEE5; "Bar", 2026-10-02, youtube.com/watch?v=FFFFFFFFFF5 | English | blocked@example-test.org | 4 | Not checked. | n |
| 9 | Theta Twitch | Twitch https://www.twitch.tv/thetatwitch | 4K followers | Battle Brothers: avg 70 viewers over 100 h | English | theta@example-test.org | 3 | Not checked. | n |
| 10 | Iota OneFact | YouTube https://www.youtube.com/@IotaOneFact | 9K subscribers | "Solo", 2026-10-01, youtube.com/watch?v=EEEEEEEEEE6 | English | iota@example-test.org | 4 | Not checked. | n |

## Long shots (over about 150,000, or poor odds)

- LongShotOne: YouTube https://www.youtube.com/@LongShotOne; 190K subscribers.

"""
MOBILE = """# Mobile list

Size read 2026-10-25.

## Creators

| # | Name | Platform and URL | Size | Recent | Language | Route | Fit | AI | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Mobile Mike | YouTube https://www.youtube.com/@MobileMike | 9K subscribers | "Foo", 2026-10-20, youtube.com/watch?v=GGGGGGGGGGG; "Bar", 2026-10-21, youtube.com/watch?v=HHHHHHHHHHH | English | mike@example-test.org | 3 | Not checked. | n |
"""
PRESS = "# Press\n\n## AI-policy findings (read first)\n\n- PressNoAi: its contact page says no.\n"
CURATORS = "# Curators\n\n## 4. Risk to flag\n\nA.I. Police (6,824 followers, https://store.steampowered.com/curator/1/)\n"
COMMUNITIES = "# Communities\n\n## AI art risk (state factually)\n\n- r/TestSub bans AI.\n"


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Every test runs against a temp HOME and temp state, never the real ~/.purplelink."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("RF_OUTREACH_HOME", str(tmp_path / "state"))
    mk = tmp_path / "marketing"
    mk.mkdir()
    for name, text in (("creators.md", LIST), ("creators-mobile.md", MOBILE), ("press.md", PRESS),
                       ("curators.md", CURATORS), ("communities.md", COMMUNITIES)):
        (mk / name).write_text(text)
    monkeypatch.setenv("RF_MARKETING_DIR", str(mk))
    g = tmp_path / "stub_guard.py"
    g.write_text(STUB_GUARD)
    monkeypatch.setenv("RF_GUARD_PATH", str(g))
    monkeypatch.setenv("PURPLELINK_QUEUE", str(tmp_path / "queue"))
    monkeypatch.setenv("RF_QUEUE_OFFLINE", "1")   # the queue lint must not resolve URLs: no network in tests
    for k in ("RF_YOUTUBE_API_KEY", "RF_TWITCH_CLIENT_ID", "RF_TWITCH_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path
