"""Application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main() -> int:
    """Create the Qt application and run its event loop."""
    app = QApplication(sys.argv)
    app.setApplicationName("Piezo Data Viewer")
    app.setOrganizationName("Piezo Project")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
