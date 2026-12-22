"""Remove what identifies the authors from a finished .docx ("Anonymize" in LaTeX to Word).

Taking the author paragraph out of the page is not enough. pandoc also writes the names to docProps/core.xml, the
\\thanks text to word/footnotes.xml (still there when nothing points to it), link addresses to the .rels files, and a
figure's file path to the picture's description. Names in the body text are the author's to check: see the tool page.
"""
from __future__ import annotations

import os
import posixpath
import re
import zipfile

from lxml import etree

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_DROP_IF_UNUSED = ("/hyperlink", "/image")
# Kept in the file properties: the title (it is on the page) and the dates. Everything else is cleared.
_KEEP_CORE = {"title", "created", "modified"}
_KEEP_APP = {"Template", "TotalTime", "Pages", "Words", "Characters", "Application", "DocSecurity", "Lines",
             "Paragraphs", "ScaleCrop", "LinksUpToDate", "CharactersWithSpaces", "SharedDoc", "HyperlinksChanged",
             "AppVersion"}
_THANKS = re.compile(r"(?<!\\)\\thanks\s*(?:\[[^\]]*\]\s*)?\{")


def strip_thanks(tex: str) -> str:
    r"""Return *tex* without its \thanks{...} commands, wherever they are. An unclosed one is left as it is."""
    out, pos = [], 0
    while True:
        m = _THANKS.search(tex, pos)
        if m is None:
            break
        depth, i = 1, m.end()
        while i < len(tex) and depth:
            if tex[i] == "\\":
                i += 1
            elif tex[i] == "{":
                depth += 1
            elif tex[i] == "}":
                depth -= 1
            i += 1
        if depth:
            out.append(tex[pos:m.end()])
            pos = m.end()
            continue
        out.append(tex[pos:m.start()])
        pos = i
    out.append(tex[pos:])
    return "".join(out)


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _dump(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _used_values(root) -> set:
    return {v for el in root.iter() if isinstance(el.tag, str) for v in el.attrib.values()}


def anonymize_docx(path) -> None:
    """Rewrite the .docx at *path* in place."""
    with zipfile.ZipFile(path) as z:
        parts = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    trees = {n: etree.fromstring(b, parser) for n, b in parts.items() if n.endswith((".xml", ".rels"))}

    for name, keep in (("docProps/core.xml", _KEEP_CORE), ("docProps/app.xml", _KEEP_APP),
                       ("docProps/custom.xml", set())):
        if name in trees:
            for el in list(trees[name]):
                if _local(el) not in keep:
                    trees[name].remove(el)

    # A figure's path, as written in \includegraphics, is stored on the picture. It is not the alt text.
    for root in trees.values():
        for el in root.iter("{*}cNvPr"):
            for attr in ("name", "descr", "title"):
                if attr in el.attrib:
                    el.set(attr, "Picture" if attr == "name" else "")

    # A footnote on the title is where funding and contact notes go, so it leaves with the author block.
    body = trees.get("word/document.xml")
    for style in list(body.iter(_W + "pStyle")) if body is not None else []:
        if style.get(_W + "val") in ("Title", "Subtitle"):
            para = style.getparent().getparent()
            for run in list(para.iter(_W + "r")):
                if run.find(_W + "footnoteReference") is not None or run.find(_W + "endnoteReference") is not None:
                    run.getparent().remove(run)

    # Notes nothing in the text points to: the \thanks and \footnote of the author block that was removed.
    for part, note, ref in (("word/footnotes.xml", "footnote", "footnoteReference"),
                            ("word/endnotes.xml", "endnote", "endnoteReference")):
        if body is None or part not in trees:
            continue
        used = {r.get(_W + "id") for r in body.iter(_W + ref)}
        for el in list(trees[part]):
            if el.tag == _W + note and el.get(_W + "type") in (None, "normal") and el.get(_W + "id") not in used:
                trees[part].remove(el)

    # Links and pictures that only the removed text used, then the picture files nothing uses any more.
    dropped, targets = set(), set()
    for name, rels in trees.items():
        if not name.endswith(".rels"):
            continue
        folder, base = posixpath.split(name)
        owner_dir = posixpath.dirname(folder)
        owner = trees.get(posixpath.join(owner_dir, base[: -len(".rels")]))
        used = _used_values(owner) if owner is not None else None
        for rel in list(rels.iter(_REL)):
            external = rel.get("TargetMode") == "External"
            target = posixpath.normpath(posixpath.join("/", owner_dir, rel.get("Target", ""))).lstrip("/")
            if used is not None and rel.get("Type", "").endswith(_DROP_IF_UNUSED) and rel.get("Id") not in used:
                rels.remove(rel)
                if not external:
                    dropped.add(target)
            elif not external:
                targets.add(target)
    gone = {n for n in dropped - targets if n.startswith("word/media/")}
    types = trees.get("[Content_Types].xml")
    if types is not None:
        for el in list(types):
            if (el.get("PartName") or "").lstrip("/") in gone:
                types.remove(el)

    tmp = f"{path}.anon"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in parts.items():
            if name not in gone:
                z.writestr(name, _dump(trees[name]) if name in trees else raw)
    os.replace(tmp, path)
