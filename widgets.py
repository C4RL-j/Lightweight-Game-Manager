import math
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QFileInfo, QPointF, Property, QEasingCurve, QPropertyAnimation, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFileIconProvider,
    QFrame,
    QGraphicsEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from models import (
    GAME_STATUS_COLORS,
    GAME_STATUS_EMOJI,
    Game,
)
from utils import (
    format_duration,
    format_rating_value,
    format_short_date,
    rating_color,
    rating_stars_text,
    resource_path,
)


CARD_SPACING = 26
CARD_INNER_MARGIN = 8
CARD_FRAME_EXTRA_WIDTH = CARD_INNER_MARGIN * 2

COVER_SIZES = {
    "Compact": (95, 130),
    "Small": (120, 165),
    "Medium": (150, 205),
    "Large": (180, 245),
}

ICON_PROVIDER = QFileIconProvider()
EMPTY_HELPER_TEXT = "Launch a game to start tracking"


def executable_icon(path: str, cached_icon_path: str = "") -> QIcon:
    if cached_icon_path and Path(cached_icon_path).is_file():
        return QIcon(cached_icon_path)
    if not path or not Path(path).exists():
        return QIcon()
    return ICON_PROVIDER.icon(QFileInfo(path))


class StatusBadgeLabel(QLabel):
    def __init__(
        self,
        status: str | None = None,
        parent: QWidget | None = None,
        fill_cell: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._selected = False
        if fill_cell:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.setFixedHeight(24)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_status(status)

    def set_status(self, status: str | None) -> None:
        if not status:
            self.setText("Status: -")
            self.setStyleSheet(
                "QLabel#statusBadge { background: transparent; border: none; "
                "color: #94a3b8; padding: 2px 0; font-size: 12px; font-weight: 600; }"
            )
            return

        status_color = QColor(GAME_STATUS_COLORS.get(status, "#475569"))
        self._status_background = (
            f"rgba({status_color.red()}, {status_color.green()}, {status_color.blue()}, 52)"
        )
        self.setText(f"{GAME_STATUS_EMOJI.get(status, '•')}  {status}")
        self.setToolTip(status)
        self.setStyleSheet(
            "QLabel#statusBadge { "
            f"background-color: {'transparent' if self._selected else self._status_background}; "
            "border: none; "
            f"color: {'#071018' if self._selected else '#f8fafc'}; "
            "border-radius: 0; padding: 0; font-size: 10px; font-weight: 700; }"
        )

    def set_selected(self, selected: bool) -> None:
        if self._selected == selected:
            return
        self._selected = selected
        self.set_status(self.toolTip())


def status_badge_cell(status: str, parent: QWidget | None = None) -> QWidget:
    return StatusBadgeLabel(status, parent, fill_cell=True)


def draw_empty_state(painter: QPainter, rect: QRect, title: str, helper: str = EMPTY_HELPER_TEXT) -> None:
    muted = painter.pen().color()
    title_font = QFont(painter.font())
    title_font.setBold(True)
    helper_font = QFont(painter.font())
    helper_font.setPointSize(max(8, helper_font.pointSize() - 1))

    title_rect = rect.adjusted(8, -14, -8, 0)
    helper_rect = rect.adjusted(8, 18, -8, 0)

    painter.setFont(title_font)
    painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, title)
    painter.setFont(helper_font)
    helper_color = QColor(muted)
    helper_color.setAlpha(180)
    painter.setPen(helper_color)
    painter.drawText(helper_rect, Qt.AlignmentFlag.AlignCenter, helper)


class PlaytimeBarChart(QWidget):
    bar_clicked = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.data: list[tuple[str, int, str]] = []
        self.bar_regions: list[tuple[QRectF, int]] = []
        self.display_limit: int | None = 5
        self.accent_color = "#2377b9"
        self.text_color = "#172033"
        self.muted_color = "#667085"
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: list[tuple[str, int, str]]) -> None:
        rows = [(title, seconds, executable) for title, seconds, executable in data if seconds > 0]
        self.data = rows if self.display_limit is None else rows[: self.display_limit]
        self.setMinimumHeight(max(260, (len(self.data) * 54) + 32))
        self.update()

    def set_display_limit(self, limit: int | None) -> None:
        self.display_limit = limit
        self.update()

    def set_accent_color(self, color: str) -> None:
        self.accent_color = color
        self.update()

    def set_text_colors(self, text_color: str, muted_color: str) -> None:
        self.text_color = text_color
        self.muted_color = muted_color
        self.update()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        for rect, index in self.bar_regions:
            if rect.contains(point) and 0 <= index < len(self.data):
                title, seconds, _executable = self.data[index]
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"{title}: {format_duration(seconds)}\nClick to view playtime details",
                    self,
                )
                return
        QToolTip.hideText()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            for rect, index in self.bar_regions:
                if rect.contains(point):
                    self.bar_clicked.emit(index)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.bar_regions = []

        chart_rect = self.rect().adjusted(18, 16, -18, -16)
        text_color = QColor(self.text_color)
        muted_color = QColor(self.muted_color)

        if not self.data:
            painter.setPen(muted_color)
            draw_empty_state(painter, chart_rect, "No playtime data yet")
            return

        max_seconds = max(seconds for _title, seconds, _executable in self.data)
        label_width = min(260, max(145, chart_rect.width() // 3))
        bar_x = chart_rect.left() + label_width + 14
        bar_width = max(40, chart_rect.width() - label_width - 80)
        row_height = chart_rect.height() / len(self.data)
        metrics = QFontMetrics(self.font())

        accent = QColor(self.accent_color)
        bar_background = QColor(accent)
        bar_background.setAlpha(38)

        icon_size = 20
        icon_gap = 8
        rank_width = 28

        for index, (title, seconds, executable) in enumerate(self.data):
            row_top = chart_rect.top() + (index * row_height)
            row_center = row_top + (row_height / 2)
            row_rect = QRectF(chart_rect.left(), row_top, chart_rect.width(), row_height)
            self.bar_regions.append((row_rect, index))
            bar_height = min(24, max(14, row_height * 0.42))
            bar_rect = QRectF(
                bar_x,
                row_center - (bar_height / 2),
                bar_width,
                bar_height,
            )
            fill_width = max(8, bar_width * (seconds / max_seconds))
            fill_rect = QRectF(bar_rect.x(), bar_rect.y(), fill_width, bar_rect.height())

            rank_rect = QRect(
                chart_rect.left(),
                int(row_center - 12),
                rank_width,
                24,
            )
            rank_font = QFont(self.font())
            rank_font.setBold(True)
            painter.setFont(rank_font)
            painter.setPen(accent)
            painter.drawText(
                rank_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"#{index + 1}",
            )
            painter.setFont(self.font())

            icon_x = chart_rect.left() + rank_width + 4
            icon = executable_icon(executable)
            icon_rect = QRect(
                icon_x,
                int(row_center - (icon_size / 2)),
                icon_size,
                icon_size,
            )
            if not icon.isNull():
                icon.paint(painter, icon_rect)
            else:
                fallback_bg = QColor(accent)
                fallback_bg.setAlpha(34)
                painter.setPen(QPen(accent, 1))
                painter.setBrush(fallback_bg)
                painter.drawRoundedRect(icon_rect, 4, 4)
                fallback_font = QFont(self.font())
                fallback_font.setBold(True)
                painter.setFont(fallback_font)
                painter.setPen(accent)
                painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, "?")
                painter.setFont(self.font())

            title_x = icon_x + icon_size + icon_gap
            title_rect = QRect(
                title_x,
                int(row_center - 12),
                label_width - rank_width - icon_size - icon_gap - 4,
                24,
            )
            title_width = max(30, title_rect.width())
            title_rect.setWidth(title_width)
            painter.setPen(text_color)
            painter.drawText(
                title_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                metrics.elidedText(title, Qt.TextElideMode.ElideRight, title_width),
            )

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bar_background)
            painter.drawRoundedRect(bar_rect, 6, 6)
            painter.setBrush(accent)
            painter.drawRoundedRect(fill_rect, 6, 6)

            duration_rect = QRect(
                int(bar_x + bar_width + 10),
                int(row_center - 12),
                68,
                24,
            )
            painter.setPen(muted_color)
            painter.drawText(
                duration_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                format_duration(seconds),
            )


