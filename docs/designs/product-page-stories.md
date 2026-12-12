# Product pages that tell a story: rendered scenes, a scroll-told task, and a look per product

Status: draft v2 after Goldfish review, 2026-12-12. Owner: Ben. Pilot page: `/moderntex/`.
Review findings and how each was resolved: `product-page-stories-review.md` next to this file.

## Background

On 2026-12-12 Ben asked: "Can we give every product page its own real design and beautiful renderings? Each one should
tell a story and really draw the reader into the app or service with visual delight." He chose a pilot (ModernTex)
then batches of 4 to 5, and all three kinds of visual: 3D device renders of real screens, a scroll-told story, and
illustrated scenes for services with no app window.

What exists today, and what this design builds on rather than replaces:

- **Scroll scenes.** `site/product-flair.js` + `product-flair.css` pin a stage while steps scroll past
  (`data-flair="steps"`), with a spotlight on one screenshot (`data-spot`) or one screenshot per step
  (`.flair-scene--swap`). They fall back to an ordinary section with no JS, reduced motion, or a short screen. Ten pages
  use them (BatteryMeter, Keyfeel, Legroom, ModernPaper, ModernTex, Outbound Veil, Panely, Summonly, Tapefolio, Vitae).
- **Hero video.** The ModernTex hero has a lazy loop (`moderntex-hero-v2.mp4/.webm`, `preload="none"`,
  `data-motion="video"` in `motion.js`, with a pause toggle).

What is missing: every page opens with the same icon-and-paragraph hero, the scenes sit mid-page among sections of the
same few shapes, and nothing visual is specific to one product. The pages show the software but do not set a scene.

## Goals

1. Each page opens with a rendered scene that could only be that product: the real app on a device, in that product's
   world and light.
2. Each page tells one task start to finish in a scroll scene placed right after the hero, built on `product-flair`.
3. Every screen shown is a capture of the shipping app, with the capture's app version recorded.
4. Trial and buy buttons stay in the first screen at 375x667 and up. The redesign must not cost conversions.
5. Same site: fonts, buttons, header, footer, dark default, WCAG 2.1 AA in both themes, reduced motion respected, no
   inline styles, no new origins (CSP already allows local AVIF, WebP, MP4, WebM; no `netlify.toml` change).
6. Renders rebuild from config with one command per product.

## Non-goals

- New scroll machinery. The story is a `product-flair` scene; anything it lacks is added to `product-flair`.
- WebGL or three.js. Renders are pre-made images.
- Changing feature text, comparisons, FAQ, prices, checkout, Sparkle feeds or downloads. Sections move, text stays.
  Strings and markers that tests or search rely on are kept word for word (list under "Tests").
- Localized pages (`de/`, `ja/`, `zh-cn/moderntex/`) in the pilot. They keep the current layout.
- The services illustration style. It is designed after the pilot reads, as its own short doc.
- Committing to batches 1 to 4. They are conditional on the pilot (see Rollout).

## Page shape

| Part | What the reader sees | Built from |
| :--- | :--- | :--- |
| 1. Scene | Name, one plain line, price, trial and buy buttons on a solid panel; the hero render beside it (wide) or under the buttons (narrow). Buy proof lines stay under the buttons. | `.app-hero` restyled; render replaces the screenshot `<img>` and is the LCP image. |
| 2. The task | A `product-flair` scene of 5 to 6 steps telling one real task. | `.flair-scene` (spotlight steps, then swap steps). |
| 3. Proof | Customer quotes, release count, facts. | Existing quote scroller (`data-quote-scroller`, `quotes.js`). |
| 4. Everything else | Features, comparisons, requirements, seats, languages, FAQ, converters, support box. | Existing sections, same text, same ids. |
| 5. Close | A second render (close-up) with the buttons again. | Existing `.closing-cta`. |

A short "On this page" line of anchor links under the hero keeps the comparisons and FAQ one click away, so moving them
lower does not hide them.

### The ModernTex pilot, in full

- **World:** a dark desk lit low and violet; the laptop shows ModernTex with source and PDF; beside it, a printed page
  of the same compiled sample PDF.
