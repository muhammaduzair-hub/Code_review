"""Extract review rules text from a user-uploaded PDF."""
from __future__ import annotations

import base64
import binascii
import io

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_PDF_BYTES = 10 * 1024 * 1024   # 10 MB
MAX_RULES_CHARS = 20_000           # keep the prompt prefix bounded


class RulesPdfError(Exception):
    """Invalid or unreadable rules PDF (user error, maps to HTTP 400)."""


def extract_rules_text(pdf_base64: str) -> str:
    try:
        raw = base64.b64decode(pdf_base64, validate=True)
    except (binascii.Error, ValueError):
        raise RulesPdfError("rules_pdf_base64 is not valid base64")

    if len(raw) > MAX_PDF_BYTES:
        raise RulesPdfError("Rules PDF exceeds the 10 MB limit")

    try:
        reader = PdfReader(io.BytesIO(raw))
        pages = [page.extract_text() or "" for page in reader.pages]
    except PyPdfError:
        raise RulesPdfError("File is not a readable PDF")

    text = "\n".join(pages).strip()
    if not text:
        raise RulesPdfError(
            "No extractable text found in the PDF (scanned images are not supported)"
        )
    if len(text) > MAX_RULES_CHARS:
        text = text[:MAX_RULES_CHARS] + "\n... [rules truncated]"
    return text