class DonutChart(QWidget):
    label_clicked = Signal(str)
    center_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.data: list[tuple[str, int, str]] = []
        self.center_title = "Total"
        self.center_value = "0"
        self.text_color = "#172033"
        self.muted_color = "#667085"
        self.background_color = "#ffffff"
        self.segment_separator_color: str | None = None
        self.segment_separator_width = 2.0
        self.hovered_segment_label: str | None = None
        self.empty_message = "No data yet"
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: list[tuple[str, int, str]], center_title: str = "Total") -> None:
        self.data = [(label, value, color) for label, value, color in data if value > 0]
        if self.hovered_segment_label not in {label for label, _value, _color in self.data}:
            self.hovered_segment_label = None
        self.center_title = center_title
        self.center_value = str(sum(value for _label, value, _color in self.data))
        self.update()

    def set_empty_message(self, message: str) -> None:
        self.empty_message = message
        self.update()

    def donut_rect_and_hole_size(self) -> tuple[QRectF, float] | None:
        chart_rect = self.rect().adjusted(18, 14, -18, -14)
        if chart_rect.width() <= 0 or chart_rect.height() <= 0:
            return None

        size = max(90, min(chart_rect.width(), chart_rect.height()) - 6)
        donut_rect = QRectF(
            chart_rect.center().x() - (size / 2),
            chart_rect.center().y() - (size / 2),
            size,
            size,
        )
        return donut_rect, size * 0.54

    def segment_at_point(self, point) -> tuple[str, int] | None:
        geometry = self.donut_rect_and_hole_size()
        if not self.data or geometry is None:
            return None

        donut_rect, hole_size = geometry
        dx = point.x() - donut_rect.center().x()
        dy = point.y() - donut_rect.center().y()
        distance = math.hypot(dx, dy)
        if distance > donut_rect.width() / 2 or distance < hole_size / 2:
            return None

        angle = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
        total = sum(value for _label, value, _color in self.data)
        cursor_angle = 0.0
        for label, value, _color in self.data:
            span = 360 * (value / total)
            if cursor_angle <= angle < cursor_angle + span:
                return label, value
            cursor_angle += span

        return None

    def center_at_point(self, point) -> bool:
        geometry = self.donut_rect_and_hole_size()
        if not self.data or geometry is None:
            return False

        donut_rect, hole_size = geometry
        dx = point.x() - donut_rect.center().x()
        dy = point.y() - donut_rect.center().y()
        return math.hypot(dx, dy) <= hole_size / 2

    def mouseMoveEvent(self, event) -> None:
        if self.center_at_point(event.position()):
            self.set_hovered_segment(None)
            value_text = f"{self.center_value} game{'s' if self.center_value != '1' else ''}"
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"View all {value_text}",
                self,
            )
            return

        segment = self.segment_at_point(event.position())
        if segment is None:
            self.set_hovered_segment(None)
            QToolTip.hideText()
            return

        label, value = segment
        self.set_hovered_segment(label)
        total = sum(segment_value for _label, segment_value, _color in self.data)
        share = (value / total * 100) if total else 0
        value_text = f"{value} game{'s' if value != 1 else ''}" if self.center_title == "Games" else format_duration(value)
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f"{label}: {value_text} ({share:.0f}%)\nClick to view details",
            self,
        )

    def leaveEvent(self, event) -> None:
        self.set_hovered_segment(None)
        QToolTip.hideText()
        super().leaveEvent(event)

    def set_hovered_segment(self, label: str | None) -> None:
        if self.hovered_segment_label == label:
            return
        self.hovered_segment_label = label
        self.update()

    def mousePressEvent(self, event) -> None:
        if self.center_at_point(event.position()):
            self.center_clicked.emit()
            event.accept()
            return

        segment = self.segment_at_point(event.position())
        if segment is None:
            super().mousePressEvent(event)
            return

        label, _value = segment
        self.label_clicked.emit(label)
        event.accept()

    def set_text_colors(self, text_color: str, muted_color: str, background_color: str | None = None) -> None:
        self.text_color = text_color
        self.muted_color = muted_color
        if background_color is not None:
            self.background_color = background_color
        self.update()

    def set_segment_separator_color(self, color: str | None, width: float = 2.0) -> None:
        self.segment_separator_color = color
        self.segment_separator_width = max(1.0, width)
        self.update()

    def fitted_center_font(self, text: str, rect: QRectF, bold: bool, preferred_size: int, minimum_size: int) -> QFont:
        font = QFont(self.font())
        font.setBold(bold)
        available_width = max(20, int(rect.width()) - 10)
        for point_size in range(preferred_size, minimum_size - 1, -1):
            font.setPointSize(point_size)
            if QFontMetrics(font).horizontalAdvance(text) <= available_width:
                return font

        font.setPointSize(minimum_size)
        return font

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        chart_rect = self.rect().adjusted(18, 14, -18, -14)
        text_color = QColor(self.text_color)
        muted_color = QColor(self.muted_color)

        if not self.data:
            painter.setPen(muted_color)
            draw_empty_state(painter, chart_rect, self.empty_message)
            return

        geometry = self.donut_rect_and_hole_size()
        if geometry is None:
            return
        donut_rect, hole_size = geometry
        total = sum(value for _label, value, _color in self.data)
        start_angle = 90 * 16

        boundary_angles: list[float] = []
        cumulative_angle = 0.0
        for index, (_label, value, color) in enumerate(self.data):
            span_angle = int(-360 * 16 * (value / total))
            painter.setBrush(QColor(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPie(donut_rect, start_angle, span_angle)
            start_angle += span_angle
            cumulative_angle += -span_angle / 16
            if index < len(self.data) - 1:
                boundary_angles.append(cumulative_angle)

        if self.segment_separator_color and boundary_angles:
            separator_pen = QPen(QColor(self.segment_separator_color), self.segment_separator_width)
            painter.setPen(separator_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            center = donut_rect.center()
            outer_radius = donut_rect.width() / 2
            inner_radius = hole_size / 2
            for angle in boundary_angles:
                radians = math.radians(angle - 90)
                direction_x = math.cos(radians)
                direction_y = math.sin(radians)
                inner_point = QPointF(
                    center.x() + direction_x * inner_radius,
                    center.y() + direction_y * inner_radius,
                )
                outer_point = QPointF(
                    center.x() + direction_x * outer_radius,
                    center.y() + direction_y * outer_radius,
                )
                painter.drawLine(inner_point, outer_point)

        if self.hovered_segment_label is not None:
            cumulative_angle = 0.0
            for label, value, _color in self.data:
                span_angle = 360 * (value / total)
                if label == self.hovered_segment_label:
                    center = donut_rect.center()
                    outer_radius = donut_rect.width() / 2
                    inner_radius = hole_size / 2
                    inner_rect = QRectF(
                        center.x() - inner_radius,
                        center.y() - inner_radius,
                        inner_radius * 2,
                        inner_radius * 2,
                    )
                    start_radians = math.radians(cumulative_angle - 90)
                    end_radians = math.radians(cumulative_angle + span_angle - 90)
                    path = QPainterPath()
                    path.moveTo(
                        center.x() + math.cos(start_radians) * outer_radius,
                        center.y() + math.sin(start_radians) * outer_radius,
                    )
                    path.arcTo(donut_rect, 90 - cumulative_angle, -span_angle)
                    path.lineTo(
                        center.x() + math.cos(end_radians) * inner_radius,
                        center.y() + math.sin(end_radians) * inner_radius,
                    )
                    path.arcTo(inner_rect, 90 - (cumulative_angle + span_angle), span_angle)
                    path.closeSubpath()
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor("#ffffff"), 2.0))
                    painter.drawPath(path)
                    break
                cumulative_angle += span_angle

        hole_rect = QRectF(
            donut_rect.center().x() - (hole_size / 2),
            donut_rect.center().y() - (hole_size / 2),
            hole_size,
            hole_size,
        )
        painter.setBrush(QColor(self.background_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(hole_rect)

        value_rect = hole_rect.adjusted(4, -10, -4, 0)
        title_rect = hole_rect.adjusted(4, 24, -4, 0)
        value_font = self.fitted_center_font(
            self.center_value,
            value_rect,
            True,
            max(12, self.font().pointSize() + 5),
            8,
        )
        painter.setFont(value_font)
        painter.setPen(text_color)
        painter.drawText(value_rect, Qt.AlignmentFlag.AlignCenter, self.center_value)

        title_font = self.fitted_center_font(
            self.center_title,
            title_rect,
            False,
            max(8, self.font().pointSize() - 1),
            7,
        )
        painter.setFont(title_font)
        painter.setPen(muted_color)
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, self.center_title)


class LineChart(QWidget):
    point_clicked = Signal(str, int)

    def __init__(self) -> None:
        super().__init__()
        self.data: list[tuple[str, int]] = []
        self.point_positions: list[tuple[float, float, str, int]] = []
        self.accent_color = "#2377b9"
        self.text_color = "#172033"
        self.muted_color = "#667085"
        self.grid_color = "#eef1f5"
        self.empty_message = "No playtime data yet"
        self.daily_mode = False
        self.daily_month_label = ""
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: list[tuple[str, int]]) -> None:
        self.data = data
        self.update()

    def set_daily_mode(self, enabled: bool, month_label: str = "") -> None:
        self.daily_mode = enabled
        self.daily_month_label = month_label
        self.update()

    def set_empty_message(self, message: str) -> None:
        self.empty_message = message
        self.update()

    def set_colors(
        self,
        accent_color: str,
        text_color: str,
        muted_color: str,
        grid_color: str,
    ) -> None:
        self.accent_color = accent_color
        self.text_color = text_color
        self.muted_color = muted_color
        self.grid_color = grid_color
        self.update()

    def nice_time_scale(self, max_seconds: int) -> int:
        steps = (60, 5 * 60, 15 * 60, 30 * 60, 60 * 60, 2 * 3600, 4 * 3600, 8 * 3600, 12 * 3600, 24 * 3600)
        for step in steps:
            if max_seconds <= step:
                return step
        hours = math.ceil(max_seconds / 3600)
        return math.ceil(hours / 6) * 6 * 3600

    @staticmethod
    def axis_time_label(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds}s"
        if seconds < 3600:
            minutes, remainder = divmod(seconds, 60)
            return f"{minutes}m" if not remainder else f"{minutes}m {remainder}s"
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds_remainder = divmod(remainder, 60)
        if seconds_remainder:
            return f"{hours}h {minutes}m {seconds_remainder}s"
        return f"{hours}h" if not minutes else f"{hours}h {minutes}m"

    def mouseMoveEvent(self, event) -> None:
        for x, y, label, seconds in self.point_positions:
            if abs(event.position().x() - x) <= 14 and abs(event.position().y() - y) <= 14:
                if self.daily_mode and str(label).isdigit():
                    hover_label = f"Day {label}"
                elif self.daily_mode:
                    try:
                        hover_label = datetime.strptime(label, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
                    except ValueError:
                        hover_label = label
                else:
                    hover_label = label
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"{hover_label}: {format_duration(seconds)}\nClick to view sessions",
                    self,
                )
                return
        QToolTip.hideText()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            for x, y, label, seconds in self.point_positions:
                if abs(point.x() - x) <= 18 and abs(point.y() - y) <= 18:
                    self.point_clicked.emit(label, seconds)
                    return
            if self.point_positions:
                nearest = min(self.point_positions, key=lambda item: abs(point.x() - item[0]))
                x, _y, label, seconds = nearest
                if abs(point.x() - x) <= 22:
                    self.point_clicked.emit(label, seconds)
                    return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        chart_rect = self.rect().adjusted(54, 18, -18, -54)
        text_color = QColor(self.text_color)
        muted_color = QColor(self.muted_color)
        grid_color = QColor(self.grid_color)
        accent_color = QColor(self.accent_color)
        self.point_positions = []

        if not self.data:
            painter.setPen(muted_color)
            draw_empty_state(painter, self.rect(), self.empty_message)
            return

        max_seconds = max(seconds for _label, seconds in self.data)
        if max_seconds <= 0:
            painter.setPen(muted_color)
            draw_empty_state(painter, self.rect(), self.empty_message)
            return

        scale_seconds = self.nice_time_scale(max_seconds)
        steps = 4
        metrics = QFontMetrics(self.font())

        grid_pen = QPen(grid_color, 1, Qt.PenStyle.DashLine)
        painter.setPen(grid_pen)
        for step in range(steps + 1):
            y = chart_rect.bottom() - (chart_rect.height() * step / steps)
            painter.drawLine(chart_rect.left(), int(y), chart_rect.right(), int(y))

            label = self.axis_time_label(int(scale_seconds * step / steps))
            painter.setPen(muted_color)
            painter.drawText(
                QRect(4, int(y - 9), chart_rect.left() - 10, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                label,
            )
            painter.setPen(grid_pen)

        point_count = len(self.data)
        gap = chart_rect.width() / max(1, point_count - 1)
        points: list[tuple[float, float]] = []
        for index, (label, seconds) in enumerate(self.data):
            x = chart_rect.left() + (gap * index)
            y = chart_rect.bottom() - (chart_rect.height() * min(seconds, scale_seconds) / scale_seconds)
            points.append((x, y))
            if seconds > 0:
                self.point_positions.append((x, y, label, seconds))

        fill_color = QColor(accent_color)
        fill_color.setAlpha(34)
        if len(points) > 1:
            path_points = [*points, (points[-1][0], chart_rect.bottom()), (points[0][0], chart_rect.bottom())]
            polygon = [QRectF(x, y, 0, 0).center() for x, y in path_points]
            painter.setBrush(fill_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(polygon)

        if self.daily_mode:
            for index, ((_label, seconds), (x, y)) in enumerate(zip(self.data, points)):
                if seconds <= 0:
                    continue
                bar_color = QColor(accent_color)
                bar_color.setAlpha(85)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bar_color)
                painter.drawRoundedRect(QRectF(x - 5, y, 10, chart_rect.bottom() - y), 3, 3)

        line_path = QPainterPath(QPointF(*points[0]))
        for index in range(1, len(points)):
            x1, y1 = points[index - 1]
            x2, y2 = points[index]
            mid_x = (x1 + x2) / 2
            line_path.cubicTo(mid_x, y1, mid_x, y2, x2, y2)
        painter.setPen(QPen(accent_color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line_path)

        if self.daily_mode:
            label_indices = {0, len(self.data) - 1}
            if all(str(label).isdigit() for label, _seconds in self.data):
                label_indices.update(index for index, (label, _seconds) in enumerate(self.data)
                                     if int(label) in {1, 7, 14, 21, 28})
            else:
                label_step = max(1, math.ceil(len(self.data) / 6))
                label_indices.update(range(0, len(self.data), label_step))
            label_indices.update(index for index, (_label, seconds) in enumerate(self.data) if seconds > 0)
        else:
            label_indices = set(range(0, len(self.data), max(1, math.ceil(len(self.data) / 6))))
            label_indices.update({0, len(self.data) - 1})
        if self.daily_mode and len(label_indices) > 1:
            anchor_indices = {0, len(self.data) - 1}
            if all(str(label).isdigit() for label, _seconds in self.data):
                anchor_indices.update(
                    index for index, (label, _seconds) in enumerate(self.data)
                    if int(label) in {1, 7, 14, 21, 28}
                )
            else:
                anchor_indices.update(range(0, len(self.data), max(1, math.ceil(len(self.data) / 6))))
            kept_indices = set(anchor_indices)
            spacing = 22 if all(str(label).isdigit() for label, _seconds in self.data) else 54
            for index in sorted(label_indices - anchor_indices):
                x = points[index][0]
                if all(abs(x - points[kept][0]) >= spacing for kept in kept_indices):
                    kept_indices.add(index)
            label_indices = kept_indices
        for index, ((label, seconds), (x, y)) in enumerate(zip(self.data, points)):
            if seconds > 0:
                painter.setBrush(accent_color)
                painter.setPen(QPen(QColor(self.text_color), 1.5))
                painter.drawEllipse(QRectF(x - 4, y - 4, 8, 8))
            if index not in label_indices:
                continue
            painter.setPen(muted_color)
            if self.daily_mode and str(label).isdigit():
                day = int(label)
                if day == 1 or day == len(self.data) or day in {7, 14, 21, 28}:
                    label_text = f"{self.daily_month_label} {day}" if self.daily_month_label else str(day)
                else:
                    label_text = str(day)
            elif self.daily_mode:
                try:
                    label_text = datetime.strptime(label, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
                except ValueError:
                    label_text = str(label)
            else:
                label_text = str(label)
            label_text = metrics.elidedText(label_text, Qt.TextElideMode.ElideRight, 52)
            painter.drawText(
                QRect(int(x - 28), chart_rect.bottom() + 8, 56, 18),
                Qt.AlignmentFlag.AlignCenter,
                label_text,
            )

        total_seconds = sum(seconds for _label, seconds in self.data)
        peak_label, peak_seconds = max(self.data, key=lambda item: item[1])
        if self.daily_mode and str(peak_label).isdigit():
            peak_label = f"Day {peak_label}"
        elif self.daily_mode:
            try:
                peak_label = datetime.strptime(peak_label, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
            except ValueError:
                pass
        painter.setPen(text_color)
        painter.drawText(
            QRect(chart_rect.left(), self.rect().bottom() - 24, chart_rect.width(), 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"Total: {format_duration(total_seconds)}   •   Peak: {peak_label} ({format_duration(peak_seconds)})",
        )

class WeeklyActivityHeatmap(QWidget):
    cell_clicked = Signal(int, int)
    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    BLOCKS = [
        ("12-4", "AM", "12 AM-4 AM"),
        ("4-8", "AM", "4 AM-8 AM"),
        ("8 AM-12", "PM", "8 AM-12 PM"),
        ("12-4", "PM", "12 PM-4 PM"),
        ("4-8", "PM", "4 PM-8 PM"),
        ("8 PM-12", "AM", "8 PM-12 AM"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.data: dict[tuple[int, int], int] = {}
        self.day_labels = self.DAYS[:]
        self.highlight_day_index: int | None = None
        self.highlight_block_index: int | None = None
        self.cell_tooltips: list[tuple[QRectF, str]] = []
        self.cell_regions: list[tuple[QRectF, int, int]] = []
        self.accent_color = "#2377b9"
        self.text_color = "#172033"
        self.muted_color = "#667085"
        self.grid_color = "#eef1f5"
        self.setMinimumHeight(290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: dict[tuple[int, int], int]) -> None:
        self.data = data
        self.update()

    def set_week_context(
        self,
        day_labels: list[str],
        highlight_day_index: int | None = None,
        highlight_block_index: int | None = None,
    ) -> None:
        self.day_labels = day_labels
        self.highlight_day_index = highlight_day_index
        self.highlight_block_index = highlight_block_index
        self.update()

    def set_colors(
        self,
        accent_color: str,
        text_color: str,
        muted_color: str,
        grid_color: str,
    ) -> None:
        self.accent_color = accent_color
        self.text_color = text_color
        self.muted_color = muted_color
        self.grid_color = grid_color
        self.update()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        for rect, tooltip in self.cell_tooltips:
            if rect.contains(point):
                QToolTip.showText(event.globalPosition().toPoint(), tooltip, self)
                return
        QToolTip.hideText()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            for rect, row, column in self.cell_regions:
                if rect.contains(point):
                    self.cell_clicked.emit(row, column)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.cell_tooltips = []
        self.cell_regions = []

        text_color = QColor(self.text_color)
        muted_color = QColor(self.muted_color)
        grid_color = QColor(self.grid_color)
        accent = QColor(self.accent_color)
        chart_rect = self.rect().adjusted(96, 44, -18, -34)

        if chart_rect.width() <= 0 or chart_rect.height() <= 0:
            return

        cell_gap = 6
        cell_width = (chart_rect.width() - (cell_gap * (len(self.BLOCKS) - 1))) / len(self.BLOCKS)
        cell_height = (chart_rect.height() - (cell_gap * (len(self.DAYS) - 1))) / len(self.DAYS)
        max_seconds = max(self.data.values(), default=0)

        label_font = QFont(self.font())
        label_font.setPointSize(max(8, self.font().pointSize() - 1))
        painter.setFont(label_font)
        painter.setPen(muted_color)
        for column, (time_label, meridiem_label, _tooltip_label) in enumerate(self.BLOCKS):
            x = chart_rect.left() + column * (cell_width + cell_gap)
            header_rect = QRect(int(x), 4, int(cell_width), 36)
            painter.drawText(
                header_rect.adjusted(0, 0, 0, -14),
                Qt.AlignmentFlag.AlignCenter,
                time_label,
            )
            painter.drawText(
                header_rect.adjusted(0, 15, 0, 0),
                Qt.AlignmentFlag.AlignCenter,
                meridiem_label,
            )

        for row, day in enumerate(self.day_labels):
            y = chart_rect.top() + row * (cell_height + cell_gap)
            painter.setFont(label_font)
            is_today_row = row == self.highlight_day_index
            day_font = QFont(label_font)
            day_font.setBold(is_today_row)
            painter.setFont(day_font)
            painter.setPen(accent if is_today_row else muted_color)
            painter.drawText(
                QRect(0, int(y + (cell_height / 2) - 17), chart_rect.left() - 12, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                day.split("\n", 1)[0],
            )
            if "\n" in day:
                painter.setPen(accent if is_today_row else muted_color)
                painter.drawText(
                    QRect(0, int(y + (cell_height / 2) + 1), chart_rect.left() - 12, 16),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    day.split("\n", 1)[1],
                )

            for column, (_time_label, _meridiem_label, tooltip_label) in enumerate(self.BLOCKS):
                seconds = self.data.get((row, column), 0)
                intensity = seconds / max_seconds if max_seconds else 0
                cell_color = QColor(accent if seconds else grid_color)
                if seconds:
                    cell_color.setAlpha(58 + int(197 * intensity))
                else:
                    cell_color.setAlpha(90)

                x = chart_rect.left() + column * (cell_width + cell_gap)
                rect = QRectF(x, y, cell_width, cell_height)
                is_current_block = is_today_row and column == self.highlight_block_index
                painter.setPen(QPen(accent, 2) if is_current_block else Qt.PenStyle.NoPen)
                painter.setBrush(cell_color)
                painter.drawRoundedRect(rect, 5, 5)

                tooltip = (
                    f"{day}, {tooltip_label}: {format_duration(seconds) if seconds else '0s'}\n"
                    "Click to view sessions"
                )
                self.cell_tooltips.append((rect, tooltip))
                self.cell_regions.append((rect, row, column))

        total_seconds = sum(self.data.values())
        painter.setFont(self.font())
        painter.setPen(text_color)
        painter.drawText(
            QRect(chart_rect.left(), self.rect().bottom() - 24, chart_rect.width(), 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"Weekly activity total: {format_duration(total_seconds)}",
        )


class MonthlyActivityHeatmap(QWidget):
    cell_clicked = Signal(int)
    DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def __init__(self) -> None:
        super().__init__()
        self.data: dict[int, int] = {}
        self.month_start = None
        self.highlight_day: int | None = None
        self.cell_tooltips: list[tuple[QRectF, str]] = []
        self.cell_regions: list[tuple[QRectF, int]] = []
        self.accent_color = "#2377b9"
        self.text_color = "#172033"
        self.muted_color = "#667085"
        self.grid_color = "#eef1f5"
        self.setMinimumHeight(290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: dict[int, int]) -> None:
        self.data = data
        self.update()

    def set_month_context(self, month_start, highlight_day: int | None = None) -> None:
        self.month_start = month_start
        self.highlight_day = highlight_day
        self.update()

    def set_colors(
        self,
        accent_color: str,
        text_color: str,
        muted_color: str,
        grid_color: str,
    ) -> None:
        self.accent_color = accent_color
        self.text_color = text_color
        self.muted_color = muted_color
        self.grid_color = grid_color
        self.update()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        for rect, tooltip in self.cell_tooltips:
            if rect.contains(point):
                QToolTip.showText(event.globalPosition().toPoint(), tooltip, self)
                return
        QToolTip.hideText()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            for rect, day in self.cell_regions:
                if rect.contains(point):
                    self.cell_clicked.emit(day)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        QToolTip.hideText()
        super().leaveEvent(event)

    def days_in_month(self) -> int:
        if self.month_start is None:
            return 0
        if self.month_start.month == 12:
            next_month = self.month_start.replace(year=self.month_start.year + 1, month=1)
        else:
            next_month = self.month_start.replace(month=self.month_start.month + 1)
        return (next_month - self.month_start).days

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.cell_tooltips = []
        self.cell_regions = []

        text_color = QColor(self.text_color)
        muted_color = QColor(self.muted_color)
        grid_color = QColor(self.grid_color)
        accent = QColor(self.accent_color)
        chart_rect = self.rect().adjusted(18, 42, -18, -34)

        if self.month_start is None or chart_rect.width() <= 0 or chart_rect.height() <= 0:
            painter.setPen(muted_color)
            draw_empty_state(painter, self.rect(), "No monthly activity yet")
            return

        cell_gap = 6
        columns = 7
        rows = 6
        cell_width = (chart_rect.width() - (cell_gap * (columns - 1))) / columns
        cell_height = (chart_rect.height() - (cell_gap * (rows - 1))) / rows
        max_seconds = max(self.data.values(), default=0)

        label_font = QFont(self.font())
        label_font.setPointSize(max(8, self.font().pointSize() - 1))
        painter.setFont(label_font)
        painter.setPen(muted_color)
        for column, day_name in enumerate(self.DAYS):
            x = chart_rect.left() + column * (cell_width + cell_gap)
            painter.drawText(
                QRect(int(x), 8, int(cell_width), 20),
                Qt.AlignmentFlag.AlignCenter,
                day_name,
            )

        days_in_month = self.days_in_month()
        first_column = self.month_start.weekday()
        for day in range(1, days_in_month + 1):
            position = first_column + day - 1
            row = position // columns
            column = position % columns
            x = chart_rect.left() + column * (cell_width + cell_gap)
            y = chart_rect.top() + row * (cell_height + cell_gap)
            seconds = self.data.get(day, 0)
            intensity = seconds / max_seconds if max_seconds else 0
            cell_color = QColor(accent if seconds else grid_color)
            if seconds:
                cell_color.setAlpha(58 + int(197 * intensity))
            else:
                cell_color.setAlpha(90)

            rect = QRectF(x, y, cell_width, cell_height)
            painter.setPen(QPen(accent, 2) if day == self.highlight_day else Qt.PenStyle.NoPen)
            painter.setBrush(cell_color)
            painter.drawRoundedRect(rect, 5, 5)

            day_font = QFont(label_font)
            day_font.setBold(day == self.highlight_day)
            painter.setFont(day_font)
            painter.setPen(text_color if seconds else muted_color)
            painter.drawText(rect.adjusted(6, 4, -6, -4), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, str(day))

            tooltip_date = self.month_start.replace(day=day).strftime("%b %d, %Y")
            tooltip = (
                f"{tooltip_date}: {format_duration(seconds) if seconds else '0s'}\n"
                "Click to view sessions"
            )
            self.cell_tooltips.append((rect, tooltip))
            self.cell_regions.append((rect, day))

        total_seconds = sum(self.data.values())
        painter.setFont(self.font())
        painter.setPen(text_color)
        painter.drawText(
            QRect(chart_rect.left(), self.rect().bottom() - 24, chart_rect.width(), 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"Monthly activity total: {format_duration(total_seconds)}",
        )


class CardScaleEffect(QGraphicsEffect):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scale = 1.0

    def boundingRectFor(self, rect: QRectF) -> QRectF:
        extra_x = rect.width() * (self._scale - 1.0) / 2
        extra_y = rect.height() * (self._scale - 1.0) / 2
        return rect.adjusted(-extra_x, -extra_y, extra_x, extra_y)

    def draw(self, painter: QPainter) -> None:
        source_rect = self.sourceBoundingRect(Qt.CoordinateSystem.LogicalCoordinates)
        pixmap = self.sourcePixmap(
            Qt.CoordinateSystem.LogicalCoordinates,
            mode=QGraphicsEffect.PixmapPadMode.NoPad,
        )
        if pixmap.isNull():
            self.drawSource(painter)
            return

        center = source_rect.center()
        painter.save()
        painter.translate(center)
        painter.scale(self._scale, self._scale)
        painter.translate(-center)
        painter.drawPixmap(source_rect.topLeft(), pixmap)
        painter.restore()

    def get_scale(self) -> float:
        return self._scale

    def set_scale(self, value: float) -> None:
        value = max(1.0, min(1.04, value))
        if self._scale == value:
            return
        self._scale = value
        self.updateBoundingRect()

    scale = Property(float, get_scale, set_scale)


class GameCard(QFrame):
    clicked = Signal(object)
    double_clicked = Signal(object)
    context_requested = Signal(object, object)
    cover_width = COVER_SIZES["Medium"][0]
    cover_height = COVER_SIZES["Medium"][1]
    show_titles = True
    show_ratings = False
    animations_enabled = True
    hover_scale_enabled = True
    hover_outline_enabled = True

    @classmethod
    def set_cover_size(cls, size_name: str) -> None:
        cls.cover_width, cls.cover_height = COVER_SIZES.get(size_name, COVER_SIZES["Medium"])

    @classmethod
    def set_show_titles(cls, show_titles: bool) -> None:
        cls.show_titles = show_titles

    @classmethod
    def set_show_ratings(cls, show_ratings: bool) -> None:
        cls.show_ratings = show_ratings

    @classmethod
    def card_width(cls) -> int:
        return cls.cover_width + CARD_FRAME_EXTRA_WIDTH

    def __init__(self, game: Game) -> None:
        super().__init__()
        self.game = game
        self._hover_progress = 0.0
        self._is_hovered = False
        self._scale_effect: CardScaleEffect | None = None
        self._scale_animation: QPropertyAnimation | None = None
        self.hover_animation = QPropertyAnimation(self, b"hoverProgress", self)
        self.hover_animation.setDuration(180)
        self.hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setObjectName("gameCard")
        self.setFixedWidth(self.card_width())
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.cover = self.build_cover(game)
        self.has_cover_image = not bool(self.cover.property("placeholder"))
        self.title_label = QLabel(game.title)
        self.title_label.setObjectName("gameTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setWordWrap(True)
        self.title_label.setFixedWidth(self.cover_width)
        self.title_label.setVisible(self.show_titles)
        self.rating_label = QLabel(rating_stars_text(game.rating))
        self.rating_label.setObjectName("gameRating")
        self.rating_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rating_label.setFixedWidth(self.cover_width)
        self.rating_label.setVisible(self.show_ratings)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(CARD_INNER_MARGIN, CARD_INNER_MARGIN, CARD_INNER_MARGIN, CARD_INNER_MARGIN)
        layout.setSpacing(6 if self.show_titles or self.show_ratings else 0)
        layout.addWidget(self.cover)
        layout.addWidget(self.title_label)
        layout.addWidget(self.rating_label)

    def enterEvent(self, event) -> None:
        self._is_hovered = True
        if self.hover_outline_enabled:
            self.animate_hover(1.0)
        if self.hover_scale_enabled:
            self.animate_card_scale(1.07)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._is_hovered = False
        if self.hover_outline_enabled:
            self.animate_hover(0.0)
        if self.hover_scale_enabled:
            self.animate_card_scale(1.0)
        else:
            self.clear_card_scale()
        super().leaveEvent(event)

    def animate_card_scale(self, scale: float) -> None:
        if not self.hover_scale_enabled:
            self.clear_card_scale()
            return

        if self._scale_effect is None:
            self._scale_effect = CardScaleEffect(self)
            self.setGraphicsEffect(self._scale_effect)
            self._scale_animation = QPropertyAnimation(
                self._scale_effect, b"scale", self._scale_effect
            )
            self._scale_animation.setDuration(160)
            self._scale_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._scale_animation.finished.connect(self.finish_card_scale_animation)

        if not self.animations_enabled:
            self._scale_effect.scale = scale
            if scale <= 1.0:
                self.clear_card_scale()
            return

        self._scale_animation.stop()
        self._scale_animation.setStartValue(self._scale_effect.scale)
        self._scale_animation.setEndValue(scale)
        self._scale_animation.start()

    def finish_card_scale_animation(self) -> None:
        if not self._is_hovered or not self.hover_scale_enabled:
            self.clear_card_scale()

    def clear_card_scale(self) -> None:
        if self._scale_animation is not None:
            self._scale_animation.stop()
            self._scale_animation = None
        if self._scale_effect is not None:
            self._scale_effect = None
            self.setGraphicsEffect(None)

    def animate_hover(self, progress: float) -> None:
        if not self.isVisible():
            return
        if not self.animations_enabled:
            self.hoverProgress = progress
            return
        self.hover_animation.stop()
        self.hover_animation.setStartValue(self.hoverProgress)
        self.hover_animation.setEndValue(progress)
        self.hover_animation.start()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._hover_progress <= 0 or not self.hover_outline_enabled:
            return
        from styles import accent_tokens

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(accent_tokens({"accent_color": HoverButton.accent_color})["main"])
        color.setAlphaF(0.18 + (0.62 * self._hover_progress))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        painter.end()

    def get_hover_progress(self) -> float:
        return self._hover_progress

    def set_hover_progress(self, value: float) -> None:
        self._hover_progress = max(0.0, min(1.0, value))
        self.update()

    hoverProgress = Property(float, get_hover_progress, set_hover_progress)

    def build_cover(self, game: Game) -> QLabel:
        cover = QLabel(self.cover_placeholder_text(game))
        cover.setObjectName("cover")
        cover.setProperty("placeholder", True)
        cover.setProperty("selected", False)
        cover.setTextFormat(Qt.TextFormat.RichText)
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover.setWordWrap(True)
        cover.setFixedSize(self.cover_width, self.cover_height)

        if game.cover and Path(game.cover).exists():
            pixmap = QPixmap(game.cover)
            if not pixmap.isNull():
                cover.setText("")
                cover.setProperty("placeholder", False)
                cover.setPixmap(
                    pixmap.scaled(
                        cover.size(),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )

        if cover.property("placeholder"):
            emblem_path = resource_path("assets/LGM Eco Gaming Emblem.png")
            emblem_pixmap = QPixmap(str(emblem_path)) if emblem_path.is_file() else QPixmap()
            if not emblem_pixmap.isNull():
                emblem_size = max(48, min(self.cover_width - 20, int(self.cover_height * 0.5)))
                emblem_pixmap = emblem_pixmap.scaled(
                    emblem_size,
                    emblem_size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                emblem = QLabel(cover)
                emblem.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                emblem.setStyleSheet("background: transparent; border: none;")
                emblem.setAlignment(Qt.AlignmentFlag.AlignCenter)
                emblem.setPixmap(emblem_pixmap)
                emblem.setGeometry(
                    (self.cover_width - emblem_pixmap.width()) // 2,
                    (self.cover_height - emblem_pixmap.height()) // 2,
                    emblem_pixmap.width(),
                    emblem_pixmap.height(),
                )
                opacity = QGraphicsOpacityEffect(emblem)
                opacity.setOpacity(0.14)
                emblem.setGraphicsEffect(opacity)
            self.fit_cover_placeholder_text(cover)

        return cover

    def cover_placeholder_text(self, game: Game) -> str:
        title = game.title.strip() or "Untitled Game"
        category = game.category.strip() or "Uncategorized"
        return (
            "<div align='center'>"
            f"<div style='font-weight:700;'>{escape(title)}</div>"
            f"<div style='font-weight:400; margin-top:8px;'>{escape(category)}</div>"
            "</div>"
        )

    def fit_cover_placeholder_text(self, cover: QLabel) -> None:
        text = cover.text().strip()
        if not text:
            return

        font = cover.font()
        available = QRect(0, 0, max(1, cover.width() - 18), max(1, cover.height() - 18))
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap

        for point_size in range(24, 8, -1):
            test_font = QFont(font)
            test_font.setPointSize(point_size)
            metrics = QFontMetrics(test_font)
            bounds = metrics.boundingRect(available, flags, text)
            if bounds.width() <= available.width() and bounds.height() <= available.height():
                cover.setFont(test_font)
                return

        fallback_font = QFont(font)
        fallback_font.setPointSize(9)
        fallback_font.setBold(True)
        cover.setFont(fallback_font)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.game)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.game)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_requested.emit(self.game, event.globalPos())
        event.accept()

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.cover.setProperty("selected", selected)
        self.cover.style().unpolish(self.cover)
        self.cover.style().polish(self.cover)
        self.style().unpolish(self)
        self.style().polish(self)


class NavRow(QFrame):
    clicked = Signal()

    def __init__(self, animated_hover: bool = False) -> None:
        super().__init__()
        self.animated_hover = animated_hover
        self._border_progress = 0.0
        self.animation = QPropertyAnimation(self, b"borderProgress", self)
        self.animation.setDuration(150)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event) -> None:
        if self.animated_hover:
            self.animate_border(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.animated_hover:
            self.animate_border(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def animate_border(self, progress: float) -> None:
        if not HoverButton.animations_enabled:
            self.borderProgress = progress
            return

        self.animation.stop()
        self.animation.setStartValue(self.borderProgress)
        self.animation.setEndValue(progress)
        self.animation.start()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.animated_hover or self._border_progress <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        from styles import accent_tokens

        color = QColor(accent_tokens({"accent_color": HoverButton.accent_color})["main"])
        color.setAlphaF(0.25 + (0.55 * self._border_progress))
        inset = 8.0 - (5.5 * self._border_progress)
        rect = self.rect().adjusted(int(inset), int(inset), -int(inset), -int(inset))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 2))
        painter.drawRoundedRect(rect, 6, 6)

    def get_border_progress(self) -> float:
        return self._border_progress

    def set_border_progress(self, value: float) -> None:
        self._border_progress = max(0.0, min(1.0, value))
        self.update()

    borderProgress = Property(float, get_border_progress, set_border_progress)


class HoverButton(QPushButton):
    animations_enabled = True
    accent_color = "Blue"

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._border_progress = 0.0
        self.animation = QPropertyAnimation(self, b"borderProgress", self)
        self.animation.setDuration(150)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def enterEvent(self, event) -> None:
        if self.isEnabled():
            self.setProperty("hovered", True)
            self.refresh_style()
            self.animate_border(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hovered", False)
        self.refresh_style()
        self.animate_border(0.0)
        super().leaveEvent(event)

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        if not enabled:
            self.setProperty("hovered", False)
            self.animation.stop()
            self.borderProgress = 0.0
        self.refresh_style()

    def animate_border(self, progress: float) -> None:
        if not self.isVisible():
            return

        if not self.animations_enabled:
            self.borderProgress = progress
            return

        self.animation.stop()
        self.animation.setStartValue(self.borderProgress)
        self.animation.setEndValue(progress)
        self.animation.start()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isEnabled() or self._border_progress <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        inset = 7.0 - (5.5 * self._border_progress)
        rect = self.rect().adjusted(int(inset), int(inset), -int(inset), -int(inset))
        from styles import accent_tokens

        color = QColor(accent_tokens({"accent_color": self.accent_color})["main"])
        color.setAlphaF(0.35 + (0.65 * self._border_progress))
        pen = QPen(color, 2)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 6, 6)

    def get_border_progress(self) -> float:
        return self._border_progress

    def set_border_progress(self, value: float) -> None:
        self._border_progress = max(0.0, min(1.0, value))
        self.update()

    borderProgress = Property(float, get_border_progress, set_border_progress)

    def refresh_style(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)


class GameGrid(QWidget):
    game_selected = Signal(object)
    game_double_clicked = Signal(object)
    game_context_requested = Signal(object, object)
    column_spacing = CARD_SPACING
    row_spacing = 34

    @classmethod
    def set_spacing(cls, column_spacing: int, row_spacing: int) -> None:
        cls.column_spacing = max(0, column_spacing)
        cls.row_spacing = max(0, row_spacing)

    def apply_spacing(self) -> None:
        self.grid.setHorizontalSpacing(self.column_spacing)
        self.grid.setVerticalSpacing(self.row_spacing)
        self.grid.invalidate()
        self.grid.activate()
        self.reflow(self.column_count())

    def __init__(self, games: list[Game]) -> None:
        super().__init__()
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.cards: list[GameCard] = []
        self.current_columns = 0
        self.selected_game: Game | None = None

        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 12, 0, 12)
        self.grid.setHorizontalSpacing(self.column_spacing)
        self.grid.setVerticalSpacing(self.row_spacing)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.set_games(games)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def sizeHint(self) -> QSize:
        return QSize(0, 0)

    def set_games(self, games: list[Game]) -> None:
        self.grid.setHorizontalSpacing(self.column_spacing)
        self.grid.setVerticalSpacing(self.row_spacing)

        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.cards = [GameCard(game) for game in games]
        for card in self.cards:
            card.clicked.connect(self.select_game)
            card.double_clicked.connect(self.launch_game)
            card.context_requested.connect(self.open_context_menu)

        if self.selected_game not in games:
            self.selected_game = None

        self.current_columns = 0
        self.reflow(self.column_count())

    def select_game(self, game: Game) -> None:
        self.selected_game = game
        for card in self.cards:
            card.set_selected(card.game == game)
        self.game_selected.emit(game)

    def launch_game(self, game: Game) -> None:
        self.select_game(game)
        self.game_double_clicked.emit(game)

    def open_context_menu(self, game: Game, global_pos) -> None:
        self.select_game(game)
        self.game_context_requested.emit(game, global_pos)

    def resizeEvent(self, event) -> None:
        self.reflow(self.column_count())
        super().resizeEvent(event)

    def column_count(self) -> int:
        margins = self.grid.contentsMargins()
        available_width = max(1, self.width() - margins.left() - margins.right())
        card_width = GameCard.card_width()
        return max(1, (available_width + self.column_spacing) // (card_width + self.column_spacing))

    def reflow(self, columns: int) -> None:
        if columns == self.current_columns:
            return

        for column in range(max(self.current_columns, columns) + 2):
            self.grid.setColumnStretch(column, 0)
        for row in range((len(self.cards) // max(1, columns)) + 3):
            self.grid.setRowStretch(row, 0)

        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                self.grid.removeWidget(widget)

        for index, card in enumerate(self.cards):
            row = index // columns
            column = index % columns
            self.grid.addWidget(card, row, column, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.grid.setColumnStretch(columns, 1)
        self.grid.setRowStretch((len(self.cards) // columns) + 1, 1)
        self.current_columns = columns


class SmoothScrollArea(QScrollArea):
    smooth_scrolling_enabled = False
    scroll_duration_ms = 150

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scroll_target = 0
        self._scroll_animation = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._scroll_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    @classmethod
    def set_smooth_scrolling_enabled(cls, enabled: bool) -> None:
        cls.smooth_scrolling_enabled = enabled

    def wheelEvent(self, event) -> None:
        if not self.smooth_scrolling_enabled:
            super().wheelEvent(event)
            return

        scroll_bar = self.verticalScrollBar()
        if scroll_bar.minimum() == scroll_bar.maximum():
            super().wheelEvent(event)
            return

        pixel_delta = event.pixelDelta().y()
        angle_delta = event.angleDelta().y()
        if pixel_delta:
            scroll_amount = pixel_delta
        elif angle_delta:
            scroll_amount = int((angle_delta / 120) * scroll_bar.singleStep() * 3)
        else:
            super().wheelEvent(event)
            return

        if self._scroll_animation.state() != QPropertyAnimation.State.Running:
            self._scroll_target = scroll_bar.value()

        self._scroll_target = max(
            scroll_bar.minimum(),
            min(scroll_bar.maximum(), self._scroll_target - scroll_amount),
        )
        if self._scroll_target == scroll_bar.value():
            event.accept()
            return

        self._scroll_animation.stop()
        self._scroll_animation.setDuration(self.scroll_duration_ms)
        self._scroll_animation.setStartValue(scroll_bar.value())
        self._scroll_animation.setEndValue(self._scroll_target)
        self._scroll_animation.start()
        event.accept()


class GameGridScrollArea(SmoothScrollArea):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def setWidget(self, widget: QWidget) -> None:
        super().setWidget(widget)
        self.sync_grid_width()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync_grid_width()

    def sync_grid_width(self) -> None:
        grid = self.widget()
        if not isinstance(grid, GameGrid):
            return

        grid.setFixedWidth(max(1, self.viewport().width()))
        grid.reflow(grid.column_count())


class GameList(QTableWidget):
    game_selected = Signal(object)
    game_double_clicked = Signal(object)
    missing_executable_requested = Signal(object)
    rating_clicked = Signal(object)
    game_context_requested = Signal(object, object)

    def __init__(self, games: list[Game]) -> None:
        super().__init__(0, 6)
        self.games: list[Game] = []
        self.setObjectName("gameList")
        self.setHorizontalHeaderLabels(["", "Title", "My Rating", "Status", "Last Played", "Executable"])
        self.horizontalHeaderItem(0).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.horizontalHeaderItem(3).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.horizontalHeaderItem(5).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)
        # Keep the table viewport width stable as filters change row counts.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.horizontalHeader().setStretchLastSection(False)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setIconSize(QSize(24, 24))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.itemSelectionChanged.connect(self.emit_selected_game)
        self.itemSelectionChanged.connect(self.update_status_badge_selection)
        self.itemDoubleClicked.connect(self.emit_double_clicked_game)
        self.customContextMenuRequested.connect(self.emit_context_menu_game)
        self.set_games(games)

    def configure_columns(self) -> None:
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(0, 34)
        self.setColumnWidth(3, 130)
        self.setColumnWidth(5, 240)

    def set_games(self, games: list[Game]) -> None:
        self.blockSignals(True)
        self.games = games
        self.setRowCount(len(games))

        for row, game in enumerate(games):
            icon_item = QTableWidgetItem()
            icon_item.setIcon(executable_icon(game.executable, game.icon_path))
            icon_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            title_item = QTableWidgetItem(game.title)
            title_font = QFont()
            title_font.setBold(True)
            title_item.setFont(title_font)
            title_item.setToolTip(game.title)

            rating_item = QTableWidgetItem(format_rating_value(game.rating))
            rating_item.setToolTip(rating_stars_text(game.rating))
            rating_font = QFont(rating_item.font())
            rating_font.setBold(True)
            rating_item.setFont(rating_font)
            rating_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            rating_item.setForeground(QColor(rating_color(game.rating)))

            # The cell widget renders the status label; keep the backing item
            # text empty so it is not drawn beside the badge.
            status_item = QTableWidgetItem("")
            status_item.setToolTip(game.status)
            status_badge_container = status_badge_cell(game.status, self)

            last_played_text = format_short_date(game.last_played) or "Never"
            last_played_item = QTableWidgetItem(last_played_text)
            last_played_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if last_played_text == "Never":
                last_played_item.setForeground(QColor("#94a3b8"))

            executable_path = (game.executable or "").strip()
            if executable_path and Path(executable_path).exists():
                executable_item = QTableWidgetItem(Path(executable_path).name)
                executable_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                executable_item.setToolTip(executable_path)
            else:
                executable_item = QTableWidgetItem("Missing")
                executable_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                executable_item.setForeground(QColor("#cbd5e1"))
                executable_item.setBackground(QColor("#334155"))
                executable_item.setToolTip(
                    f"Executable path not found: {executable_path}"
                    if executable_path
                    else "Executable path is not set."
                )

            self.setItem(row, 0, icon_item)
            self.setItem(row, 1, title_item)
            self.setItem(row, 2, rating_item)
            self.setItem(row, 3, status_item)
            self.setCellWidget(row, 3, status_badge_container)
            self.setItem(row, 4, last_played_item)
            self.setItem(row, 5, executable_item)

        self.configure_columns()
        self.blockSignals(False)

    def update_status_badge_selection(self) -> None:
        current_row = self.currentRow()
        for row in range(self.rowCount()):
            badge = self.cellWidget(row, 3)
            if isinstance(badge, StatusBadgeLabel):
                badge.set_selected(row == current_row)

    def select_game(self, game: Game) -> None:
        if game not in self.games:
            self.clearSelection()
            return

        row = self.games.index(game)
        self.selectRow(row)

    def emit_selected_game(self) -> None:
        selected_items = self.selectedItems()
        if not selected_items:
            return

        row = selected_items[0].row()
        if 0 <= row < len(self.games):
            self.game_selected.emit(self.games[row])

    def emit_double_clicked_game(self, item: QTableWidgetItem) -> None:
        if item.column() == 2:
            row = item.row()
            if 0 <= row < len(self.games):
                self.rating_clicked.emit(self.games[row])
            return

        row = item.row()
        if 0 <= row < len(self.games):
            game = self.games[row]
            if item.column() == 5:
                executable_path = (game.executable or "").strip()
                if not executable_path or not Path(executable_path).exists():
                    self.missing_executable_requested.emit(game)
                    return
            self.game_double_clicked.emit(game)

    def emit_context_menu_game(self, position) -> None:
        item = self.itemAt(position)
        if item is None:
            return

        row = item.row()
        if 0 <= row < len(self.games):
            game = self.games[row]
            self.select_game(game)
            self.game_context_requested.emit(game, self.viewport().mapToGlobal(position))
