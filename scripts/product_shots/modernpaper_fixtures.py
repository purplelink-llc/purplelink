#!/usr/bin/env python3
"""Invented sample documents for the ModernPaper product-page captures.

    python3 scripts/product_shots/modernpaper_fixtures.py <out-dir>

Writes:
  paper.pdf          a three-page, two-column research paper (made up: authors, data and findings) with an outline
  paper-marked.pdf   the same paper with four highlights, three of them with a comment, by "Dana"
  interview.pdf      one page of interview notes with made-up names, emails and phone numbers, for redaction
  Reading list/      five one-page invented papers, for the folder search
  draft.docx         a short Word draft, to show a .docx opening as a PDF

Every person, place, email and number in these files is invented. Metadata is set explicitly, so the files carry no
Mac user name. Needs reportlab, pypdf, pymupdf and matplotlib. The .docx is written by hand, so python-docx is not needed.
"""
import io
import os
import sys
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject,  # noqa: E402
                           TextStringObject)
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY  # noqa: E402
from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import (BaseDocTemplate, Frame, FrameBreak, Image, NextPageTemplate, PageTemplate,  # noqa: E402
                                Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

TITLE = "Reading Time and Annotation Density in Graduate Seminars"
AUTHORS = "Mara Quillfeather and Tobin Ashgrove"
AFFIL = "Department of Example Studies, Northfield Example University"

body = ParagraphStyle("body", fontName="Times-Roman", fontSize=9.6, leading=12.2, alignment=TA_JUSTIFY,
                      spaceAfter=5)
h1 = ParagraphStyle("h1", fontName="Times-Bold", fontSize=10.5, leading=13, spaceBefore=8, spaceAfter=4)
h2 = ParagraphStyle("h2", fontName="Times-BoldItalic", fontSize=9.8, leading=12, spaceBefore=5, spaceAfter=3)
title_s = ParagraphStyle("title", fontName="Times-Bold", fontSize=17, leading=21, alignment=TA_CENTER, spaceAfter=6)
auth_s = ParagraphStyle("auth", fontName="Times-Roman", fontSize=10.5, leading=13, alignment=TA_CENTER)
affil_s = ParagraphStyle("affil", fontName="Times-Italic", fontSize=9.5, leading=12, alignment=TA_CENTER,
                         spaceAfter=10)
abs_s = ParagraphStyle("abs", parent=body, fontSize=9.2, leading=11.6, leftIndent=30, rightIndent=30)
cap_s = ParagraphStyle("cap", fontName="Times-Italic", fontSize=8.6, leading=10.5, alignment=TA_JUSTIFY,
                       spaceBefore=3, spaceAfter=8)

ABSTRACT = (
    "<b>Abstract.</b> How long do graduate students spend on an assigned paper, and does marking it up change "
    "what they remember a week later? We followed 148 students across 22 seminars at one university for a full "
    "semester. Each week they read the assigned paper on a tablet or laptop that logged reading time and every "
    "highlight and note, then answered six recall questions seven days later. Median reading time was 52 "
    "minutes per paper. Students who wrote at least one margin note per page recalled 18 percent more than "
    "students who only highlighted, after controlling for prior grades and paper length. Highlighting alone "
    "had no measurable effect. We discuss what this means for how seminars assign reading and how reading "
    "software could prompt for notes rather than color.")

SECTIONS = [
    ("1  Introduction", [
        "Reading research papers is most of the work of a graduate seminar, yet very little is known about how "
        "students actually do it. Instructors assign two or three papers a week and assume they are read closely. "
        "Students, for their part, report reading strategies that range from a careful line-by-line pass to a "
        "skim of the abstract and figures the night before.",
        "Earlier studies of annotation looked at undergraduates reading textbook chapters on paper. They found "
        "that highlighting is popular and largely ineffective, while summarizing in one's own words helps. "
        "Whether the same holds for dense research papers read on a screen, by readers who are training to "
        "write such papers themselves, has not been tested at scale.",
        "This paper reports a semester-long field study. We ask three questions. How long do students spend on "
        "an assigned paper? What do they mark? And does the kind of marking predict what they recall a week "
        "later, beyond what grades and paper length already explain?",
    ]),
    ("2  Related Work", [
        "Work on active reading distinguishes marking that selects text from marking that transforms it. "
        "Highlighting and underlining select. Margin notes, questions and summaries transform, because the "
        "reader has to put the idea into new words. Laboratory studies consistently favor transforming "
        "strategies, though effect sizes vary with the material and the delay before testing.",
        "Screen reading adds its own complications. Readers scroll rather than turn pages, lose the spatial "
        "memory of where a passage sat, and tend to skim more. Reading software has responded with features "
        "such as search, outlines and read-aloud, but their effect on comprehension is rarely measured outside "
        "short laboratory sessions.",
    ]),
    ("3  Method", []),
    ("3.1  Participants and setting", [
        "We recruited 148 students (82 doctoral, 66 master's) enrolled in 22 seminars across the social "
        "sciences, engineering and the humanities. Participation was voluntary and did not affect grades. "
        "Each seminar assigned between one and three papers per week, for 341 distinct papers in total.",
    ]),
    ("3.2  Measures", [
        "Reading software logged active reading time (window visible and input within the last two minutes), "
        "every highlight with its length, and every note with its word count. Seven days after each seminar, "
        "students answered six short recall questions written by the instructor, scored zero to two by a "
        "rater who did not see the reading logs. Inter-rater agreement on a 10 percent sample was high "
        "(weighted kappa 0.86).",
        "We define annotation density as notes per page and highlight density as highlighted lines per page. "
        "Prior grades are the student's grade point average in the program at the start of the semester.",
    ]),
    ("3.3  Analysis", [
        "Recall scores were modeled with a linear mixed model: random intercepts for student, seminar and "
        "paper, and fixed effects for annotation density, highlight density, reading time, paper length and "
        "prior grades. All continuous predictors were standardized.",
    ]),
    ("4  Results", [
        "Students logged 4,912 reading sessions. Median active reading time was 52 minutes per paper "
        "(interquartile range 31 to 84). Reading time rose with paper length but flattened beyond about 25 "
        "pages, which suggests that longer papers were skimmed rather than read more slowly.",
        "Figure 1 shows recall by annotation group. Students who averaged at least one note per page scored "
        "higher than students who only highlighted, and higher than students who marked nothing. Table 1 "
        "gives the model estimates.",
    ]),
    ("4.1  Reading time", [
        "Doctoral students read for longer than master's students (median 61 versus 44 minutes), and papers "
        "assigned in the first half of the semester got more time than papers assigned after the midterm. "
        "Figure 2 shows the full distribution. A long right tail comes from a small group of students, about "
        "one in twelve, who regularly spent more than two hours on a paper.",
        "Sessions were short. Half of all reading happened in sittings under 20 minutes, and the typical paper "
        "was read across three sittings. Students rarely read a paper start to finish in one go.",
    ]),
    ("4.2  What students marked", [
        "Highlighting was common and notes were not. Students highlighted a median of 4.6 lines per page and "
        "wrote 0.4 notes per page. Only 23 percent of students averaged one note per page or more across the "
        "semester. Notes were short, with a median of nine words, and most were questions or one-line "
        "summaries rather than critiques.",
        "Highlights clustered in abstracts, the last paragraph of introductions and the first paragraph of "
        "discussions. Methods sections received the fewest marks of any kind, which matches what instructors "
        "told us about where class discussion tends to stall.",
    ]),
    ("4.3  Recall", [
        "In the mixed model, notes per page was the strongest reading-related predictor of recall, about as "
        "large as prior grades. Highlights per page had an estimate close to zero with an interval that "
        "includes zero. Reading time had a small positive effect. Paper length had a small negative effect "
        "that did not reach conventional thresholds.",
        "The note effect was similar across disciplines and across doctoral and master's students. It was "
        "somewhat larger for papers with heavy methods sections, where a note may force the reader to work "
        "out what was actually done.",
    ]),
    ("5  Discussion", [
        "The central finding is simple. Writing a note in the margin was associated with better recall a week "
        "later, and highlighting was not. The difference held after accounting for reading time, which rules "
        "out the plain explanation that note-takers just spent longer with the paper.",
        "For instructors, the result argues for asking students to bring two or three written notes per paper "
        "rather than a general impression. For the people who build reading software, it suggests that the "
        "easiest action to take on a selection should be writing a note, with color as the secondary choice.",
        "The study has limits. It took place at one university, the recall questions were written by many "
        "different instructors, and students chose how to annotate, so the association may partly reflect "
        "who chooses to write notes. A randomized follow-up that prompts some students to write notes is "
        "planned for the next academic year.",
    ]),
    ("6  Conclusion", [
        "Across a semester of real seminar reading, margin notes, not highlights, went with better recall. "
        "Reading time alone explained little. The cheapest intervention we can suggest is to ask for notes.",
        "<b>Data availability.</b> This paper and its data are invented for software demonstration. No real "
        "students, seminars or institutions were involved.",
    ]),
]


YELLOW, GREEN = (1, 0.86, 0.3), (0.55, 0.88, 0.5)
# (page index, the exact words marked, colour, comment or "")
MARKS = [
    (0, "Margin notes, questions and summaries transform, because the reader has to put the idea into new words.",
     YELLOW, "Select vs. transform: use this framing in the intro of my chapter."),
    (0, "lose the spatial memory of where a passage sat", GREEN, "Find the screen-reading study they cite."),
    (0, "Inter-rater agreement on a 10 percent sample was high (weighted kappa 0.86).", YELLOW, ""),
    (1, "Only 23 percent of students averaged one note per page or more across the semester.",
     YELLOW, "Good number for the motivation slide."),
]


def figure_png():
    fig, ax = plt.subplots(figsize=(3.3, 2.1), dpi=220)
    groups = ["None", "Highlights\nonly", "Notes\n(<1/page)", "Notes\n(1+/page)"]
    vals = [6.1, 6.3, 6.9, 7.4]
    errs = [0.25, 0.2, 0.22, 0.24]
    ax.bar(groups, vals, yerr=errs, capsize=3, color=["#9aa0a6", "#9aa0a6", "#6b5b95", "#4b2e83"], width=0.62)
    ax.set_ylim(5, 8)
    ax.set_ylabel("Recall score (0-12)", fontsize=7)
    ax.tick_params(labelsize=6.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def hist_png():
    import random
    rng = random.Random(7)
    vals = [min(240, rng.lognormvariate(3.95, 0.55)) for _ in range(900)]
    fig, ax = plt.subplots(figsize=(3.3, 2.0), dpi=220)
    ax.hist(vals, bins=30, color="#6b5b95")
    ax.axvline(52, color="#222", linestyle="--", linewidth=0.8)
    ax.set_xlabel("Minutes per paper", fontsize=7)
    ax.set_ylabel("Papers", fontsize=7)
    ax.tick_params(labelsize=6.5)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


class PaperDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name in ("h1", "h2"):
            text = flowable.getPlainText()
            key = "s%d" % id(flowable)
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=0 if flowable.style.name == "h1" else 1, closed=False)


def footer(canv, doc):
    canv.saveState()
    canv.setFont("Times-Roman", 8)
    canv.drawCentredString(letter[0] / 2, 0.5 * inch, str(doc.page))
    canv.restoreState()


def build_paper(path):
    W, H = letter
    m = 0.75 * inch
    gap = 0.25 * inch
    colw = (W - 2 * m - gap) / 2
    title_h = 3.05 * inch
    first = [Frame(m, H - m - title_h, W - 2 * m, title_h, id="title"),
             Frame(m, m, colw, H - 2 * m - title_h, id="c1"),
             Frame(m + colw + gap, m, colw, H - 2 * m - title_h, id="c2")]
    later = [Frame(m, m, colw, H - 2 * m, id="l1"), Frame(m + colw + gap, m, colw, H - 2 * m, id="l2")]
    doc = PaperDoc(path, pagesize=letter, title=TITLE, author=AUTHORS, subject="Sample paper (invented)",
                   creator="Purplelink sample document", producer="Purplelink sample document")
    doc.addPageTemplates([PageTemplate("first", first, onPage=footer), PageTemplate("later", later, onPage=footer)])
    story = [Paragraph(TITLE, title_s), Paragraph(AUTHORS, auth_s), Paragraph(AFFIL, affil_s),
             Paragraph(ABSTRACT, abs_s), NextPageTemplate("later"), FrameBreak()]
    for head, paras in SECTIONS:
        story.append(Paragraph(head, h2 if head[1] == "." or head[:3].count(".") else h1))
        for p in paras:
            story.append(Paragraph(p, body))
        if head.startswith("4.1"):
            story.append(Image(hist_png(), width=colw, height=colw * 2.0 / 3.3))
            story.append(Paragraph("<b>Figure 2.</b> Active reading time per paper, all 4,912 sessions "
                                   "combined by paper. The dashed line marks the median.", cap_s))
        if head.startswith("4  "):
            story.append(Image(figure_png(), width=colw, height=colw * 2.1 / 3.3))
            story.append(Paragraph("<b>Figure 1.</b> Mean recall score a week after reading, by annotation "
                                   "group. Bars show 95 percent confidence intervals.", cap_s))
            data = [["Predictor", "Estimate", "95% CI"],
                    ["Notes per page", "0.41", "0.29 to 0.53"],
                    ["Highlights per page", "0.03", "-0.08 to 0.14"],
                    ["Reading time", "0.12", "0.02 to 0.22"],
                    ["Paper length", "-0.09", "-0.20 to 0.02"],
                    ["Prior grades", "0.33", "0.21 to 0.45"]]
            t = Table(data, colWidths=[colw * 0.44, colw * 0.22, colw * 0.34])
            t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Times-Roman", 8.4),
                                   ("FONT", (0, 0), (-1, 0), "Times-Bold", 8.4),
                                   ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                                   ("LINEBELOW", (0, 0), (-1, 0), 0.4, colors.black),
                                   ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                                   ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
            story.append(Paragraph("<b>Table 1.</b> Mixed-model estimates for recall (standardized).", cap_s))
            story.append(t)
            story.append(Spacer(1, 8))
    refs = ["Ashby, L. and Kerrow, P. (2019). Selecting versus transforming: a meta-analysis of study marking. "
            "<i>Journal of Example Learning</i> 12(3), 201-230.",
            "Brightwater, S. (2021). Scrolling and spatial memory in screen reading. <i>Example Reading "
            "Quarterly</i> 44(1), 55-79.",
            "Corrin, D., Vale, M. and Ostrander, J. (2023). Reading software features and comprehension. "
            "<i>Proceedings of the Example Conference on Reading Tools</i>, 88-97."]
    story.append(Paragraph("References", h1))
    for r in refs:
        story.append(Paragraph(r, ParagraphStyle("ref", parent=body, fontSize=8.6, leading=10.6, leftIndent=10,
                                                 firstLineIndent=-10)))
    story.append(Paragraph("Appendix A  Seminars in the study", h1))
    story.append(Paragraph("Table A1 lists the seminars by field, with enrollment and the number of papers "
                           "assigned over the semester. Seminar names are generic labels.", body))
    rows = [["Seminar", "Field", "Students", "Papers"]]
    fields = ["Sociology", "Economics", "Psychology", "Comp. sci.", "History", "Mech. eng.", "Linguistics",
              "Pub. policy", "Philosophy", "Education", "Biology"]
    for i in range(22):
        rows.append(["Seminar %s" % chr(65 + i), fields[i % len(fields)], str(5 + (i * 7) % 6),
                     str(12 + (i * 5) % 19)])
    ta = Table(rows, colWidths=[colw * 0.3, colw * 0.36, colw * 0.17, colw * 0.17])
    ta.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Times-Roman", 8.4),
                            ("FONT", (0, 0), (-1, 0), "Times-Bold", 8.4),
                            ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.4, colors.black),
                            ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                            ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2)]))
    story.append(Paragraph("<b>Table A1.</b> Seminars, enrollment and assigned papers.", cap_s))
    story.append(ta)
    doc.build(story)


