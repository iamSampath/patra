"""Start Patra:  python -m patra [file.pdf]"""
import os
import sys


def main():
    if "--selftest" in sys.argv:
        from .selftest import run
        sys.exit(run())

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    icon_path = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             "assets", "patra.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    win = MainWindow()
    win.show()
    files = [a for a in sys.argv[1:] if os.path.exists(a)]
    if files:
        win._guard(lambda: win.open_file(files[0]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
