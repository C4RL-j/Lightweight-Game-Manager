import sys

from PySide6.QtWidgets import QApplication

from app_window import MainWindow
from storage import load_settings
from styles import build_stylesheet


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet(load_settings()))

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
