"""Extract plain text from PDF and DOCX resumes."""
import io

from docx import Document
from pypdf import PdfReader
from pypdf.errors import PdfReadError

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"  # DOCX is a zip container


class UnsupportedFile(Exception):
    pass


def detect_type(data: bytes, file_name: str) -> str:
    name = file_name.lower()
    if data.startswith(PDF_MAGIC) and name.endswith(".pdf"):
        return "pdf"
    if data.startswith(ZIP_MAGIC) and name.endswith(".docx"):
        return "docx"
    raise UnsupportedFile("Only PDF or DOCX resumes are supported")


def extract_text(data: bytes, file_type: str) -> str:
    try:
        if file_type == "pdf":
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise UnsupportedFile("Password-protected PDFs are not supported")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif file_type == "docx":
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            text = "\n".join(parts)
        else:
            raise UnsupportedFile(file_type)
    except UnsupportedFile:
        raise
    except (PdfReadError, ValueError, KeyError, OSError) as exc:
        raise UnsupportedFile("Could not read this file. Is it a valid PDF or DOCX?") from exc

    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()
