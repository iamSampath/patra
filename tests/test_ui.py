"""Drives the real Patra window off-screen: every tool and most menu actions, then saves a screenshot."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from tests.test_core import make_scan_pdf, make_text_pdf

app = QApplication.instance() or QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    import patra.ui.main_window as mw
    answers = {}
    monkeypatch.setattr(mw, "ask", lambda parent, title, fields, intro="": answers.pop(title, None) or
                        {f[0]: (f[3] if len(f) > 3 else "") for f in fields})
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: (_ for _ in ()).throw(AssertionError(a[2])))
    saves = {}
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (saves.pop("next", str(tmp_path / "out.pdf")), ""))
    w = mw.MainWindow()
    w.answers, w.saves, w.tmp = answers, saves, tmp_path
    monkeypatch.setattr(w, "_get_signature", lambda: __import__("patra.core.sign", fromlist=["x"]).typed_signature_png("Sampath"))
    w.resize(1300, 850)
    w.show()
    pdf = make_text_pdf(str(tmp_path / "sample.pdf"))
    w.open_file(pdf)
    app.processEvents()
    return w


def region(w, tool, pno, rect):
    w.set_tool(tool)
    w._region(pno, pymupdf.Rect(rect))
    app.processEvents()


def test_every_tool(win):
    w = win
    a = w.answers
    assert w.doc.page_count == 3 and w.thumbs.count() == 3
    region(w, "highlight", 0, (60, 55, 300, 80))
    region(w, "underline", 0, (60, 85, 300, 105))
    region(w, "strikeout", 1, (60, 115, 300, 135))
    a["Text box"] = {"text": "Please check", "size": 11, "color": "#000000"}
    region(w, "textbox", 0, (350, 300, 550, 360))
    region(w, "rect", 0, (70, 190, 440, 300))
    region(w, "arrow", 0, (300, 400, 360, 460))
    a["Stamp"] = {"label": "Approved"}
    region(w, "stamp", 1, (300, 300, 480, 360))
    w.set_tool("note")
    a["Sticky note"] = {"text": "Look here"}
    w.on_point(0, pymupdf.Point(520, 70))
    w.on_stroke(2, [(100, 600), (120, 620), (140, 600)])
    assert w.comments.rowCount() >= 8
    a["Add text"] = {"text": "Paid in full", "size": 14, "font": "Helvetica Bold", "color": "#c62828"}
    region(w, "add_text", 2, (72, 500, 300, 540))
    assert "Paid in full" in w.doc[2].get_text()
    a["Edit text"] = {"text": "Total amount due 99.00"}
    region(w, "edit_text", 2, (70, 118, 400, 135))
    assert "99.00" in w.doc[2].get_text()
    a["Add link"] = {"target": "example.com"}
    region(w, "link", 2, (72, 60, 200, 80))
    region(w, "signature", 2, (350, 650, 550, 710))
    a["New text field"] = {"name": "FullName"}
    region(w, "field_text", 2, (72, 300, 300, 320))
    a["New checkbox field"] = {"name": "Agree"}
    region(w, "field_checkbox", 2, (72, 340, 86, 354))
    a["New dropdown field"] = {"name": "State", "options": "TX, CA"}
    region(w, "field_dropdown", 2, (72, 370, 200, 390))
    assert w.fields.rowCount() == 3
    w.fields.item(0, 2).setText("Sampath")  # fill via the panel
    assert any(f["value"] == "Sampath" for f in __import__("patra.core.forms", fromlist=["x"]).list_fields(w.doc))
    region(w, "redact", 1, (60, 95, 400, 110))
    region(w, "select_text", 0, (60, 55, 300, 80))
    assert "Invoice" in QApplication.clipboard().text()
    w.on_measure(0, pymupdf.Point(0, 0), pymupdf.Point(72, 0))
    assert "1.00 in" in w.status.text()
    # undo/redo
    n = w.doc[2].get_text()
    w.undo(); w.redo()
    assert w.doc[2].get_text() == n
    # search
    w.search.setText("amount")
    w.find_next()
    assert w.hit_label.text().strip().startswith("1 of")
    w.grab().save(str(w.tmp / "screenshot_tools.png"))


def test_menus(win):
    w = win
    a = w.answers
    w.header_footer(); w.page_numbers(); w.watermark(); w.bates(); w.add_bookmark()
    assert "Page 1 of 3" in w.doc[0].get_text() and "CONFIDENTIAL" in w.doc[0].get_text()
    a["Find and replace text"] = {"old": "Ravi Kumar", "new": "Sita Devi", "case": True}
    w.replace_text()
    assert "Sita Devi" in w.doc[1].get_text()
    w.rotate(90); assert w.doc[0].rotation == 90
    w.insert_blank(); assert w.doc.page_count == 4
    a["Delete pages"] = {"pages": "2"}
    w.delete_pages(); assert w.doc.page_count == 3
    a["Crop pages"] = {"l": 0.25, "t": 0.25, "r": 0.25, "b": 0.25, "scope": "3"}
    w.crop_pages()
    a["Find and redact"] = {"terms": "", "preset": "Email addresses", "regex": ""}
    w.find_redact(); w.apply_redactions()
    assert "ravi@example.com" not in "".join(p.get_text() for p in w.doc)
    w.detect_fields()
    w.highlight_all()
    for kind, ext in (("excel", "xlsx"), ("pptx", "pptx"), ("text", "txt"), ("html", "html"), ("word", "docx")):
        w.saves["next"] = str(w.tmp / f"o.{ext}")
        a  # noqa
        w.export(kind)
        assert os.path.getsize(w.tmp / f"o.{ext}") > 0
    a["Export as images"] = {"fmt": "png", "dpi": 72, "dir": str(w.tmp), "scope": ""}
    w.export("images")
    a["Reduce file size"] = {"level": "Balanced", "out": str(w.tmp / "small.pdf")}
    w.compress()
    a["Password protect"] = {"open": "x1", "open2": "x1", "owner": "", "print": True, "copy": True, "edit": True,
                             "comments": True, "formsok": True, "out": str(w.tmp / "locked.pdf")}
    w.encrypt()
    assert pymupdf.open(str(w.tmp / "locked.pdf")).needs_pass
    w.saves["next"] = str(w.tmp / "saved.pdf")
    assert w.save_as() and not w.dirty
    # accessibility fix
    a["Fix what Patra can"] = {"title": "Invoice", "lang": "en-US"}
    import patra.ui.main_window as mw
    mw.TableDialog.exec = lambda self: 0
    w.accessibility()
    assert w.doc.metadata["title"] == "Invoice"
    w.grab().save(str(w.tmp / "screenshot_menus.png"))


def test_ocr_sign_compare(win, tmp_path):
    w = win
    a = w.answers
    scan = make_scan_pdf(str(tmp_path / "scan.pdf"), str(tmp_path / "sample.pdf"))
    w.dirty = False
    w.open_file(scan)
    a["OCR: make scans searchable"] = {"lang": "eng - English", "lang2": "(none)", "dpi": "200", "only": True}
    w.run_ocr()
    assert "Invoice" in w.doc[0].get_text()
    pfx = str(tmp_path / "id.pfx")
    a["Create my digital ID"] = {"name": "Sampath", "email": "", "org": "", "pw": "pw", "pw2": "pw", "out": pfx}
    w.create_digital_id()
    a["Digitally sign"] = {"pfx": pfx, "pw": "pw", "reason": "OK", "location": "", "out": str(tmp_path / "s.pdf")}
    w.digital_sign(0, (300, 600, 500, 650))
    from PySide6.QtTest import QTest
    QTest.qWait(600)
    assert w.signed_file
    assert w.path.endswith("s.pdf") and w.sig_list.count() == 1 and "✔" in w.sig_list.item(0).text()
    b = str(tmp_path / "b.pdf")
    d = pymupdf.open(str(tmp_path / "sample.pdf"))
    __import__("patra.core.edit", fromlist=["x"]).replace_text(d, "1,250.00", "1,900.00", pages=[0])
    d.save(b)
    a["Compare files"] = {"old": str(tmp_path / "sample.pdf"), "new": b}
    w.compare_files()
    assert "Comparison report" in w.doc[0].get_text()
    w.grab().save(str(w.tmp / "screenshot_compare.png"))
