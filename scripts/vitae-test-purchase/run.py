#!/usr/bin/env python3
"""Buys Vitae with Stripe test cards, end to end, without money and without touching anything live.

    python3 scripts/vitae-test-purchase/run.py [--keep-key FILE]

Starts server.mjs (read its header for what is real and what is replaced), then drives the real buy page in headless Chrome.
Every purplelink.llc address is answered by that server, so no live counter, order or email is touched. Three orders:

  paid      buy page -> Stripe test checkout -> success page shows the key -> webhook email -> recovery email -> refund -> no key
  declined  a card Stripe declines: no order, no key
  canceled  back from checkout to the buy page, and the button works again

Needs Google Chrome, Python playwright 1.64 and the Stripe TEST key in the keychain (service stripe-test-secret).
--keep-key writes, when every check passed, the issued key and the public key that checks it (JSON), for testing the app's own check.
"""
import hashlib, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SITE = "https://purplelink.llc"
EMAIL = "vitae-test-{}@example.com"
# What a sale also tells the backend; refused here, and the function carries on without it.
EXPECTED_REFUSALS = {"POST https://ben-ampel--purplelink-latextools-web.modal.run/referral/register"}
# Outside hosts our own pages may ask for: blocked here, and the purchase works without them (Cloudflare's analytics).
# What Stripe's checkout page loads for itself (wallets, address lookup, pictures) is blocked too, and is not ours to judge.
EXPECTED_BLOCKS = {"https://static.cloudflareinsights.com"}
SHOTS = Path(os.environ.get("VITAE_TEST_SHOTS", "")) if os.environ.get("VITAE_TEST_SHOTS") else None


def ours(url):
    return urlsplit(url).hostname in ("purplelink.llc", "www.purplelink.llc")


def write_whole(path, text):
    """Replaces a file in one step, through a temporary file nobody else can be using."""
    path = Path(path).resolve()
    part = tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=f".{path.name}.", delete=False)
    try:
        with part:
            part.write(text)
        os.replace(part.name, path)
    except BaseException:
        os.unlink(part.name)
        raise


