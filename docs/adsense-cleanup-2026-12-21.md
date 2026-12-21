# AdSense cleanup, 2026-12-21

After the Dec 11 rejection (policy violations, nothing named) the site was cleaned in three PRs. No review is requested by these PRs.

- Ad tag (PR 1430): 134 pages carried it. It now stays on 30 (21 long guides, 4 blog posts, 5 LaTeX error pages) and is off the home page, hubs, changelog and ModernTex page.
- Wording Review (PR 1431): copy describes an editor for stock phrases and padding; the AI-detector question is gone.
- Prune (this PR): eight journal-ranking lookup guides are merged into `/guides/journal-rankings-in-google-scholar/`; six short reference-format pages (ACM CSUR, IEEE S&P, IEEE TDSC, MISQ, NDSS, USENIX Security) go to `/format/`. All 14 are 301s in `netlify.toml` and are out of the sitemap, guides index, llms.txt, buddy links and sibling link lists.

Left as they are, on purpose: about 11 guides under 600 words (each is linked from a tool page or template and needs its own call), and the 15 kept guides from the Dec 16 triage, which are first-hand with labelled caveats.

Re-request review about 14 days after the last change is recrawled in Search Console. Do not add templated, lookup or comparison pages in the meantime.
