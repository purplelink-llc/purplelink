"""Upload end-to-end test for the three browser-only vision tools: Alt Text Generator, Caption Safe-Zone Checker and
Lecture Video to Slides PDF. It serves the checked-out site/ folder on a local port, drives headless Chromium with a
real file upload and checks what the page does with it. No network, no live site.

It needs the Python `playwright` package with a Chromium build, and ffmpeg. When either is missing it skips, so a
local checkout without them stays green. The Site tests workflow installs both and sets REQUIRE_BROWSER_TESTS=1, which
turns every one of those skips into a failure, so CI cannot pass by skipping.

The test video is WebM (VP8) because Playwright's bundled Chromium has no H.264 decoder. Media is made with ffmpeg
lavfi sources; drawtext is not used because some ffmpeg builds lack it.
"""
import functools
import http.server
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from common import SITE

REQUIRED = os.environ.get("REQUIRE_BROWSER_TESTS") == "1"  # set by the Site tests workflow

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # a checkout without Playwright
    if REQUIRED:
        raise
    sync_playwright = None

FFMPEG = shutil.which("ffmpeg")
if REQUIRED and FFMPEG is None:
    raise RuntimeError("REQUIRE_BROWSER_TESTS=1 but ffmpeg is not installed")
SLIDES = 3
SEGMENT_SECONDS = 6  # longer than the page's default minimum gap between slides (4 s)
FPS = 5


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def _ffmpeg(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True, timeout=120)


def _still(src, seconds):
    """One lavfi source frozen on its first frame, so the slide does not change during the segment."""
    frames = FPS * seconds
    sep = ":" if "=" in src else "="
    return (f"{src}{sep}size=640x360:rate={FPS}:duration={seconds}",
            f"trim=end_frame=1,loop=loop={frames - 1}:size=1,setpts=N/{FPS}/TB,format=yuv420p")


@unittest.skipIf(sync_playwright is None, "python playwright is not installed")
@unittest.skipIf(FFMPEG is None, "ffmpeg is not installed")
class VisionToolsUpload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="vision-e2e-"))
        cls.png = cls.tmp / "vertical.png"
        cls.webm = cls.tmp / "lecture.webm"
        try:
            _ffmpeg("-f", "lavfi", "-i", "testsrc=size=360x640:rate=1:duration=1", "-frames:v", "1", str(cls.png))
            sources = [_still("testsrc", SEGMENT_SECONDS), _still("smptebars", SEGMENT_SECONDS),
                       _still("color=c=0x2255aa", SEGMENT_SECONDS)]
            inputs, chains = [], []
            for i, (src, chain) in enumerate(sources):
                inputs += ["-f", "lavfi", "-i", src]
                chains.append(f"[{i}]{chain}[v{i}]")
            joined = "".join(f"[v{i}]" for i in range(SLIDES))
            _ffmpeg(*inputs, "-filter_complex", ";".join(chains) + f";{joined}concat=n={SLIDES}:v=1:a=0",
                    "-c:v", "libvpx", "-b:v", "1M", str(cls.webm))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise  # ffmpeg is present, so a failure here is a bug in this test, not a missing tool
        handler = functools.partial(_Quiet, directory=str(SITE))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.browser, failure = None, None
        for opts in ({}, {"channel": "chrome"}):  # bundled Chromium first, then an installed Chrome
            try:
                cls.browser = cls.pw.chromium.launch(headless=True, **opts)
                break
            except Exception as e:  # browser binary not downloaded
                failure = e
        if cls.browser is None:
            if REQUIRED:
                cls.pw.stop()
                cls.server.shutdown()
                cls.server.server_close()
                shutil.rmtree(cls.tmp, ignore_errors=True)
                raise RuntimeError(f"REQUIRE_BROWSER_TESTS=1 but no browser launched: {failure}")
            cls.pw.stop()
            cls.server.shutdown()
            cls.server.server_close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise unittest.SkipTest(f"No Chromium or Chrome available to Playwright: {str(failure).splitlines()[0]}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def open(self, slug):
        ctx = self.browser.new_context(accept_downloads=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errors, [], f"{slug} raised page errors"))
        page.goto(f"{self.base}/tools/{slug}/", wait_until="load")
        return page

    def test_alt_text_shows_the_uploaded_image(self):
        page = self.open("alt-text-generator")
        page.set_input_files("#at-file", str(self.png))
        page.wait_for_function("document.querySelector('#at-preview-img')?.getAttribute('src')", timeout=15000)
        self.assertTrue(page.get_attribute("#at-preview-img", "src"))

    def test_safe_zone_fills_in_results(self):
        page = self.open("caption-safe-zone-checker")
        page.set_input_files("#sz-file", str(self.png))
        page.wait_for_function("document.querySelector('#sz-results')?.innerText.trim().length > 0", timeout=15000)
        self.assertTrue(page.inner_text("#sz-results").strip())

    def test_lecture_video_gives_three_slides_and_a_pdf(self):
        page = self.open("lecture-video-to-slides")
        page.set_input_files("#ls-file", str(self.webm))
        page.wait_for_function("!document.querySelector('#ls-run')?.disabled", timeout=30000)
        page.click("#ls-run")
        page.wait_for_selector("#ls-results:not([hidden])", timeout=90000)
        self.assertEqual(page.locator("#ls-thumbs img, #ls-thumbs canvas").count(), SLIDES + 1)
        with page.expect_download(timeout=60000) as dl:
            page.click("#ls-save")
        out = self.tmp / "slides.pdf"
        dl.value.save_as(str(out))
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        pages = re.search(rb"/Type /Pages /Count (\d+)", data)
        self.assertIsNotNone(pages, "no page count in the PDF")
        self.assertEqual(int(pages.group(1)), SLIDES)


if __name__ == "__main__":
    unittest.main()
