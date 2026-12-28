#!/usr/bin/env python3
"""Data, CSV and table for /guides/mac-keyboard-sound-apps-compared/.

One data set feeds both outputs. Every value is what the developer publishes, read on CHECKED.
Nothing here is a measurement. Run from the repo root:

  python3 scripts/keyboard_sound_compare.py          # write the CSV and refresh the table in the page
  python3 scripts/keyboard_sound_compare.py --check  # exit 1 if the page or CSV is out of step
"""
import csv, html, io, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site/guides/mac-keyboard-sound-apps-compared/index.html"
CSV_OUT = ROOT / "site/guides/mac-keyboard-sound-apps-compared/mac-keyboard-sound-apps.csv"
CHECKED = "2026-12-19"
KEYFEEL_CHECKED = "2026-12-27"  # our row is re-read from the product page when it changes
NS = "Not stated"

FIELDS = [
    ("price", "Price"),
    ("distribution", "Where from"),
    ("open_source", "Open source"),
    ("offline", "Offline use"),
    ("permission", "Permission stated"),
    ("macos", "macOS"),
    ("last_update", "Last update"),
    ("sound_packs", "Sound packs"),
]

KF = "https://purplelink.llc/keyfeel/"
KLAKK_AS = "https://apps.apple.com/us/app/klakk-keyboard-sounds/id6754638652?mt=12"
KLAKK_WEB = "https://www.tryklakk.com/en/"
KLACK_AS = "https://apps.apple.com/us/app/klack/id6446206067?mt=12"
KLACK_FAQ = "https://tryklack.com/faqs"
KLACK_LOG = "https://tryklack.com/changelog"
THOCK_GH = "https://github.com/kamillobinski/thock"
THOCK_PERM = "https://thockapp.com/docs/1.24.0/getting-started/permissions"
THOCK_SITE = "https://thockapp.com/"
THOCK_REL = "https://github.com/kamillobinski/thock/releases/tag/1.24.0"
THOCK_MAN = "https://raw.githubusercontent.com/kamillobinski/thock-soundpacks/refs/heads/main/manifest.json"
THOCK_AS = "https://apps.apple.com/us/app/thock-mechanical-keyboard/id6757373836?mt=12"
THLICK_AS = "https://apps.apple.com/us/app/thlick/id6831892172?mt=12"
THLICK_GH = "https://github.com/khamkarsuraj/thlick"
MV_GH = "https://github.com/hainguyents13/mechvibes"
MV_REL = "https://github.com/hainguyents13/mechvibes/releases/tag/v3.5.12"
MV_PACKS = "https://mechvibes.com/sound-packs"

