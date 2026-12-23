#!/usr/bin/env python3
"""Start and read YouTube Test & Compare thumbnail tests through the automation Chrome (port 9340, signed in).

  python3 scripts/yt-abtest.py start VIDEO_ID A.jpg B.jpg C.jpg   # A becomes the current thumbnail, B and C the others
  python3 scripts/yt-abtest.py status [VIDEO_ID ...]               # read results of open tests from Studio

Test & Compare works on long-form public videos only (not Shorts). Studio splits impressions evenly and picks by
share of watch time; results read Winner, Preferred, or None. Every start is recorded in video/thumbs/ab-tests.json
and in the change log (~/.purplelink/insights/changelog/log_change.py). See video/README.md, "A/B testing".
"""
import atexit, datetime as dt, importlib.util, json, os, subprocess, sys, time, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cdp_tab import Tab, may_launch  # noqa: E402
import yt_abtest_lib as lib  # noqa: E402

def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

ytu = _load("ytu", "yt-upload.py")
ytt = _load("ytt", "yt-thumbnail.py")
# the weekly job (llc.purplelink.ytabtest) runs local copies and keeps its own log: YT_ABTEST_LOG overrides the path
LOG = os.environ.get("YT_ABTEST_LOG") or os.path.join(HERE, "..", "video", "thumbs", "ab-tests.json")
CHANGELOG = os.path.expanduser("~/.purplelink/insights/changelog/log_change.py")
WALK = "const all=[];(function w(r){for(const e of r.querySelectorAll('*')){all.push(e);if(e.shadowRoot)w(e.shadowRoot);}})(document);"


PROFILE = os.path.expanduser("~/.photo-automation-chrome")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PURPLELINK_CHANNEL = "UCUv28P5SUzT4RLQOmi3EK8w"  # scripts/yt-channels.json, "purplelink"
# Studio refuses Chrome's headless user agent ("unsupported browser"), so every tab presents the normal one.
VIEWPORT = (1440, 900)
_launched = False  # True when this run started the Chrome on 9340 (and so closes it at exit)
_channel_ok = False


def _debug_port_up():
    try:
        urllib.request.urlopen("http://127.0.0.1:9340/json/version", timeout=3).read()
        return True
    except Exception:
        return False


def _profile_in_use():
    """True when any Chrome process runs with the automation profile (by its link or its real path)."""
    names = {PROFILE, os.path.realpath(PROFILE)}
    out = subprocess.run(["ps", "-axo", "args="], capture_output=True, text=True).stdout
    return any("--user-data-dir=" + n in out for n in names)


def clear_stale_profile_lock():
    """See yt_abtest_lib.clear_stale_profile_lock: only the automation profile, only when no Chrome uses it."""
    return lib.clear_stale_profile_lock(os.path.realpath(PROFILE), _profile_in_use)


def ensure_chrome():
    """Start the automation Chrome (its own signed-in profile) when nothing answers on port 9340.
    Headless by default so it never takes focus; set YT_ABTEST_HEADFUL=1 to watch it."""
    if not may_launch():
        return
    clear_stale_profile_lock()
    args = [CHROME, "--remote-debugging-port=9340", f"--user-data-dir={PROFILE}", "--no-first-run",
            "--no-default-browser-check"]
    if not os.environ.get("YT_ABTEST_HEADFUL"):
        args.append("--headless=new")
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    global _launched
    _launched = True
    atexit.register(_close_launched_chrome)
    for _ in range(30):
        time.sleep(1)
        if _debug_port_up():
            time.sleep(4)
            return
    raise SystemExit("automation Chrome did not start on port 9340")


def _close_launched_chrome():
    """Close the headless Chrome this run started, so other jobs do not find a stray one on port 9340.
    A Chrome that was already running (Ben's watched session, another job's) is left alone."""
    if not _launched:
        return
    try:
        import websocket
        ws_url = json.load(urllib.request.urlopen("http://127.0.0.1:9340/json/version", timeout=3))["webSocketDebuggerUrl"]
        ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
        ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
        ws.close()
    except Exception:
        pass


def _new_tab(url):
    """A tab with the normal (non-headless) user agent, then navigated to url."""
    tab = Tab.new("about:blank")
    ua = (tab.eval("navigator.userAgent") or "").replace("HeadlessChrome", "Chrome")
    tab.send("Network.setUserAgentOverride", userAgent=ua)
    # headless Chrome opens a ~735 px wide page; Studio's dialogs are wider, and a click outside the page does nothing
    tab.send("Emulation.setDeviceMetricsOverride", width=VIEWPORT[0], height=VIEWPORT[1], deviceScaleFactor=0, mobile=False)
    tab.send("Page.navigate", url=url)
    return tab


