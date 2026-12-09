import io

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

RESUME_LINES = [
    "PRIYA SHARMA",
    "priya.sharma@example.com | +91 98765 43210 | linkedin.com/in/priyasharma | github.com/priyas",
    "Summary",
    "Final-year computer science student who builds data tools.",
    "Education",
    "B.Tech in Computer Science, ABC Institute of Technology 2022 - 2026",
    "CGPA: 8.4",
    "Experience",
    "Software Intern | Acme Analytics Jun 2025 - Aug 2025",
    "- Built ETL jobs in Python and SQL",
    "Skills",
    "Languages: Python, SQL, JavaScript",
    "Frameworks: FastAPI, React",
    "Projects",
    "Job Tracker: web app to track applications",
    "- Next.js frontend with a FastAPI backend",
    "Certifications",
    "AWS Certified Cloud Practitioner",
]


def make_pdf(lines=RESUME_LINES) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in lines:
        c.drawString(40, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


def make_docx(lines=RESUME_LINES) -> bytes:
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
