"""Edit content: text, images, find & replace, headers/footers, page numbers, watermarks,
Bates numbering, links, bookmarks and document properties."""
from __future__ import annotations

import re

import pymupdf

# Base-14 fonts that every PDF viewer has. Display name -> PyMuPDF code.
FONTS = {
    "Helvetica": "helv", "Helvetica Bold": "hebo", "Times": "tiro", "Times Bold": "tibo",
    "Times Italic": "tiit", "Courier": "cour", "Courier Bold": "cobo",
}


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def add_text(page: pymupdf.Page, rect: pymupdf.Rect, text: str, fontsize: float = 12,
             font: str = "Helvetica", color: str = "#000000", align: int = 0) -> None:
    """Write text into a box on the page (becomes part of the page content)."""
    rc = page.insert_textbox(rect, text, fontsize=fontsize, fontname=FONTS.get(font, "helv"),
                             color=hex_to_rgb(color), align=align)
    if rc < 0:
        raise ValueError("The text does not fit in the box. Draw a bigger box or use a smaller size.")


def add_image(page: pymupdf.Page, rect: pymupdf.Rect, image_path: str) -> None:
    page.insert_image(rect, filename=image_path, keep_proportion=True)


def _span_at(page: pymupdf.Page, rect: pymupdf.Rect) -> dict | None:
    """The text span that overlaps rect the most, for matching font size and color."""
    best, best_area = None, 0.0
    for block in page.get_text("dict", clip=rect)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                area = abs(pymupdf.Rect(span["bbox"]) & rect)
                if area > best_area:
                    best, best_area = span, area
    return best


def _base_font(span: dict | None) -> str:
    if not span:
        return "helv"
    name = span["font"].lower()
    bold = "bold" in name or bool(span["flags"] & 16)
    italic = "italic" in name or "oblique" in name or bool(span["flags"] & 2)
    if "times" in name or "serif" in name and "sans" not in name:
        return "tibo" if bold else ("tiit" if italic else "tiro")
    if "courier" in name or "mono" in name:
        return "cobo" if bold else "cour"
    return "hebo" if bold else "helv"


