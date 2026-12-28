"""Customer data never goes to a free AI tier (Gemini, Exa, Jina Reader, Tavily, Firecrawl).

Those free tiers may train on what they are sent. Paper Review manuscripts, letters and every other customer text
are handled here in backend/ and in netlify/functions/, so neither tree may import the shared free-tier client
(scripts/free_ai/free_ai.py) or name a free-tier host. The client also refuses at run time when called from these
paths or inside Modal; this test is the static half and runs with Backend tests on every push.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FORBIDDEN = re.compile(
    r"free_ai|generativelanguage\.googleapis\.com|google\.generativeai|google\.genai|from google import genai"
    r"|api\.exa\.ai|exa_py|r\.jina\.ai|s\.jina\.ai|api\.tavily\.com|tavily|firecrawl", re.I)
SUFFIXES = {".py", ".mjs", ".js", ".cjs", ".ts", ".toml", ".txt", ".cfg"}


def test_customer_paths_never_reach_free_tier_ai():
    hits = []
    for sub in ("backend", "netlify/functions"):
        for p in (REPO / sub).rglob("*"):
            if not p.is_file() or p.suffix not in SUFFIXES or "node_modules" in p.parts or p.name == Path(__file__).name:
                continue
            for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{p.relative_to(REPO)}:{n}: {line.strip()[:100]}")
    assert not hits, "free-tier AI referenced from a customer path:\n" + "\n".join(hits)