def ensure_channel():
    """The automation profile's Google account manages many channels and Studio shows whichever was used last
    (video pages of another channel say "Oops, something went wrong"). Switch to Purplelink once per run."""
    global _channel_ok
    if _channel_ok:
        return
    tab = _new_tab("https://studio.youtube.com/")
    try:
        tab.wait_idle(3)
        try:
            ytu.wait_for(tab, "location.href.includes('/channel/') || location.hostname==='accounts.google.com'", 30, 1)
        except TimeoutError:
            pass
        if urllib.parse.urlparse(tab.eval("location.href") or "").hostname == "accounts.google.com":
            raise SystemExit("needs sign-in: the automation Chrome profile is signed out of Studio (Ben signs in; never automated)")
        if PURPLELINK_CHANNEL not in (tab.eval("location.href") or ""):
            tab.click("#avatar-btn")
            time.sleep(2)
            tab.click_text("Switch account")
            time.sleep(3)
            pos = tab.eval("(()=>{" + WALK + "const e=all.find(x=>x.tagName==='YTD-ACCOUNT-ITEM-RENDERER'&&/^Purplelink\\b/.test(x.innerText.trim()));"
                           "if(!e) return null; const r=e.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]})()")
            if not pos:
                raise SystemExit("Studio account list has no Purplelink channel; is the automation profile signed in?")
            tab.tap(pos[0], pos[1], pause=8)
            if PURPLELINK_CHANNEL not in (tab.eval("location.href") or ""):
                raise SystemExit("could not switch Studio to the Purplelink channel")
    finally:
        tab.close()
    _channel_ok = True


def _open(vid):
    ensure_chrome()
    ensure_channel()
    tab = _new_tab(f"https://studio.youtube.com/video/{vid}/edit")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:9340/json/activate/{tab.info['id']}", timeout=5).read()
    except Exception:
        pass
    tab.wait_idle(10)
    ytu.wait_for(tab, "document.querySelectorAll('#textbox').length >= 2", 60)
    time.sleep(3)
    return tab


def _tap(tab, find_js, what, hover=False):
    pos = tab.eval("(()=>{" + WALK + find_js + "if(!e) return null; e.scrollIntoView({block:'center'}); "
                   "const r=e.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]})()")
    if not pos:
        raise LookupError(f"could not find {what}")
    if not (0 <= pos[0] < VIEWPORT[0] and 0 <= pos[1] < VIEWPORT[1]):
        raise LookupError(f"{what} is outside the page at {pos}")
    if hover:  # some Studio controls only take a click once the pointer is over their card
        for dx, dy in ((-40, 20), (-10, 5), (0, 0)):
            tab.send("Input.dispatchMouseEvent", type="mouseMoved", x=pos[0] + dx, y=pos[1] + dy)
            time.sleep(0.4)
    tab.tap(pos[0], pos[1], pause=2)


def _thumbnail_menu(tab, item, what):
    """Open the current thumbnail's Options menu and press one item, by Studio's test-id: TEST_AND_COMPARE
    ("Experiments", no test yet) or VIEW_REPORT ("View test report", a test runs or has finished)."""
    _tap(tab, "const ed=all.find(x=>x.tagName==='YTCP-VIDEO-THUMBNAIL-EDITOR');const inner=[];"
              "if(ed)(function w(r){for(const q of r.querySelectorAll('*')){inner.push(q);if(q.shadowRoot)w(q.shadowRoot);}})(ed);"
              "const e=inner.find(x=>x.tagName==='BUTTON'&&x.getAttribute('aria-label')==='Options'&&x.getBoundingClientRect().width>0);",
         "the thumbnail's Options button", hover=True)
    _tap(tab, f"const e=all.find(x=>x.getAttribute('test-id')==={json.dumps(item)}&&x.getBoundingClientRect().width>0);", what)


def _editor_text(tab):
    return tab.eval("(()=>{" + WALK + "const e=all.find(x=>x.tagName==='YTCP-VIDEO-THUMBNAIL-EDITOR');"
                    "return e? e.innerText.trim() : ''})()") or ""


