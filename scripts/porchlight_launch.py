#!/usr/bin/env python3
"""Put Porchlight Security on the public site, on the day its sale opens.

Until then its pages exist but are hidden (noindex, not in the sitemap, linked from nowhere). This script makes every
release-day edit at once: it unhides the product page and the four guides, lists the app beside the other Mac apps, adds
the privacy paragraph and the terms section, and then runs the site's own generators (footer, support topics, sitemap,
chat links). /porchlight/buy/ and /porchlight/success/ stay noindex for good.

It does not touch prices, the Suite, bundles, Stripe, Netlify settings or PORCHLIGHT_OPEN, and it does not commit or push.
See docs/products/porchlight.md for the order of steps.

  python3 scripts/porchlight_launch.py --check                     # is every place still where this script expects it?
  python3 scripts/porchlight_launch.py --legal-only "January 5, 2027"   # only /privacy/, /terms/ and /security/: they go live before the app
  python3 scripts/porchlight_launch.py "January 5, 2027"           # everything; the date goes in the changelog

Safe to run twice: a file that already has its edit is left alone. If any anchor has moved, nothing is written.
"""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://purplelink.llc/porchlight/"
NOINDEX = '    <meta name="robots" content="noindex, nofollow">\n'
MAIL = '<a href="mailto:ben@purplelink.llc">ben@purplelink.llc</a>'
GUIDES = [
    ("i-think-i-was-scammed", "What to do if you think you were scammed",
     "What to do first if you sent money, gave out a code or a password, or let someone use your computer, with the numbers to call in the United States."),
    ("porchlight-getting-started", "Get started with Porchlight Security",
     "Install it, answer the four questions, check a first message and, if you bought it, enter your key."),
    ("porchlight-allow-the-warning", "Allow the Porchlight Security warning in Mail, Messages and Safari",
     "The steps in System Settings for macOS 27.3, and for macOS 26 to 27.2."),
    ("porchlight-advanced-tools", "The advanced tools in Porchlight Security",
     "Block websites you choose in Safari, look at your Wi-Fi, and see which programs use the internet or start by themselves."),
]
UNHIDE = ["site/porchlight/index.html"] + [f"site/guides/{slug}/index.html" for slug, _, _ in GUIDES]

LIMITS = "No system is perfect, and it can miss something. Remember to double-check."  # Ben's wording, 2026-12-30; no other hedging and no test scores in public copy

PRIVACY = (
    '      <p id="porchlight"><strong>Porchlight Security</strong> checks your messages on your Mac and does not send them to us. The list of '
    'websites you block also stays on your Mac. The app has no account. Until you enter a key, and only while &ldquo;Help us count&rdquo; is on, it counts '
    'its first start, the days it is open, the end of the free days, a visit to the plan page after that, and a press of Buy, and sends these counts to purplelink.llc. '
    'Each count carries the event, the app and its version, the time, a random number for that count and, while the app has one, a random number for your trial. '
    'The app deletes the trial number after 45 days or when you enter a key, whichever comes first. If a count cannot be sent, the app tries again when it next starts, for up to 30 days or 10 tries, even after you buy. '
    'If you press Buy while the app has a trial number, the link to the Buy page carries it, so a purchase can be matched to its trial. '
    'A count carries no name, no message, no website list and nothing that identifies your Mac. You can turn the counts off in Settings and privacy. The app contacts purplelink.llc for two other reasons. '
    'Once a day, and when you ask it to, it looks for a new version and downloads it if there is one. That request carries the app version and a token that marks it as coming from the app. '
    'If you have a key, the app asks for a newer one when your year is ending, when your key was made with an older signing key, when you press Check again and when you enter a key whose year is over. '
    'It sends only a purchase number, not your email address. As with any web request, our server sees your IP address when '
    'the app connects. When you buy, our server makes the purchase number from your email address and a secret, so the number does not show your address. '
    'Under it we keep the day of each order, its Stripe checkout number and its Stripe payment number, without your email address. Purchases are '
    "paid on Stripe's checkout page, and the email address Stripe captures is used to send your download link and key and to issue a refund if "
    'you ask for one.</p>\n')

