"""Every product the checkout sells has a readable name and a profit line in the dashboard.

A key without a label shows as its raw checkout key; one without its own rule falls through to "Paper Review & tools".
"""
import pathlib
import re

import pytest

import traffic_dashboard as td

CHECKOUT = pathlib.Path(__file__).resolve().parents[2] / "netlify" / "functions" / "checkout.mjs"


def _catalog_keys() -> list[str]:
    body = CHECKOUT.read_text().split("export const PRODUCT_CATALOG = {", 1)[1].split("\n};", 1)[0]
    return re.findall(r'^  "?([a-z0-9][a-z0-9-]*)"?:\s*\{', body, re.M)


def test_the_catalog_was_read():
    keys = _catalog_keys()
    assert len(keys) > 30 and {"moderntex", "modernpaper", "photo-calendar-bundle"} <= set(keys)


def test_every_checkout_product_has_a_label():
    assert [k for k in _catalog_keys() if k not in td.PRODUCT_LABELS] == []


def test_every_checkout_product_has_a_profit_line_and_a_chart_colour():
    groups = {td.product_group({"product": k, "site": "purplelink"}) for k in _catalog_keys()}
    assert groups <= set(td.PROFIT_LINES)
    assert groups <= {g for g, _c in td.PRODUCT_GROUPS}


@pytest.mark.parametrize("product,line", [
    ("modernpaper", "ModernPaper"), ("moderntex-seats", "ModernTex"), ("moderntex", "ModernTex"),
    ("bundle-4", "Mac Suite"), ("paper-review-annual", "Paper Review & tools"),
    ("photo-license-web", "Photo licenses & calendars"), ("photo-calendar-bundle", "Photo licenses & calendars"),
    ("photo-print", "Photo prints (Etsy)"),
])
def test_product_lines(product, line):
    assert td.product_group({"product": product, "site": "purplelink"}) == line
