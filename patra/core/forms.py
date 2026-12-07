"""PDF forms: read and fill fields, add new fields, detect likely fields, flatten."""
from __future__ import annotations

import pymupdf

FIELD_TYPES = {
    "Text": pymupdf.PDF_WIDGET_TYPE_TEXT, "Checkbox": pymupdf.PDF_WIDGET_TYPE_CHECKBOX,
    "Dropdown": pymupdf.PDF_WIDGET_TYPE_COMBOBOX, "List": pymupdf.PDF_WIDGET_TYPE_LISTBOX,
    "Radio": pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON, "Signature": pymupdf.PDF_WIDGET_TYPE_SIGNATURE,
}


def list_fields(doc: pymupdf.Document) -> list[dict]:
    out = []
    for page in doc:
        for w in page.widgets():
            out.append({"page": page.number, "name": w.field_name, "type": w.field_type_string,
                        "value": w.field_value, "options": list(w.choice_values or []),
                        "on_state": w.on_state() if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX,
                                                                     pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON) else None,
                        "xref": w.xref, "rect": tuple(w.rect)})
    return out


def set_field(doc: pymupdf.Document, page_no: int, xref: int, value) -> None:
    for w in doc[page_no].widgets():
        if w.xref == xref:
            if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                truthy = value in (True, "Yes", "yes", "true", "True", "1", "on", w.on_state())
                w.field_value = w.on_state() if truthy else "Off"
            else:
                w.field_value = "" if value is None else str(value)
            w.update()
            return
    raise KeyError(f"Field {xref} not found on page {page_no + 1}.")


def fill_by_name(doc: pymupdf.Document, values: dict[str, object]) -> int:
    n = 0
    for f in list_fields(doc):
        if f["name"] in values:
            set_field(doc, f["page"], f["xref"], values[f["name"]])
            n += 1
    return n


def add_field(page: pymupdf.Page, rect: pymupdf.Rect, kind: str, name: str, options: list[str] | None = None,
              value: str = "", fontsize: float = 0) -> pymupdf.Widget:
    w = pymupdf.Widget()
    w.field_type = FIELD_TYPES[kind]
    w.field_name = name
    w.rect = rect
    w.text_fontsize = fontsize  # 0 = auto-size
    w.border_color = (0.4, 0.4, 0.4)
    w.border_width = 0.5
    if kind in ("Dropdown", "List"):
        w.choice_values = options or ["Option 1", "Option 2"]
        w.field_value = value or w.choice_values[0]
    elif kind == "Checkbox":
        w.field_value = False
    elif kind == "Radio":
        w.field_value = False
    else:
        w.field_value = value
    page.add_widget(w)
    return w


def unique_name(doc: pymupdf.Document, base: str) -> str:
    names = {f["name"] for f in list_fields(doc)}
    i = 1
    while f"{base}{i}" in names:
        i += 1
    return f"{base}{i}"


def detect_fields(doc: pymupdf.Document) -> int:
    """Turn blank lines (underscores) and empty boxes after labels into text fields; turn small
    empty squares into checkboxes. A quick way to make a flat form fillable."""
    added = 0
    for page in doc:
        existing = [pymupdf.Rect(w.rect) for w in page.widgets()]

        def free(r):
            return not any(r.intersects(e) for e in existing)

        # 1) Runs of underscores: "Name: ________"
        for w in page.get_text("words"):
            word = w[4]
            if word.count("_") >= 5 and word.strip("_") == "":
                r = pymupdf.Rect(w[0], w[1] - 4, w[2], w[3])
                if free(r):
                    add_field(page, r, "Text", unique_name(doc, "Field"))
                    existing.append(r)
                    added += 1
        # 2) Drawn shapes: small squares -> checkboxes, wide short boxes or lines -> text fields
        for d in page.get_drawings():
            r = d["rect"]
            if 6 <= r.width <= 18 and 6 <= r.height <= 18 and abs(r.width - r.height) < 3:
                if free(r) and not page.get_textbox(r).strip():
                    add_field(page, r, "Checkbox", unique_name(doc, "Check"))
                    existing.append(r)
                    added += 1
            elif r.width > 60 and r.height < 1.5:  # a horizontal rule to write on
                box = pymupdf.Rect(r.x0, r.y0 - 14, r.x1, r.y0)
                if free(box) and not page.get_textbox(box).strip():
                    add_field(page, box, "Text", unique_name(doc, "Field"))
                    existing.append(box)
                    added += 1
            elif r.width > 60 and 12 <= r.height <= 30:
                if free(r) and not page.get_textbox(r).strip():
                    add_field(page, r, "Text", unique_name(doc, "Field"))
                    existing.append(r)
                    added += 1
    return added


def delete_field(doc: pymupdf.Document, page_no: int, xref: int) -> None:
    page = doc[page_no]
    for w in page.widgets():
        if w.xref == xref:
            page.delete_widget(w)
            return


def flatten(doc: pymupdf.Document) -> None:
    """Make the form's current values part of the page so they can't be changed."""
    doc.bake(annots=False, widgets=True)
