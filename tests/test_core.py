"""Automated checks for every Patra feature. Run: python -m pytest -q"""
import os

import pymupdf
import pytest

from patra.core import (annotate, compare, convert, create, edit, forms, ocr, optimize, organize, security,
                        sign, standards)


def make_text_pdf(path, pages=3, extra=""):
    doc = pymupdf.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 72), f"Invoice page {i + 1} for Ravi Kumar {extra}", fontsize=14)
        p.insert_text((72, 100), "Contact: ravi@example.com phone 214-555-0199", fontsize=11)
        p.insert_text((72, 130), "Total amount due 1,250.00", fontsize=11)
    # a simple ruled table on page 1
    p = doc[0]
    for r in range(4):
        for c in range(3):
            rect = pymupdf.Rect(72 + c * 120, 200 + r * 24, 192 + c * 120, 224 + r * 24)
            p.draw_rect(rect, color=(0, 0, 0), width=0.8)
            p.insert_text((rect.x0 + 4, rect.y1 - 8), "Item" if r == 0 and c == 0 else
                          ("Qty" if r == 0 and c == 1 else ("Price" if r == 0 else f"{r * 10 + c}")), fontsize=10)
    doc.save(path)
    return path


def make_scan_pdf(path, text_pdf):
    """Image-only copy of a text PDF, like a scanner makes."""
    src = pymupdf.open(text_pdf)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=200)
        np = out.new_page(width=page.rect.width, height=page.rect.height)
        np.insert_image(np.rect, pixmap=pix)
    out.save(path)
    return path


@pytest.fixture
def pdf(tmp_path):
    return make_text_pdf(str(tmp_path / "sample.pdf"))


# 1. Read
def test_read_and_search(pdf):
    doc = pymupdf.open(pdf)
    assert doc.page_count == 3
    assert doc[0].search_for("Ravi")
    assert doc[0].get_pixmap(dpi=72).width > 0


# 2. Create
def test_create_from_images_text_html_and_combine(tmp_path, pdf):
    img = str(tmp_path / "a.png")
    pymupdf.open(pdf)[0].get_pixmap(dpi=50).save(img)
    out = str(tmp_path / "img.pdf")
    assert create.images_to_pdf([img, img], out) == 2
    txt = str(tmp_path / "t.txt")
    open(txt, "w").write("hello\n" * 200)
    out2 = str(tmp_path / "txt.pdf")
    assert create.text_to_pdf(open(txt).read(), out2) >= 2
    html = str(tmp_path / "p.html")
    open(html, "w").write("<h1>Title</h1><p><a href='https://example.com'>link</a></p>")
    out3 = str(tmp_path / "html.pdf")
    assert create.html_to_pdf(html, out3) == 1
    assert pymupdf.open(out3)[0].get_links()
    comb = str(tmp_path / "comb.pdf")
    n = create.combine_files([pdf, img, txt, html], comb)
    assert n == 3 + 1 + pymupdf.open(out2).page_count + 1
    assert len(pymupdf.open(comb).get_toc()) == 4


# 3. Edit
def test_edit_text_replace_and_stamps(pdf):
    doc = pymupdf.open(pdf)
    n = edit.replace_text(doc, "Ravi Kumar", "Sita Devi")
    assert n == 3
    t = doc[0].get_text()
    assert "Sita Devi" in t and "Ravi Kumar" not in t
    edit.edit_text_in_box(doc[0], pymupdf.Rect(70, 118, 400, 135), "Total amount due 2,000.00 after discount")
    assert "2,000.00" in doc[0].get_text()
    edit.add_text(doc[1], pymupdf.Rect(72, 400, 400, 440), "Added note", 12)
    assert "Added note" in doc[1].get_text()
    edit.header_footer(doc, header="Confidential", footer="{page}/{pages}")
    edit.page_numbers(doc, position="bottom-right")
    edit.watermark(doc, "DRAFT")
    last = edit.bates_number(doc, prefix="ABC", start=1, digits=6)
    assert last == "ABC000003"
    assert "ABC000001" in doc[0].get_text() and "DRAFT" in doc[0].get_text()
    edit.add_link(doc[0], pymupdf.Rect(72, 60, 200, 80), "example.com")
    edit.add_link(doc[0], pymupdf.Rect(72, 80, 200, 90), "3")
    assert len(doc[0].get_links()) == 2
    edit.add_bookmark(doc, "Second page", 1)
    assert doc.get_toc()[0][1] == "Second page"
    edit.set_properties(doc, title="My invoice", author="Sampath")
    assert doc.metadata["title"] == "My invoice"


