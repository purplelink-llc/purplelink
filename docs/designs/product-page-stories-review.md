# Review notes: product page stories (2026-12-12)

Three zero-context Goldfish reviewers (zoom out, design critic, implementation readiness) read draft v1. Draft v2
resolves every Blocker and Major finding as below.

| Finding | Severity | Resolution |
| :--- | :--- | :--- |
| A scroll story already exists (`product-flair`, 10 pages); v1 proposed a second one | Blocker | PROPOSE FIX: story is a `product-flair` scene; `story.js` dropped |
| A whole-page switchback has no delivery mechanism; `exp-trial-link` runs to 12-27; 28 days underpowered | Blocker | PROPOSE FIX: three measured options for Ben, with dates and power caveat |
| Transparent still cannot hand over to an MP4 loop (no alpha; Safari has no WebM alpha) | Blocker | PROPOSE FIX: no hero loop in v1; existing hero video retired on redesigned pages |
| Step 3 (DOI) had no capture; steps 1 and 2 same image; versions unconfirmed | Blocker | PROPOSE FIX: six steps from existing captures, spotlight steps on one capture, versions checked and re-captured at 3.5.0 if older |
| LCP budget unproven, wrong baseline element | Major | FIXED by measurement: spike hero 43 KB AVIF at 1600 px with alpha; budget and method stated |
| Capture illegible / colours shifted by AgX | Major | FIXED in spike: Standard view transform, code legible at 1600 px |
| WCAG 2.2.2 pause control for loop | Major | Moot in v1 (no loop) |
| Determinism across hardware | Major | PROPOSE FIX: pinned version, device, seed; not bit-for-bit |
| Assets in a public repo | Major | PROPOSE FIX: downloaded props outside the repo with sha256 |
| Moved sections and tests | Major | PROPOSE FIX: test list and kept strings named; ids move with their content |
| Accent question a false fork on a purple product | Major | PROPOSE FIX: Ben also sees an Outbound Veil hero |
| log_change path, gen_og_cards scope, product count, locales, `ad.sh` launch | Major/Minor | PROPOSE FIX: each named in v2 |
| Services illustration system speculative | Minor | PROPOSE FIX: moved to its own doc after the pilot |
| Batches committed before evidence | Minor | PROPOSE FIX: conditional on the pilot |
| "The moment" dramatised line | Minor | PROPOSE FIX: cut |
| Busy rule and Cycles detail are weeds | Nit | DECLINE: kept, they are the earlier pipeline's hard-won rules |
