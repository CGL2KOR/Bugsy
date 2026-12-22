"""Bugsy desktop companion - start here.

    pythonw main.py      (no console)
    python  main.py      (with console, shows errors)
"""
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Qt works in physical pixels, like the Windows calls Bugsy uses to find windows.
# Bugsy scales itself for high-DPI screens instead (see App.pet_scale).
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")

from bugsy import winapi            # noqa: E402  (sets DPI awareness before Qt starts)
from bugsy.config import data_dir   # noqa: E402


def main():
    logging.basicConfig(
        filename=os.path.join(data_dir(), "bugsy.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if not winapi.single_instance("Local\\BugsyDesktopCompanion"):
        logging.info("Bugsy is already running")
        return 0
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("Bugsy needs PySide6. Run:  pip install -r requirements.txt")
        return 1
    from bugsy.app import App

    logging.info("Bugsy starting")
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("Bugsy")
    app = App(qapp)          # noqa: F841  (keeps everything alive)
    code = qapp.exec()
    logging.info("Bugsy stopped")
    return code


if __name__ == "__main__":
    sys.exit(main())
