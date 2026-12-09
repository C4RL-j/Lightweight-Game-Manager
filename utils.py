import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QComboBox

if sys.platform == "win32":
    import winreg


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


def format_short_date(value: str) -> str:
    if not value:
        return ""

    try:
        date_value = datetime.fromisoformat(value)
    except ValueError:
        return value

    return date_value.strftime("%m/%d/%y")


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, remaining_seconds = divmod(remainder, 60)

    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{remaining_seconds}s"


RATING_VALUES = tuple(step / 2 for step in range(11))


def normalize_rating(rating: float) -> float:
    try:
        value = float(rating or 0)
    except (TypeError, ValueError):
        value = 0.0
    return round(max(0.0, min(5.0, value)) * 2) / 2


def rating_color(rating: float) -> str:
    value = normalize_rating(rating)
    if value >= 4.5:
        return "#4ade80"
    if value >= 3.5:
        return "#38bdf8"
    if value >= 2.5:
        return "#fbbf24"
    if value >= 1.5:
        return "#fb923c"
    if value >= 0.5:
        return "#f87171"
    return "#6e7f91"


def populate_rating_combo(combo: QComboBox, selected_rating: float = 0.0) -> None:
    combo.clear()
    combo.addItem("Unrated", 0.0)
    for value in RATING_VALUES[1:]:
        combo.addItem(f"{value:.1f}", value)
    combo.setCurrentIndex(combo.findData(normalize_rating(selected_rating)))


def rating_stars_text(rating: float) -> str:
    return format_rating_value(rating)


def format_rating_value(rating: float) -> str:
    rating = normalize_rating(rating)
    if rating <= 0:
        return "Not rated"
    return f"★ {rating:.1f}"


def system_theme_name() -> str:
    if sys.platform != "win32":
        return "Light"

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            apps_use_light_theme, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except OSError:
        return "Light"

    return "Light" if apps_use_light_theme else "Dark"


def build_app_icon() -> QIcon:
    logo_icon = resource_path("assets/logo/LGM.png")
    if logo_icon.exists():
        return QIcon(str(logo_icon))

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


def build_tracking_icon() -> QIcon:
    tracking_icon = resource_path("assets/logo/LGM tracking.png")
    if tracking_icon.exists():
        return QIcon(str(tracking_icon))

    return build_app_icon()


def tinted_icon(icon: QIcon, color: str, size: int = 18) -> QIcon:
    pixmap = icon.pixmap(size, size)
    if pixmap.isNull():
        return icon

    tinted = QPixmap(pixmap.size())
    tinted.fill(Qt.GlobalColor.transparent)

    painter = QPainter(tinted)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), QColor(color))
    painter.end()

    return QIcon(tinted)


def build_heart_icon(size: int = 18) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    scale = size / 24
    path = QPainterPath()
    path.moveTo(12 * scale, 21 * scale)
    path.cubicTo(8 * scale, 17.2 * scale, 3 * scale, 13.6 * scale, 3 * scale, 8.4 * scale)
    path.cubicTo(3 * scale, 5.2 * scale, 5.4 * scale, 3 * scale, 8.4 * scale, 3 * scale)
    path.cubicTo(10.1 * scale, 3 * scale, 11.3 * scale, 3.8 * scale, 12 * scale, 5 * scale)
    path.cubicTo(12.7 * scale, 3.8 * scale, 13.9 * scale, 3 * scale, 15.6 * scale, 3 * scale)
    path.cubicTo(18.6 * scale, 3 * scale, 21 * scale, 5.2 * scale, 21 * scale, 8.4 * scale)
    path.cubicTo(21 * scale, 13.6 * scale, 16 * scale, 17.2 * scale, 12 * scale, 21 * scale)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#020617"), max(3, int(3 * scale))))
    painter.setBrush(QColor("#ef4444"))
    painter.drawPath(path)
    painter.setPen(QPen(QColor("#7f1d1d"), max(1, int(1 * scale))))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.end()

    return QIcon(pixmap)


def build_gear_icon(size: int = 18) -> QIcon:
    asset_icon = resource_path("assets/gear.png")
    if asset_icon.exists():
        image = QImage(str(asset_icon)).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        image = image.convertToFormat(QImage.Format.Format_ARGB32)
        if not image.isNull():
            for y in range(image.height()):
                for x in range(image.width()):
                    color = QColor(image.pixelColor(x, y))
                    if color.red() > 238 and color.green() > 238 and color.blue() > 238:
                        color.setAlpha(0)
                        image.setPixelColor(x, y, color)

            return QIcon(QPixmap.fromImage(image))

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    scale = size / 24
    center = 12 * scale
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(center, center)

    painter.setPen(QPen(QColor("#ffffff"), max(2, int(2 * scale))))
    painter.setBrush(QColor("#64748b"))
    for index in range(8):
        painter.save()
        painter.rotate(index * 45)
        painter.drawRoundedRect(
            int(-2.1 * scale),
            int(-10.2 * scale),
            int(4.2 * scale),
            int(5.2 * scale),
            int(1.2 * scale),
            int(1.2 * scale),
        )
        painter.restore()

    painter.drawEllipse(
        int(-6.8 * scale),
        int(-6.8 * scale),
        int(13.6 * scale),
        int(13.6 * scale),
    )
    painter.setPen(QPen(QColor("#1f2937"), max(1, int(1 * scale))))
    painter.setBrush(QColor("#f8fafc"))
    painter.drawEllipse(
        int(-2.7 * scale),
        int(-2.7 * scale),
        int(5.4 * scale),
        int(5.4 * scale),
    )
    painter.end()

    return QIcon(pixmap)
