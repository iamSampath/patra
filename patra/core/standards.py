"""PDF/A archiving and accessibility checks."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

import pymupdf


# ---------- PDF/A (needs Ghostscript, free: ghostscript.com) ----------

def find_ghostscript() -> str | None:
    for name in ("gswin64c", "gswin32c", "gs"):
        p = shutil.which(name)
        if p:
            return p
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            hits = sorted(glob.glob(os.path.join(base, "gs", "gs*", "bin", "gswin64c.exe")), reverse=True)
            if hits:
                return hits[0]
    return None


def to_pdfa(in_path: str, out_path: str, part: int = 2) -> None:
    """Convert to PDF/A-1b, 2b or 3b for long-term archiving (fonts embedded, no encryption,
    device-independent color)."""
    gs = find_ghostscript()
    if not gs:
        raise RuntimeError("PDF/A conversion needs Ghostscript (free). Install it from ghostscript.com, "
                           "then try again.")
    cmd = [gs, f"-dPDFA={part}", "-dBATCH", "-dNOPAUSE", "-dNOSAFER", "-dNOOUTERSAVE",
           "-sColorConversionStrategy=RGB", "-sDEVICE=pdfwrite", "-dPDFACompatibilityPolicy=1",
           "-dEmbedAllFonts=true", f"-sOutputFile={out_path}", in_path]
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600, creationflags=flags)
    if res.returncode != 0 or not os.path.exists(out_path):
        raise RuntimeError("Ghostscript could not convert the file:\n" + (res.stderr or res.stdout)[-1500:])


def pdfa_claim(doc: pymupdf.Document) -> str | None:
    """Return 'PDF/A-2B' etc. if the file declares PDF/A conformance in its metadata."""
    xml = doc.get_xml_metadata() or ""
    import re
    part = re.search(r"pdfaid:part[=>\"']+\s*(\d)", xml)
    conf = re.search(r"pdfaid:conformance[=>\"']+\s*([ABUabu])", xml)
    return f"PDF/A-{part.group(1)}{(conf.group(1) if conf else '').upper()}" if part else None


# ---------- Accessibility ----------

@dataclass
class Issue:
    severity: str   # 'Fail', 'Warning', 'Pass'
    check: str
    detail: str
    fixable: bool = False


def accessibility_check(doc: pymupdf.Document) -> list[Issue]:
    issues: list[Issue] = []
    cat = doc.pdf_catalog()
    title = (doc.metadata or {}).get("title", "").strip()
    issues.append(Issue("Pass", "Title", f"'{title}'") if title else
                  Issue("Fail", "Title", "The document has no title.", True))
    lang = doc.xref_get_key(cat, "Lang")[1].strip("()") if cat else ""
    issues.append(Issue("Pass", "Language", lang) if lang and lang != "null" else
                  Issue("Fail", "Language", "No document language is set (screen readers need it).", True))
    tagged = doc.xref_get_key(cat, "StructTreeRoot")[0] != "null" if cat else False
    issues.append(Issue("Pass", "Tags", "The PDF is tagged.") if tagged else
                  Issue("Fail", "Tags", "The PDF has no tags (structure), so screen readers can't tell headings, "
                                       "lists and tables apart. Re-create it from Word with 'accessible PDF' "
                                       "turned on."))
    scanned = [p.number + 1 for p in doc if len(p.get_text("text").strip()) < 20 and p.get_images()]
    issues.append(Issue("Fail", "Readable text", f"Pages {_short(scanned)} are images only. Run OCR.")
                  if scanned else Issue("Pass", "Readable text", "All pages have text."))
    if doc.page_count > 20 and not doc.get_toc():
        issues.append(Issue("Warning", "Bookmarks", "Long document with no bookmarks for navigation."))
    else:
        issues.append(Issue("Pass", "Bookmarks", "OK"))
    if doc.is_encrypted and not (doc.permissions & pymupdf.PDF_PERM_ACCESSIBILITY):
        issues.append(Issue("Fail", "Security", "Security settings block screen readers."))
    else:
        issues.append(Issue("Pass", "Security", "Screen readers are allowed."))
    unlabeled = [w.field_name for p in doc for w in p.widgets() if not (w.field_label or "").strip()]
    if unlabeled:
        issues.append(Issue("Warning", "Form field labels",
                            f"{len(unlabeled)} form fields have no tooltip/label, e.g. {unlabeled[0]}.", True))
    images = sum(len(p.get_images()) for p in doc)
    if images:
        issues.append(Issue("Warning", "Image descriptions",
                            f"{images} images found. Check that meaningful images have alternate text "
                            "(Patra can't verify alt text in untagged PDFs)."))
    return issues


def fix_basic(doc: pymupdf.Document, title: str, language: str = "en-US") -> None:
    """Fix the issues Patra can fix: title, language, 'show title' flag, form field tooltips."""
    meta = dict(doc.metadata or {})
    meta["title"] = title
    doc.set_metadata(meta)
    cat = doc.pdf_catalog()
    doc.xref_set_key(cat, "Lang", pymupdf.get_pdf_str(language))
    doc.xref_set_key(cat, "ViewerPreferences", "<</DisplayDocTitle true>>")
    for page in doc:
        for w in page.widgets():
            if not (w.field_label or "").strip():
                w.field_label = w.field_name.replace("_", " ")
                w.update()


def _short(nums: list[int]) -> str:
    return ", ".join(map(str, nums[:10])) + (f" and {len(nums) - 10} more" if len(nums) > 10 else "")
