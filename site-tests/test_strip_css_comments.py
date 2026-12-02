"""Build-time CSS comment stripping (scripts/strip_css_comments.py).

The Netlify build strips /* comments */ from every stylesheet before fingerprinting, which cuts about a third of the
render-blocking styles.css. These tests pin the tokenizer cases that would change meaning if handled naively, and the
build order (strip must run before fingerprint_assets.py, because the ?v= stamp hashes the file bytes).
The full proof (every rule of every stylesheet serializes the same in Chrome's CSSOM) was run by hand on 2026-12-02.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from strip_css_comments import strip_comments, stylesheets  # noqa: E402


def test_plain_comments_go():
    assert strip_comments("a{x:1}\n/* note */\nb{y:2}\n") == "a{x:1}\nb{y:2}\n"
    assert strip_comments("a{x:1/* inline */;y:2}") == "a{x:1;y:2}"


def test_comment_between_tokens_that_would_merge_is_kept_empty():
    # a/**/.b is the selector a.b; a space would make it a descendant selector
    assert strip_comments("a/* x */.b{}") == "a/**/.b{}"
    assert strip_comments("1px/* x */2px") == "1px/**/2px"


def test_strings_urls_and_licences_are_untouched():
    for css in ('b{content:"/* keep */"}', "b{content:'a\\'/*b*/'}", "b{background:url(/a/*b.png)}",
                "b{background:url( 'x/*y' )}", "/*! licence */a{}"):
        assert strip_comments(css) == css


def test_every_stylesheet_loses_its_comments_and_nothing_else_structural():
    for path in stylesheets():
        src = path.read_text(encoding="utf-8")
        out = strip_comments(src)
        assert out.count("{") == src.count("{") - _in_comments(src, "{"), path
        assert out.count("}") == src.count("}") - _in_comments(src, "}"), path
        assert not re.search(r"/\*(?!\*/|!)", _outside_strings(out)), path


def test_strip_runs_before_fingerprint_in_the_build():
    cmd = re.search(r'^\s*command = "(.*)"', (ROOT / "netlify.toml").read_text(), re.M).group(1)
    steps = [s.strip() for s in cmd.split("&&")]
    assert "python3 scripts/strip_css_comments.py" in steps
    assert steps.index("python3 scripts/strip_css_comments.py") < steps.index("python3 scripts/fingerprint_assets.py")


def _outside_strings(css):
    return re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|url\([^)"\']*\)', "", css)


def _in_comments(css, ch):
    body = _outside_strings(css)
    return sum(c.count(ch) for c in re.findall(r"/\*(?!!).*?\*/", body, re.S))
