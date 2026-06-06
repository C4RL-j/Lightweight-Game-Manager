import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap


def resource_path(relative_path: str) -> Path:
    base_path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base_path / relative_path


def format_last_played(value: str) -> str:
    if not value:
        return ""

    try:
        played_at = datetime.fromisoformat(value)
    except ValueError:
        return value

    return played_at.strftime("%Y-%m-%d %I:%M %p")


def build_app_icon() -> QIcon:
    asset_icon = resource_path("assets/app_icon.png")
    if asset_icon.exists():
        return QIcon(str(asset_icon))

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#2377b9"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(8, 16, 48, 32, 10, 10)

    painter.setBrush(QColor("#f7f8fb"))
    painter.drawEllipse(17, 25, 8, 8)
    painter.drawEllipse(39, 25, 8, 8)
    painter.setPen(QColor("#f7f8fb"))
    painter.drawLine(28, 32, 36, 32)
    painter.drawLine(32, 28, 32, 36)
    painter.end()

    return QIcon(pixmap)
