import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app_window import MainWindow
from storage import load_settings
from styles import accent_tokens, build_stylesheet, theme_tokens
from utils import build_app_icon


class StartupSplash(QWidget):
    def __init__(self, settings: dict) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(420, 180)

        theme = theme_tokens(settings)
        accent = accent_tokens(settings)

        panel = QFrame()
        panel.setObjectName("startupSplashPanel")
        panel.setStyleSheet(
            f"""
            #startupSplashPanel {{
                background: {theme["panel_bg"]};
                border: 1px solid {accent["border"]};
                border-radius: 10px;
            }}
            QLabel {{
                color: {theme["text"]};
                background: transparent;
            }}
            #startupSplashTitle {{
                color: {theme["text_strong"]};
                font-size: 20px;
                font-weight: 800;
            }}
            #startupSplashStatus {{
                color: {theme["text_meta"]};
                font-size: 13px;
            }}
            #startupSplashAccent {{
                background: {accent["main"]};
                border-radius: 2px;
            }}
            """
        )

        icon_label = QLabel()
        icon_label.setFixedSize(56, 56)
        icon_label.setPixmap(build_app_icon().pixmap(56, 56))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("Lightweight Game Manager")
        title.setObjectName("startupSplashTitle")
        subtitle = QLabel("Starting your local game library")
        subtitle.setObjectName("startupSplashStatus")

        self.status_label = QLabel("Initializing...")
        self.status_label.setObjectName("startupSplashStatus")

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(4)
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        text_layout.addSpacing(14)
        text_layout.addWidget(self.status_label)

        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(22, 22, 22, 18)
        content_layout.setSpacing(16)
        content_layout.addWidget(icon_label)
        content_layout.addLayout(text_layout, 1)

        accent_line = QFrame()
        accent_line.setObjectName("startupSplashAccent")
        accent_line.setFixedHeight(4)

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        panel_layout.addLayout(content_layout, 1)
        panel_layout.addWidget(accent_line)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(panel)

        screen = QApplication.primaryScreen()
        if screen is not None:
            screen_geometry = screen.availableGeometry()
            self.move(screen_geometry.center() - self.rect().center())

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)
        QApplication.processEvents()


def main() -> int:
    app = QApplication(sys.argv)
    app.setWindowIcon(build_app_icon())
    settings = load_settings()

    splash = StartupSplash(settings)
    splash.show()
    splash.set_status("Initializing settings...")

    app.setStyleSheet(build_stylesheet(settings))
    splash.set_status("Loading library data...")

    window = MainWindow()
    splash.set_status("Preparing interface...")
    window.apply_window_mode()
    splash.set_status("Ready")
    splash.close()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