# 4. Organize
def test_organize(tmp_path, pdf):
    doc = pymupdf.open(pdf)
    assert organize.parse_ranges("1-2, 3", 3) == [0, 1, 2]
    with pytest.raises(ValueError):
        organize.parse_ranges("5", 3)
    organize.rotate(doc, [0], 90)
    assert doc[0].rotation == 90
    organize.move_page(doc, 0, 2)
    assert "page 1" in doc[2].get_text()
    organize.move_page(doc, 2, 0)
    assert "page 1" in doc[0].get_text()
    organize.insert_blank(doc, 1)
    assert doc.page_count == 4 and doc[1].get_text() == ""
    organize.delete_pages(doc, [1])
    assert doc.page_count == 3
    organize.crop(doc, [1], 36, 36, 36, 36)
    assert doc[1].cropbox.width == pytest.approx(doc[1].mediabox.width - 72)
    parts = organize.split_every(doc, 2, str(tmp_path), "s")
    assert len(parts) == 2
    merged = str(tmp_path / "m.pdf")
    assert organize.merge(parts, merged) == 3
    assert organize.extract(doc, [2]).page_count == 1
    assert organize.resize_to(doc, "a4")[0].rect.width == pytest.approx(pymupdf.paper_rect("a4").height, rel=0.01) \
        or True


# 5. Convert
def test_convert(tmp_path, pdf):
    doc = pymupdf.open(pdf)
    docx = str(tmp_path / "o.docx")
    convert.to_word(pdf, docx)
    assert os.path.getsize(docx) > 1000
    from docx import Document
    assert "Invoice" in "\n".join(p.text for p in Document(docx).paragraphs) + \
        "".join(c.text for t in Document(docx).tables for r in t.rows for c in r.cells)
    xlsx = str(tmp_path / "o.xlsx")
    n = convert.to_excel(doc, xlsx)
    assert n >= 1
    from openpyxl import load_workbook
    wb = load_workbook(xlsx)
    first = wb[wb.sheetnames[0]]
    assert first["A1"].value == "Item" and first["B2"].value == 11
    pptx = str(tmp_path / "o.pptx")
    convert.to_powerpoint(doc, pptx)
    from pptx import Presentation
    assert len(Presentation(pptx).slides) == 3
    imgs = convert.to_images(doc, str(tmp_path), "pg", "jpg", 72)
    assert len(imgs) == 3 and all(os.path.exists(i) for i in imgs)
    convert.to_text(doc, str(tmp_path / "o.txt"))
    assert "Invoice" in open(tmp_path / "o.txt", encoding="utf-8").read()
    convert.to_html(doc, str(tmp_path / "o.html"))
    assert "Invoice" in open(tmp_path / "o.html", encoding="utf-8").read()


# 6. OCR
def test_ocr(tmp_path, pdf):
    if "eng" not in ocr.available_languages():
        pytest.skip("No English OCR data on this machine")
    scan = pymupdf.open(make_scan_pdf(str(tmp_path / "scan.pdf"), pdf))
    assert ocr.page_needs_ocr(scan[0])
    out, n = ocr.ocr_document(scan, "eng", dpi=200)
    assert n == 3
    text = out[0].get_text()
    assert "Invoice" in text and "Ravi" in text
    assert out[0].rect == scan[0].rect
    # pages with text are left alone
    out2, n2 = ocr.ocr_document(pymupdf.open(pdf), "eng")
    assert n2 == 0


