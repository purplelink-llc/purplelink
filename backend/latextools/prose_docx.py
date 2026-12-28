"""Wording Review: read the prose of a .docx and write suggested edits back as Word tracked changes or comments.

Offsets: a paragraph's text is the concatenation of its runs' text (w:t, with w:tab as a tab and w:br/w:cr as a
newline), skipping runs that are already inside a tracked insertion or deletion. paragraphs() returns that text and
apply() takes edits in the same offsets, so what the model saw is exactly what gets marked.

Tracked changes are word-level: a suggested sentence is diffed against the original and only the changed words are
struck and inserted, the way an editor marks a manuscript. A change that would have to split a run holding anything
other than plain text (a footnote reference, a field, an image) is not attempted; that edit becomes a comment instead,
so the document is never damaged.

Works with python-docx 1.1.2 (the backend image's pin), which has no comments API: the comments part is written as
an OPC part directly.
"""

from __future__ import annotations

import copy
import difflib
import io
import re
from datetime import datetime, timezone

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml.ns import qn
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
COMMENTS_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
AUTHOR = "Wording Review"
INITIALS = "PR"

OBJ = "\ufffc"  # stands for an equation, footnote mark, picture or symbol the text cannot show
_TEXT_TAGS = {qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n", qn("w:noBreakHyphen"): "-",
              qn("w:softHyphen"): "", qn("w:sym"): OBJ, qn("w:footnoteReference"): OBJ,
              qn("w:endnoteReference"): OBJ, qn("w:drawing"): OBJ, qn("w:object"): OBJ, qn("w:pict"): OBJ}
# Containers whose runs are part of the paragraph's visible text. Anything else (text boxes inside
# mc:AlternateContent, a co-author's w:ins / w:del, our own revisions) is not walked.
_CONTAINERS = {qn("w:hyperlink"), qn("w:smartTag"), qn("w:customXml"), qn("w:sdt"), qn("w:sdtContent"),
               qn("w:fldSimple")}
_MATH = {"{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath",
         "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMathPara"}


def _run_text(r) -> tuple[str, bool]:
    """(text, simple). simple is True when the run holds only rPr and w:t children."""
    out, simple = [], True
    for ch in r:
        if ch.tag == qn("w:rPr"):
            continue
        if ch.tag == qn("w:t"):
            out.append(ch.text or "")
        elif ch.tag in _TEXT_TAGS:
            out.append(_TEXT_TAGS[ch.tag])
            simple = False
        else:
            simple = False
    return "".join(out), simple


def _items(p):
    """The paragraph's visible pieces in order: (element, text, simple). Runs inside a complex field (a Zotero or
    EndNote citation, a cross-reference) and inside w:fldSimple are never simple, so they are never split."""
    out, depth = [], [0]

    def walk(node, in_field):
        for ch in node:
            if ch.tag == qn("w:r"):
                fld = ch.find(qn("w:fldChar"))
                if fld is not None:
                    kind = fld.get(qn("w:fldCharType"))
                    if kind == "begin":
                        depth[0] += 1
                    elif kind == "end":
                        depth[0] = max(0, depth[0] - 1)
                text, simple = _run_text(ch)
                if ch.find(qn("w:instrText")) is not None:
                    text = ""
                out.append((ch, text, simple and not in_field and depth[0] == 0))
            elif ch.tag in _MATH:
                out.append((ch, OBJ, False))
            elif ch.tag in _CONTAINERS:
                walk(ch, in_field or ch.tag == qn("w:fldSimple"))

    walk(p, False)
    return out


def _runs(p):
    """[(element, start, end, simple)] for the visible, unrevised pieces of a paragraph."""
    res, pos = [], 0
    for el, text, simple in _items(p):
        res.append((el, pos, pos + len(text), simple))
        pos += len(text)
    return res


def _para_text(p) -> str:
    return "".join(t for _, t, _ in _items(p))


def pending_revisions(docx_bytes: bytes) -> int:
    """How many tracked insertions and deletions the document already holds."""
    doc = Document(io.BytesIO(docx_bytes))
    return len(doc.element.findall(".//" + qn("w:ins"))) + len(doc.element.findall(".//" + qn("w:del")))


def _body_paragraphs(doc):
    return [p._p for p in doc.paragraphs]


def paragraphs(docx_bytes: bytes) -> list[dict]:
    """Body paragraphs in order: {"index", "text", "style"}. Tables, headers and footnotes are left out."""
    doc = Document(io.BytesIO(docx_bytes))
    out = []
    for i, p in enumerate(doc.paragraphs):
        out.append({"index": i, "text": _para_text(p._p), "style": (p.style.name if p.style is not None else "")})
    return out


# ---------- run surgery ----------

def _set_text(t, text):
    t.text = text
    t.set(XML_SPACE, "preserve")


