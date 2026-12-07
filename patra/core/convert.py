"""Export PDFs to Word, Excel, PowerPoint, images, text and HTML."""
from __future__ import annotations

import io
import os
from pathlib import Path

import pymupdf


def to_word(pdf_path: str, out_path: str, pages: list[int] | None = None, progress=None) -> None:
    """Editable .docx with text, tables and images laid out like the PDF (pdf2docx)."""
    from pdf2docx import Converter

    cv = Converter(pdf_path)
    try:
        cv.convert(out_path, pages=pages)
    finally:
        cv.close()


def to_excel(doc: pymupdf.Document, out_path: str, progress=None) -> int:
    """Each table found becomes a sheet. Pages with no detected table go to a 'Text' sheet,
    one line per row. Returns the number of tables found."""
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    n_tables = 0
    text_rows: list[list] = []
    for page in doc:
        if progress:
            progress(page.number, doc.page_count)
        tables = page.find_tables().tables
        for t in tables:
            rows = t.extract()
            if not rows or not any(any(c for c in r if c) for r in rows):
                continue
            n_tables += 1
            ws = wb.create_sheet(f"P{page.number + 1} Table {n_tables}"[:31])
            for r in rows:
                ws.append([_clean(c) for c in r])
            for i, col in enumerate(ws.columns, 1):
                width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
                ws.column_dimensions[get_column_letter(i)].width = min(60, max(8, width + 2))
        if not tables:
            for line in page.get_text("text").splitlines():
                if line.strip():
                    text_rows.append([page.number + 1, line.strip()])
    if text_rows:
        ws = wb.create_sheet("Text")
        ws.append(["Page", "Line"])
        for r in text_rows:
            ws.append([r[0], _number(r[1])])
        ws.column_dimensions["B"].width = 90
    if not wb.sheetnames:
        wb.create_sheet("Empty").append(["No text found. Run OCR first if this is a scan."])
    wb.save(out_path)
    return n_tables


def _clean(cell):
    if cell is None:
        return None
    return _number(str(cell).replace("\n", " ").strip())


def _number(s: str):
    t = s.replace(",", "").replace("$", "").strip()
    try:
        return int(t) if t.lstrip("-").isdigit() else float(t)
    except ValueError:
        return s


def to_powerpoint(doc: pymupdf.Document, out_path: str, dpi: int = 150, progress=None) -> None:
    """One slide per page. Each slide shows the page as a picture, with the page's text in the notes."""
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation()
    first = doc[0].rect
    emu_per_pt = 12700
    prs.slide_width = Emu(int(first.width * emu_per_pt))
    prs.slide_height = Emu(int(first.height * emu_per_pt))
    blank = prs.slide_layouts[6]
    for page in doc:
        if progress:
            progress(page.number, doc.page_count)
        slide = prs.slides.add_slide(blank)
        png = page.get_pixmap(dpi=dpi).tobytes("png")
        slide.shapes.add_picture(io.BytesIO(png), 0, 0, prs.slide_width, prs.slide_height)
        slide.notes_slide.notes_text_frame.text = page.get_text("text")
    prs.save(out_path)


def to_images(doc: pymupdf.Document, out_dir: str, stem: str, fmt: str = "png", dpi: int = 150,
              pages: list[int] | None = None, progress=None) -> list[str]:
    fmt = fmt.lower().replace("jpeg", "jpg")
    outs = []
    pages = list(pages if pages is not None else range(doc.page_count))
    for i, pno in enumerate(pages):
        if progress:
            progress(i, len(pages))
        pix = doc[pno].get_pixmap(dpi=dpi, alpha=False)
        path = os.path.join(out_dir, f"{stem}_page{pno + 1}.{fmt}")
        if fmt == "tif" or fmt == "tiff":
            pil = pix.pil_image()
            pil.save(path)
        else:
            pix.save(path, jpg_quality=90) if fmt == "jpg" else pix.save(path)
        outs.append(path)
    return outs


def to_text(doc: pymupdf.Document, out_path: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        for page in doc:
            f.write(page.get_text("text", sort=True))
            f.write("\f\n")


def to_html(doc: pymupdf.Document, out_path: str) -> None:
    parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title></head><body>"
             % (doc.metadata.get("title") or Path(doc.name or "document").stem)]
    for page in doc:
        parts.append(page.get_text("xhtml"))
        parts.append("<hr>")
    parts.append("</body></html>")
    Path(out_path).write_text("\n".join(parts), encoding="utf-8")