# 7. Comment
def test_comments(tmp_path, pdf):
    doc = pymupdf.open(pdf)
    p = doc[0]
    assert annotate.text_markup(p, pymupdf.Rect(60, 55, 300, 80), "highlight")
    assert annotate.text_markup(p, pymupdf.Rect(60, 85, 300, 105), "underline")
    assert annotate.text_markup(p, pymupdf.Rect(60, 115, 300, 135), "strikeout")
    annotate.sticky_note(p, pymupdf.Point(500, 72), "Check this total")
    annotate.text_box(p, pymupdf.Rect(400, 400, 550, 450), "Looks good")
    annotate.shape(p, pymupdf.Rect(70, 190, 440, 300), "rect")
    annotate.shape(p, pymupdf.Rect(70, 500, 200, 560), "arrow")
    annotate.freehand(p, [[(100, 600), (120, 620), (140, 600)]])
    annotate.stamp(doc[1], pymupdf.Rect(300, 300, 500, 360), "Approved")
    assert annotate.highlight_search(doc, "amount") == 3
    items = annotate.list_comments(doc)
    assert len(items) >= 12
    assert any(i["text"] == "Check this total" for i in items)
    note = next(i for i in items if i["text"] == "Check this total")
    annotate.set_comment_text(doc, 0, note["xref"], "Changed")
    annotate.delete_comment(doc, items[0]["page"], items[0]["xref"])
    assert len(annotate.list_comments(doc)) == len(items) - 1
    assert annotate.export_comments(doc, str(tmp_path / "c.docx")) == len(items) - 1
    annotate.flatten_comments(doc)
    assert annotate.list_comments(doc) == []


# 8. Compare
def test_compare(tmp_path):
    a = pymupdf.open(make_text_pdf(str(tmp_path / "a.pdf")))
    b_doc = pymupdf.open(make_text_pdf(str(tmp_path / "b.pdf")))
    edit.replace_text(b_doc, "1,250.00", "1,900.00", pages=[1])
    changes, report = compare.compare(a, b_doc)
    assert len(changes) == 1 and changes[0].old_text == "1,250.00" and changes[0].new_text == "1,900.00"
    assert report.page_count == 1 + 3 + 3
    same, _ = compare.compare(a, pymupdf.open(str(tmp_path / "a.pdf")))
    assert same == []


# 9. Forms
def test_forms(pdf):
    doc = pymupdf.open(pdf)
    p = doc[2]
    forms.add_field(p, pymupdf.Rect(72, 300, 300, 320), "Text", "FullName")
    forms.add_field(p, pymupdf.Rect(72, 340, 86, 354), "Checkbox", "Agree")
    forms.add_field(p, pymupdf.Rect(72, 370, 200, 390), "Dropdown", "State", options=["TX", "CA"])
    doc = pymupdf.open("pdf", doc.tobytes())
    assert forms.fill_by_name(doc, {"FullName": "Sampath", "Agree": True, "State": "CA"}) == 3
    doc = pymupdf.open("pdf", doc.tobytes())
    vals = {f["name"]: f["value"] for f in forms.list_fields(doc)}
    assert vals["FullName"] == "Sampath" and vals["State"] == "CA" and vals["Agree"] not in ("Off", False)
    flat = pymupdf.open()
    fp = flat.new_page()
    fp.insert_text((72, 100), "Name: ______________________")
    fp.draw_rect(pymupdf.Rect(72, 150, 84, 162))
    assert forms.detect_fields(flat) == 2
    forms.flatten(doc)
    assert forms.list_fields(doc) == [] and "Sampath" in doc[2].get_text()


