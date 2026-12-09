import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from app_window import MainWindow
from storage import load_settings
from styles import accent_tokens, build_stylesheet, theme_tokens
from utils import build_app_icon


class StartupSplash(QWidget):
    def __init__(self, settings: dict) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(520, 180)

        theme = theme_tokens(settings)
        accent = accent_tokens(settings)

        panel = QFrame()
        panel.setObjectName("startupSplashPanel")
        panel.setStyleSheet(
            f"""
            #startupSplashPanel {{
                background: {theme["panel_bg"]};
                border: 1px solid {accent["main"]};
                border-radius: 16px;
            }}
            QLabel {{
                color: {theme["text"]};
                background: transparent;
            }}
            #startupSplashTitle {{
                color: {theme["text_strong"]};
                font-size: 19px;
                font-weight: 700;
            }}
            #startupSplashSubtitle {{
                color: {accent["main"]};
                font-size: 13px;
            }}
            #startupSplashStatus {{
                color: {theme["text_meta"]};
                font-size: 12px;
            }}
            #startupSplashPercent {{
                color: {accent["main"]};
                font-size: 12px;
                font-weight: 700;
            }}
            QProgressBar#startupSplashProgress {{
                background: {theme["gridline"]};
                border: none;
                border-radius: 3px;
                max-height: 6px;
            }}
            QProgressBar#startupSplashProgress::chunk {{
                background: {accent["main"]};
                border-radius: 3px;
            }}
            """
        )

        icon_label = QLabel()
        icon_label.setFixedSize(80, 80)
        source_pixmap = build_app_icon().pixmap(80, 80)
        rounded_pixmap = QPixmap(80, 80)
        rounded_pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded_pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip_path = QPainterPath()
        clip_path.addRoundedRect(0, 0, 80, 80, 18, 18)
        painter.setClipPath(clip_path)
        painter.drawPixmap(0, 0, source_pixmap)
        painter.end()
        icon_label.setPixmap(rounded_pixmap)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("Lightweight Game Manager")
        title.setObjectName("startupSplashTitle")
        subtitle = QLabel("Starting your local game library")
        subtitle.setObjectName("startupSplashSubtitle")

        self.status_label = QLabel("Initializing...")
        self.status_label.setObjectName("startupSplashStatus")
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("startupSplashPercent")
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.percent_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("startupSplashProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(5)
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        text_layout.addSpacing(8)
        text_layout.addLayout(status_row)
        text_layout.addWidget(self.progress_bar)

        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(24, 24, 24, 24)
        content_layout.setSpacing(20)
        content_layout.addWidget(icon_label)
        content_layout.addLayout(text_layout, 1)

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.addLayout(content_layout, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(panel)

        screen = QApplication.primaryScreen()
        if screen is not None:
            screen_geometry = screen.availableGeometry()
            self.move(screen_geometry.center() - self.rect().center())

    def set_status(self, message: str, percent: int) -> None:
        self.status_label.setText(message)
        self.progress_bar.setValue(percent)
        self.percent_label.setText(f"{percent}%")
        QApplication.processEvents()


def main() -> int:
    app = QApplication(sys.argv)
    app.setWindowIcon(build_app_icon())
    settings = load_settings()

    splash = StartupSplash(settings)
    splash.show()
    splash.set_status("Initializing settings...", 20)

    app.setStyleSheet(build_stylesheet(settings))
    splash.set_status("Loading library data...", 55)

    window = MainWindow()
    splash.set_status("Preparing interface...", 85)
    window.apply_window_mode()
    splash.set_status("Ready", 100)
    splash.close()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
