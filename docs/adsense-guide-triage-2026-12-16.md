# AdSense guide triage, 2026-12-16

Context: AdSense rejected purplelink.llc on Oct 10, Nov 26 and Dec 11. The likeliest cause is low-value, scaled comparison content. The 39 guides under `site/guides/` that say outright they were not installed or tested were ranked from weakest to strongest (weak: vendor-description summary, untested, affiliate links, lists our own apps, overlaps another guide, no Search Console clicks). Search Console figures are the 28 days to 2026-12-14 from the traffic history.

Decision (Ben, 2026-12-16): pull the weakest, keep the rest without ad units.

## Pulled: 24 (page deleted, 301 in `netlify.toml`, removed from sitemap, feed, index lists, llms.txt, buddy links and related-link blocks)

| Slug | 301 target | Why |
|---|---|---|
| best-keyboard-sound-apps-for-mac | /guides/keyboard-sounds-on-mac/ | 7,100-word vendor roundup, apps read not tested, Setapp links, lists our Keyfeel |
| best-window-managers-for-mac | /guides/snap-windows-on-mac/ | vendor-description roundup, 'not tested ourselves', Setapp links, lists Panely |
| best-disk-space-analyzer-for-mac | /guides/mac-system-data-huge/ | 7,500-word 20-tool table from store listings, untested, Setapp links, lists Legroom |
| best-alfred-alternatives-for-mac | /guides/find-files-on-mac-when-spotlight-cant/ | launcher roundup from vendor pages, two entries untested, lists Summonly |
| best-travel-map-apps-for-iphone | /guides/globepin-vs-polarsteps/ | App Store listing summary, overlaps the GlobePin comparison, lists GlobePin |
| best-pii-redaction-tools-for-chatgpt | /guides/before-you-paste-client-notes-into-chatgpt/ | 7,300-word tool comparison, vendor claims untested, lists Outbound Veil; same intent as the checklist guide |
| free-offline-file-converters-mac | /guides/permute-alternative-mac/ | tool list with an untested row, promotes Nee |
| ai-paper-review-tools-compared | /tools/paper-review/ | compares competitors we did not run, promotes Paper Review (also the dishonest-behavior risk area) |
| overleaf-alternative-mac | /guides/best-mac-latex-editors/ | same intent as the editors comparison, lists untested editors, promotes ModernTex |
| vscode-latex-workshop-mac | /guides/best-mac-latex-editors/ | setup relayed from docs and a user report, 'not tested here' |
| zotero-latex-mac | /guides/bibtex/ | other editors described from docs, untested; thin |
| move-prism-project-to-mac | /guides/install-latex-on-mac/ | no real Prism export tested; thin |
| move-overleaf-project-to-mac-with-git | /guides/overleaf-git-sync-free-plan/ | third-party tool 'not tested'; overlaps the Git sync guide |
| overleaf-collaborator-limit | /guides/overleaf-git-sync-free-plan/ | workaround 'not tested'; thin |
| latexdiff-online | /guides/latex-track-changes/ | comparison features 'not tested'; overlaps the track-changes guide |
| tagged-accessible-pdf-latex-mac | /guides/install-latex-on-mac/ | no validator tested; thin |
| import-publications-into-faculty180 | /guides/faculty-annual-report-import-faculty180-faculty-success/ | imports untested against any campus system; one of five overlapping Vitae-adjacent guides |
| import-cv-and-publications-into-faculty-success | /guides/faculty-annual-report-import-faculty180-faculty-success/ | same as above |
| faculty-annual-report-from-your-record | /guides/faculty-annual-report-import-faculty180-faculty-success/ | same as above; 'not tested against any department form' |
| nih-common-form-biosketch | /vitae/ | paste into SciENcv untested; promotes Vitae |
| manuscript-declaration-statements | /tools/submission-checklist/ | two packages checked only on CTAN, untested; overlaps the checklist tool |
| mac-privacy-permissions-explained | /guides/mac/ | built on press reports of a beta not installed; supports our own apps' permission asks |
| stop-sending-email-to-the-wrong-person-mac | /guides/is-it-safe-to-email-social-security-number/ | most apps 'not tested'; promotes Outbound Veil |
| convert-references-bibtex-ris-endnote | /tools/reference-converter/ | Word for Mac import untested; thin, duplicates the tool page |

## Kept: 15 (still indexable, AdSense script removed)

| Slug | Why |
|---|---|
| best-mac-latex-editors | 229 clicks and 6,700 impressions in the last 28 days; best-ranked guide. Untested editors are labelled. Ad tag removed. |
| best-chrome-extensions-for-google-scholar | 63 clicks. Ad tag removed. |
| install-latex-on-mac | 27 clicks; real install steps. Ad tag removed. |
| mac-system-data-huge | 20 clicks, 6,690 impressions; commands run and output shown. Ad tag removed. |
| faculty-annual-report-import-faculty180-faculty-success | kept as the single survivor of the faculty-report cluster, with citations next to each claim. Ad tag removed. |
| before-you-paste-client-notes-into-chatgpt | provider pages cited with dates; survivor for the AI-paste intent. Ad tag removed. |
| methodology-problems-peer-reviewers-flag | original explainers with anchored sections; many redirects target it. Only a definition matches the untested pattern. Ad tag removed. |
| latex-to-word | firsthand Pandoc steps; one untested Word-for-Mac caveat. Ad tag removed. |
| show-free-disk-space-mac-menu-bar | commands run on a real Mac; 'without installing an app' is just the topic. Ad tag removed. |
| check-mac-battery-health-voltage-and-cycle-count | real Terminal output; 'without installing anything' is the topic. Ad tag removed. |
| delete-node-modules-mac | commands run in a temp folder, measured sizes; pnpm and npkill disclosed as not run. Ad tag removed. |
| final-cut-pro-library-too-big | Apple's documented steps with real commands; one caveat. Ad tag removed. |
| ar-glasses-mac-setup | firsthand on RayNeo, with screenshots; XREAL and VITURE marked untested. Ad tag removed. |
| mac-mini-under-desk-heat | four images and measured temperatures; one caveat. Ad tag removed. |
| export-orcid-works-to-bibtex-or-ris | distinct how-to (ORCID export, with a table); one untested import claim. Ad tag removed. |

## Notes
- Setapp affiliate links lived only in the pulled keyboard, window-manager and disk-space roundups.
- OG card PNGs of the pulled guides were deleted; no test needed them.
- Tests that pinned pulled pages were removed (converters guide, latexdiff guide) or had the pin dropped (Nee, PII checker, new-guides list).
- Not done: noindex on the kept pages. Ben chose 'Noindex + pull weakest', the brief for this PR was pull plus ad-tag removal. Add `noindex` to the kept untested guides if the review fails again.

## Restored: 1 (Ben, 2026-12-16, "keep the guides that are driving sales")

`overleaf-alternative-mac` is back (301 removed, relisted, no ad unit): it is the only pulled guide with a paid order in the Stripe attribution (1 ModernTex order, first or last touch). No other pulled guide shows a sale.