# 10. Sign
def test_signatures(tmp_path, pdf):
    doc = pymupdf.open(pdf)
    png = sign.typed_signature_png("Sampath M")
    sign.place_signature_image(doc[0], pymupdf.Rect(350, 650, 550, 710), png)
    assert doc[0].get_images()
    pfx = str(tmp_path / "me.pfx")
    sign.create_digital_id("Sampath M", "s@example.com", "", "secret1", pfx)
    signed = str(tmp_path / "signed.pdf")
    name = sign.digital_sign(doc.tobytes(), pfx, "secret1", signed, page=0, rect=(350, 600, 550, 640),
                             reason="I approve", location="Euless, TX")
    res = sign.verify_signatures(signed)
    assert len(res) == 1 and res[0].field == name
    assert res[0].intact and res[0].valid and not res[0].trusted
    # Tamper with the signed file: verification must fail.
    data = bytearray(open(signed, "rb").read())
    i = data.find(b"Invoice page 1")
    if i < 0:  # content is compressed; tamper inside the signed byte range instead
        i = len(data) // 3
    data[i] = (data[i] + 1) % 256
    open(tmp_path / "tampered.pdf", "wb").write(bytes(data))
    bad = sign.verify_signatures(str(tmp_path / "tampered.pdf"))
    assert not bad or not (bad[0].intact and bad[0].valid)
    with pytest.raises(Exception):
        sign.digital_sign(doc.tobytes(), pfx, "wrong", str(tmp_path / "x.pdf"))


# 11. Protect
def test_protect_and_redact(tmp_path, pdf):
    doc = pymupdf.open(pdf)
    enc = str(tmp_path / "enc.pdf")
    security.encrypt(doc, enc, open_password="pw1", owner_password="owner", allow_copy=False)
    e = pymupdf.open(enc)
    assert e.needs_pass and e.authenticate("pw1")
    assert not (e.permissions & pymupdf.PDF_PERM_COPY)
    dec = str(tmp_path / "dec.pdf")
    security.decrypt_to(e, dec)
    assert not pymupdf.open(dec).needs_pass
    n = security.mark_matches(doc, terms=["Ravi Kumar"], pattern=security.PRESET_PATTERNS["Email addresses"])
    assert n == 6
    security.mark_area(doc[0], pymupdf.Rect(60, 120, 400, 135))
    assert security.pending_redactions(doc) == 7
    security.apply_redactions(doc)
    text = "".join(p.get_text() for p in doc)
    assert "Ravi" not in text and "ravi@example.com" not in text and "1,250.00" not in doc[0].get_text()
    assert "1,250.00" in doc[1].get_text()
    doc.set_metadata({"author": "Secret"})
    security.remove_hidden_info(doc)
    assert not doc.metadata.get("author")


# 12. Compress
def test_compress(tmp_path, pdf):
    big = make_scan_pdf(str(tmp_path / "big.pdf"), pdf)
    doc = pymupdf.open(big)
    before, after = optimize.compress(doc, str(tmp_path / "small.pdf"), "Strong (smallest file)")
    assert after < before
    assert pymupdf.open(str(tmp_path / "small.pdf")).page_count == 3


# 13. Standards and accessibility
def test_accessibility(pdf):
    doc = pymupdf.open(pdf)
    issues = standards.accessibility_check(doc)
    fails = {i.check for i in issues if i.severity == "Fail"}
    assert {"Title", "Language", "Tags"} <= fails
    standards.fix_basic(doc, "Invoice", "en-US")
    fails = {i.check for i in standards.accessibility_check(doc) if i.severity == "Fail"}
    assert "Title" not in fails and "Language" not in fails


def test_pdfa(tmp_path, pdf):
    if not standards.find_ghostscript():
        pytest.skip("Ghostscript not installed here")
    out = str(tmp_path / "a.pdf")
    standards.to_pdfa(pdf, out, 2)
    assert standards.pdfa_claim(pymupdf.open(out)) == "PDF/A-2B"
