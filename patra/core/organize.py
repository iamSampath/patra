"""Page operations: merge, split, extract, delete, rotate, move, insert, crop."""
from __future__ import annotations

import os
from pathlib import Path

import pymupdf


def parse_ranges(spec: str, page_count: int) -> list[int]:
    """'1-3, 5, 8-' -> zero-based page numbers. Raises ValueError on bad input."""
    pages: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a else 1
            end = int(b) if b else page_count
        else:
            start = end = int(part)
        if not (1 <= start <= page_count and 1 <= end <= page_count) or start > end:
            raise ValueError(f"'{part}' is outside pages 1-{page_count}.")
        pages.extend(range(start - 1, end))
    if not pages:
        raise ValueError("No pages given.")
    return pages


def merge(paths: list[str], out_path: str) -> int:
    out = pymupdf.open()
    toc = []
    for p in paths:
        src = pymupdf.open(p)
        toc.append([1, Path(p).stem, out.page_count + 1])
        out.insert_pdf(src)
    out.set_toc(toc)
    out.save(out_path, garbage=3, deflate=True)
    return out.page_count


def extract(doc: pymupdf.Document, pages: list[int]) -> pymupdf.Document:
    new = pymupdf.open()
    for p in pages:
        new.insert_pdf(doc, from_page=p, to_page=p)
    return new


def split_every(doc: pymupdf.Document, n: int, out_dir: str, stem: str) -> list[str]:
    """Split into files of n pages each."""
    if n < 1:
        raise ValueError("Pages per file must be at least 1.")
    outs = []
    for i, start in enumerate(range(0, doc.page_count, n), 1):
        part = pymupdf.open()
        part.insert_pdf(doc, from_page=start, to_page=min(start + n, doc.page_count) - 1)
        path = os.path.join(out_dir, f"{stem}_part{i}.pdf")
        part.save(path, garbage=3, deflate=True)
        outs.append(path)
    return outs


def split_by_ranges(doc: pymupdf.Document, specs: list[str], out_dir: str, stem: str) -> list[str]:
    """Each spec ('1-3', '4,6') becomes one file."""
    outs = []
    for i, spec in enumerate(specs, 1):
        part = extract(doc, parse_ranges(spec, doc.page_count))
        path = os.path.join(out_dir, f"{stem}_part{i}.pdf")
        part.save(path, garbage=3, deflate=True)
        outs.append(path)
    return outs


def delete_pages(doc: pymupdf.Document, pages: list[int]) -> None:
    if len(set(pages)) >= doc.page_count:
        raise ValueError("A PDF must keep at least one page.")
    doc.delete_pages(sorted(set(pages)))


def rotate(doc: pymupdf.Document, pages: list[int], degrees: int) -> None:
    for p in pages:
        page = doc[p]
        page.set_rotation((page.rotation + degrees) % 360)


def move_page(doc: pymupdf.Document, src: int, dest: int) -> None:
    """Move page src so it ends up at index dest."""
    if src == dest:
        return
    # pymupdf.move_page inserts before 'to'; -1 means after the last page.
    if dest >= doc.page_count - 1:
        doc.move_page(src, -1)
    elif dest > src:
        doc.move_page(src, dest + 1)
    else:
        doc.move_page(src, dest)


def insert_blank(doc: pymupdf.Document, at: int, like_page: int | None = None) -> None:
    ref = doc[like_page if like_page is not None else max(0, min(at, doc.page_count - 1))].rect \
        if doc.page_count else pymupdf.paper_rect("letter")
    doc.new_page(pno=at, width=ref.width, height=ref.height)


def insert_file(doc: pymupdf.Document, other: pymupdf.Document, at: int) -> None:
    doc.insert_pdf(other, start_at=at)


def crop(doc: pymupdf.Document, pages: list[int], left: float, top: float, right: float, bottom: float) -> None:
    """Trim margins (in points, 72 = 1 inch) from each page's visible area."""
    for p in pages:
        page = doc[p]
        r = page.mediabox
        new = pymupdf.Rect(r.x0 + left, r.y0 + top, r.x1 - right, r.y1 - bottom)
        if new.is_empty or new.width < 10 or new.height < 10:
            raise ValueError(f"Crop leaves nothing on page {p + 1}.")
        page.set_cropbox(new)


def resize_to(doc: pymupdf.Document, paper: str = "letter") -> pymupdf.Document:
    """Scale every page onto a standard paper size (letter, a4, legal...)."""
    target = pymupdf.paper_rect(paper)
    out = pymupdf.open()
    for page in doc:
        r = target if page.rect.width <= page.rect.height else pymupdf.Rect(0, 0, target.height, target.width)
        new = out.new_page(width=r.width, height=r.height)
        new.show_pdf_page(new.rect, doc, page.number)
    return out
