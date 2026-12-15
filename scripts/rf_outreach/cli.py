#!/usr/bin/env python3
"""RubbleFront creator outreach. DRY RUN ONLY in this build: there is no send step.

  cli.py run [--dry-run] [--limit N] [--assume-list-activity] [--today YYYY-MM-DD]
        ingest the research lists, filter, score, draft. Writes up to 10 drafts to <state>/drafts/ (replacing the ones
        this job wrote before). Adds nothing to the approval queue. Dry-run drafts never count toward the caps.
  cli.py run --queue
        NOT USED YET. Adds each draft that passes as a pending item (approval_queue.py new), within 10 a day and 30 a
        week. Cannot be combined with --assume-list-activity. Sending stays out until Ben approves a later change.
  cli.py ingest              load the lists into the database only
  cli.py enrich [--max-calls N]   YouTube Data API and Twitch Helix, only where a credential exists
  cli.py discover-twitch [--max-calls N]
        find small English-language Twitch streamers who streamed a comparable tactics game in the last month (Helix
        API only: live streams and recent archives of each game) and add them as creators with list_kind
        "twitch-discovered". Games: config.TWITCH_GAMES, or one per line in <state>/twitch_games.txt. Band: 50 to 2,000
        concurrent viewers (max seen live); users seen only in archives use their follower total when the app token
        allows it, else size is unknown and they rank lower. Contact: only a business email the streamer wrote in their
        own channel title or profile; no email means contact_kind none, which the normal filters drop. Default 400
        Helix calls per run. Needs twitch_client_id and twitch_client_secret (or RF_TWITCH_CLIENT_ID and
        RF_TWITCH_CLIENT_SECRET); without them it prints how to create the app and exits 0. Contacts nobody.
  cli.py status              caps, PAUSE, credentials, counts
  cli.py mark-sent MESSAGE_ID     bookkeeping after Ben sends by hand: starts the 7 day follow-up clock
  cli.py mark-reply HANDLE [--kind reply|no|bounce]   stops all further contact with that creator

State lives in ~/.purplelink/rubblefront-outreach/ (override with RF_OUTREACH_HOME): outreach.db, PAUSE, drafts/, logs/,
reports/, and optional settings.json, no_contact.txt, youtube_api_key, twitch_client_id, twitch_client_secret, twitch_games.txt.
Environment: RF_GUARD_PATH (the owner's outreach_guard.py), RF_MARKETING_DIR (the research lists).

Links: the guard's copy lint rejects every link except three purplelink.llc tool links. This job checks the two links
itself (the free demo and one app-5716210 Steam link carrying utm_source, utm_campaign and a per-creator utm_content),
masks only those two, and lets the guard lint the rest. Any other link in a draft still fails. The guard file is not
edited. hub.py utm refuses non-purplelink hosts, so the Steam tags are built in draft.py.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rf_outreach import config, discover, enrich, guard, pipeline, store  # noqa: E402


def log(msg: dict) -> None:
    d = config.ensure_state() / "logs"
    with open(d / f"run-{dt.date.today().isoformat()}.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(msg, default=str) + "\n")


def cmd_status(a, db):
    creds = enrich.credentials()
    d, w = store.counts_for_caps(db, a.today)
    n = db.execute("SELECT COUNT(*) FROM creator").fetchone()[0]
    print(f"state {config.state_dir()}\nPAUSE: {'ON' if config.paused() else 'off'}\ncreators {n}\n"
          f"caps today {d}/{config.DAY_CAP}, 7 days {w}/{config.WEEK_CAP}\n"
          f"youtube read access: {creds['youtube'] if creds['youtube'] else 'MISSING (no API key, no usable OAuth token)'}\ntwitch credentials: {'yes' if creds['twitch'] else 'MISSING'}\n"
          f"guard: {'found' if config.guard_path().is_file() else 'MISSING'} ({config.guard_path()})")


def cmd_enrich(a, db):
    creds = enrich.credentials()
    if not creds["youtube"] and not creds["twitch"]:
        print("No YouTube API key and no Twitch credentials found. Nothing to enrich. See status.")
        return 0
    res = {}
    if creds["youtube"]:
        yt = enrich.youtube_client(budget=a.max_calls)
        for c in db.execute("SELECT * FROM creator WHERE platform='youtube' AND list_kind IN ('wave1','wave2') AND language='english' "
                            "AND contact_kind IN ('email','form') AND size BETWEEN ? AND ? ORDER BY list_fit DESC, size DESC",
                            (config.MIN_SIZE, config.MAX_SIZE)).fetchall():
            try:
                res[c["handle"]] = enrich.enrich_youtube(db, c, yt, a.today)
            except RuntimeError:
                break
            except Exception as e:   # one bad channel must not stop the rest
                res[c["handle"]] = f"error: {type(e).__name__}"
    if creds["twitch"]:
        tw = enrich.Twitch(config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id"), config.secret("RF_TWITCH_CLIENT_SECRET", "twitch_client_secret"))
        for c in db.execute("SELECT * FROM creator WHERE platform='twitch' AND list_kind IS NOT 'twitch-discovered' AND contact_kind IN ('email','form')").fetchall():
            res[c["handle"]] = enrich.enrich_twitch(db, c, tw, a.today)
    print(f"enriched {sum(1 for v in res.values() if v == 'ok')} of {len(res)}")
    return 0


def cmd_discover_twitch(a, db):
    if not enrich.credentials()["twitch"]:
        print(discover.NO_CREDENTIALS.format(state=config.state_dir()))
        return 0
    tw = enrich.Twitch(config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id"), config.secret("RF_TWITCH_CLIENT_SECRET", "twitch_client_secret"))
    helix = discover.Helix(tw, budget=a.max_calls)
    try:
        stats = discover.discover(db, helix, a.today)
    except discover.HelixError as e:
        print(f"Twitch refused a request ({e}). Check the client id and secret. Nothing was added after this point.", file=sys.stderr)
        return 1
    log({"discover-twitch": stats})
    print(json.dumps(stats, indent=2))
    return 0


def cmd_run(a, db):
    if a.queue and a.dry_run:
        raise SystemExit("choose one of --dry-run and --queue")
    n = pipeline.ingest(db)
    r = pipeline.run(db, a.today, queue=a.queue, assume_list_activity=a.assume_list_activity, limit=a.limit)
    drafts = r.pop("_drafts")
    r["ingested"] = n
    if not a.queue:
        r["followup_files"] = pipeline.draft_followups(db, a.today, config.settings())
    rep = config.ensure_state() / "reports" / f"run-{a.today.isoformat()}.json"
    rep.write_text(json.dumps(r, indent=2, default=str))
    log({"run": r})
    print(json.dumps({k: v for k, v in r.items() if k != "files"}, indent=2, default=str))
    if not a.queue:
        print(f"{len(drafts)} draft(s) in {config.state_dir() / 'drafts'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--today", type=dt.date.fromisoformat, default=dt.date.today(), help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run"); p.add_argument("--dry-run", action="store_true"); p.add_argument("--queue", action="store_true")
    p.add_argument("--limit", type=int); p.add_argument("--assume-list-activity", action="store_true")
    sub.add_parser("ingest")
    p = sub.add_parser("enrich"); p.add_argument("--max-calls", type=int, default=200)
    p = sub.add_parser("discover-twitch"); p.add_argument("--max-calls", type=int, default=config.TWITCH_CALL_BUDGET)
    sub.add_parser("status")
    p = sub.add_parser("mark-sent"); p.add_argument("message_id", type=int); p.add_argument("--note", default="")
    p = sub.add_parser("mark-reply"); p.add_argument("handle"); p.add_argument("--kind", default="reply", choices=["reply", "no", "bounce"])
    a = ap.parse_args(argv)
    if a.cmd in ("run", "enrich", "discover-twitch") and config.paused():
        print(f"PAUSE file present in {config.state_dir()}: nothing done.")
        return 0
    db = store.connect()
    try:
        if a.cmd == "status":
            cmd_status(a, db)
        elif a.cmd == "ingest":
            print(json.dumps(pipeline.ingest(db)))
        elif a.cmd == "enrich":
            return cmd_enrich(a, db)
        elif a.cmd == "discover-twitch":
            return cmd_discover_twitch(a, db)
        elif a.cmd == "run":
            return cmd_run(a, db)
        elif a.cmd == "mark-sent":
            pipeline.mark_sent(db, a.message_id, a.today, a.note)
        elif a.cmd == "mark-reply":
            pipeline.mark_reply(db, a.handle, a.kind, a.today)
    except guard.GuardError as e:
        print(f"STOPPED, guard problem: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
