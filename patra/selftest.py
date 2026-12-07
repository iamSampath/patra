"""`Patra.exe --selftest`: proves a build works end to end (used by the GitHub build before publishing).
Exercises every engine feature on generated files and opens the main window off-screen."""
from __future__ import annotations

import os
import sys
import tempfile
import traceback


def run() -> int:
    import pymupdf

    from .core import (annotate, compare, convert, create, edit, forms, ocr, optimize, organize, security, sign,
                       standards)

    results = []

    def check(name, fn):
        try:
            fn()
            results.append((name, "ok"))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            results.append((name, f"FAILED: {exc}"))

    tmp = tempfile.mkdtemp(prefix="patra-selftest-")
    src = os.path.join(tmp, "a.pdf")
    doc = pymupdf.open()
    for i in range(2):
        p = doc.new_page()
        p.insert_text((72, 72), f"Patra self test page {i + 1} total 125.00", fontsize=14)
    doc.save(src)

    def t_create():
        png = os.path.join(tmp, "a.png")
        doc[0].get_pixmap(dpi=72).save(png)
        assert create.combine_files([src, png], os.path.join(tmp, "c.pdf")) == 3

    def t_edit():
        d = pymupdf.open(src)
        assert edit.replace_text(d, "125.00", "200.00") == 2
        edit.page_numbers(d)
        edit.watermark(d, "DRAFT")

    def t_organize():
        d = pymupdf.open(src)
        organize.rotate(d, [0], 90)
        organize.move_page(d, 0, 1)
        organize.insert_blank(d, 0)
        assert d.page_count == 3

    def t_convert():
        d = pymupdf.open(src)
        convert.to_word(src, os.path.join(tmp, "a.docx"))
        convert.to_excel(d, os.path.join(tmp, "a.xlsx"))
        convert.to_powerpoint(d, os.path.join(tmp, "a.pptx"))
        convert.to_images(d, tmp, "a", "png", 50)

    def t_ocr():
        scan = pymupdf.open()
        for page in pymupdf.open(src):
            np_ = scan.new_page(width=page.rect.width, height=page.rect.height)
            np_.insert_image(np_.rect, pixmap=page.get_pixmap(dpi=200))
        out, n = ocr.ocr_document(scan, "eng", 200)
        assert n == 2 and "self test" in out[0].get_text().lower(), out[0].get_text()
        assert "tel" in ocr.available_languages(), ocr.available_languages()

    def t_comment():
        d = pymupdf.open(src)
        assert annotate.text_markup(d[0], pymupdf.Rect(60, 55, 400, 80))
        annotate.sticky_note(d[0], pymupdf.Point(400, 60), "x")
        assert len(annotate.list_comments(d)) == 2

    def t_compare():
        changes, _ = compare.compare(pymupdf.open(src), pymupdf.open(src))
        assert changes == []

    def t_forms():
        d = pymupdf.open(src)
        forms.add_field(d[0], pymupdf.Rect(72, 200, 300, 220), "Text", "Name")
        d = pymupdf.open("pdf", d.tobytes())
        assert forms.fill_by_name(d, {"Name": "Sampath"}) == 1

    def t_sign():
        pfx = os.path.join(tmp, "id.pfx")
        sign.create_digital_id("Self Test", "", "", "pw", pfx)
        out = os.path.join(tmp, "signed.pdf")
        sign.digital_sign(open(src, "rb").read(), pfx, "pw", out, rect=(300, 600, 500, 650))
        r = sign.verify_signatures(out)
        assert r and r[0].intact and r[0].valid

    def t_protect():
        d = pymupdf.open(src)
        security.encrypt(d, os.path.join(tmp, "e.pdf"), "pw")
        assert security.mark_matches(d, ["self test"]) == 2
        security.apply_redactions(d)
        assert "self test" not in d[0].get_text().lower()

    def t_compress():
        optimize.compress(pymupdf.open(src), os.path.join(tmp, "s.pdf"))

    def t_standards():
        assert standards.accessibility_check(pymupdf.open(src))

    def t_window():
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from .ui.main_window import MainWindow
        app = QApplication.instance() or QApplication(sys.argv[:1])
        w = MainWindow()
        w.open_file(src)
        app.processEvents()
        assert w.doc.page_count == 2
        w.dirty = False
        w.close()

    for name, fn in [("create", t_create), ("edit", t_edit), ("organize", t_organize), ("convert", t_convert),
                     ("ocr", t_ocr), ("comment", t_comment), ("compare", t_compare), ("forms", t_forms),
                     ("sign", t_sign), ("protect", t_protect), ("compress", t_compress),
                     ("standards", t_standards), ("window", t_window)]:
        check(name, fn)

    failed = [r for r in results if r[1] != "ok"]
    report = "\n".join(f"{n:10s} {s}" for n, s in results)
    print(report)
    with open(os.path.join(os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else tmp,
                           "selftest-result.txt"), "w") as f:
        f.write(report + "\n")
    print("SELFTEST", "FAILED" if failed else "PASSED")
    return 1 if failed else 0
