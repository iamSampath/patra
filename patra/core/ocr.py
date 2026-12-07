"""Make scanned PDFs searchable and selectable with OCR (MuPDF's built-in Tesseract engine).

Language data (*.traineddata) is looked up in, in order: the TESSDATA_PREFIX environment variable,
the 'tessdata' folder bundled next to Patra, and a system Tesseract install."""
from __future__ import annotations

import glob
import os
import sys

import pymupdf

LANGUAGE_NAMES = {
    "eng": "English", "tel": "Telugu", "hin": "Hindi", "tam": "Tamil", "kan": "Kannada", "mal": "Malayalam",
    "mar": "Marathi", "ben": "Bengali", "guj": "Gujarati", "pan": "Punjabi", "urd": "Urdu", "spa": "Spanish",
    "fra": "French", "deu": "German", "ita": "Italian", "por": "Portuguese", "ara": "Arabic",
    "chi_sim": "Chinese (Simplified)", "chi_tra": "Chinese (Traditional)", "jpn": "Japanese", "kor": "Korean",
}


def _app_dir() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller build
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def find_tessdata() -> str | None:
    candidates = [os.environ.get("TESSDATA_PREFIX", ""), os.path.join(_app_dir(), "tessdata")]
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
            candidates.append(os.path.join(base, "Tesseract-OCR", "tessdata"))
    candidates += glob.glob("/usr/share/tesseract-ocr/*/tessdata") + ["/usr/share/tessdata",
                                                                      "/usr/local/share/tessdata"]
    for c in candidates:
        if c and glob.glob(os.path.join(c, "*.traineddata")):
            return c
    return None


def available_languages() -> list[str]:
    td = find_tessdata()
    if not td:
        return []
    langs = sorted(os.path.basename(p)[:-12] for p in glob.glob(os.path.join(td, "*.traineddata")))
    return [l for l in langs if l != "osd"]


def page_needs_ocr(page: pymupdf.Page) -> bool:
    """True when the page has (almost) no real text but does show an image, i.e. it's a scan."""
    text = page.get_text("text").strip()
    return len(text) < 20 and bool(page.get_images())


def ocr_document(doc: pymupdf.Document, languages: str = "eng", dpi: int = 300, only_scanned: bool = True,
                 progress=None) -> tuple[pymupdf.Document, int]:
    """Return a new PDF where scanned pages carry an invisible, searchable text layer.
    languages: e.g. 'eng' or 'eng+tel'. Pages that already have text are copied unchanged when
    only_scanned is True. Returns (new_doc, number_of_pages_ocrd)."""
    tessdata = find_tessdata()
    if not tessdata:
        raise RuntimeError("OCR language files were not found. Reinstall Patra, or install Tesseract OCR.")
    missing = [l for l in languages.split("+") if not os.path.exists(os.path.join(tessdata, l + ".traineddata"))]
    if missing:
        raise RuntimeError(f"OCR language not installed: {', '.join(missing)}. Found in {tessdata}: "
                           f"{', '.join(available_languages())}")
    out = pymupdf.open()
    done = 0
    for page in doc:
        if progress:
            progress(page.number, doc.page_count)
        if only_scanned and not page_needs_ocr(page):
            out.insert_pdf(doc, from_page=page.number, to_page=page.number)
            continue
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        ocr_pdf = pymupdf.open("pdf", pix.pdfocr_tobytes(compress=True, language=languages, tessdata=tessdata))
        # Keep the original page size: draw the OCR'd page into a page of the same dimensions.
        new_page = out.new_page(width=page.rect.width, height=page.rect.height)
        new_page.show_pdf_page(new_page.rect, ocr_pdf, 0)
        done += 1
    out.set_toc(doc.get_toc())
    out.set_metadata(doc.metadata or {})
    return out, done