# app label -> (anchor id of its note or "", {field: (value, source_url)})
APPS = [
    ("Keyfeel (ours)", "", {
        "price": ("$9.99 once, 7-day trial", KF),
        "distribution": ("Direct download", KF),
        "open_source": ("No", KF),
        "offline": ("Stated: works offline", KF),
        "permission": ("Input Monitoring; Accessibility optional", KF),
        "macos": ("13 or later", KF),
        "last_update": ("2026-12-26 (1.13.0)", KF),
        "sound_packs": ("31 built-in sounds", KF),
    }),
    ("Klack", "n-klack", {
        "price": ("$4.99 (App Store)", KLACK_AS),
        "distribution": ("App Store, standalone", KLACK_FAQ),
        "open_source": (NS, KLACK_FAQ),
        "offline": (NS, KLACK_FAQ),
        "permission": ("Input Monitoring", KLACK_FAQ),
        "macos": ("15.0 (App Store)", KLACK_AS),
        "last_update": ("2026-12-03", KLACK_LOG),
        "sound_packs": ("7 switch sets shown", "https://tryklack.com/"),
    }),
    ("Klakk, App Store", "n-klakk", {
        "price": ("Free, $4.99 unlock after 3-day trial", KLAKK_AS),
        "distribution": ("App Store", KLAKK_AS),
        "open_source": (NS, KLAKK_AS),
        "offline": (NS, KLAKK_AS),
        "permission": (NS, KLAKK_WEB),
        "macos": ("14.0", KLAKK_AS),
        "last_update": ("2026-03-17 (1.3.8)", KLAKK_AS),
        "sound_packs": ("14", KLAKK_AS),
    }),
    ("Klakk, website", "n-klakk", {
        "price": ("$6.99 once, 3-day trial", KLAKK_WEB),
        "distribution": ("Direct download", KLAKK_WEB),
        "open_source": (NS, KLAKK_WEB),
        "offline": (NS, KLAKK_WEB),
        "permission": ("Input Monitoring", KLAKK_WEB),
        "macos": ("14 or later", KLAKK_WEB),
        "last_update": (NS, KLAKK_WEB),
        "sound_packs": ("14", KLAKK_WEB),
    }),
    ("Thock, open source", "n-thock", {
        "price": ("Free", THOCK_SITE),
        "distribution": ("GitHub, Homebrew", THOCK_GH),
        "open_source": ("Yes (MIT)", THOCK_GH),
        "offline": (NS, THOCK_SITE),
        "permission": ("Accessibility", THOCK_PERM),
        "macos": ("13.5 or later", THOCK_SITE),
        "last_update": ("2026-11-29 (1.24.0)", THOCK_REL),
        "sound_packs": ("23 keyboard, 3 mouse", THOCK_MAN),
    }),
    ("Thock, App Store", "n-thock", {
        "price": ("$4.99", THOCK_AS),
        "distribution": ("App Store", THOCK_AS),
        "open_source": (NS, THOCK_AS),
        "offline": (NS, THOCK_AS),
        "permission": (NS, THOCK_AS),
        "macos": ("13.0", THOCK_AS),
        "last_update": ("2026-01-27 (1.01)", THOCK_AS),
        "sound_packs": (NS, THOCK_AS),
    }),
    ("Thlick", "", {
        "price": ("Free", THLICK_AS),
        "distribution": ("App Store, direct download", THLICK_GH),
        "open_source": ("Yes (MIT)", THLICK_GH),
        "offline": ("Stated: no internet connection", THLICK_AS),
        "permission": ("Input Monitoring", THLICK_AS),
        "macos": ("13.0", THLICK_AS),
        "last_update": ("2026-12-13 (1.0)", THLICK_AS),
        "sound_packs": ("4 profiles", THLICK_AS),
    }),
    ("Mechvibes", "n-mechvibes", {
        "price": ("Free", MV_GH),
        "distribution": ("GitHub", MV_GH),
        "open_source": ("Yes (MIT)", MV_GH),
        "offline": (NS, MV_GH),
        "permission": ("Accessibility, Input Monitoring", MV_GH),
        "macos": (NS, MV_GH),
        "last_update": ("2026-12-06 (3.5.12)", MV_REL),
        "sound_packs": ("1,210 community", MV_PACKS),
    }),
]


def csv_text():
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["app", "field", "value", "source_url", "checked"])
    for app, _n, data in APPS:
        for key, label in FIELDS:
            v, url = data[key]
            w.writerow([app, label, v, url, KEYFEEL_CHECKED if app == "Keyfeel (ours)" else CHECKED])
    return out.getvalue()


def table_html():
    ind = " " * 8
    rows = [ind + '<table class="compare-table">',
            ind + "  <caption>What each developer publishes, read on December 19, 2026 (Keyfeel on December 27). Sources for every cell are in the CSV below.</caption>",
            ind + "  <thead>", ind + "    <tr>", ind + '      <th scope="col">App</th>']
    rows += [ind + '      <th scope="col">%s</th>' % html.escape(l) for _k, l in FIELDS]
    rows += [ind + "    </tr>", ind + "  </thead>", ind + "  <tbody>"]
    for app, note, data in APPS:
        label = html.escape(app)
        if note:
            label += ' <a href="#%s">(note)</a>' % note
        rows.append(ind + "    <tr>")
        rows.append(ind + '      <th scope="row">%s</th>' % label)
        for k, _l in FIELDS:
            rows.append(ind + "      <td>%s</td>" % html.escape(data[k][0]))
        rows.append(ind + "    </tr>")
    rows += [ind + "  </tbody>", ind + "</table>"]
    return "\n".join(rows)


S, E = "<!-- TABLE:start -->", "<!-- TABLE:end -->"


def render_page(text):
    a, b = text.index(S) + len(S), text.index(E)
    return text[:a] + "\n" + table_html() + "\n        " + text[b:]


def main():
    page = PAGE.read_text()
    new_page, new_csv = render_page(page), csv_text()
    if "--check" in sys.argv:
        ok = new_page == page and CSV_OUT.exists() and CSV_OUT.read_text() == new_csv
        print("in step" if ok else "OUT OF STEP")
        sys.exit(0 if ok else 1)
    PAGE.write_text(new_page)
    CSV_OUT.write_text(new_csv)
    print("wrote", CSV_OUT.relative_to(ROOT), "and refreshed the table")


if __name__ == "__main__":
    main()
