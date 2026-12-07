"""Compare two PDFs word by word and produce a report PDF that marks every difference."""
from __future__ import annotations

import difflib
from dataclasses import dataclass

import pymupdf

RED = (0.9, 0.2, 0.2)
GREEN = (0.15, 0.7, 0.3)


@dataclass
class Change:
    kind: str           # 'added', 'removed', 'changed'
    old_text: str
    new_text: str
    old_page: int | None
    new_page: int | None


def _words(doc: pymupdf.Document):
    out = []
    for page in doc:
        for w in page.get_text("words", sort=True):
            out.append((page.number, pymupdf.Rect(w[:4]), w[4]))
    return out


def compare(old: pymupdf.Document, new: pymupdf.Document, progress=None) -> tuple[list[Change], pymupdf.Document]:
    """Return (changes, report). The report starts with a summary, then the old version with
    removed words struck in red, then the new version with added words highlighted in green."""
    a, b = _words(old), _words(new)
    sm = difflib.SequenceMatcher(None, [w[2] for w in a], [w[2] for w in b], autojunk=False)
    changes: list[Change] = []
    old_marks: dict[int, list[pymupdf.Rect]] = {}
    new_marks: dict[int, list[pymupdf.Rect]] = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        for pno, r, _ in a[i1:i2]:
            old_marks.setdefault(pno, []).append(r)
        for pno, r, _ in b[j1:j2]:
            new_marks.setdefault(pno, []).append(r)
        kind = {"delete": "removed", "insert": "added", "replace": "changed"}[tag]
        changes.append(Change(kind, " ".join(w[2] for w in a[i1:i2]), " ".join(w[2] for w in b[j1:j2]),
                              a[i1][0] if i2 > i1 else None, b[j1][0] if j2 > j1 else None))

    report = pymupdf.open()
    _summary_pages(report, changes, old, new)
    old_copy = pymupdf.open("pdf", old.tobytes())
    new_copy = pymupdf.open("pdf", new.tobytes())
    for pno, rects in old_marks.items():
        page = old_copy[pno]
        for r in rects:
            s = page.add_strikeout_annot(r)
            s.set_colors(stroke=RED)
            s.update()
    for pno, rects in new_marks.items():
        page = new_copy[pno]
        for r in rects:
            h = page.add_highlight_annot(r)
            h.set_colors(stroke=GREEN)
            h.update()
    toc = [[1, "Summary of changes", 1]]
    toc.append([1, "Old version (removed in red)", report.page_count + 1])
    report.insert_pdf(old_copy)
    toc.append([1, "New version (added in green)", report.page_count + 1])
    report.insert_pdf(new_copy)
    report.set_toc(toc)
    return changes, report


def _summary_pages(report: pymupdf.Document, changes: list[Change], old, new) -> None:
    rect = pymupdf.paper_rect("letter")
    added = sum(c.kind == "added" for c in changes)
    removed = sum(c.kind == "removed" for c in changes)
    changed = sum(c.kind == "changed" for c in changes)
    rows = "".join(
        f"<tr><td>{_pg(c.old_page)}</td><td>{_pg(c.new_page)}</td><td>{c.kind}</td>"
        f"<td style='color:#c62828'>{_esc(c.old_text[:300])}</td>"
        f"<td style='color:#2e7d32'>{_esc(c.new_text[:300])}</td></tr>" for c in changes)
    html = f"""
    <h2 style='font-family:sans-serif'>Comparison report</h2>
    <p style='font-family:sans-serif;font-size:10pt'>Old: {_esc(old.name or 'old.pdf')} ({old.page_count} pages)<br>
    New: {_esc(new.name or 'new.pdf')} ({new.page_count} pages)</p>
    <p style='font-family:sans-serif;font-size:11pt'><b>{len(changes)} differences</b>: {changed} changed,
    {added} added, {removed} removed.</p>
    {"<p style='font-family:sans-serif'>The documents' text is identical.</p>" if not changes else ""}
    <table style='font-family:sans-serif;font-size:8pt;border-collapse:collapse' border='1' cellpadding='3'>
    <tr><th>Old page</th><th>New page</th><th>Type</th><th>Old text</th><th>New text</th></tr>{rows}</table>"""
    story = pymupdf.Story(html=html)
    import io
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    more = True
    while more:
        dev = writer.begin_page(rect)
        more, _ = story.place(rect + (40, 40, -40, -40))
        story.draw(dev)
        writer.end_page()
    writer.close()
    report.insert_pdf(pymupdf.open("pdf", buf.getvalue()))


def _pg(p):
    return "" if p is None else str(p + 1)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
