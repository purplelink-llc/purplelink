# Free-tier AI services

`free_ai.py` is one stdlib-only client for four free services, shared by Purplelink and TikTokPipeline jobs
(TikTokPipeline keeps an exact copy at its root; edit this one and copy it over).

| Service | Used for | Free allowance (read 2026-12-17) | Budget in code |
|---|---|---|---|
| Gemini API (Flash-Lite) | NL Toon shot plans, NL hooks and setup cards (TikTokPipeline) | about 15 a minute, 500 a day; resets midnight Pacific | 10 a minute, 400 a day |
| Exa search | dashboard "What changed and why" outside leads, lab lead finding | $10 credit a month | stops at $8.00 a month |
| Tavily search | backup when Exa has no key, is spent or fails | 1,000 credits a month, no card; requests stop when spent | stops at 900 credits |
| Jina Reader (`r.jina.ai`) | contest-finder rules pages built by scripts or PDFs; lab pages | 20 a minute without a key, but keyless reads refused from our network: key needed | 18 a minute, waits for a slot |

Limits sit in `DEFAULT_LIMITS`; override any value in `~/.purplelink/free-ai/limits.json`, for example
`{"gemini": {"model": "gemini-flash-lite-latest", "rpd": 450}}`. Google publishes no fixed free numbers, so check
AI Studio's Rate Limit page after sign-up and set `rpd` under what it shows.

**Why Tavily, not Firecrawl.** Both give 1,000 credits a month without a card. The gap Exa leaves when its credit
runs out is search, and Tavily is a search API (one credit per basic search). Firecrawl is mainly a scraper, which
Jina Reader already covers for free, and its search costs more per call.

## The rule: no customer data

Free tiers may train on what they are sent. Paper Review manuscripts, letters and anything a customer typed or
uploaded never go here.

- Every call must pass `public=True` and a purpose.
- The client refuses any call whose call stack runs through `backend/`, `netlify/functions/`, `latextools` or a
  Paper Review module, or that runs inside Modal (`MODAL_*`) or with `PURPLELINK_CUSTOMER_CONTEXT` set. It also
  refuses text that looks like a manuscript (`\documentclass`, `\begin{abstract}`) or is over 40,000 characters.
- `backend/tests/test_no_free_tier_ai.py` (runs on every push) and `test_free_ai.py` fail if anything in
  `backend/` or `netlify/functions/` imports this client or names a free-tier host.
- Citation checks for Paper Review stay on their current path. Jina may read a DOI or URL only when it comes from
  a public reference list. When unsure, leave it out.
- Jina refuses our own sites (purplelink.llc, rubblefront.com, netlify.app): its fetcher does not say "bot", so a
  read would count as a real visit or download. Our own requests send `PurplelinkBot/1.0 ... bot`.
- The contest finder uses Jina only for script-built pages and PDFs, never to get past a 401, 403, 429 or bot check.

## Failing safely

A missing key, a spent quota, a 429 or any error returns `None`, or runs the caller's fallback (Claude for the NL
jobs). Nothing raises to the job except `CustomerDataRefused`, which means the code is wrong.
`~/.purplelink/free-ai/calls.jsonl` logs provider, purpose and outcome for each call, never the prompt or reply.

## Sign-up checklist (Ben)

Each key is one line in a file under `~/.purplelink/secrets/` (`chmod 600`). Nothing else is needed: the jobs pick
the key up on their next run.

1. **Gemini**: https://aistudio.google.com/apikey, then "Create API key", in a new project with no billing.
   Do not link a billing account (that ends the free tier). Save to `~/.purplelink/secrets/gemini-api.key`.
   Then open the Rate Limit page and tell me the Flash-Lite requests per day.
2. **Exa**: https://dashboard.exa.ai, then API Keys. No card is needed for the free credit; if it asks for one, skip
   or stop and tell me. Save to `~/.purplelink/secrets/exa-api.key`.
3. **Tavily**: https://app.tavily.com, the free Researcher plan (no card). Save to
   `~/.purplelink/secrets/tavily-api.key`.
4. **Jina**: https://jina.ai/reader, then "API key" (free, no card; it comes with a one-time token allowance).
   Needed: on 2026-12-17 Jina refused keyless reads from our network.
   Save to `~/.purplelink/secrets/jina-api.key`. The code stays at 18 reads a minute either way.

Then run `python3 scripts/free_ai/free_ai.py verify`: one live call each, which prints ok, skipped or FAILED. A
refusal earned with no key or an old key ends when a new key is saved. If Gemini fails with "model not found", set
`{"gemini": {"model": "<a Flash-Lite id from AI Studio>"}}` in `~/.purplelink/free-ai/limits.json`.

```bash
chmod 600 ~/.purplelink/secrets/*.key
```

## Commands

```
free_ai.py status            keys present or missing, limits, usage this day and month (never the key)
free_ai.py verify            one live call per provider with a key
free_ai.py gemini PROMPT     ad hoc public prompt
free_ai.py search QUERY      Exa, else Tavily
free_ai.py read URL          page text through Jina Reader
what_moved.py                outside leads for analysis_changed.json (run by the dashboard export)
lab_leads.py INPUT.csv       candidate lab pages for the private verifier; never touches the send list
```

Sources: [Gemini rate limits](https://aistudio.google.com/docs/rate-limits),
[Exa pricing](https://exa.ai/pricing?tab=api), [Tavily credits](https://docs.tavily.com/documentation/api-credits),
[Firecrawl billing](https://docs.firecrawl.dev/billing).
