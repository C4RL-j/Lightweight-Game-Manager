from pathlib import Path

from PySide6.QtCore import QFileInfo, Property, QEasingCurve, QPropertyAnimation, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFileIconProvider,
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from models import Game
from utils import format_last_played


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


def executable_icon(path: str) -> QIcon:
    if not path or not Path(path).exists():
        return QIcon()
    return ICON_PROVIDER.icon(QFileInfo(path))


class GameCard(QFrame):
    clicked = Signal(object)
    double_clicked = Signal(object)
    context_requested = Signal(object, object)
    cover_width = COVER_SIZES["Medium"][0]
    cover_height = COVER_SIZES["Medium"][1]

    @classmethod
    def set_cover_size(cls, size_name: str) -> None:
        cls.cover_width, cls.cover_height = COVER_SIZES.get(size_name, COVER_SIZES["Medium"])

    @classmethod
    def card_width(cls) -> int:
        return cls.cover_width + CARD_FRAME_EXTRA_WIDTH

    def __init__(self, game: Game) -> None:
        super().__init__()
        self.game = game
        self.setObjectName("gameCard")
        self.setFixedWidth(self.card_width())
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.cover = self.build_cover(game)

        title_label = QLabel(game.title)
        title_label.setObjectName("gameTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setWordWrap(True)
        title_label.setFixedWidth(self.cover_width)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(CARD_INNER_MARGIN, CARD_INNER_MARGIN, CARD_INNER_MARGIN, CARD_INNER_MARGIN)
        layout.setSpacing(10)
        layout.addWidget(self.cover)
        layout.addWidget(title_label)

    def build_cover(self, game: Game) -> QLabel:
        cover = QLabel(self.cover_placeholder_text(game.category))
        cover.setObjectName("cover")
        cover.setProperty("placeholder", True)
        cover.setProperty("selected", False)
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
            self.fit_cover_placeholder_text(cover)

        return cover

    def cover_placeholder_text(self, category: str) -> str:
        text = category.strip() or "Uncategorized"
        if text == "Uncategorized":
            return "Un-\ncategorized"
        return text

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
            test_font.setBold(True)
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

    def __init__(self, games: list[Game]) -> None:
        super().__init__()
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.cards: list[GameCard] = []
        self.current_columns = 0
        self.selected_game: Game | None = None

        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 12, 0, 12)
        self.grid.setHorizontalSpacing(CARD_SPACING)
        self.grid.setVerticalSpacing(34)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.set_games(games)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def sizeHint(self) -> QSize:
        return QSize(0, 0)

    def set_games(self, games: list[Game]) -> None:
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
        return max(1, (available_width + CARD_SPACING) // (card_width + CARD_SPACING))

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


class GameGridScrollArea(QScrollArea):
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
    game_context_requested = Signal(object, object)

    def __init__(self, games: list[Game]) -> None:
        super().__init__(0, 6)
        self.games: list[Game] = []
        self.setObjectName("gameList")
        self.setHorizontalHeaderLabels(["", "Favorite", "Title", "Category", "Last Played", "Executable"])
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.setIconSize(QSize(24, 24))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.itemSelectionChanged.connect(self.emit_selected_game)
        self.itemDoubleClicked.connect(self.emit_double_clicked_game)
        self.customContextMenuRequested.connect(self.emit_context_menu_game)
        self.set_games(games)

    def set_games(self, games: list[Game]) -> None:
        self.blockSignals(True)
        self.games = games
        self.setRowCount(len(games))

        for row, game in enumerate(games):
            icon_item = QTableWidgetItem()
            icon_item.setIcon(executable_icon(game.executable))

            title_item = QTableWidgetItem(game.title)
            title_font = QFont()
            title_font.setBold(True)
            title_item.setFont(title_font)

            self.setItem(row, 0, icon_item)
            self.setItem(row, 1, QTableWidgetItem("Yes" if game.favorite else ""))
            self.setItem(row, 2, title_item)
            self.setItem(row, 3, QTableWidgetItem(game.category))
            self.setItem(row, 4, QTableWidgetItem(format_last_played(game.last_played)))
            self.setItem(row, 5, QTableWidgetItem(game.executable))

        self.resizeColumnsToContents()
        self.setColumnWidth(0, 34)
        self.blockSignals(False)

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
        row = item.row()
        if 0 <= row < len(self.games):
            self.game_double_clicked.emit(self.games[row])

    def emit_context_menu_game(self, position) -> None:
        item = self.itemAt(position)
        if item is None:
            return

        row = item.row()
        if 0 <= row < len(self.games):
            game = self.games[row]
            self.select_game(game)
            self.game_context_requested.emit(game, self.viewport().mapToGlobal(position))
