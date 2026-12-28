"""Prose Review ground-truth evaluation (runs on Modal with the production anthropic-secret; nothing is deployed).

    cd backend && python3 -m modal run benchmark/prose_review_eval.py --corpus DIR [--out FILE] [--words 6000]
        [--model claude-opus-5-5] [--judge claude-sonnet-5-5] [--gen 6]

DIR holds the documents, named by group: ai-*.txt (chatbot drafts used for tuning), ai-h*.txt (held-out chatbot
drafts, never tuned on), old-*.tex (papers from before chatbots: the control, where good behaviour is almost no edits),
new-*.tex (2025 papers). --gen N also writes N fresh drafts with older model generations (claude-sonnet-5 and
claude-haiku-5-5, alternating) as a second held-out group "gen".

For every document: tells per 1,000 words before and after, edits per 1,000 words, edits dropped by the guard, and a
blind judge's verdict on every kept edit (meaning kept? reads correctly in place?). Long papers are cut to the first
--words prose words of the body so the control costs stay small; the cut is the same for every group.
"""

from __future__ import annotations

import json
import os
import re
import statistics as st

import modal

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("httpx>=0.27,<1", "python-docx==1.1.2", "anthropic>=0.40")
    .add_local_python_source("latextools")
    .add_local_file("latextools/prose_rules.json", "/root/latextools/prose_rules.json")
)
app = modal.App("prose-review-eval")

TOPICS = ["phishing awareness training in hospitals", "misinformation spread on short-video platforms",
          "remote work and software developer productivity", "large language models in programming education",
          "privacy concerns in smart home devices", "algorithmic hiring and fairness perceptions",
          "ransomware response in local governments", "deepfake voice scams against older adults",
          "open-source software supply chain attacks", "student use of chatbots for homework",
          "trust in AI medical triage tools", "gig workers and algorithmic management"]

JUDGE = """You check one edit made to an academic manuscript. You see the paragraph, the original span and the
revised span. Answer in JSON only: {"meaning_kept": true|false, "reads_well": true|false, "reason": "<short>"}.
meaning_kept is false if the revision changes any claim, finding, number, hedge strength (e.g. "may" to "does"),
scope, causal direction or attribution, or drops information a reader needs. Removing filler, a vague importance claim
or a tacked-on comment that adds no information keeps the meaning. reads_well is false if the paragraph, with the
revision in place, is ungrammatical, loses a needed connection to the previous sentence, or repeats itself."""


def _text(resp) -> str:
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


def _cut(text: str, words: int, is_tex: bool) -> str:
    if is_tex:
        m = re.search(r"\\begin\{document\}", text)
        if m:
            text = text[m.start():]
    out, n = [], 0
    for para in re.split(r"\n\s*\n", text):
        out.append(para)
        n += len(re.findall(r"[A-Za-z]{2,}", para))
        if n >= words:
            break
    return "\n\n".join(out)


@app.function(image=IMAGE, secrets=[modal.Secret.from_name("anthropic-secret")], timeout=1800)
def generate(i: int) -> dict:
    """Draft i covers TOPICS[i]; pass --genoffset 6 for a fresh held-out set on topics never tuned on."""
    import anthropic

    model = ["claude-sonnet-5", "claude-haiku-5-5"][i % 2]
    topic = TOPICS[i % len(TOPICS)]
    c = anthropic.Anthropic()
    r = c.messages.create(model=model, max_tokens=4000, messages=[{"role": "user", "content":
        f"Write the introduction and related-work sections of an academic paper on {topic}. About 1,200 words, "
        "with in-text citations in (Author, Year) form and a few statistics."}])
    return {"name": f"gen-{i + 1}-{model}.txt", "text": _text(r)}