TERMS = (
    '      <h2 id="porchlight">Porchlight Security: additional terms</h2>\n'
    '      <p>Porchlight Security is a macOS app sold through Stripe Checkout for $49 USD, one payment for one year, with a free 7-day trial '
    'before purchase. It is sold on its own and is not part of the Mac Suite. By buying Porchlight Security you agree to the following, '
    'which apply only to Porchlight Security:</p>\n      <ul>\n'
    '        <li><strong>One year.</strong> The payment covers every Mac in your household for one year. It does not renew by itself. When the '
    'year ends there are 14 more days. Then the warning before you send and the hourly look at your Mac stop. The help pages, checking a '
    'message and blocking websites in Safari keep working.</li>\n'
    f'        <li><strong>Refunds.</strong> Email {MAIL} within 14 days of purchase and we will refund the full $49 to the original payment '
    "method. You don't need to give a reason. A refunded purchase does not add a year.</li>\n"
    '        <li><strong>No system is perfect.</strong> Porchlight Security helps you notice scams. It can miss something, and it can warn about a message '
    'that is real. Remember to double-check before you send money or a code. It is not antivirus software, and it cannot stop a message from being sent.</li>\n'
    '        <li><strong>Your key.</strong> The key is for the Macs in your household. Please do not share it outside your home.</li>\n'
    "        <li><strong>Liability cap for Porchlight Security.</strong> Purplelink's total cumulative liability to you for all claims arising out of or related to "
    'Porchlight Security will not exceed the greater of: (i) the amount you paid for Porchlight Security; or (ii) USD $25. This cap supersedes the $100 cap below '
    'for Porchlight Security claims.</li>\n'
    '      </ul>\n\n')

SECURITY = (
    '          <div><dt>Porchlight Security</dt><dd>A Mac app with no account. It checks the messages, screenshots and emails you give it on your Mac and does not send them to us. '
    'The warning about sign-in codes, card numbers and passwords is optional and uses the macOS Accessibility permission. You choose the apps: message apps, mail apps and browsers. '
    'While one of them is in front, the warning keeps reading the text box that has the cursor. In browsers it reads only boxes that take more than one line, and in Apple Mail only an email you are writing. '
    'It skips password and search fields. It holds what it reads in memory for the check, and never saves, logs or sends it. '
    'The list of websites you block in Safari stays on your Mac. The signature on your license key is checked on your Mac. '
    'The <a href="/privacy/#porchlight">privacy policy</a> says what the app sends and when.</dd></div>\n')

LEGAL = [
    ("site/privacy/index.html", 'id="porchlight"', "before", '      <p id="globepin-counts">', PRIVACY),
    ("site/terms/index.html", 'id="porchlight"', "before", '        <h2>RubbleFront: additional terms</h2>', TERMS.replace("      <h2", "        <h2", 1)),
    ("site/security/index.html", "<dt>Porchlight Security</dt>", "before", '          <div><dt>BatteryMeter</dt>', SECURITY),
    ("site/security/index.html", "Summonly, Porchlight Security and BatteryMeter do not,", "replace", "Summonly and BatteryMeter do not,,", "Summonly, Porchlight Security and BatteryMeter do not,"),
    ("site/security/index.html", "Summonly, Porchlight Security and BatteryMeter update", "replace", "Summonly and BatteryMeter update", "Summonly, Porchlight Security and BatteryMeter update"),
]