- **Task scene, 6 steps, all from captures that exist now** (versions confirmed and re-captured at 3.5.0 if older):
  1. Open the folder: spotlight on the sidebar of `20-editor-v2`.
  2. Write, and it builds: spotlight on the editor of `20-editor-v2`.
  3. Click to jump either way: spotlight on the PDF of `20-editor-v2`.
     (Steps 1 to 3 are today's `#sync` scene, moved up.)
  4. A build fails; ModernTex says why and offers the fix: `24-fix-before` then `24-fix-after` (today's fix demo).
  5. Insert the theorem environment the template wants: `22-theorem-insert`.
  6. Export the ZIP the journal asked for: `23-export-zip`.
  The 65-second tour (a YouTube click-to-play embed) sits under step 6 as "Watch the whole thing".
- The `#sync` id moves with the scene; the fix-demo section's id is kept on step 4, so inbound anchors still land.
- The "moment" line from v1 is cut: PRODUCT.md asks for useful before persuasive, and the scene and steps carry it.

### Per-product look

- One `data-story="<product>"` attribute on `<main>`, and per-product rules in `site/product-story.css` (loaded only on
  redesigned pages). No inline styles.
- What varies per product: the render's world, light and props; the panel and stage tint (composed with
  `color-mix(in oklch, …)` so both themes work); and, if Ben picks option (b) below, a product accent.
- Each product's card lives in `site/assets/stories/<product>/story.json`: world, accent, task, steps with capture
  file and app version, camera, props with source and licence, Blender version, device, seed.

## Renderings

### Device renders

- `scripts/stories/render_scene.py <product>` runs Blender headless (pinned 5.2.3), reads `story.json`, builds a
  generic laptop, phone or display from primitives (no Apple models, no logo), maps the capture onto the screen as an
  emissive image with the Standard view transform (so the capture's colours are unchanged), and renders with Cycles on
  a transparent film with a shadow catcher.
- Spike, 2026-12-12: a generic laptop with the real 3.5.0 editor capture rendered in 15 s; the code on screen is
  legible; one transparent file reads on both the dark and the light background; 43 KB AVIF / 101 KB WebP at
  1600 px, 30 / 73 KB at 1200, 17 / 40 KB at 800. Encoded with Pillow (AVIF supported in the installed build).
- Outputs: hero and close-up stills at 1600, 1200 and 800 px, AVIF plus WebP, `srcset` with `sizes`. Only the size the
  viewport uses is preloaded.
- **No hero loop in v1.** An MP4 cannot carry alpha and Safari does not play WebM alpha, so a transparent still cannot
  hand over to a loop without a box appearing. The existing hero video is retired on redesigned pages. A per-theme
  opaque loop can be a later step if Ben wants motion in the hero.
- Reproducible on the same Blender version, device and seed (all recorded); not promised bit-for-bit across machines.
- Props are made in the script or taken from CC0 sources; downloaded assets live outside the repo in
  `~/Models/stories/_assets` with sha256 values in `assets.json`. Only final images and `story.json` are committed.
- One render at a time (`pgrep -f Blender.app/Contents/MacOS/Blender` first); a still over 15 minutes is hung.

### Scroll scene

Uses `product-flair` as it is. The only addition expected: a step may show a new screenshot (swap) after spotlight
steps on an earlier one, in the same scene. If that needs code, it goes into `product-flair.js` with its tests, and
every page already using flair is checked for no change.

## Performance budget (first view)

| Item | Budget |
| :--- | :--- |
| Hero render (LCP) | 45 KB AVIF at the size served to a 1440 px desktop; 20 KB on a phone; preloaded with `fetchpriority="high"` (the icon preload goes) |
| Story images | Existing captures, lazy |
| New CSS | `product-story.css` under 4 KB gzipped |
| Layout shift | 0 from new parts |
| LCP | Measured before and after with the same method: Lighthouse mobile, 5 runs, median, on the preview and on the live page |

## Measuring the pilot (owner decision)

Two tests already touch this page: `exp-moderntex-hero` (last day 2026-12-13) and `exp-trial-link` (to 2026-12-27).
A pilot that runs as a test cannot start before 2026-12-28. Three ways, for Ben to choose:

- **(a) Switchback through an edge function.** One URL; on B days an edge function serves the new page, crawlers always
  get the current page. Clean comparison, but a new edge function, and 28 pairs (56 days) are needed to see anything
  at this page's traffic; the old page lives on as a hidden file for two months.
- **(b) Before and after, logged.** Ship, log with `~/.purplelink/insights/changelog/log_change.py` (`--area site`,
  `--affected /moderntex/`, `--comparison` the other app pages), compare 28 days before and after against unchanged
  pages. Cheap; confounded by season (late December).
- **(c) Ship on review.** Ben approves the preview; no measurement beyond the usual dashboard.

When the old experiment script is removed: also remove its `<script>` tag, `scripts/exp-moderntex-hero.test.mjs`, and
the `.exp-hero-shot` / `.app-hero-tagline-lower` rules and comments (`buy.css`, `product-flair.css`,
`test_send_to_mac.py`, `draw_buddy_schedule.py`). Its arm data is the UTC date plus the analytics events, which stay;
the analysis is a separate task.

## Rollout

1. **Pilot:** renders first (Ben sees stills of ModernTex and, to show what a product accent would do, one Outbound Veil
   hero), then the page on the preview server. Nothing merges before Ben's yes. Live at the next 06:00 or 17:00 ET build
   after merge (after 2026-12-13 at the earliest; after 12-27 under option (a)).
2. **If the pilot holds:** batches of 4 to 5 apps (first: Outbound Veil, Legroom, Tapefolio, Lenscrib, Keyfeel), each
   with art cards shown before renders and renders before pages. Services follow once their illustration doc is done.
   Scope is the product catalog on `/products/` plus `/suite/`, `/vitae/plus/` and `/publication-suite/`.
3. Per batch gates: `python3 -m pytest -q site-tests`, `npm ci` then the netlify node tests, `apply_layout.py --check`,
   `fingerprint_assets.py --strip`, an impeccable critique per page, LCP before and after. App pages are not in
   `gen_og_cards.py`'s sections; their OG card stays `assets/og/<product>.png` (a render may replace it, by hand).

## Captures

Existing captures are reused when their version is confirmed. New captures come from a throwaway `.handtest` copy with
a throwaway bundle id, launched the way `docs/mac-app-ui-testing.md` describes (`ad.sh` itself refuses launches), with
sample documents we own.

## Tests

- New `site-tests/test_product_stories.py`: every `story.json` capture exists and names an app version; every
  redesigned page loads `product-story.css`, has one preloaded hero image with width and height, keeps its buy buttons
  inside `.app-hero`, and loads no inline styles.
- Kept unchanged on the pilot page (tests depend on them): the release-proof markers and `release-list`, `#seat-form`
  and seat rows, the chat loader, `support-box.js`, `send-to-mac.js`, the advertise banner, the `tool_offers` feature
  phrases ("Live mode keeps the PDF in sync as you type", "Table editor"), JSON-LD and FAQ schema.
- Removed with the old experiment: `scripts/exp-moderntex-hero.test.mjs`.

## Risks

- **Staleness:** captures date with each release. The test above fails when a `story.json` version is older than the
  app's current major.minor, so a release cannot silently leave a stale story.
- **Sameness:** a shared shape can still make pages feel alike; the art cards are where they differ, and Ben sees them
  per batch.
- **A moody hero for a skeptical audience:** the render shows the real app at its real size, on a plain surface, not a
  stock-photo scene. Ben judges it on the stills before any page work.
- **Effort:** about 25 product pages. Conditional batches keep it from running ahead of the evidence.

## Decisions (Ben, 2026-12-12)

1. **Full per-page theme.** Inside `<main data-story="<product>">` the page redefines `--purple`, `--purple-dim`,
   `--purple-light` and `--purple-xlight` from the product's accent, for both themes, in `product-story.css`. Buttons,
   links, focus rings, tints and the render light all follow it. Header and footer sit outside `<main>` and stay site
   purple, so the site still reads as one. `test_product_stories.py` computes contrast for every accent: button label
   on button fill, link on `--bg`, in dark and light, all at least 4.5:1. DESIGN.md gains a note that product pages may
   carry their own accent.
2. **Ship on review.** No switchback. The pilot ships after `exp-moderntex-hero` ends (2026-12-13) once Ben approves the
   renders and the preview page; the change is logged with `log_change.py`. `exp-trial-link` keeps running to 12-27; its
   header link is outside `<main>` and is left untouched.
