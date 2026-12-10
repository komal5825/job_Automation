"""Render tailored content to DOCX and PDF. Plain single-column layout: ATS parsers read it reliably."""
import io
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer


def _dates(item: dict) -> str:
    return " – ".join(x for x in (item.get("start_date"), item.get("end_date")) if x)


def _contact(h: dict) -> str:
    parts = [h.get("email"), h.get("phone"), h.get("location")] + [l.get("url") for l in h.get("links") or []]
    return " | ".join(p for p in parts if p)


def _edu_line(e: dict) -> str:
    left = ", ".join(x for x in (e.get("degree"), e.get("institution")) if x)
    extra = " · ".join(x for x in (_dates(e), e.get("grade")) if x)
    return f"{left} ({extra})" if extra else left


def _cert_line(c: dict) -> str:
    return " · ".join(x for x in (c.get("name"), c.get("issuer"), c.get("issued_date")) if x)


def to_docx(c: dict) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Calibri", Pt(10.5)
    h = c["header"]
    doc.add_heading(h.get("name") or "", level=0)
    if _contact(h):
        doc.add_paragraph(_contact(h))

    def section(title: str):
        doc.add_heading(title, level=1)

    if c.get("summary"):
        section("Summary")
        doc.add_paragraph(c["summary"])
    if c.get("skills"):
        section("Skills")
        doc.add_paragraph(", ".join(c["skills"]))
    if c.get("experience"):
        section("Experience")
        for e in c["experience"]:
            p = doc.add_paragraph()
            p.add_run(f"{e.get('title')}, {e.get('company')}").bold = True
            if _dates(e):
                p.add_run(f"   {_dates(e)}")
            for b in e["bullets"]:
                doc.add_paragraph(b, style="List Bullet")
    if c.get("projects"):
        section("Projects")
        for pr in c["projects"]:
            p = doc.add_paragraph()
            p.add_run(pr.get("name") or "").bold = True
            if pr.get("url"):
                p.add_run(f"   {pr['url']}")
            for b in pr["bullets"]:
                doc.add_paragraph(b, style="List Bullet")
    if c.get("education"):
        section("Education")
        for e in c["education"]:
            doc.add_paragraph(_edu_line(e))
    if c.get("certifications"):
        section("Certifications")
        for cert in c["certifications"]:
            doc.add_paragraph(_cert_line(cert), style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_pdf(c: dict) -> bytes:
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=10, leading=13)
    name = ParagraphStyle("name", parent=ss["Title"], fontSize=18, spaceAfter=2, alignment=0)
    head = ParagraphStyle("head", parent=ss["Heading2"], fontSize=11.5, spaceBefore=8, spaceAfter=3)
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold")
    P = lambda text, st=body: Paragraph(escape(text or ""), st)  # noqa: E731
    bullets = lambda items: ListFlowable([ListItem(P(b), leftIndent=10) for b in items],  # noqa: E731
                                         bulletType="bullet", start="•", leftIndent=12)

    h = c["header"]
    story = [P(h.get("name"), name)]
    if _contact(h):
        story.append(P(_contact(h)))
    if c.get("summary"):
        story += [P("Summary", head), P(c["summary"])]
    if c.get("skills"):
        story += [P("Skills", head), P(", ".join(c["skills"]))]
    if c.get("experience"):
        story.append(P("Experience", head))
        for e in c["experience"]:
            line = f"{e.get('title')}, {e.get('company')}" + (f"   {_dates(e)}" if _dates(e) else "")
            story.append(P(line, bold))
            if e["bullets"]:
                story.append(bullets(e["bullets"]))
    if c.get("projects"):
        story.append(P("Projects", head))
        for pr in c["projects"]:
            story.append(P(pr.get("name") + (f"   {pr['url']}" if pr.get("url") else ""), bold))
            if pr["bullets"]:
                story.append(bullets(pr["bullets"]))
    if c.get("education"):
        story.append(P("Education", head))
        story += [P(_edu_line(e)) for e in c["education"]]
    if c.get("certifications"):
        story += [P("Certifications", head), bullets([_cert_line(x) for x in c["certifications"]])]
    story.append(Spacer(1, 4))

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                      bottomMargin=14 * mm, title=f"{h.get('name') or 'Resume'} - {c['target']['company']}").build(story)
    return buf.getvalue()