def listings(date: str) -> list[tuple[str, str, str, str, str]]:
    """(file, text that shows the edit is already there, before|after|replace, anchor that occurs once, new text)"""
    out = [
        ("scripts/apply_layout.py", '("Porchlight Security", "/porchlight/")', "after",
         '        ("Lenscrib", "/lenscrib/"),\n', '        ("Porchlight Security", "/porchlight/"),\n'),
        ("scripts/apply_support_box.py", '"porchlight": "Porchlight Security"', "after",
         '    "lenscrib": "Lenscrib",\n', '    "porchlight": "Porchlight Security",\n'),
        ("netlify/functions/support-message.mjs", 'porchlight: "Porchlight Security"', "after",
         '  lenscrib: "Lenscrib",\n', '  porchlight: "Porchlight Security",\n'),
        ("scripts/uptime-checks.txt", "dl-porchlight|", "after",
         "dl-lenscrib|GET|https://purplelink.llc/.netlify/functions/lenscrib-download|400\n",
         "dl-porchlight|GET|https://purplelink.llc/.netlify/functions/porchlight-download|400\n"),
        ("scripts/gen_llms_full.py", '"porchlight/"', "after", '    "lenscrib/",\n', '    "porchlight/",\n'),
        # what the site chat may say; the chat itself is not on the Porchlight pages, where people may paste a message to be judged
        ("backend/latextools/buddy_notes.py", "Porchlight Security\n- Never judge", "before", "Orders\n- Paid for a Paper Review",
         "Porchlight Security\n- Never judge whether a message, email, call or website is a scam or is safe, and never ask to see one. Someone with a doubtful message:\n"
         "  do not answer, click or pay, and call the company or person on a number they know is real, such as the one on their card or a bill. Someone who sent money or gave out a\n"
         "  code: https://purplelink.llc/guides/i-think-i-was-scammed/.\n"
         "- $49, one payment for one year, for every Mac in one household. It does not renew by itself. It is not in the Mac Suite or bundles.\n"
         "  The rules above about one person and two Macs do not apply to it.\n"
         "- No system is perfect, and it can miss something: tell people to double-check. Do not say that it protects someone or blocks scams.\n"
         "- When the free days end, or 14 days after a paid year, the warning about codes, card numbers and passwords and the hourly look at the Mac's settings stop. Checking a message, the help pages and the advanced tools keep working.\n\n"),
        # home page: the dock and the price ladder
        ("site/index.html", 'data-track-meta="dock-porchlight"', "before",
         '          <li>\n            <a class="dock-app" href="/vitae/"',
         '          <li>\n            <a class="dock-app" href="/porchlight/" data-track="home_cta" data-track-meta="dock-porchlight">\n'
         '              <span class="dock-art"><img src="/assets/dock/porchlight-icon.webp" alt="" width="96" height="96" loading="lazy" decoding="async"></span>\n'
         '              <strong class="dock-name">Porchlight Security</strong>\n'
         '              <span class="dock-desc">Helps you spot scams. Sold on its own.</span>\n'
         '              <span class="dock-price">Free for 7 days, then $49 for a year. It does not renew by itself.</span>\n            </a>\n          </li>\n'),
        ("site/index.html", '<span class="cost-price">$49 for a year</span>', "after",
         '<a href="/tapefolio/">Tapefolio</a>, after a 7-day trial.</span></li>\n',
         '          <li class="cost-step"><span class="cost-price">$49 for a year</span><span class="cost-what"><a href="/porchlight/">Porchlight Security</a>, '
         'for one household, after a 7-day trial. It does not renew by itself.</span></li>\n'),
        # products page
        ("site/products/index.html", '"name": "Porchlight Security"', "jsonld", '"name": "Lenscrib", "url": "https://purplelink.llc/lenscrib/" },\n',
         f'            {{ "@type": "ListItem", "position": 0, "name": "Porchlight Security", "url": "{URL}" }},\n'),
        ("site/products/index.html", "<dt>A message that might be a scam</dt>", "before",
         "          <div><dt>A battery percent that tells you too little</dt>",
         '          <div><dt>A message that might be a scam</dt><dd><a href="/porchlight/">Porchlight Security</a> checks a message on your Mac and says what to do '
         'next.</dd></div>\n'),
        ("site/products/index.html", '<span class="app-card-name">Porchlight Security</span>', "before", '          <li class="app-card" data-shop-row>\n            <a class="app-card-head" href="/batterymeter/">\n',
         '          <li class="app-card" data-shop-row>\n'
         '            <a class="app-card-head" href="/porchlight/">\n'
         '              <img src="/porchlight/icon.webp" alt="" width="60" height="60" loading="lazy" decoding="async">\n'
         '              <span class="app-card-text"><span class="app-card-name">Porchlight Security</span><span class="app-card-line">Checks a message that might be a scam</span></span>\n'
         '            </a>\n'
         '            <div class="app-card-actions">\n'
         '              <a class="btn btn-ghost" href="/porchlight/">See Porchlight, $49</a>\n'
         '            </div>\n'
         '            <p class="app-card-note">Free 7-day trial, then $49 for one year</p>\n'
         '            <p class="shop-status" role="status" aria-live="polite"></p>\n'
         '          </li>\n'),
        # pricing
        ("site/pricing/index.html", 'href="/porchlight/">Porchlight Security for macOS</a>', "before",
         '          <li class="price-row">\n            <a class="price-name" href="/vitae/">',
         '          <li class="price-row">\n            <a class="price-name" href="/porchlight/">Porchlight Security for macOS</a>\n'
         '            <span class="price-amount">$49 for one year<span class="price-note">after a free 7-day trial. You can ask for a full refund within 14 days of paying</span></span>\n'
         '            <p class="price-desc">Helps you spot scams in messages, and shows what to do if you were scammed. One payment covers every Mac in your household and '
         'does not renew by itself. Sold on its own, not in the Mac Suite, and discount codes do not apply. It needs macOS 26 or later.</p>\n          </li>\n'),
        ("site/pricing.md", "| Porchlight Security |", "before", "| Panely | $9.99 once |",
         f"| Porchlight Security | $49 for one year, one payment, does not renew by itself | 7 days | macOS 26 or later | Helps people spot scams: checks a pasted message, a screenshot or an email on the Mac, can warn, if allowed, when "
         f"a sign-in code, card number or password is typed in the apps the person chooses, and gives the steps after a scam. One key covers every Mac in a household. {LIMITS} Not antivirus software. Not in the Mac Suite. {URL} |\n"),
        ("site/pricing.md", "Porchlight Security is one payment for one year", "replace", "There is no account and no subscription for these apps.",
         "There is no account and no subscription for these apps. Porchlight Security is one payment for one year, and it does not renew by itself."),
        # support and key recovery
        ("site/support/index.html", "For Porchlight Security, one key covers", "replace",
         "one key unlocks the app on up to two of your own Macs. For any other app,",
         "one key unlocks the app on up to two of your own Macs. For Porchlight Security, one key covers every Mac in your household. For any other app,"),
        ("site/recover/index.html", "Lenscrib, Porchlight Security, the Mac Suite", "replace", "Lenscrib, the Mac Suite", "Lenscrib, Porchlight Security, the Mac Suite"),
        ("site/recover/index.html", "<li><strong>Porchlight Security.</strong>", "before", "        <li><strong>Kits and spreadsheets.</strong>",
         "        <li><strong>Porchlight Security.</strong> Your key, the day your year ends, and your download page. In the app, open Settings and privacy, press Your plan, "
         "then press Enter your key.</li>\n"),
        ("site/changelog/index.html", "<h2>Porchlight Security</h2>", "after", '    <div class="changelog-list">\n',
         f'\n      <div class="changelog-entry">\n        <span class="changelog-date">{date}</span>\n        <div class="changelog-content">\n'
         '          <span class="changelog-tag tag-launch">Launch</span>\n          <h2>Porchlight Security</h2>\n'
         '          <p>A Mac app that helps you spot scams. Check a message, turn on a warning for when you type a sign-in code, a card number or a password in the apps you choose, and see who to call in the United States if you were scammed. '
         'Messages are checked on your Mac. Free for 7 days, then $49 for one year for every Mac in your household. It does not renew by itself. '
         'It needs macOS 26 or later. <a href="/porchlight/">See Porchlight Security</a>.</p>\n        </div>\n      </div>\n'),
        # llms.txt
        ("site/llms.txt", "Also Porchlight Security (a Mac app", "replace", " Also Vitae (a Mac app for tracking",
         " Also Porchlight Security (a Mac app that helps people spot scams, free for 7 days, then $49 for one year, one payment that does not renew by itself, sold on its own), Vitae (a Mac app for tracking"),
        ("site/llms.txt", "Porchlight Security (helps people spot scams", "replace", "then $19.99 once, not in the Suite), the Mac Suite bundle,",
         "then $19.99 once, not in the Suite), Porchlight Security (helps people spot scams in messages; free 7-day trial, then $49 for one year, one payment that does not renew by itself, sold on its own), the Mac Suite bundle,"),
        ("site/llms.txt", "### Porchlight Security (macOS)", "before", "### BatteryMeter (macOS)\n",
         "### Porchlight Security (macOS)\n- **Platform:** macOS 26 or later\n- **Category:** Help spotting scams, for older and less technical people and their families\n"
         "- **Description:** Checks a pasted message, a screenshot or an email on the Mac and says what to do next. If you allow it, it warns when you type a sign-in code, card number or password in the "
         "apps you choose. It has steps for people who were already scammed, help with weak passwords, and a look at the Mac's safety settings. Advanced tools, off until turned on: websites to block in Safari, "
         "Wi-Fi, connections and startup programs.\n"
         f"- **Limits:** {LIMITS} Blocking works in Safari only, for websites on the person's own list. It is not antivirus software.\n"
         "- **Pricing:** $49 for one year, one payment that does not renew by itself, for every Mac in a household. 7-day free trial with no payment details. When the free days end, or 14 days after a paid year, the warning and the hourly look at the Mac's settings stop; "
         "checking a message, the help pages and the advanced tools keep working. 14-day refund, no reason needed. Not in the Mac Suite or bundles.\n"
         f"- **Privacy:** Messages, screenshots and emails are checked on the Mac and are not sent to Purplelink. During the trial the app sends a few counts, with no name and no message in them, and they can be turned off.\n- **Trial and purchase:** {URL}\n- **Help:** {URL}#help\n\n"),
        ("site/llms.txt", "- Porchlight Security (macOS,", "before", "- Mac Suite (macOS, $99.99 once:",
         f"- Porchlight Security (macOS, free 7-day trial then $49 for one year, helps people spot scams): {URL}\n"),
        ("site/llms.txt", "/guides/i-think-i-was-scammed/", "before", "- How to check a Mac or iPhone for spyware: ",
         "".join(f"- {t}: https://purplelink.llc/guides/{s}/ — {d[0].lower() + d[1:]}\n" for s, t, d in GUIDES)),
        # guides
        ("site/guides/index.html", "/guides/i-think-i-was-scammed/", "before", '                <li><a href="/guides/check-mac-iphone-for-spyware/">',
         "".join(f'                <li><a href="/guides/{s}/">{t}</a></li>\n' for s, t, _ in GUIDES)),
        ("site/guides/mac/index.html", "/guides/i-think-i-was-scammed/", "before", '          <li><strong><a href="/guides/check-mac-iphone-for-spyware/">',
         "".join(f'          <li><strong><a href="/guides/{s}/">{t}</a></strong>: {d}</li>\n' for s, t, d in GUIDES)),
        ("site/guides/mac/index.html", '          <li><a href="/guides/i-think-i-was-scammed/">', "before", '          <li><a href="/guides/check-mac-iphone-for-spyware/">',
         "".join(f'          <li><a href="/guides/{s}/">{t}</a></li>\n' for s, t, _ in GUIDES)),
        # tests that list the apps by name or number
        ("netlify/tests/tapefolio-site.test.mjs", '"/lenscrib/", "/porchlight/", "/vitae/"', "replace", '"/lenscrib/", "/vitae/", "/globepin/"',
         '"/lenscrib/", "/porchlight/", "/vitae/", "/globepin/"'),
        ("site/guides/mac/index.html", '"name": "What to do if you think you were scammed"', "jsonld",
         '                "url": "https://purplelink.llc/guides/check-mac-iphone-for-spyware/"\n              }',
         "".join(f',\n              {{\n                "@type": "ListItem",\n                "position": 0,\n                "name": "{t}",\n'
                 f'                "url": "https://purplelink.llc/guides/{s}/"\n              }}' for s, t, _ in GUIDES)),
        ("site/guides/mac/index.html", '"numberOfItems": 18,', "replace", '"numberOfItems": 14,', '"numberOfItems": 18,'),
        # the test's list of hidden pages keeps the two pages that stay hidden
        ("site-tests/test_m5_noindex_sitemap.py", "# porchlight: the buy and key pages stay out of search", "replace",
         '          # porchlight: held back until the sale opens (scripts/porchlight_launch.py takes the public ones off this list)\n'
         '          "/porchlight/", "/porchlight/buy/", "/porchlight/success/",\n'
         '          "/guides/i-think-i-was-scammed/", "/guides/porchlight-getting-started/",\n'
         '          "/guides/porchlight-allow-the-warning/", "/guides/porchlight-advanced-tools/"]\n',
         '          # porchlight: the buy and key pages stay out of search\n          "/porchlight/buy/", "/porchlight/success/"]\n'),
    ]
    out += [(rel, "", "unhide", NOINDEX, "") for rel in UNHIDE]
    return out


