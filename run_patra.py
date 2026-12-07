"""Entry point for the Windows build (PyInstaller) and for running from source: python run_patra.py"""
from patra.__main__ import main

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
