# ModernTex five-bot product review, 2026-12-19

Five reviewers read the same brief and a contact sheet of six sample screenshots: Claude (this session), ChatGPT (6.3 Astra, Medium), Gemini (Helium, thinking level Low), Grok (Fast, private chat; Expert and Auto are behind a paid plan) and Meta AI (Thinking mode). Each got the same question: rank the ten changes that most improve usability and profitability, and flag anything wrong or risky in the brief. The brief held the feature list, price, three months of release history, competitors, the product page copy and aggregate funnel figures (not reproduced here).

## Answer quality

| Bot | Quality | Notes |
|---|---|---|
| Meta AI | High | The most thorough. Read the screenshots closely (BETA badges, left-aligned numeric columns, the ZIP file list), checked competitor facts, named missing competitors. |
| ChatGPT | High | Specific and quantified; flagged claims and screenshot problems; asked for measurement before redesign. |
| Gemini | Medium to good | Better than earlier free-tier runs. Competitor facts checked. Some generic items, and it overstated that a FAQ block leads the page (it sits below the download buttons and a customer quote). |
| Grok | Medium | Fast mode with web search. Sensible but more generic; its item 10 (CSV macros) repeats the brief's own candidate list. The page reader cut its flags section short. |
| Claude | High on code facts | Written after reading the four answers, with access to the code and docs. Not independent of them. |

Claude's own ten, written after the other four: first-launch TeX setup; product-page lede and TeX line; surface Changes Since Last Sync; pandoc without Terminal; find the cause of the fall in download clicks first; extra first-run counts; price and update promise (a decision); trial clock (a decision); ZIP list shows final names; exact privacy claims.

## What the bots corrected in the brief

- Overleaf prices were low: Student $13/mo, Standard $25/mo ($199/yr), Pro $45/mo (ChatGPT, Gemini, Grok, Meta).
- Texifier is a $39.99 one-time Mac license with a built-in typesetter; the brief called it "subscription or license" and left the typesetter out (ChatGPT, Gemini, Meta).
- TeXstudio and Typst are missing competitors (Meta only).
- "Documents never leave the Mac" is not absolute: optional AI features, citation lookup, Overleaf sync and update checks use the network (ChatGPT, Gemini, Meta). The product page is already careful; the brief and `site/llms.txt` were not.
- "Edit the PDF directly" edits the LaTeX source through the PDF (ChatGPT, Meta). The product page does not use that phrase.
- The funnel figures mix cohorts: views to trials and views to orders are different denominators, so no trial-to-paid rate follows (ChatGPT, Meta).
- The fall in download clicks had no base or source split; seasonality (finals, winter break), search decay and bot filtering are all possible (all four bots).

What the bots asked for that already exists (the brief left it out, so the checks below were against the code):
- "Changes Since Last Sync" (Opt-Cmd-D, a latexdiff PDF) is in the app. Four bots asked for it as new.
- The submission checker's package export runs a clean test build of what it exports. The separate Project as ZIP sheet does not; Meta's request stands for that sheet.
- The welcome screen has a sample manuscript and a tour. A one-click TinyTeX install exists, but only as a chip in the diagnostics panel after a build fails, and `UserGuideView` says so. The welcome screen has no TeX check.
- The app already sends counts for first launch, trial end, locked feature, Buy click and the expired-trial screen. What is not counted: TeX found, first successful PDF.

## Consensus table

x = raised by that bot. Sorted by number of bots, then impact. "(flag)" = mentioned only as a risk, not counted.

