# PyInstaller build recipe for Patra (Windows). Run: pyinstaller patra.spec
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas = [("assets", "assets"), ("tessdata", "tessdata")]
binaries = []
hiddenimports = ["win32com.client", "pythoncom", "pywintypes"]
for pkg in ("pyhanko", "pyhanko_certvalidator", "pdf2docx", "docx", "pptx", "openpyxl", "qtawesome"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["run_patra.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "scipy", "pandas", "PIL.ImageQt", "PySide6.Qt3DCore", "PySide6.QtWebEngineCore",
              "PySide6.QtMultimedia", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtCharts",
              "PySide6.QtDataVisualization"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Patra",
    icon="assets/patra.ico",
    console=False,
    version="version_info.txt",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Patra")