def _file_inputs(tab):
    """backendNodeIds of every thumbnail <input type=file id=file-loader>, in document order."""
    tab.send("DOM.enable")
    root = tab.send("DOM.getDocument", depth=-1, pierce=True)["root"]
    out = []
    def walk(n):
        a = n.get("attributes", [])
        if n.get("nodeName") == "INPUT" and "file-loader" in a:
            out.append(n["backendNodeId"])
        for c in n.get("children", []) + n.get("shadowRoots", []) + ([n["contentDocument"]] if "contentDocument" in n else []):
            walk(c)
    walk(root)
    return out


WEEKLY_LOG = os.path.expanduser("~/.purplelink/yt-abtest/ab-tests.json")


def _record(entry):
    # the repo log, plus the weekly job's own copy so a new test is checked without a manual step
    for path in dict.fromkeys([LOG, WEEKLY_LOG]):
        if path == WEEKLY_LOG and not os.path.isdir(os.path.dirname(path)):
            continue
        log = json.load(open(path)) if os.path.exists(path) else []
        log = [x for x in log if not (x["video"] == entry["video"] and x["started"] == entry["started"])] + [entry]
        with open(path, "w") as f:
            json.dump(log, f, indent=1)
            f.write("\n")


def start(vid, a, b, c):
    paths = [os.path.abspath(p) for p in (a, b, c)]
    for p in paths:
        if "placeholder" in os.path.basename(p).lower():
            raise SystemExit(f"{p} is a face placeholder render; placeholders are never uploaded")
        if not os.path.isfile(p) or os.path.getsize(p) >= 2_000_000:
            raise SystemExit(f"thumbnail missing or 2 MB or more: {p}")
    # Look before touching anything: changing the thumbnail under a running test could end it
    panel, report, _ = read_studio(vid)
    if lib.parse_panel(panel) == "running":
        return _adopt_running(vid, paths, panel, report)
    # A is the control: make it the video's current thumbnail first (no-op when it already is)
    if not ytt.public_matches(vid, paths[0]) and not ytt.apply(vid, paths[0]):
        raise SystemExit(f"{vid}: could not make A the current thumbnail; not starting a test")
    tab = _open(vid)
    try:
        before = len(_file_inputs(tab))
        _thumbnail_menu(tab, "TEST_AND_COMPARE", "Experiments in the thumbnail menu")
        # Experiments offers Dynamic Thumbnails (per-viewer picks, no winner) and A/B test; only the second is ours
        _tap(tab, "const e=all.find(x=>x.id==='select-ab-test-button'&&x.getBoundingClientRect().width>0);", "Select A/B test")
        ytu.wait_for(tab, "(()=>{" + WALK + "return all.some(x=>x.tagName==='TP-YT-PAPER-DIALOG'&&/Test and compare/.test(x.innerText||'')&&x.getBoundingClientRect().width>0)})()", 20)
        tab.click_text("Thumbnail only")
        time.sleep(2)
        inputs = _file_inputs(tab)[before:]
        if len(inputs) < 3:
            raise RuntimeError(f"expected 3 thumbnail slots in the dialog, found {len(inputs)}")
        for node, p in zip(inputs[1:3], paths[1:]):  # slot 1 is the current thumbnail (A)
            tab.send("DOM.setFileInputFiles", files=[p], backendNodeId=node)
            time.sleep(6)
        ytu.wait_for(tab, "(()=>{" + WALK + "const b=all.find(x=>x.id==='set-test-button'&&x.getBoundingClientRect().width>0);"
                     "return !!b && b.getAttribute('aria-disabled')!=='true'})()", 90, 1)
        _tap(tab, "const e=all.find(x=>x.id==='set-test-button'&&x.getBoundingClientRect().width>0);", "Set test")
        time.sleep(3)
        # the dialog closes into the edit page, which needs a Save to keep the test
        try:
            ytu.wait_for(tab, """(()=>{const b=document.querySelector('ytcp-button#save');
                return !!b && !b.hasAttribute('disabled') && b.getAttribute('aria-disabled')!=='true'})()""", 20, 0.5)
            tab.click("ytcp-button#save")
            time.sleep(5)
        except TimeoutError:
            pass  # some Studio builds save the test directly from the dialog
    finally:
        tab.close()
    state = status_of(vid)
    # a running test shows "Running..." in the thumbnail panel and three custom_N images; check slot 3 is C
    if not any(w in state.lower() for w in ("running", "test")):
        raise SystemExit(f"{vid}: Studio does not show a running test; thumbnail panel says: {state[:200]!r}")
    slots = slot_match(vid, paths)
    if slots.get(3) != "C":
        print(f"WARNING {vid}: slot images look like {slots}; check the test in Studio", file=sys.stderr)
    today = dt.date.today().isoformat()
    _record({"video": vid, "variants": dict(zip("ABC", [os.path.relpath(p, os.path.join(HERE, "..")) for p in paths])),
             "started": today, "status": state, "checked": today})
    if os.path.exists(CHANGELOG):
        subprocess.run([sys.executable, CHANGELOG, "add", "--date", today, "--area", "content",
                        "--what", f"YouTube Test & Compare thumbnail test started on {vid} (A/B/C)",
                        "--affected", f"impressions split evenly across 3 thumbnails on {vid}",
                        "--comparison", "the variants against each other (YouTube randomizes); titles unchanged",
                        "--metric", "Studio result by share of watch time: Winner, Preferred or None"], check=False)
    print(f"{vid}: test running. Studio says: {state[:160]}")