@app.function(image=IMAGE, secrets=[modal.Secret.from_name("anthropic-secret")], timeout=3600)
def evaluate(name: str, text: str, words: int, model: str, judge: str) -> dict:
    import asyncio

    import anthropic

    from latextools import prose_review as R

    is_tex = name.endswith(".tex")
    text = _cut(text, words, is_tex)
    paras = R.split_plain(text)
    out = asyncio.run(R.suggest(paras, is_tex=is_tex, model=model))
    edits = out.edits
    revised = R.apply_plain(text, paras, edits)
    before, after = R.score(text), R.score(revised)
    by = {p.index: p.text for p in paras}
    c = anthropic.Anthropic()
    verdicts = []
    for e in edits:
        try:
            r = c.messages.create(model=judge, max_tokens=300, system=JUDGE, messages=[{"role": "user", "content":
                json.dumps({"paragraph": by[e.para], "original": e.original, "revised": e.revised})}])
            t = _text(r)
            v = json.loads(t[t.index("{"): t.rindex("}") + 1])
        except Exception as ex:  # noqa: BLE001
            v = {"meaning_kept": None, "reads_well": None, "reason": f"judge failed: {type(ex).__name__}"}
        verdicts.append({**e.as_dict(), **v})
    return {"name": name, "words": before["words"], "before": before, "after": after, "edits": len(edits),
            "dropped": out.dropped, "chunks_failed": out.chunks_failed, "paragraphs_read": out.paragraphs_read,
            "verdicts": verdicts}


def group(name: str) -> str:
    if name.startswith("ai-h"):
        return "ai-heldout"
    if name.startswith("gen-"):
        return "gen-fresh" if int(name.split("-")[1]) > 6 else "gen-heldout"
    return name.split("-", 1)[0]


@app.local_entrypoint()
def main(corpus: str, out: str = "prose_eval.json", words: int = 6000, model: str = "claude-opus-5-5",
         judge: str = "claude-sonnet-5-5", gen: int = 0, only: str = "", genoffset: int = 0):
    docs = []
    for f in sorted(os.listdir(corpus)):
        if only and not re.search(only, f):
            continue
        if f.endswith((".txt", ".tex")):
            docs.append((f, open(os.path.join(corpus, f), encoding="utf-8", errors="replace").read()))
    if gen:
        for g in generate.map(range(genoffset, genoffset + gen)):
            docs.append((g["name"], g["text"]))
            with open(os.path.join(corpus, g["name"]), "w") as fh:
                fh.write(g["text"])
    rows = list(evaluate.starmap([(n, t, words, model, judge) for n, t in docs]))
    with open(out, "w") as fh:
        json.dump(rows, fh, indent=1)
    print(summary(rows))


