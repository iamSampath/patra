"""Comments and markup: highlight, underline, strike-out, notes, text boxes, shapes, stamps, drawing."""
from __future__ import annotations

import pymupdf

from .edit import hex_to_rgb

STAMPS = {
    "Approved": pymupdf.STAMP_Approved, "Not Approved": pymupdf.STAMP_NotApproved, "Draft": pymupdf.STAMP_Draft,
    "Final": pymupdf.STAMP_Final, "Confidential": pymupdf.STAMP_Confidential, "For Comment": pymupdf.STAMP_ForComment,
    "Experimental": pymupdf.STAMP_Experimental, "Expired": pymupdf.STAMP_Expired, "As Is": pymupdf.STAMP_AsIs,
    "Departmental": pymupdf.STAMP_Departmental, "Sold": pymupdf.STAMP_Sold, "Top Secret": pymupdf.STAMP_TopSecret,
    "For Public Release": pymupdf.STAMP_ForPublicRelease,
    "Not For Public Release": pymupdf.STAMP_NotForPublicRelease,
}

AUTHOR = "Patra user"


def _words_in(page: pymupdf.Page, rect: pymupdf.Rect) -> list[pymupdf.Quad]:
    quads = []
    for w in page.get_text("words"):
        r = pymupdf.Rect(w[:4])
        # A word counts if most of it is inside the selection.
        if abs(r & rect) >= 0.5 * abs(r):
            quads.append(r.quad)
    return quads


def text_markup(page: pymupdf.Page, rect: pymupdf.Rect, kind: str = "highlight",
                color: str | None = None) -> pymupdf.Annot | None:
    """kind: highlight | underline | strikeout | squiggly. Marks the words inside rect."""
    quads = _words_in(page, rect)
    if not quads:
        return None
    adder = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
             "strikeout": page.add_strikeout_annot, "squiggly": page.add_squiggly_annot}[kind]
    annot = adder(quads=quads)
    if color:
        annot.set_colors(stroke=hex_to_rgb(color))
    annot.set_info(title=AUTHOR)
    annot.update()
    return annot


def highlight_search(doc: pymupdf.Document, term: str, color: str = "#ffeb3b") -> int:
    n = 0
    for page in doc:
        hits = page.search_for(term, quads=True)
        if hits:
            a = page.add_highlight_annot(quads=hits)
            a.set_colors(stroke=hex_to_rgb(color))
            a.set_info(title=AUTHOR)
            a.update()
            n += len(hits)
    return n


def sticky_note(page: pymupdf.Page, point: pymupdf.Point, text: str) -> pymupdf.Annot:
    a = page.add_text_annot(point, text, icon="Comment")
    a.set_info(title=AUTHOR, content=text)
    a.update()
    return a


def text_box(page: pymupdf.Page, rect: pymupdf.Rect, text: str, fontsize: float = 11,
             color: str = "#000000", fill: str | None = "#fffbe6") -> pymupdf.Annot:
    a = page.add_freetext_annot(rect, text, fontsize=fontsize, text_color=hex_to_rgb(color),
                                fill_color=hex_to_rgb(fill) if fill else None, border_width=0.5)
    a.set_info(title=AUTHOR)
    a.update()
    return a


def shape(page: pymupdf.Page, rect: pymupdf.Rect, kind: str = "rect", color: str = "#e53935",
          width: float = 1.5) -> pymupdf.Annot:
    if kind == "circle":
        a = page.add_circle_annot(rect)
    elif kind == "line":
        a = page.add_line_annot(rect.tl, rect.br)
    elif kind == "arrow":
        a = page.add_line_annot(rect.tl, rect.br)
        a.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
    else:
        a = page.add_rect_annot(rect)
    a.set_colors(stroke=hex_to_rgb(color))
    a.set_border(width=width)
    a.set_info(title=AUTHOR)
    a.update()
    return a


def freehand(page: pymupdf.Page, strokes: list[list[tuple[float, float]]], color: str = "#1565c0",
             width: float = 2) -> pymupdf.Annot:
    a = page.add_ink_annot(strokes)
    a.set_colors(stroke=hex_to_rgb(color))
    a.set_border(width=width)
    a.set_info(title=AUTHOR)
    a.update()
    return a


def stamp(page: pymupdf.Page, rect: pymupdf.Rect, label: str) -> pymupdf.Annot:
    a = page.add_stamp_annot(rect, stamp=STAMPS[label])
    a.set_info(title=AUTHOR)
    a.update()
    return a


def list_comments(doc: pymupdf.Document) -> list[dict]:
    out = []
    for page in doc:
        for a in page.annots():
            if a.type[0] in (pymupdf.PDF_ANNOT_WIDGET, pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP):
                continue
            info = a.info
            text = info.get("content", "")
            if a.type[0] in (pymupdf.PDF_ANNOT_HIGHLIGHT, pymupdf.PDF_ANNOT_UNDERLINE,
                             pymupdf.PDF_ANNOT_STRIKE_OUT, pymupdf.PDF_ANNOT_SQUIGGLY) and not text:
                text = page.get_textbox(a.rect).strip()
            out.append({"page": page.number, "xref": a.xref, "type": a.type[1], "author": info.get("title", ""),
                        "text": text, "rect": tuple(a.rect)})
    return out


def delete_comment(doc: pymupdf.Document, page_no: int, xref: int) -> None:
    page = doc[page_no]
    for a in page.annots():
        if a.xref == xref:
            page.delete_annot(a)
            return


def set_comment_text(doc: pymupdf.Document, page_no: int, xref: int, text: str) -> None:
    for a in doc[page_no].annots():
        if a.xref == xref:
            a.set_info(content=text)
            a.update()
            return


def export_comments(doc: pymupdf.Document, out_path: str) -> int:
    """Export comments to a Word document (.docx) or plain text (.txt)."""
    items = list_comments(doc)
    if out_path.lower().endswith(".docx"):
        from docx import Document as Docx

        d = Docx()
        d.add_heading(f"Comments: {doc.metadata.get('title') or doc.name}", 1)
        t = d.add_table(rows=1, cols=4)
        t.style = "Light Grid Accent 1"
        for cell, h in zip(t.rows[0].cells, ("Page", "Type", "Author", "Comment")):
            cell.text = h
        for c in items:
            row = t.add_row().cells
            row[0].text, row[1].text, row[2].text, row[3].text = str(c["page"] + 1), c["type"], c["author"], c["text"]
        d.save(out_path)
    else:
        with open(out_path, "w", encoding="utf-8") as f:
            for c in items:
                f.write(f"Page {c['page'] + 1} | {c['type']} | {c['author']}: {c['text']}\n")
    return len(items)


def flatten_comments(doc: pymupdf.Document) -> None:
    """Burn comments into the page so they can't be edited or removed."""
    doc.bake(annots=True, widgets=False)