def _adopt_running(vid, paths, panel, report):
    """Studio already runs a test on this video that an earlier run started but did not record: log it, start nothing.
    Refused when the slots are not these A/B/C files, because the log would then name the wrong variants."""
    if any(x["video"] == vid and not _has_result(x) for x in (json.load(open(LOG)) if os.path.exists(LOG) else [])):
        print(f"{vid}: test already running and already recorded")
        return
    slots = slot_match(vid, paths)
    if slots != {1: "A", 2: "B", 3: "C"}:
        raise SystemExit(f"{vid}: a test is already running with other thumbnails (slots look like {slots}); not recorded")
    started = lib.started_from_remaining(report, dt.datetime.now())
    if not started:
        raise SystemExit(f"{vid}: a test is already running but its report gives no time remaining; not recorded")
    _record({"video": vid, "variants": dict(zip("ABC", [os.path.relpath(p, os.path.join(HERE, "..")) for p in paths])),
             "started": started, "status": panel, "checked": dt.date.today().isoformat()})
    print(f"{vid}: test already running since about {started}; recorded it")


def slot_match(vid, paths):
    """Screenshot each test slot inside Studio (the i9.ytimg images need the signed-in session) and name the
    closest local variant. Small dark cards can sit close together, so only a clear match is trusted."""
    import base64, tempfile
    loc = {k: ytt.tiny(p) for k, p in zip("ABC", paths)}
    tab = _open(vid)
    out = {}
    try:
        rects = json.loads(tab.eval("(()=>{" + WALK + """const ed=all.find(x=>x.tagName==='YTCP-VIDEO-THUMBNAIL-EDITOR');
            ed.scrollIntoView({block:'center'});
            const inner=[];(function w(r){for(const e of r.querySelectorAll('*')){inner.push(e);if(e.shadowRoot)w(e.shadowRoot);}})(ed);
            return JSON.stringify(inner.filter(e=>e.tagName==='IMG'&&/custom_/.test(e.src)).map(e=>{const b=e.getBoundingClientRect();
            return [+e.src.match(/custom_(\\d)/)[1],b.x,b.y,b.width,b.height]}))})()"""))
        time.sleep(1.5)
        for n, x, y, w, h in rects:
            png = tab.send("Page.captureScreenshot", format="png", clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})["data"]
            with tempfile.NamedTemporaryFile(suffix=".png") as f:
                f.write(base64.b64decode(png)); f.flush()
                g = ytt.tiny(f.name)
            d = {k: sum(abs(a - b) for a, b in zip(v, g)) / len(v) for k, v in loc.items()}
            out[n] = min(d, key=d.get)
    finally:
        tab.close()
    return out


REPORT_JS = ("(()=>{" + WALK + "return all.filter(x=>x.tagName==='TP-YT-PAPER-DIALOG'&&x.getBoundingClientRect().width>0)"
             ".map(x=>x.innerText).join('\\n=====\\n')})()")
SLOTS_JS = ("(()=>{" + WALK + "const d=all.find(x=>x.tagName==='TP-YT-PAPER-DIALOG'&&x.getBoundingClientRect().width>0);"
            "if(!d) return [];const inner=[];(function w(r){for(const e of r.querySelectorAll('*')){inner.push(e);if(e.shadowRoot)w(e.shadowRoot);}})(d);"
            "return inner.filter(e=>e.tagName==='IMG'&&/custom_\\d/.test(e.src)).map(e=>+e.src.match(/custom_(\\d)/)[1])})()")