def replace_text(doc: pymupdf.Document, old: str, new: str, pages: list[int] | None = None,
                 match_case: bool = True) -> int:
    """Find every occurrence of old and replace it with new, keeping size, color and a close font.
    Returns the number of replacements. The original words are truly removed (redacted)."""
    if not old:
        raise ValueError("Enter the text to find.")
    count = 0
    for pno in pages if pages is not None else range(doc.page_count):
        page = doc[pno]
        hits = page.search_for(old)  # PyMuPDF search ignores case
        if match_case:
            hits = [h for h in hits if old in page.get_textbox(h + (-1, -1, 1, 1))]
        if not hits:
            continue
        styles = []
        for h in hits:
            span = _span_at(page, h)
            size = span["size"] if span else 11
            color = pymupdf.sRGB_to_pdf(span["color"]) if span else (0, 0, 0)
            origin = pymupdf.Point(h.x0, (span["origin"][1] if span else h.y1 - size * 0.2))
            styles.append((h, size, color, _base_font(span), origin))
            page.add_redact_annot(h, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        for h, size, color, font, origin in styles:
            if new:
                page.insert_text(origin, new, fontsize=size, fontname=font, color=color)
            count += 1
    return count


def edit_text_in_box(page: pymupdf.Page, rect: pymupdf.Rect, new_text: str) -> None:
    """Replace whatever text is inside rect with new_text, reflowed inside the same box,
    matching the size and color of the original text."""
    span = _span_at(page, rect)
    size = span["size"] if span else 11
    color = pymupdf.sRGB_to_pdf(span["color"]) if span else (0, 0, 0)
    font = _base_font(span)
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    box = pymupdf.Rect(rect)
    # Grow the box downward until the text fits (reflow).
    for _ in range(40):
        rc = page.insert_textbox(box, new_text, fontsize=size, fontname=font, color=color)
        if rc >= 0:
            return
        box.y1 += size * 1.2
        if box.y1 > page.rect.y1:
            break
    raise ValueError("The new text doesn't fit on the page at its original size.")


def page_text_in(page: pymupdf.Page, rect: pymupdf.Rect) -> str:
    return page.get_textbox(rect).strip()


def _stamp(doc: pymupdf.Document, pages, make_text, position: str, fontsize: float,
           color: str, margin: float = 28) -> None:
    rgb = hex_to_rgb(color)
    for i, pno in enumerate(pages):
        page = doc[pno]
        text = make_text(i, pno)
        r = page.rect
        width = pymupdf.get_text_length(text, fontname="helv", fontsize=fontsize)
        vert, horiz = position.split("-") if "-" in position else ("bottom", position)
        y = r.y0 + margin + fontsize if vert == "top" else r.y1 - margin
        x = {"left": r.x0 + margin, "center": (r.width - width) / 2, "right": r.x1 - margin - width}[horiz]
        # Undo page rotation so the text reads upright on screen.
        point = pymupdf.Point(x, y) * page.derotation_matrix
        page.insert_text(point, text, fontsize=fontsize, fontname="helv", color=rgb, rotate=page.rotation)


def header_footer(doc: pymupdf.Document, header: str = "", footer: str = "", fontsize: float = 10,
                  color: str = "#333333", pages: list[int] | None = None) -> None:
    """Add header/footer text. {page}, {pages} and {date} are filled in."""
    import datetime
    pages = list(pages if pages is not None else range(doc.page_count))
    today = datetime.date.today().isoformat()
    fill = lambda t, pno: t.replace("{page}", str(pno + 1)).replace("{pages}", str(doc.page_count)).replace("{date}", today)
    if header:
        _stamp(doc, pages, lambda i, p: fill(header, p), "top-center", fontsize, color)
    if footer:
        _stamp(doc, pages, lambda i, p: fill(footer, p), "bottom-center", fontsize, color)


def page_numbers(doc: pymupdf.Document, fmt: str = "Page {page} of {pages}", position: str = "bottom-center",
                 start: int = 1, fontsize: float = 10, color: str = "#333333",
                 pages: list[int] | None = None) -> None:
    pages = list(pages if pages is not None else range(doc.page_count))
    total = len(pages) + start - 1
    _stamp(doc, pages, lambda i, p: fmt.replace("{page}", str(i + start)).replace("{pages}", str(total)),
           position, fontsize, color)


def bates_number(doc: pymupdf.Document, prefix: str = "", start: int = 1, digits: int = 6, suffix: str = "",
                 position: str = "bottom-right", fontsize: float = 10) -> str:
    """Stamp legal Bates numbers (e.g. ABC000001). Returns the last number used."""
    last = ""

    def make(i, p):
        nonlocal last
        last = f"{prefix}{start + i:0{digits}d}{suffix}"
        return last

    _stamp(doc, range(doc.page_count), make, position, fontsize, "#000000")
    return last


def watermark(doc: pymupdf.Document, text: str, fontsize: float = 60, color: str = "#888888",
              opacity: float = 0.25, angle: float = 45, pages: list[int] | None = None) -> None:
    rgb = hex_to_rgb(color)
    for pno in pages if pages is not None else range(doc.page_count):
        page = doc[pno]
        r = page.rect
        width = pymupdf.get_text_length(text, fontname="hebo", fontsize=fontsize)
        center = pymupdf.Point(r.width / 2, r.height / 2) * page.derotation_matrix
        start = pymupdf.Point(center.x - width / 2, center.y + fontsize / 3)
        page.insert_text(start, text, fontsize=fontsize, fontname="hebo", color=rgb,
                         fill_opacity=opacity, stroke_opacity=opacity, overlay=True,
                         morph=(center, pymupdf.Matrix(-angle + page.rotation)))


def image_watermark(doc: pymupdf.Document, image_path: str, scale: float = 0.5) -> None:
    """Place an image (e.g. a logo) behind each page's content."""
    for page in doc:
        r = page.rect
        w, h = r.width * scale, r.height * scale
        box = pymupdf.Rect((r.width - w) / 2, (r.height - h) / 2, (r.width + w) / 2, (r.height + h) / 2)
        page.insert_image(box, filename=image_path, keep_proportion=True, overlay=False)


def add_link(page: pymupdf.Page, rect: pymupdf.Rect, target: str) -> None:
    """target: a web address, or a page number to jump to inside this PDF."""
    if target.strip().isdigit():
        page.insert_link({"kind": pymupdf.LINK_GOTO, "from": rect, "page": int(target) - 1,
                          "to": pymupdf.Point(0, 0)})
    else:
        url = target if re.match(r"^[a-z]+:", target) else "https://" + target
        page.insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": url})


def add_bookmark(doc: pymupdf.Document, title: str, page: int, level: int = 1) -> None:
    toc = doc.get_toc()
    toc.append([level, title, page + 1])
    toc.sort(key=lambda t: t[2])
    # A bookmark can't be more than one level deeper than the one before it.
    fixed, prev = [], 0
    for lvl, t, p in toc:
        lvl = min(lvl, prev + 1)
        fixed.append([lvl, t, p])
        prev = lvl
    doc.set_toc(fixed)


def set_properties(doc: pymupdf.Document, title: str = None, author: str = None, subject: str = None,
                   keywords: str = None) -> None:
    meta = dict(doc.metadata or {})
    for k, v in (("title", title), ("author", author), ("subject", subject), ("keywords", keywords)):
        if v is not None:
            meta[k] = v
    doc.set_metadata(meta)