def ask(port, name, **body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/__control/{name}", json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        return json.load(e)


def license_for(port, session):
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/.netlify/functions/vitae-license?session_id={session}", timeout=30)
        return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


class Shopper:
    """One buyer in a blank Chrome profile."""

    def __init__(self, p, port, name):
        self.port, self.name = port, name
        self.browser = p.chromium.launch(channel="chrome", headless=True)
        # Routed on the whole context, with service workers off, so a popup or a worker cannot reach the live site either.
        self.context = self.browser.new_context(viewport={"width": 1200, "height": 1100}, locale="en-US", service_workers="block")
        self.context.route(re.compile(r"^https?://"), self.route)
        self.page = self.context.new_page()
        self.errors, self.blocked = [], set()
        self.page.on("pageerror", lambda e: self.errors.append(str(e)) if ours(self.page.url) else None)

    def route(self, route):
        url = urlsplit(route.request.url)
        host = url.hostname or ""
        if ours(route.request.url):
            r = route.fetch(url=f"http://127.0.0.1:{self.port}{url.path or '/'}" + (f"?{url.query}" if url.query else ""), max_redirects=0)
            return route.fulfill(response=r)
        if re.search(r"(^|\.)(stripe\.com|stripe\.network|stripecdn\.com|link\.com|hcaptcha\.com)$", host):
            return route.continue_()
        if ours(route.request.frame.url):
            self.blocked.add(f"{url.scheme}://{host}")
        return route.abort()

    def shot(self, label):
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(SHOTS / f"{self.name}-{label}.png"))

    def frame_with(self, selector, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            for f in self.page.frames:
                try:
                    if f.query_selector(selector):
                        return f
                except Exception:
                    pass
            self.page.wait_for_timeout(250)
        raise AssertionError(f"{self.name}: nothing on the page matches {selector}")

    def open_checkout(self):
        self.page.goto(f"{SITE}/vitae/plus/?ref=vitae-app")
        self.page.locator('.plus-plan-btn[data-product="vitae"]').first.click()
        self.page.wait_for_url(re.compile(r"^https://checkout\.stripe\.com/"), timeout=30000)
        session = re.search(r"cs_test_[A-Za-z0-9]+", self.page.url)
        assert session, "Stripe did not open a TEST checkout"
        self.session = session.group(0)
        self.frame_with("input[name=email]")
        return self.session

    def pay(self, card):
        f = self.frame_with("input[name=email]")
        f.fill("input[name=email]", EMAIL.format(self.name))
        self.page.wait_for_timeout(1000)
        f.get_by_text("Card", exact=True).first.click()
        f.wait_for_selector("input[name=number]", timeout=15000)
        f.fill("input[name=number]", card)
        f.fill("input[name=expiry]", "12 / 34")
        f.fill("input[name=cvc]", "123")
        f.fill("input[name=name]", "Test Buyer")
        f.select_option("select[name=country]", "US")
        f.fill("input[name=addressLine1]", "354 Oyster Point Blvd")
        f.fill("input[name=locality]", "South San Francisco")
        f.select_option("select[name=administrativeArea]", "CA")
        f.fill("input[name=postalCode]", "94080")
        for box in ("linkOptIn", "promotionsConsent"):
            if f.query_selector(f"input[name={box}]:checked"):
                f.eval_on_selector(f"input[name={box}]", "e => e.click()")
        self.page.wait_for_timeout(1500)
        self.shot("filled")
        f.locator("button[type=submit]:visible").last.click()


def scenario(name, port, run):
    from playwright.sync_api import sync_playwright
    checks, extra = [], {}
    def check(what, ok, seen=""):
        checks.append((bool(ok), what, "" if ok else str(seen)[:300]))
        return ok
    with sync_playwright() as p:
        s = Shopper(p, port, f"{name}-{run}")
        try:
            {"paid": paid, "declined": declined, "canceled": canceled, "popup": popup}[name](s, port, check, extra)
            check("no script error on our pages", not s.errors, s.errors)
            unexpected = sorted(s.blocked - EXPECTED_BLOCKS)
            check("our pages asked for nothing unexpected outside", not unexpected, unexpected)
        except Exception as e:
            s.shot("failed")
            check("ran to the end", False, f"{type(e).__name__}: {e}")
        finally:
            s.browser.close()
    return name, checks, extra


def mails_to(port, address):
    return [m for m in ask(port, "state")["mails"] if address in m["to"]]


def recover(port, email):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/.netlify/functions/vitae-license", json.dumps({"recover": email}).encode(), {"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def paid(s, port, check, extra):
    sid = s.open_checkout()
    check("checkout shows $24.99", s.page.get_by_text("$24.99").first.is_visible())
    code, body = license_for(port, sid)
    check("no key before payment (402)", code == 402, (code, body))
    s.pay("4242424242424242")
    s.page.wait_for_url(re.compile(re.escape(SITE) + "/vitae/plus/success/"), timeout=45000)
    s.page.wait_for_selector("#license-key", timeout=30000)
    key = s.page.inner_text("#license-key")
    s.shot("success")
    issued = ask(port, "check", key=key)
    order_id = hashlib.sha256(sid.encode()).hexdigest()[:16]
    check("success page shows a lifetime key for this order that passes the app's rules", issued == {"ok": True, "id": order_id, "plan": "lifetime"}, issued)
    check("success page names the buyer's address", s.page.get_by_text(EMAIL.format(s.name)).count() == 1)
    order = ask(port, "session", id=sid)
    check("Stripe has the order paid, in test mode, for this product", order.get("payment_status") == "paid" and order.get("livemode") is False and order.get("product") == "vitae", order)
    check("charged 2499 US cents before tax, and the total is that plus tax", order.get("currency") == "usd" and order.get("amount_subtotal") == 2499 and order.get("amount_total") == 2499 + order.get("amount_tax", -1), order)
    extra.update(key=key, amount=order.get("amount_total"))
    hook = ask(port, "completed", id=sid)
    check("webhook accepts Stripe's own event", hook.get("http") == 200 and hook.get("status") == "delivered_by_blobs", hook)
    mail = mails_to(port, EMAIL.format(s.name))
    check("one purchase email, linking this order's key page", len(mail) == 1 and f"/vitae/plus/success/?session_id={sid}" in mail[0]["text"], [m.get("subject") for m in mail])
    again = ask(port, "completed", id=sid)
    check("the same event twice sends nothing more", again.get("status") == "duplicate_event_ignored" and len(mails_to(port, EMAIL.format(s.name))) == 1, again)

    answer = recover(port, EMAIL.format(s.name))
    mail = mails_to(port, EMAIL.format(s.name))
    sent = re.findall(r"VP2-[\w.-]+", mail[-1]["text"])
    again = ask(port, "check", key=sent[0] if sent else "")
    check("lost key: recovery emails one working key for the same order", answer.get("status") == "sent_if_found" and len(mail) == 2 and len(sent) == 1 and again == issued, (answer, again))

    refund = ask(port, "refund", payment_intent=order["payment_intent"])
    check("test refund goes through in full", refund.get("status") == "succeeded" and refund.get("amount") == order["amount_total"], refund)
    hook = ask(port, "refunded", payment_intent=order["payment_intent"])
    check("webhook records the refund", hook.get("http") == 200, hook)
    code, body = license_for(port, sid)
    check("no key after a refund (403)", code == 403, (code, body))
    before = ask(port, "state")["mails"]
    answer = recover(port, EMAIL.format(s.name))
    after = ask(port, "state")["mails"]
    check("recovery after a refund answers the same and emails nobody", answer.get("status") == "sent_if_found" and after == before, (answer, [m["to"] for m in after[len(before):]]))
    s.page.goto(f"{SITE}/vitae/plus/success/?session_id={sid}")
    s.page.get_by_text("it was refunded").wait_for(timeout=10000)
    check("success page says it was refunded and shows no key", s.page.locator("#license-key").count() == 0)


def declined(s, port, check, extra):
    sid = s.open_checkout()
    s.pay("4000000000000002")
    s.page.wait_for_timeout(9000)
    s.shot("declined")
    text = " ".join(f.inner_text("body") for f in s.page.frames if f.query_selector("input[name=number]"))
    check("the buyer is told the card was declined", "declined" in text.lower(), text[-300:])
    check("the buyer is still at checkout", s.page.url.startswith("https://checkout.stripe.com/"), s.page.url)
    order = ask(port, "session", id=sid)
    check("Stripe has no payment", order.get("payment_status") == "unpaid" and order.get("status") == "open", order)
    code, body = license_for(port, sid)
    check("no key (402)", code == 402, (code, body))


def popup(s, port, check, extra):
    """The intercept itself: a window our page opens must be answered here, not by the live site."""
    s.page.goto(f"{SITE}/vitae/plus/")
    with s.context.expect_page() as opened:
        s.page.evaluate("window.open('https://purplelink.llc/__control/state')")
    opened.value.wait_for_load_state()
    check("a popup to purplelink.llc is answered by this run's server", '"refused"' in opened.value.content())


def canceled(s, port, check, extra):
    s.open_checkout()
    s.page.locator('a[href*="checkout=canceled"], a[data-testid="business-link"], a[aria-label*="Back"]').first.click()
    s.page.wait_for_url(re.compile(re.escape(SITE) + r"/vitae/plus/\?checkout=canceled"), timeout=20000)
    s.shot("canceled")
    button = s.page.locator('.plus-plan-btn[data-product="vitae"]').first
    check("back on the buy page with a working button", button.is_enabled())
    button.click()
    s.page.wait_for_url(re.compile(r"^https://checkout\.stripe\.com/"), timeout=30000)
    check("the button opens checkout again", "cs_test_" in s.page.url)


def main():
    keep = sys.argv[sys.argv.index("--keep-key") + 1] if "--keep-key" in sys.argv else None
    server = subprocess.Popen(["node", "--no-warnings", "--experimental-test-module-mocks", str(HERE / "server.mjs")], stdout=subprocess.PIPE, text=True)
    try:
        line = server.stdout.readline()
        if not line.startswith("{"):
            return server.wait() or 1
        info = json.loads(line)
        port, run = info["port"], f"{int(time.time())}-{os.getpid()}"   # its own buyers: recovery finds every order of an address
        bad, kept = 0, None
        with ProcessPoolExecutor(4) as pool:
            for name, checks, extra in pool.map(scenario, ["paid", "declined", "canceled", "popup"], [port] * 4, [run] * 4):
                print(f"\n{name}")
                for ok, what, seen in checks:
                    bad += not ok
                    print(f"  {'ok  ' if ok else 'FAIL'} {what}" + (f"\n       saw: {seen}" if seen else ""))
                if name == "paid" and extra.get("amount"):
                    print(f"  paid in total: ${extra['amount'] / 100:.2f}")
                if keep and extra.get("key"):
                    kept = json.dumps({"key": extra["key"], "publicKey": info["publicKey"]})
        state = ask(port, "state")
        surprises = sorted(set(state["refused"]) - EXPECTED_REFUSALS) + state["failed"]
        bad += len(surprises)
        print("\nrefused as expected:", sorted(set(state["refused"]) & EXPECTED_REFUSALS) or "none")
        print("unexpected outside calls or failed background work:", surprises or "none")
        print("FAILED" if bad else "All passed.", f"({bad} failed)" if bad else "")
        if kept and not bad:   # only a key from a clean run replaces an earlier one, and in one step
            write_whole(keep, kept)
        return 1 if bad else 0
    finally:
        server.terminate()


if __name__ == "__main__":
    sys.exit(main())