def _normalise_run(r):
    """Merge a simple run's several w:t into one, so it can be split at any offset."""
    ts = [ch for ch in r if ch.tag == qn("w:t")]
    if len(ts) > 1:
        _set_text(ts[0], "".join(t.text or "" for t in ts))
        for t in ts[1:]:
            r.remove(t)


def _split_at(p, offset) -> bool:
    """Make a run boundary at offset. False if that needs splitting a run that is not plain text."""
    for r, s, e, simple in _runs(p):
        if s < offset < e:
            if not simple:
                return False
            _normalise_run(r)
            t = r.find(qn("w:t"))
            text = t.text or ""
            k = offset - s
            right = copy.deepcopy(r)
            _set_text(t, text[:k])
            _set_text(right.find(qn("w:t")), text[k:])
            r.addnext(right)
            return True
    return True


def _runs_in(p, s, e):
    return [(r, rs, re_, simple) for r, rs, re_, simple in _runs(p) if rs >= s and re_ <= e and re_ > rs]


class _Ids:
    def __init__(self, *roots):
        used = []
        for root in roots:
            used += [int(x) for x in etree.ElementBase.xpath(root, "//w:ins/@w:id|//w:del/@w:id|//w:comment/@w:id|"
                                                             "//w:commentRangeStart/@w:id|//w:bookmarkStart/@w:id",
                                                             namespaces={"w": W_NS})
                     if str(x).lstrip("-").isdigit()]
        self.n = max(used, default=0) + 1

    def next(self) -> str:
        self.n += 1
        return str(self.n)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rev(tag, ids, date):
    el = etree.Element(qn(tag))
    el.set(qn("w:id"), ids.next())
    el.set(qn("w:author"), AUTHOR)
    el.set(qn("w:date"), date)
    return el


def _new_run(template, text):
    r = etree.Element(qn("w:r"))
    rpr = template.find(qn("w:rPr")) if template is not None else None
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    t = etree.SubElement(r, qn("w:t"))
    _set_text(t, text)
    return r


def _replace(p, s, e, new, ids, date) -> bool:
    """Mark [s, e) of paragraph p as deleted and new as inserted. False (and p untouched) if not possible."""
    before = copy.deepcopy(p)
    try:
        if not (_split_at(p, s) and _split_at(p, e)):
            raise ValueError("complex run")
        inside = _runs_in(p, s, e)
        if s < e and (not inside or any(not simple for _, _, _, simple in inside)):
            raise ValueError("complex run")
        if inside and len({r.getparent() for r, _, _, _ in inside}) != 1:
            raise ValueError("crosses a hyperlink")
        anchor_after = None
        if inside:
            first = inside[0][0]
            d = _rev("w:del", ids, date)
            first.addprevious(d)
            for r, _, _, _ in inside:
                d.append(r)
                for t in r.findall(qn("w:t")):
                    t.tag = qn("w:delText")
            anchor_after, template = d, first
        else:
            runs = _runs(p)
            prev = [r for r, rs, re_, _ in runs if re_ == s and re_ > rs]
            nxt = [r for r, rs, re_, _ in runs if rs == s]
            template = prev[-1] if prev else (nxt[0] if nxt else None)
            if prev:
                anchor_after = prev[-1]
        if new:
            ins = _rev("w:ins", ids, date)
            ins.append(_new_run(template, new))
            if anchor_after is not None:
                anchor_after.addnext(ins)
            elif template is not None:
                template.addprevious(ins)
            else:
                p.append(ins)
        return True
    except ValueError:
        p.getparent().replace(p, before)
        return False