def renumber(text: str) -> str:
    """The page's first ItemList counts its positions from 1."""
    start = text.index('"itemListElement": [')
    end = text.index("]", start + 20)
    n = iter(range(1, 1000))
    return text[:start] + re.sub(r'"position": \d+', lambda _m: f'"position": {next(n)}', text[start:end]) + text[end:]


def apply(edits) -> tuple[dict[str, str], list[str]]:
    texts: dict[str, str] = {}
    problems: list[str] = []
    for rel, done, how, anchor, new in edits:
        text = texts.get(rel) or (ROOT / rel).read_text(encoding="utf-8")
        texts[rel] = text
        if how == "unhide":
            texts[rel] = text.replace(NOINDEX, "", 1)
            continue
        if done in text:
            continue
        if text.count(anchor) != 1:
            problems.append(f"{rel}: expected this once, found it {text.count(anchor)} times: {anchor.strip()[:90]!r}")
            continue
        if how in ("after", "jsonld"):
            text = text.replace(anchor, anchor + new)
        elif how == "before":
            text = text.replace(anchor, new + anchor)
        else:
            text = text.replace(anchor, new)
        texts[rel] = renumber(text) if how == "jsonld" else text
        if done not in texts[rel]:
            problems.append(f"{rel}: the new text does not contain its own marker {done!r}")
    return texts, problems


