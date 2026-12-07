"""Passwords, permissions, redaction and removing hidden information."""
from __future__ import annotations

import re

import pymupdf

PRESET_PATTERNS = {
    "Email addresses": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "Phone numbers": r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?\d{3}[\s-]?\d{4}|\d{5}[\s-]?\d{5})",
    "US Social Security numbers": r"\b\d{3}-\d{2}-\d{4}\b",
    "Credit card numbers": r"\b(?:\d[ -]?){13,16}\b",
    "Dates": r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",
    "Aadhaar numbers": r"\b\d{4}\s?\d{4}\s?\d{4}\b",
    "PAN numbers": r"\b[A-Z]{5}\d{4}[A-Z]\b",
}


def encrypt(doc: pymupdf.Document, out_path: str, open_password: str = "", owner_password: str = "",
            allow_print: bool = True, allow_copy: bool = True, allow_edit: bool = True,
            allow_comments: bool = True, allow_forms: bool = True) -> None:
    """Save a copy protected with AES-256. open_password is needed to open it; owner_password controls
    the permissions (printing, copying, editing)."""
    if not open_password and not owner_password:
        raise ValueError("Set an open password, a permissions password, or both.")
    perm = pymupdf.PDF_PERM_ACCESSIBILITY
    if allow_print:
        perm |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if allow_copy:
        perm |= pymupdf.PDF_PERM_COPY
    if allow_edit:
        perm |= pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ASSEMBLE
    if allow_comments:
        perm |= pymupdf.PDF_PERM_ANNOTATE
    if allow_forms:
        perm |= pymupdf.PDF_PERM_FORM
    doc.save(out_path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=open_password,
             owner_pw=owner_password or open_password, permissions=perm, garbage=3, deflate=True)


def decrypt_to(doc: pymupdf.Document, out_path: str) -> None:
    """Save an unprotected copy (the document must already be opened with its password)."""
    if doc.is_encrypted:  # still locked: authenticate() wasn't called or failed
        raise ValueError("Open the document with its password first.")
    doc.save(out_path, encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)


def mark_area(page: pymupdf.Page, rect: pymupdf.Rect) -> None:
    """Mark an area for redaction (shown as an outline until applied)."""
    page.add_redact_annot(rect, fill=(0, 0, 0))


def find_matches(doc: pymupdf.Document, terms: list[str] | None = None,
                 pattern: str | None = None) -> list[tuple[int, pymupdf.Rect, str]]:
    """Find words/phrases (case-insensitive) and/or regular-expression matches on every page."""
    found = []
    regex = re.compile(pattern) if pattern else None
    for page in doc:
        needles: set[str] = set(t for t in (terms or []) if t.strip())
        if regex:
            needles |= {m.group(0).strip() for m in regex.finditer(page.get_text("text")) if m.group(0).strip()}
        for n in needles:
            for r in page.search_for(n):
                found.append((page.number, r, n))
    return found


def mark_matches(doc: pymupdf.Document, terms: list[str] | None = None, pattern: str | None = None) -> int:
    hits = find_matches(doc, terms, pattern)
    for pno, r, _ in hits:
        doc[pno].add_redact_annot(r, fill=(0, 0, 0))
    return len(hits)


def pending_redactions(doc: pymupdf.Document) -> int:
    return sum(1 for p in doc for a in p.annots(types=[pymupdf.PDF_ANNOT_REDACT]))


def apply_redactions(doc: pymupdf.Document) -> int:
    """Permanently remove text, image parts and drawings under every redaction mark.
    Returns the number of pages changed."""
    changed = 0
    for page in doc:
        if any(True for _ in page.annots(types=[pymupdf.PDF_ANNOT_REDACT])):
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
            changed += 1
    return changed


def remove_hidden_info(doc: pymupdf.Document) -> None:
    """Remove metadata, JavaScript, attached files, hidden text, thumbnails, and leftover content."""
    doc.scrub(attached_files=True, clean_pages=True, embedded_files=True, hidden_text=True, javascript=True,
              metadata=True, redactions=True, redact_images=0, remove_links=False, reset_fields=False,
              reset_responses=True, thumbnails=True, xml_metadata=True)