| # | Recommendation | Claude | ChatGPT | Gemini | Grok | Meta | Bots | Effort | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 1 | First launch ends in a PDF: check for TeX on the welcome screen, offer TinyTeX with size and progress, then the sample | x | x | x | x | x | 5 | M | **Do.** The only TeX check is after a failed build. |
| 2 | Product page: outcome-led lede, TeX requirement and its one-click remedy near the download button, demo before the FAQ, demote bundle and update-count lines | x | x | x | x | x | 5 | S | **Do the lede and TeX line** (page copy only). Reordering the generated bundle and release-proof blocks is left to Ben. |
| 3 | Pandoc without Terminal: managed download or bundling for Word export | x | x | x | x | x | 5 | M | **Decision.** GPL redistribution, notarization and a network fetch. Missing-pandoc help with a copy button shipped 12-12. |
| 4 | Overleaf companion: import, changes since last pull, return zip | x | x | x | x | x | 5 | M | **Exists; discoverability only.** The page mentions Changes Since Last Sync once, deep in the Overleaf section; the lede leaves out the Overleaf workflow. Folded into item 2. |
| 5 | Funnel counts beyond the current ones (TeX found, first PDF), expired-trial question | x | x | x | (flag) | x | 4 | S/M | **Decision.** The count contract and the privacy page are Ben's call. |
| 6 | Find why download clicks fell before redesigning: split by source, query, language, device; check seasonality and bots | x | x | x | (flag) | x | 4 | S | **Process.** For Ben. |
| 7 | Higher price and/or 12 months of updates instead of forever | x (decision) | x | x | no: keep the price, show seats | x | 4 | S | **Decision.** Three for, one against; no consensus on a number. No change made. |
| 8 | Exact claims: privacy wording, "edit source through the PDF" | x | x | x | | x | 4 | S | **Do** the `site/llms.txt` privacy sentence. |
| 9 | Trial rhythm: 14 days, or clock starts at first successful compile; files stay readable | x (decision) | x | | | x | 3 | S/M | **Decision** (licensing). |
| 10 | Calmer public release cadence, outcome-based notes | | (flag) | x | x | x | 3 | S | **Decision.** The beta policy already says monthly; the page still headlines "70 updates". |
| 11 | ZIP sheet must match what is saved (list shows project paths even with "One folder for arXiv" on) | x | x | | | x | 3 | S | **Do** a note on the sheet; a preview of final names or a test build is a later item. |
| 12 | Social proof: more quotes, a rating prompt | | | x | x | (flag) | 2 | S | Two bots, no data. Collecting quotes is outward. Skipped. |
| 13 | Simplify compile modes and toolbar, calmer hierarchy | | x | | | x | 2 | M | Skipped: no usage data. |
| 14 | Faster incremental preview | | x | | x | (measure first) | 2 | L | Skipped. Live already reuses a cached preamble format. |
| 15 | Table editor round trip, freeze TikZ designer | | | | | x | 1 | M/L | One bot, no evidence. |
| 16 | Cloud-folder (iCloud, OneDrive) reliability | | | | x | | 1 | M | One bot; two fixes already shipped. |
| 17 | CSV-driven macros | | (no) | | x | (no) | 1 | M | Rejected: two bots say do not build. |
| 18 | Real-time co-editing, Windows, more voices or languages | | (no) | (no) | | (no) | 0 | L | Rejected by every bot that mentioned it. |

## Safe, code-only items chosen for implementation

- Item 1: welcome-screen TeX setup card (ModernTex repo).
- Items 2 and 4: product-page lede, a TeX line next to the download button, and the Overleaf workflow in the lede (site).
- Item 8: the `site/llms.txt` privacy sentence (site; the Buddy facts file regenerates from it and goes live with a backend deploy).
- Item 11: note on the ZIP sheet (ModernTex repo).

## Decisions for Ben (no change made)

- Price and the updates-forever promise (7); trial length and clock (9).
- New trial counts such as TeX found and first PDF, and the privacy page that must precede them (5).
- Bundling or downloading pandoc (3).
- The hero's "70 updates since launch" and pair-discount lines, which come from generators with tests, and the release cadence (2, 10).
- A source split of the fall in download clicks before any redesign (6).
- Screenshot fixes the bots noticed: BETA badges, placeholder table label, left-aligned numbers, grey bars in the clean-build shot.