def _word_ops(orig: str, new: str):
    """Word-level differences between orig and new: [(start, end, insert_text)] in orig's offsets."""
    tok = re.compile(r"\S+\s*|\s+")
    a = [(m.start(), m.group(0)) for m in tok.finditer(orig)]
    b = [m.group(0) for m in tok.finditer(new)]
    sm = difflib.SequenceMatcher(None, [x for _, x in a], b, autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        s = a[i1][0] if i1 < len(a) else len(orig)
        e = (a[i2 - 1][0] + len(a[i2 - 1][1])) if i2 > i1 else s
        ops.append([s, e, "".join(b[j1:j2])])
    merged = []
    for op in ops:  # join changes separated by one short unchanged word, so the marks read as one edit
        if merged and op[0] - merged[-1][1] <= 4 and orig[merged[-1][1]:op[0]].strip():
            gap = orig[merged[-1][1]:op[0]]
            merged[-1] = [merged[-1][0], op[1], merged[-1][2] + gap + op[2]]
        else:
            merged.append(op)
    return merged


# ---------- comments part ----------

def _comments_part(doc):
    for rel in doc.part.rels.values():
        if rel.reltype == RT.COMMENTS:
            part = rel.target_part
            root = etree.fromstring(part.blob)
            return part, root
    root = etree.Element(qn("w:comments"), nsmap={"w": W_NS})
    part = Part(PackURI("/word/comments.xml"), COMMENTS_CT, b"", doc.part.package)
    doc.part.relate_to(part, RT.COMMENTS)
    return part, root


def _save_comments(part, root):
    blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if hasattr(part, "_element"):
        part._element = etree.fromstring(blob)
    else:
        part._blob = blob


def _add_comment(p, s, e, text, ids, date, croot) -> bool:
    before = copy.deepcopy(p)
    if _split_at(p, s) and _split_at(p, e):
        inside = _runs_in(p, s, e)
        first, last = (inside[0][0], inside[-1][0]) if inside else (None, None)
    else:
        p.getparent().replace(p, before)
        p, first, last = before, None, None
    if first is None:
        # The edit starts or ends inside a field, equation or other piece that cannot be split: anchor the comment
        # to the whole paragraph (its text says which sentence), so the suggestion is never lost.
        kids = [ch for ch in p if ch.tag != qn("w:pPr")]
        if not kids:
            return False
        first, last = kids[0], kids[-1]
    cid = ids.next()
    start = etree.Element(qn("w:commentRangeStart")); start.set(qn("w:id"), cid)
    end = etree.Element(qn("w:commentRangeEnd")); end.set(qn("w:id"), cid)
    ref_run = etree.Element(qn("w:r"))
    rpr = etree.SubElement(ref_run, qn("w:rPr"))
    st = etree.SubElement(rpr, qn("w:rStyle")); st.set(qn("w:val"), "CommentReference")
    ref = etree.SubElement(ref_run, qn("w:commentReference")); ref.set(qn("w:id"), cid)
    first.addprevious(start)
    last.addnext(end)
    end.addnext(ref_run)
    c = etree.SubElement(croot, qn("w:comment"))
    c.set(qn("w:id"), cid); c.set(qn("w:author"), AUTHOR); c.set(qn("w:date"), date); c.set(qn("w:initials"), INITIALS)
    for line in text.split("\n"):
        cp = etree.SubElement(c, qn("w:p"))
        cr = etree.SubElement(cp, qn("w:r"))
        _set_text(etree.SubElement(cr, qn("w:t")), line)
    return True


# ---------- entry point ----------

def apply(docx_bytes: bytes, edits: list[dict], mode: str = "track") -> tuple[bytes, dict]:
    """Write edits into a copy of the document.

    edits: [{"para": index, "start": s, "end": e, "new": text, "note": why}] in paragraphs() offsets, where
    [s, e) is the original sentence and new its rewrite. mode "track" marks word-level tracked changes (falling back
    to a comment where a run cannot be split safely); mode "comment" leaves the text alone and adds one comment per
    edit with the suggested wording. Returns (bytes, {"tracked": n, "commented": n, "skipped": n}).
    """
    doc = Document(io.BytesIO(docx_bytes))
    root = doc.element
    existing = [etree.fromstring(rel.target_part.blob) for rel in doc.part.rels.values() if rel.reltype == RT.COMMENTS]
    ids, date = _Ids(root, *existing), _now()
    paras = _body_paragraphs(doc)
    stats = {"tracked": 0, "commented": 0, "skipped": 0}
    croot = cpart = None
    by_para: dict[int, list[dict]] = {}
    for ed in edits:
        by_para.setdefault(ed["para"], []).append(ed)
    for pi, eds in by_para.items():
        if pi < 0 or pi >= len(paras):
            stats["skipped"] += len(eds)
            continue
        # right to left, so earlier offsets stay valid
        for ed in sorted(eds, key=lambda x: x["start"], reverse=True):
            p = paras[pi]
            text = _para_text(p)
            s, e = ed["start"], ed["end"]
            if not (0 <= s < e <= len(text)):
                stats["skipped"] += 1
                continue
            done = False
            if mode == "track":
                snapshot = copy.deepcopy(paras[pi])
                ok_all = True
                for os_, oe, ins in reversed(_word_ops(text[s:e], ed["new"])):
                    p = paras[pi] = _current(doc, pi)
                    if not _replace(p, s + os_, s + oe, ins, ids, date):
                        ok_all = False
                        break
                if ok_all:
                    stats["tracked"] += 1
                    done = True
                else:  # all or nothing: undo the word changes this edit already made
                    cur = _current(doc, pi)
                    cur.getparent().replace(cur, snapshot)
                    paras[pi] = _current(doc, pi)
            if not done:
                if croot is None:
                    cpart, croot = _comments_part(doc)
                p = paras[pi] = _current(doc, pi)
                note = ("Suggested: " + ed["new"]) + (("\nWhy: " + ed["note"]) if ed.get("note") else "")
                if mode == "track":
                    note = "Not marked as a tracked change because this passage has a field, note or image.\n" + note
                if _add_comment(p, s, e, note, ids, date, croot):
                    stats["commented"] += 1
                else:
                    stats["skipped"] += 1
                paras[pi] = _current(doc, pi)
    if croot is not None:
        _save_comments(cpart, croot)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), stats


def _current(doc, pi):
    return doc.paragraphs[pi]._p