def main(argv: list[str]) -> int:
    check, legal_only = "--check" in argv, "--legal-only" in argv
    dates = [a for a in argv if not a.startswith("--")]
    if not check:
        try:
            dt.datetime.strptime(dates[0], "%B %d, %Y")
        except (IndexError, ValueError):
            print('Give the release date, for example: "January 5, 2027"')
            return 2
    edits = LEGAL + ([] if legal_only else listings(dates[0] if dates else "January 1, 2027"))
    texts, problems = apply(edits)
    if problems:
        print("Nothing was written. These places have moved; fix the anchors in this script:")
        print("\n".join("  " + p for p in problems))
        return 1
    changed = [rel for rel, text in texts.items() if text != (ROOT / rel).read_text(encoding="utf-8")]
    if check:
        print(f"ready: {len(changed)} file(s) to change")
        return 0
    for rel in changed:
        (ROOT / rel).write_text(texts[rel], encoding="utf-8")
        print("changed", rel)
    if legal_only:
        return 0
    for script in ("apply_layout.py", "apply_support_box.py", "gen_sitemap.py", "build_buddy_assets.py"):
        print("running", script, flush=True)
        subprocess.run([sys.executable, str(ROOT / "scripts" / script)], cwd=ROOT, check=True)
    print("Done. Next: run both test suites, look at the pages, then follow docs/products/porchlight.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