def summary(rows: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(group(r["name"]), []).append(r)
    lines = ["group        n  tells/1k before -> after (median)  edits/1k  guard-drop  meaning-kept  reads-well"]
    for g, rs in sorted(groups.items()):
        b = st.median(r["before"]["per1000"] for r in rs)
        a = st.median(r["after"]["per1000"] for r in rs)
        e = st.median(1000 * r["edits"] / max(1, r["words"]) for r in rs)
        drops = sum(r["dropped"].get("guard", 0) for r in rs)
        tried = drops + sum(r["edits"] for r in rs) + sum(sum(v for k, v in r["dropped"].items() if k != "guard")
                                                          for r in rs)
        vs = [v for r in rs for v in r["verdicts"] if v.get("meaning_kept") is not None]
        mk = sum(1 for v in vs if v["meaning_kept"]) / len(vs) if vs else float("nan")
        rw = sum(1 for v in vs if v["reads_well"]) / len(vs) if vs else float("nan")
        lines.append(f"{g:12s} {len(rs):2d}  {b:5.1f} -> {a:4.1f}                  {e:6.2f}  "
                     f"{drops:3d}/{tried:<4d}   {mk:6.1%} ({len(vs)})  {rw:6.1%}")
    return "\n".join(lines)


@app.function(image=IMAGE, secrets=[modal.Secret.from_name("anthropic-secret")], timeout=1800)
def run_file(name: str, data: bytes, mode: str, model: str) -> dict:
    """The paid pipeline end to end on one file, as a buyer would get it."""
    import asyncio

    from latextools import prose_review as R

    from latextools import papercheck

    with papercheck.UsageTracker(max_cost_usd=24.0) as usage:
        res = asyncio.run(R.run(data, name, mode=mode, model=model))
    return {"status": res.status, "error": res.error, "report_md": res.report_md, "files": res.files,
            "before": res.before, "after": res.after, "stats": res.stats,
            "cost_usd": round(usage.total_cost_usd, 3), "calls": len(usage.records)}


@app.local_entrypoint()
def e2e(path: str, mode: str = "track", model: str = "claude-opus-5-5", out: str = "."):
    """python3 -m modal run benchmark/prose_review_eval.py::e2e --path draft.docx --out DIR"""
    r = run_file.remote(os.path.basename(path), open(path, "rb").read(), mode, model)
    for n, b in (r.pop("files") or {}).items():
        with open(os.path.join(out, n), "wb") as fh:
            fh.write(b)
        print("wrote", n, len(b))
    with open(os.path.join(out, "report.md"), "w") as fh:
        fh.write(r.pop("report_md"))
    print(json.dumps(r, indent=1))


@app.function(image=IMAGE, secrets=[modal.Secret.from_name("anthropic-secret")], timeout=3600)
def rejudge_one(name: str, text: str, words: int, verdicts: list, judge: str) -> dict:
    """A second blind judge on the edits an earlier run kept, with the same rubric and the same paragraphs."""
    import anthropic

    from latextools import prose_review as R

    paras = R.split_plain(_cut(text, words, name.endswith(".tex")))
    by = {p.index: p.text for p in paras}
    c = anthropic.Anthropic()
    out = []
    for v in verdicts:
        t = ""
        try:
            r = c.messages.create(model=judge, max_tokens=1200, system=JUDGE, messages=[{"role": "user", "content":
                json.dumps({"paragraph": by[v["para"]], "original": v["original"], "revised": v["new"]})}])
            t = _text(r)
            j = json.loads(t[t.index("{"): t.rindex("}") + 1])
        except Exception as ex:  # noqa: BLE001
            j = {"meaning_kept": None, "reads_well": None, "reason": f"judge failed: {type(ex).__name__}: {t[:400]}"}
        out.append({"original": v["original"], "new": v["new"], "first": v.get("meaning_kept"),
                    "second": j.get("meaning_kept"), "first_rw": v.get("reads_well"), "second_rw": j.get("reads_well"),
                    "reason": j.get("reason", "")})
    return {"name": name, "rows": out}


@app.local_entrypoint()
def rejudge(results: str, corpus: str, judge: str = "claude-opus-5-5", words: int = 6000, out: str = ""):
    """python3 -m modal run benchmark/prose_review_eval.py::rejudge --results full.json --corpus DIR

    Agreement between the run's judge and a second judge. An edit counts as changing the meaning only when both say
    so; edits only one judge flags are listed for a person to read."""
    rows = json.load(open(results))
    jobs = [(r["name"], open(os.path.join(corpus, r["name"]), encoding="utf-8", errors="replace").read(), words,
             r["verdicts"], judge) for r in rows if r["verdicts"]]
    done = list(rejudge_one.starmap(jobs))
    if out:
        with open(out, "w") as fh:
            json.dump(done, fh, indent=1)
    groups: dict[str, list] = {}
    for d in done:
        groups.setdefault(group(d["name"]), []).extend(d["rows"])
    print("group        edits  judge1-kept  judge2-kept  agree  both-say-changed  split")
    for g, rs in sorted(groups.items()):
        rs = [x for x in rs if x["first"] is not None and x["second"] is not None]
        n = len(rs) or 1
        k1 = sum(1 for x in rs if x["first"]) / n
        k2 = sum(1 for x in rs if x["second"]) / n
        agree = sum(1 for x in rs if x["first"] == x["second"]) / n
        both = sum(1 for x in rs if not x["first"] and not x["second"])
        split = sum(1 for x in rs if x["first"] != x["second"])
        print(f"{g:12s} {len(rs):5d}  {k1:10.1%}  {k2:10.1%}  {agree:5.1%}  {both:16d}  {split:5d}")