def add_marks(src, dst):
    """One highlight per passage in MARKS with its comment, as the app makes them, by "Dana" (never the Mac's user)."""
    import pymupdf
    doc = pymupdf.open(src)
    for pi, words, colour, comment in MARKS:
        page = doc[pi]   # kept: an annotation is lost with its page object
        quads = page.search_for(words, quads=True)
        if not quads:
            raise SystemExit(f"words to mark not found on page {pi + 1}: {words}")
        a = page.add_highlight_annot(quads)
        a.set_colors(stroke=colour)
        a.set_info(content=comment, title="Dana")
        a.update(opacity=0.5)
    doc.set_metadata({"title": TITLE, "author": AUTHORS, "creator": "Purplelink sample document",
                      "producer": "Purplelink sample document"})
    doc.save(dst)
    return len(MARKS)


def build_interview(path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(path, pagesize=letter)
    c.setTitle("Interview notes, participant 07 (sample)")
    c.setAuthor("Sample author")
    c.setCreator("Purplelink sample document")
    c.setProducer("Purplelink sample document")
    W, H = letter
    y = H - 1.0 * inch
    c.setFont("Times-Bold", 15)
    c.drawString(inch, y, "Interview notes: participant 07")
    y -= 22
    c.setFont("Times-Italic", 10)
    c.drawString(inch, y, "Seminar reading study, week 6. Sample document with invented details.")
    y -= 30
    lines = [
        ("Times-Bold", "Participant"), ("Times-Roman", "Name: Delphine Arkwright"),
        ("Times-Roman", "Email: d.arkwright@example.edu      Phone: (555) 014-2297"),
        ("Times-Roman", "Program: second-year PhD, Example Studies"), ("", ""),
        ("Times-Bold", "Notes"),
        ("Times-Roman", "Reads every assigned paper twice: once fast for the argument, once slowly with notes."),
        ("Times-Roman", "Stopped highlighting in her first year. \"The yellow never told me why I marked it.\""),
        ("Times-Roman", "Keeps a running notes file per seminar and copies her margin notes into it on Sundays."),
        ("Times-Roman", "Her advisor, Prof. Henrik Salgado, asks for three written questions per paper."),
        ("Times-Roman", "Prefers papers as PDF over the journal's web view because the notes stay with the file."),
        ("", ""),
        ("Times-Bold", "Follow-up"),
        ("Times-Roman", "Send the week 7 recall questions to d.arkwright@example.edu by Friday."),
        ("Times-Roman", "Ask whether Prof. Salgado would share his seminar's question list."),
    ]
    for font, text in lines:
        if font:
            c.setFont(font, 11.5)
            c.drawString(inch, y, text)
        y -= 18
    c.showPage()
    c.save()


def build_docx(path):
    paras = [
        ("Title", "Seminar reading guide (draft)"),
        ("", "This guide is for students in the spring seminar. It explains how to read the assigned papers and "
             "what to bring to class each week."),
        ("Heading1", "Before class"),
        ("", "Read each paper once for its argument. Then read it again with a pen, or with notes in your PDF "
             "reader, and write at least one note per page in your own words."),
        ("Heading1", "In class"),
        ("", "Bring three written questions per paper. We will start with the questions that more than one "
             "person asked."),
        ("Heading1", "After class"),
        ("", "Copy your best notes into one file per paper. You will want them when you write your own "
             "literature review."),
        ("", "Sample document with invented details, made to show a Word file opening in ModernPaper."),
    ]
    from xml.sax.saxutils import escape
    body_xml = "".join(
        '<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (
            '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % s if s else "", escape(t)) for s, t in paras)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + body_xml + '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" '
           'w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Georgia" w:hAnsi="Georgia"/>'
              '<w:sz w:val="23"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:rPr><w:b/>'
              '<w:sz w:val="40"/></w:rPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr>'
              '<w:spacing w:before="240"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style></w:styles>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'wordprocessingml.styles+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.'
          'core-properties+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/'
            'core-properties" Target="docProps/core.xml"/></Relationships>')
    docrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
               'styles" Target="styles.xml"/></Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Seminar reading guide</dc:title>'
            '<dc:creator>Sample author</dc:creator></cp:coreProperties>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", docrels)
        z.writestr("docProps/core.xml", core)


LIBRARY = {
    "Ashgrove 2023 Margin notes and recall": [
        "We asked 64 readers to write margin notes on one article and to read a second without a pen.",
        "Margin notes were longer in the first pages of the article and rarer near the end.",
        "Readers who reviewed their margin notes the next day recalled more of the argument."],
    "Brightwater 2021 Reading on screens": [
        "Screen readers lost their place more often than paper readers when a paper ran past twenty pages.",
        "Participants wrote fewer margin notes on a screen, even with a stylus."],
    "Fennimore 2020 What highlighting is for": [
        "Most highlights were never looked at again. Few readers added margin notes beside them.",
        "We treat highlighting as a way to stay awake, and test that claim."],
    "Okonjo 2024 Seminar preparation": [
        "Students prepared for seminar in the two hours before it, whatever the length of the reading."],
    "Quillfeather 2022 Annotation in teams": [
        "Shared margin notes changed what a lab discussed, and mostly for the better."],
}


def build_library(folder):
    os.makedirs(folder, exist_ok=True)
    for name, paras in LIBRARY.items():
        author, year, title = name.split(" ", 2)
        doc = SimpleDocTemplate(os.path.join(folder, name + ".pdf"), pagesize=letter, title=title, author=author,
                                creator="Purplelink sample document", producer="Purplelink sample document")
        doc.build([Paragraph(title, title_s), Paragraph(f"{author}, {year}", auth_s), Spacer(1, 18)]
                  + [Paragraph(p, body) for p in paras])


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    paper = os.path.join(out, "paper.pdf")
    build_paper(paper)
    n = add_marks(paper, os.path.join(out, "paper-marked.pdf"))
    build_interview(os.path.join(out, "interview.pdf"))
    build_library(os.path.join(out, "Reading list"))
    build_docx(os.path.join(out, "draft.docx"))
    print("wrote", out, "pages", len(PdfReader(paper).pages), "marks", n)


if __name__ == "__main__":
    main()
