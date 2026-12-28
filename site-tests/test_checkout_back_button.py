"""A buyer who presses Back on Stripe must find a working buy button.

Browsers restore the page from the back-forward cache exactly as it was left, which is with the button disabled and
"Opening checkout" showing, and they do not run the scripts again. Each checkout script therefore resets itself on a
`pageshow` event whose `persisted` flag is true. This test clicks each button against a stubbed checkout and sends that
event. Skipped without Playwright unless REQUIRE_BROWSER_TESTS=1.
"""
import functools
import http.server
import os
import threading
import unittest

from common import SITE

REQUIRED = os.environ.get("REQUIRE_BROWSER_TESTS") == "1"
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    if REQUIRED:
        raise
    sync_playwright = None

RESTORE = "window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))"
# page, buy button, setup clicks before it, status element
PAGES = [
    ("/keyfeel/", "#checkout-btn", [], "#checkout-status"),
    ("/tools/paper-review/", "#checkout-btn", [], "#checkout-status"),
    ("/tools/paper-review/packs/", "#checkout-btn", [], "#checkout-status"),
    ("/tools/paper-review/", "[data-lab-product=lab-monthly]", [], None),
    ("/labs/", "[data-lab-product]", [], None),
    ("/moderntex/buy/", "#checkout-btn", [], "#checkout-status"),
    ("/moderntex/", "#seat-buy", [], "#seat-status"),
    ("/suite/", "#bundle-buy", ["input[value=moderntex]", "input[value=keyfeel]"], "#bundle-status"),
    ("/photography/calendars/", ".pl-buy", [], None),
]


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipIf(sync_playwright is None, "python playwright is not installed")
class CheckoutBackButton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser, failure = None, None
        for opts in ({}, {"channel": "chrome"}):
            try:
                cls.browser = cls.pw.chromium.launch(headless=True, **opts)
                break
            except Exception as e:  # browser binary not downloaded
                failure = e
        if cls.browser is None:
            if REQUIRED:
                raise RuntimeError(f"REQUIRE_BROWSER_TESTS=1 but no browser launched: {failure}")
            raise unittest.SkipTest("No Chromium or Chrome available to Playwright")
        cls.addClassCleanup(cls.browser.close)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(SITE)))
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    def open(self, path):
        page = self.browser.new_page(viewport={"width": 1280, "height": 900})
        self.addCleanup(page.close)
        self.posts = []

        def route(r):
            url = r.request.url
            if url.endswith("/.netlify/functions/checkout"):
                self.posts.append(r.request.post_data)
                # A fragment keeps the page open, in the state the browser would cache.
                r.fulfill(status=200, content_type="application/json", body='{"url":"#stripe"}')
            elif url.startswith(self.base) and "/.netlify/" not in url:
                r.continue_()
            else:
                r.abort()

        page.route("**/*", route)
        page.goto(self.base + path, wait_until="load")
        return page

    def test_button_works_again_after_back(self):
        for path, selector, setup, status in PAGES:
            with self.subTest(path=path, button=selector):
                page = self.open(path)
                for s in setup:
                    page.locator(s).first.check(force=True)
                btn = page.locator(selector).first
                btn.evaluate("b => b.click()")
                page.wait_for_url("**#stripe")
                self.assertTrue(btn.is_disabled(), "the click should disable the button")
                page.evaluate(RESTORE)
                self.assertTrue(btn.is_enabled(), "still disabled after Back")
                if status:
                    self.assertEqual(page.locator(status).inner_text().strip(), "")
                self.assertEqual(len(self.posts), 1, "Back must not start a second checkout")
                btn.evaluate("b => b.click()")
                page.wait_for_timeout(100)
                self.assertEqual(len(self.posts), 2, "the restored button should start checkout again")

    def test_modernpaper_sends_a_buyers_code(self):
        # Purchase emails send ModernTex buyers to /modernpaper/?code=...; site.js puts the code on the checkout request.
        page = self.open("/modernpaper/?code=PL-ABCDEFGH")
        self.assertEqual(page.locator(".buyer-code-note").count(), 1)
        page.locator("#checkout-btn").first.evaluate("b => b.click()")
        page.wait_for_url("**#stripe")
        self.assertIn('"code":"PL-ABCDEFGH"', self.posts[0].replace(" ", ""))

    def test_license_tiers_stay_off_until_a_photo_is_chosen(self):
        page = self.open("/photography/license/")
        page.evaluate(RESTORE)
        tiers = page.locator(".pl-buy[data-tier]")
        self.assertGreater(tiers.count(), 0)
        self.assertTrue(all(tiers.nth(i).is_disabled() for i in range(tiers.count())))

    def test_paper_review_does_not_scroll_sideways(self):
        page = self.open("/tools/paper-review/")
        for width in (390, 768, 1100, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width, f"at {width}px")


if __name__ == "__main__":
    unittest.main()
