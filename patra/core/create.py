"""Create PDFs from images, text, HTML, Office files and web pages, and combine files."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import pymupdf

# Formats MuPDF opens directly and can turn into PDF.
DIRECT_EXTS = {
    ".pdf", ".xps", ".oxps", ".epub", ".mobi", ".fb2", ".cbz", ".svg", ".txt",
    ".html", ".htm", ".xhtml",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".jxr", ".pnm", ".pam", ".psd", ".webp"}
OFFICE_EXTS = {".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}


class ConversionError(RuntimeError):
    pass


def file_to_pdf_doc(path: str) -> pymupdf.Document:
    """Return any supported file as an open PDF document."""
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        return pymupdf.open(path)
    if ext in IMAGE_EXTS:
        return image_to_pdf_doc(path)
    if ext in {".txt", ".html", ".htm", ".xhtml"}:
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.pdf")
            if ext == ".txt":
                text_to_pdf(Path(path).read_text(encoding="utf-8", errors="replace"), out)
            else:
                html_to_pdf(path, out)
            return pymupdf.open("pdf", Path(out).read_bytes())
    if ext in DIRECT_EXTS:
        src = pymupdf.open(path)
        return pymupdf.open("pdf", src.convert_to_pdf())
    if ext in OFFICE_EXTS:
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.pdf")
            office_to_pdf(path, out)
            return pymupdf.open("pdf", Path(out).read_bytes())
    raise ConversionError(f"Patra can't turn {ext or 'this file'} into a PDF.")


def image_to_pdf_doc(path: str) -> pymupdf.Document:
    # Multi-frame images (TIFF, GIF) give one page per frame.
    img = pymupdf.open(path)
    return pymupdf.open("pdf", img.convert_to_pdf())


def images_to_pdf(paths: list[str], out_path: str) -> int:
    pdf = pymupdf.open()
    for p in paths:
        pdf.insert_pdf(image_to_pdf_doc(p))
    pdf.save(out_path, garbage=3, deflate=True)
    return pdf.page_count


def combine_files(paths: list[str], out_path: str) -> int:
    """Combine PDFs, images, text, HTML and Office files into one PDF, in the given order."""
    out = pymupdf.open()
    toc = []
    for p in paths:
        start = out.page_count
        out.insert_pdf(file_to_pdf_doc(p))
        toc.append([1, Path(p).stem, start + 1])
    out.set_toc(toc)
    out.save(out_path, garbage=3, deflate=True)
    return out.page_count


def text_to_pdf(text: str, out_path: str, fontsize: float = 11) -> int:
    story = pymupdf.Story(html="<pre style='font-family:monospace;white-space:pre-wrap;font-size:%spt'>%s</pre>"
                          % (fontsize, _escape(text)))
    _story_to_pdf(story, out_path, margin=54)
    return pymupdf.open(out_path).page_count


def html_to_pdf(source: str, out_path: str) -> int:
    """Convert a local HTML file or a web address (http/https) to PDF, keeping links."""
    if source.lower().startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0 Patra"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode(resp.headers.get_content_charset() or "utf-8", "replace")
        base = source
    else:
        html = Path(source).read_text(encoding="utf-8", errors="replace")
        base = os.path.dirname(os.path.abspath(source))
    archive = pymupdf.Archive(base) if not base.startswith("http") else None
    story = pymupdf.Story(html=html, archive=archive)
    _story_to_pdf(story, out_path, margin=36)
    return pymupdf.open(out_path).page_count


def office_to_pdf(path: str, out_path: str) -> None:
    """Convert Word, Excel or PowerPoint files. Uses Microsoft Office on Windows, else LibreOffice."""
    ext = Path(path).suffix.lower()
    path = os.path.abspath(path)
    out_path = os.path.abspath(out_path)
    if sys.platform == "win32":
        try:
            _office_com(path, out_path, ext)
            return
        except Exception as exc:  # Office missing or failed: try LibreOffice below
            office_error = exc
    else:
        office_error = None
    soffice = shutil.which("soffice") or shutil.which("libreoffice") or _windows_libreoffice()
    if not soffice:
        raise ConversionError(
            "To convert Office files, install Microsoft Office or LibreOffice."
            + (f" (Office error: {office_error})" if office_error else ""))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, path],
                       check=True, capture_output=True, timeout=300)
        produced = os.path.join(tmp, Path(path).stem + ".pdf")
        if not os.path.exists(produced):
            raise ConversionError("LibreOffice did not produce a PDF.")
        shutil.move(produced, out_path)


def _windows_libreoffice() -> str | None:
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
        cand = os.path.join(base, "LibreOffice", "program", "soffice.exe")
        if base and os.path.exists(cand):
            return cand
    return None


def _office_com(path: str, out_path: str, ext: str) -> None:
    import win32com.client  # type: ignore  # pywin32, Windows only

    if ext in {".doc", ".docx", ".rtf", ".odt"}:
        app = win32com.client.DispatchEx("Word.Application")
        app.Visible = False
        try:
            d = app.Documents.Open(path, ReadOnly=True)
            d.ExportAsFixedFormat(out_path, 17)  # wdExportFormatPDF
            d.Close(False)
        finally:
            app.Quit()
    elif ext in {".xls", ".xlsx", ".ods"}:
        app = win32com.client.DispatchEx("Excel.Application")
        app.Visible = False
        app.DisplayAlerts = False
        try:
            wb = app.Workbooks.Open(path, ReadOnly=True)
            wb.ExportAsFixedFormat(0, out_path)  # xlTypePDF
            wb.Close(False)
        finally:
            app.Quit()
    else:
        app = win32com.client.DispatchEx("PowerPoint.Application")
        try:
            pres = app.Presentations.Open(path, ReadOnly=True, WithWindow=False)
            pres.SaveAs(out_path, 32)  # ppSaveAsPDF
            pres.Close()
        finally:
            app.Quit()


def _escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _story_to_pdf(story: "pymupdf.Story", out_path: str, margin: float = 36, paper: str = "letter") -> None:
    """Lay out HTML across as many pages as needed, keeping hyperlinks clickable."""
    page_rect = pymupdf.paper_rect(paper)
    content = page_rect + (margin, margin, -margin, -margin)

    def rectfn(rect_num, filled):
        return page_rect, content, None

    doc = story.write_with_links(rectfn)
    doc.save(out_path, garbage=3, deflate=True)
