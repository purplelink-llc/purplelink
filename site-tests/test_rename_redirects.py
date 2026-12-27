"""Outbound Veil was renamed Penpause: every old address must reach the new page, and the new page must not redirect.
The rename's search-and-replace once rewrote the rule's own `from`, so /penpause/* pointed at itself
(Netlify ignores such a rule) and every old address would have been a 404."""
import re
import tomllib
import unittest
from urllib.parse import urlsplit

from common import SITE, page_of, read

OLD, NEW = "/outbound-veil/", "/penpause/"


def match(pattern, path):
    """The splat ("" when none) if a netlify.toml `from` pattern matches path, else None. A trailing slash is ignored
    and /x/* also matches /x, as on Netlify."""
    parts = [p for p in pattern.split("/") if p]
    rx = ""
    for p in parts:
        rx += "(?:/(?P<splat>.*))?" if p == "*" else "/[^/]+" if p.startswith(":") else "/" + re.escape(p)
    m = re.fullmatch(rx + "/?", path)
    return None if m is None else (m.groupdict().get("splat") or "")


class RenameRedirects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = tomllib.loads(read("netlify.toml"))["redirects"]

    def resolve(self, url):
        """(status, path, query) of the first forced rule for url, or None when the page itself is served."""
        u = urlsplit(url)
        for r in self.rules:
            splat = match(r["from"], u.path)
            if splat is None or not r.get("force") or r.get("conditions") or r.get("query"):
                continue
            to = urlsplit(r["to"].replace(":splat", splat))
            return r["status"], to.path, to.query or u.query   # Netlify passes the query on when `to` has none
        return None

    def test_old_root_deep_link_and_query_reach_penpause(self):
        for url, path, query in (
            ("/outbound-veil", NEW, ""),
            (OLD, NEW, ""),
            (OLD + "start/", NEW + "start/", ""),
            (OLD + "success/?session_id=cs_test_1", NEW + "success/", "session_id=cs_test_1"),
            (OLD + "?utm_source=x&utm_medium=social", NEW, "utm_source=x&utm_medium=social"),
        ):
            self.assertEqual(self.resolve(url), (301, path, query), url)

    def test_every_page_that_moved_exists_at_the_new_address(self):
        for sub in ("", "organizations/", "start/", "success/", "works-in/"):
            _, path, _ = self.resolve(OLD + sub)
            self.assertTrue(page_of(path).exists(), path)
        self.assertFalse((SITE / "outbound-veil").exists())

    def test_penpause_pages_are_served_and_not_redirected(self):
        for page in sorted((SITE / "penpause").rglob("index.html")):
            path = "/" + page.parent.relative_to(SITE).as_posix() + "/"
            self.assertIsNone(self.resolve(path), path)
            self.assertIsNone(self.resolve(path + "?utm_source=x"), path)

    def test_no_wildcard_redirect_points_back_at_itself(self):
        """Wildcards only: an exact rule such as /instagram -> /instagram/ is a deliberate trailing-slash rule."""
        for r in self.rules:
            if "*" not in r["from"] or not 300 <= r.get("status", 301) < 400 or r["to"].startswith("http"):
                continue
            target = urlsplit(r["to"].replace(":splat", "x")).path
            self.assertIsNone(match(r["from"], target), f'{r["from"]} -> {r["to"]}')


if __name__ == "__main__":
    unittest.main()