def read_studio(vid):
    """(thumbnail panel text, A/B Test report text, thumbnail slot numbers) for one video. The report is the
    dialog behind "View test report" in the thumbnail's Options menu; it holds the winner and the watch-time share per variant.
    Only reads: the dialog's buttons (Set this option, New test, Done) are never pressed."""
    tab = _open(vid)
    try:
        panel = _editor_text(tab)
        report, slots = "", []
        try:
            _thumbnail_menu(tab, "VIEW_REPORT", "View test report in the thumbnail menu")
            ytu.wait_for(tab, "(" + REPORT_JS + ").length > 20", 15, 0.5)
            try:  # the dialog fills in stages; its last line is the time remaining or the dates it ran
                ytu.wait_for(tab, "/Estimated time remaining|Test finished/.test(" + REPORT_JS + ")", 15, 0.5)
            except TimeoutError:
                pass  # a stopped test may have neither line; read what is there
            time.sleep(1.5)
            report = tab.eval(REPORT_JS) or ""
            slots = tab.eval(SLOTS_JS) or []
        except (LookupError, TimeoutError):
            pass
        return panel, report, slots
    finally:
        tab.close()


def status_of(vid):
    tab = _open(vid)
    try:
        return _editor_text(tab)
    finally:
        tab.close()


def _has_result(x):
    return x.get("result_state") in ("finished", "stopped")


def status(vids):
    """Read Studio's A/B Test report for every test that has no captured result yet.

    Per entry this adds (additively) result_state (finished | running | stopped | unknown), result (winner |
    inconclusive | stopped), winner (A/B/C or null), shares (watch-time share per variant, percent, null when Studio
    shows a dash), result_headline, result_ran (start, end) and result_checked. A RESULT line is printed when a test
    has just reached a result; "open" lines for tests still running. One video whose Studio page does not load is an
    ERROR line; the rest are still read and saved and the run then exits 1 so the weekly job's failure notice fires."""
    log = json.load(open(LOG)) if os.path.exists(LOG) else []
    todo = list(dict.fromkeys(vids or [x["video"] for x in log if not _has_result(x)]))
    today = dt.date.today().isoformat()
    failed = 0
    for vid in todo:
        try:
            panel, report, slots = read_studio(vid)
            if lib.parse_panel(panel) == "results" and not report:  # the dialog did not open once: try again
                panel, report, slots = read_studio(vid)
        except Exception as e:  # a Studio timeout on one video must not drop the others
            failed += 1
            print(f"ERROR {vid}: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)
            continue
        if not report and lib.parse_panel(panel) != "none":  # Studio shows a test but its report did not open
            failed += 1
            print(f"ERROR {vid}: the test report did not open (Studio page changed?)", file=sys.stderr)
            continue
        parsed = lib.parse_report(report, slots)
        mine = [x for x in log if x["video"] == vid]
        target = lib.match_entry([x for x in mine if not _has_result(x)] or mine, parsed)
        if target is None:  # a running test has no report date; it belongs to the newest open entry
            open_ = [x for x in mine if not _has_result(x)]
            target = open_[-1] if open_ else None
        for x in mine:
            x["status"], x["checked"] = panel, today
        if target is None:
            continue
        state = parsed["state"]
        if state == "unknown" and lib.parse_panel(panel) == "running":
            state = "running"
        target.update({"result_state": state, "result_checked": today})
        if parsed["result"]:
            target.update({"result": parsed["result"], "winner": parsed["winner"], "shares": parsed["shares"],
                           "result_headline": parsed["headline"], "result_ran": [parsed["ran_from"], parsed["ran_to"]]})
        shares = " ".join(f"{k}={'-' if v is None else str(v) + '%'}" for k, v in sorted(parsed["shares"].items()))
        if _has_result(target):
            print(f"RESULT {vid} {target['started']}: {parsed['result']} winner={parsed['winner'] or 'none'} | "
                  f"watch-time share {shares} | {parsed['headline']}")
        else:
            print(f"open {vid} {target['started']}: {state}; panel: {' '.join(panel.split())[:120]}")
    with open(LOG, "w") as f:
        json.dump(log, f, indent=1)
        f.write("\n")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) >= 6 and sys.argv[1] == "start":
        start(*sys.argv[2:6])
    elif len(sys.argv) >= 2 and sys.argv[1] == "status":
        status(sys.argv[2:])
    else:
        sys.exit(__doc__)
