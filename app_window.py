import ctypes
import shlex
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

from ctypes import wintypes

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStackedWidget,
    QApplication,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dialogs import (
    EditNotesDialog,
    GameDialog,
    GameDetailsDialog,
    MostPlayedChartDialog,
    PlaySessionsDialog,
    SessionDetailsDialog,
    SettingsDialog,
    StatusGamesDialog,
)
from models import DEFAULT_GAME_STATUS, GAME_STATUS_OPTIONS, Game
from storage import (
    archive_removed_game,
    archived_game_matches,
    load_archived_game_records,
    load_archived_games,
    load_games,
    load_settings,
    restore_archived_game_data,
    save_archived_games,
    save_games,
    save_settings,
)
from styles import accent_tokens, build_stylesheet, theme_tokens
from utils import build_app_icon, build_gear_icon, build_heart_icon, format_duration, format_last_played, resource_path, tinted_icon
from widgets import (
    DonutChart,
    GameCard,
    GameGrid,
    GameGridScrollArea,
    GameList,
    HoverButton,
    LineChart,
    NavRow,
    MonthlyActivityHeatmap,
    PlaytimeBarChart,
    SmoothScrollArea,
    WeeklyActivityHeatmap,
    executable_icon,
)


FILTER_SENTINEL = object()
ACTION_GREEN = "#22c55e"
DEFAULT_CATEGORY_OPTIONS = [
    "Action",
    "Action-Adventure",
    "Role-Playing Games (RPGs)",
    "Strategy",
    "Simulation",
    "Sports",
    "Racing",
    "Puzzle",
    "Sandbox",
    "Open-World",
    "Survival and Horror",
]
STATUS_COLORS = {
    "Backlog": "#f97316",
    "Playing": "#2377b9",
    "Completed": "#22c55e",
    "On Hold": "#a855f7",
    "Dropped": "#ef4444",
}
CATEGORY_COLORS = [
    "#2377b9",
    "#22c55e",
    "#f97316",
    "#a855f7",
    "#14b8a6",
    "#ef4444",
    "#eab308",
    "#64748b",
]
DEFAULT_CATEGORY_COLORS = {
    "Action": "#2377b9",
    "Action-Adventure": "#14b8a6",
    "Role-Playing Games (RPGs)": "#a855f7",
    "RPG": "#a855f7",
    "Strategy": "#22c55e",
    "Simulation": "#06b6d4",
    "Sports": "#eab308",
    "Racing": "#f97316",
    "Puzzle": "#ec4899",
    "Sandbox": "#84cc16",
    "Open-World": "#3b82f6",
    "Survival and Horror": "#ef4444",
    "Shooter": "#6366f1",
    "Platformer": "#f59e0b",
}
CUSTOM_CATEGORY_COLOR = "#64748b"
UNCATEGORIZED_CATEGORY_COLOR = "#94a3b8"


def color_dot_icon(color: str, size: int = 12) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()

    return QIcon(pixmap)


def category_color(category: str) -> str:
    if category == "Uncategorized":
        return UNCATEGORIZED_CATEGORY_COLOR
    return DEFAULT_CATEGORY_COLORS.get(category, CUSTOM_CATEGORY_COLOR)


def sorted_categories_with_uncategorized_last(categories: set[str]) -> list[str]:
    sorted_categories = sorted(
        (category for category in categories if category != "Uncategorized"),
        key=lambda category: category.casefold(),
    )
    if "Uncategorized" in categories:
        sorted_categories.append("Uncategorized")
    return sorted_categories


class MainWindow(QMainWindow):
    play_session_finished = Signal(object, str, str, int)

    def __init__(self) -> None:
        super().__init__()
        self.games = load_games()
        self.settings = load_settings()
        HoverButton.animations_enabled = self.settings.get("show_animations", True)
        HoverButton.accent_color = self.settings.get("accent_color", "Blue")
        SmoothScrollArea.set_smooth_scrolling_enabled(self.settings.get("smooth_scrolling", False))
        self.apply_card_settings()
        self.selected_game: Game | None = None
        self.active_library_filter = "all"
        self.active_category: str | None = None
        self.search_text = ""
        self.sort_mode = "Name (A-Z)"
        self.all_games_count = QLabel(str(len(self.games)))
        self.favorite_games_count = QLabel(str(self.favorite_count()))
        self.recent_games_count = QLabel(str(self.recently_played_count()))
        self.installed_games_count = QLabel(str(self.installed_count()))
        self.playtime_source_cache: list[Game] | None = None
        self.playtime_games_count = QLabel(str(self.playtime_count()))
        self.category_count_labels: dict[str, QLabel] = {}
        self.filter_rows: dict[str, QFrame] = {}
        self.category_layout: QVBoxLayout | None = None
        self.search_input: QLineEdit | None = None
        self.sort_combo: QComboBox | None = None
        self.library_toolbar: QWidget | None = None
        self.game_grid: GameGrid | None = None
        self.game_list: GameList | None = None
        self.content_stack: QStackedWidget | None = None
        self.view_stack: QStackedWidget | None = None
        self.main_header_title: QLabel | None = None
        self.main_header_subtitle: QLabel | None = None
        self.playtime_total_label: QLabel | None = None
        self.playtime_launches_label: QLabel | None = None
        self.playtime_most_played_label: QLabel | None = None
        self.playtime_recent_label: QLabel | None = None
        self.playtime_average_label: QLabel | None = None
        self.playtime_longest_label: QLabel | None = None
        self.statistics_most_played_chart: PlaytimeBarChart | None = None
        self.playtime_period_combo: QComboBox | None = None
        self.playtime_period_filter = "All Time"
        self.playtime_top_table: QTableWidget | None = None
        self.playtime_sessions_table: QTableWidget | None = None
        self.playtime_top_games: list[Game] = []
        self.playtime_session_games: list[Game] = []
        self.playtime_session_rows: list[tuple[Game, dict]] = []
        self.playtime_focus_game: Game | None = None
        self.playtime_focus_key: str | None = None
        self.playtime_game_combo: QComboBox | None = None
        self.playtime_cover_label: QLabel | None = None
        self.playtime_title_label: QLabel | None = None
        self.playtime_meta_label: QLabel | None = None
        self.playtime_line_chart: LineChart | None = None
        self.playtime_month_chart: DonutChart | None = None
        self.playtime_month_table: QTableWidget | None = None
        self.playtime_weekly_heatmap: WeeklyActivityHeatmap | None = None
        self.playtime_monthly_heatmap: MonthlyActivityHeatmap | None = None
        self.playtime_activity_stack: QStackedWidget | None = None
        self.playtime_activity_mode_combo: QComboBox | None = None
        self.playtime_heatmap_period_combo: QComboBox | None = None
        self.playtime_heatmap_period_label: QLabel | None = None
        self.playtime_heatmap_selected_week: datetime | None = None
        self.playtime_heatmap_selected_month: datetime | None = None
        self.playtime_notes_label: QLabel | None = None
        self.active_tracking_games: dict[int, Game] = {}
        self.tracking_status: QFrame | None = None
        self.tracking_dot_label: QLabel | None = None
        self.tracking_icon_label: QLabel | None = None
        self.tracking_text_label: QLabel | None = None
        self.statistics_total_games_label: QLabel | None = None
        self.statistics_total_playtime_label: QLabel | None = None
        self.statistics_average_playtime_label: QLabel | None = None
        self.statistics_completed_games_label: QLabel | None = None
        self.statistics_playtime_over_time_chart: LineChart | None = None
        self.statistics_category_chart: DonutChart | None = None
        self.statistics_status_chart: DonutChart | None = None
        self.statistics_weekly_heatmap: WeeklyActivityHeatmap | None = None
        self.statistics_monthly_heatmap: MonthlyActivityHeatmap | None = None
        self.statistics_activity_stack: QStackedWidget | None = None
        self.statistics_activity_mode_combo: QComboBox | None = None
        self.statistics_heatmap_week_combo: QComboBox | None = None
        self.statistics_heatmap_week_label: QLabel | None = None
        self.statistics_heatmap_selected_week: datetime | None = None
        self.statistics_heatmap_selected_month: datetime | None = None
        self.statistics_category_table: QTableWidget | None = None
        self.statistics_status_table: QTableWidget | None = None
        self.statistics_most_played_table: QTableWidget | None = None
        self.statistics_recent_table: QTableWidget | None = None
        self.statistics_dirty = True
        self.current_view_mode = "grid"
        self.empty_title_label: QLabel | None = None
        self.empty_description_label: QLabel | None = None
        self.details_title_label: QLabel | None = None
        self.details_category_label: QLabel | None = None
        self.details_status_label: QLabel | None = None
        self.details_favorite_label: QLabel | None = None
        self.details_last_played_label: QLabel | None = None
        self.details_playtime_label: QLabel | None = None
        self.details_launches_label: QLabel | None = None
        self.details_average_label: QLabel | None = None
        self.details_notes_label: QLabel | None = None
        self.details_path_label: QLabel | None = None
        self.details_panel: QWidget | None = None
        self.details_content_widget: QWidget | None = None
        self.details_collapse_button: QPushButton | None = None
        self.details_collapsed = False
        self.grid_button: QPushButton | None = None
        self.list_button: QPushButton | None = None
        self.favorite_button: QPushButton | None = None
        self.details_button: QPushButton | None = None
        self.edit_button: QPushButton | None = None
        self.remove_button: QPushButton | None = None
        self.launch_button: QPushButton | None = None

        self.setWindowTitle("Lightweight Game Manager")
        self.setWindowIcon(build_app_icon())
        self.resize(1180, 760)
        self.setMinimumSize(960, 620)
        self.play_session_finished.connect(self.finish_play_session)

        root = QWidget()
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        main_layout.addWidget(self.build_sidebar())
        main_layout.addWidget(self.build_content(), 1)

        self.setCentralWidget(root)

    def build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(240)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 28, 18, 18)
        layout.setSpacing(10)

        layout.addWidget(self.section_label("LIBRARY"))
        layout.addWidget(
            self.nav_button(
                QStyle.StandardPixmap.SP_DirHomeIcon,
                "All Games",
                active=True,
                count_label=self.all_games_count,
                on_click=lambda: self.set_library_filter("all"),
                filter_key="library:all",
            )
        )
        layout.addWidget(
            self.nav_button(
                build_heart_icon(),
                "Favorites",
                count_label=self.favorite_games_count,
                on_click=lambda: self.set_library_filter("favorites"),
                filter_key="library:favorites",
            )
        )
        layout.addWidget(
            self.nav_button(
                QStyle.StandardPixmap.SP_BrowserReload,
                "Recently Played",
                count_label=self.recent_games_count,
                on_click=lambda: self.set_library_filter("recent"),
                filter_key="library:recent",
            )
        )
        layout.addWidget(
            self.nav_button(
                QStyle.StandardPixmap.SP_ArrowDown,
                "Installed",
                count_label=self.installed_games_count,
                on_click=lambda: self.set_library_filter("installed"),
                filter_key="library:installed",
                icon_color=ACTION_GREEN,
            )
        )

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("separator")
        layout.addWidget(separator)

        layout.addWidget(self.section_label("CATEGORIES"))
        category_container = QWidget()
        self.category_layout = QVBoxLayout()
        category_container.setLayout(self.category_layout)
        self.category_layout.setContentsMargins(0, 0, 0, 0)
        self.category_layout.setSpacing(10)

        category_scroll = SmoothScrollArea()
        category_scroll.setObjectName("categoryScroll")
        category_scroll.setWidgetResizable(True)
        category_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        category_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        category_scroll.setFrameShape(QFrame.Shape.NoFrame)
        category_scroll.setWidget(category_container)
        layout.addWidget(category_scroll, 1)
        self.rebuild_category_rows()
        layout.addWidget(self.section_label("TOOLS"))
        layout.addWidget(
            self.nav_button(
                QStyle.StandardPixmap.SP_MediaPlay,
                "Playtime Tracking",
                count_label=self.playtime_games_count,
                on_click=lambda: self.set_library_filter("playtime"),
                filter_key="library:playtime",
                icon_color=ACTION_GREEN,
            )
        )
        layout.addWidget(
            self.nav_button(
                QStyle.StandardPixmap.SP_FileDialogInfoView,
                "Statistics",
                on_click=lambda: self.set_library_filter("statistics"),
                filter_key="library:statistics",
                icon_color=ACTION_GREEN,
            )
        )
        layout.addWidget(
            self.nav_button(
                build_gear_icon(),
                "Settings",
                on_click=self.open_settings_dialog,
                animated_hover=True,
            )
        )

        return sidebar

    def section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionLabel")
        return label

    def nav_button(
        self,
        icon: QStyle.StandardPixmap | QIcon | None,
        text: str,
        count: str = "",
        active: bool = False,
        count_label: QLabel | None = None,
        on_click=None,
        filter_key: str | object = FILTER_SENTINEL,
        icon_color: str | None = None,
        animated_hover: bool = False,
    ) -> QWidget:
        row = NavRow(animated_hover=animated_hover) if on_click is not None else QFrame()
        row.setObjectName("navActive" if active else "navRow")
        row.setFixedHeight(44)
        if on_click is not None:
            row.clicked.connect(on_click)
        if filter_key is not FILTER_SENTINEL:
            self.filter_rows[filter_key] = row

        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(10)

        if icon is not None:
            icon_label = QLabel()
            icon_label.setObjectName("navIcon")
            nav_icon = icon if isinstance(icon, QIcon) else self.style().standardIcon(icon)
            if icon_color is not None:
                nav_icon = tinted_icon(nav_icon, icon_color)
            icon_label.setPixmap(nav_icon.pixmap(18, 18))
            layout.addWidget(icon_label)

        label = QLabel(text)
        label.setObjectName("navText")
        label.setProperty("active", active)
        label.setProperty("compact", len(text) > 14)
        label.setToolTip(text)
        if count_label is None:
            count_label = QLabel(count)
        count_label.setObjectName("navCount")
        count_label.setProperty("active", active)
        count_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.nav_labels = [label, count_label]

        layout.addWidget(label, 1)
        layout.addWidget(count_label)
        return row

    def build_content(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(26, 24, 26, 20)
        layout.setSpacing(18)

        toolbar_container = QWidget()
        toolbar = QHBoxLayout(toolbar_container)
        toolbar.setContentsMargins(0, 0, 0, 0)
        search = QLineEdit()
        search.setPlaceholderText("Search games...")
        search.setMinimumWidth(220)
        search.setMaximumWidth(360)
        search.setObjectName("search")
        search.textChanged.connect(self.set_search_text)
        search.addAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_input = search

        grid_button = HoverButton("Grid View")
        grid_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView))
        grid_button.setObjectName("toolbarActive")
        grid_button.clicked.connect(lambda: self.set_view_mode("grid"))
        list_button = HoverButton("List View")
        list_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView))
        list_button.clicked.connect(lambda: self.set_view_mode("list"))
        self.grid_button = grid_button
        self.list_button = list_button
        sort = QComboBox()
        sort.addItems(
            ["Name (A-Z)", "Name (Z-A)", "Recently Added", "Last Played", "Most Played", "Launch Count"]
        )
        sort.setFixedWidth(160)
        sort.currentTextChanged.connect(self.set_sort_mode)
        self.sort_combo = sort

        toolbar.addWidget(search)
        toolbar.addStretch()
        toolbar.addWidget(grid_button)
        toolbar.addWidget(list_button)
        toolbar.addWidget(sort)
        self.library_toolbar = toolbar_container
        layout.addWidget(toolbar_container)

        self.main_header_title = QLabel("All Games")
        self.main_header_title.setObjectName("mainHeaderTitle")
        self.main_header_subtitle = QLabel("0 games in your library")
        self.main_header_subtitle.setObjectName("mainHeaderSubtitle")

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        header.addWidget(self.main_header_title)
        header.addWidget(self.main_header_subtitle)
        layout.addLayout(header)

        scroll = GameGridScrollArea()
        scroll.setMinimumSize(0, 220)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        scroll.setObjectName("gameScroll")
        self.game_grid = GameGrid(self.filtered_games())
        self.game_grid.game_selected.connect(self.select_game)
        self.game_grid.game_double_clicked.connect(self.launch_game_from_double_click)
        self.game_grid.game_context_requested.connect(self.show_game_context_menu)
        scroll.setWidget(self.game_grid)

        self.game_list = GameList(self.filtered_games())
        self.game_list.game_selected.connect(self.select_game)
        self.game_list.game_double_clicked.connect(self.launch_game_from_double_click)
        self.game_list.game_context_requested.connect(self.show_game_context_menu)

        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(scroll)
        self.view_stack.addWidget(self.game_list)

        self.content_stack = QStackedWidget()
        self.content_stack.addWidget(self.view_stack)
        self.content_stack.addWidget(self.build_empty_state())
        self.content_stack.addWidget(self.build_playtime_page())
        self.content_stack.addWidget(self.build_statistics_page())
        layout.addWidget(self.content_stack, 1)
        self.update_empty_state(self.filtered_games())

        self.details_panel = self.build_details_panel()
        layout.addWidget(self.details_panel)

        bottom = QHBoxLayout()
        add_game = HoverButton("Add Game")
        add_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogNewFolder))
        add_game.clicked.connect(self.add_game)
        favorite_game = HoverButton("Add Favorite")
        favorite_game.setIcon(build_heart_icon())
        favorite_game.clicked.connect(self.toggle_selected_favorite)
        favorite_game.setEnabled(False)
        details_game = HoverButton("Details")
        details_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogInfoView))
        details_game.clicked.connect(self.open_selected_game_details)
        details_game.setEnabled(False)
        edit_game = HoverButton("Edit Game")
        edit_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        edit_game.clicked.connect(self.edit_selected_game)
        edit_game.setEnabled(False)
        remove_game = HoverButton("Remove Game")
        remove_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon))
        remove_game.clicked.connect(self.remove_selected_game)
        remove_game.setEnabled(False)
        launch_game = HoverButton("Launch Game")
        launch_game.setIcon(
            tinted_icon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay), ACTION_GREEN)
        )
        launch_game.clicked.connect(self.launch_selected_game)
        launch_game.setEnabled(False)
        self.favorite_button = favorite_game
        self.details_button = details_game
        self.edit_button = edit_game
        self.remove_button = remove_game
        self.launch_button = launch_game
        add_game.setFixedSize(180, 48)
        favorite_game.setFixedSize(180, 48)
        details_game.setFixedSize(140, 48)
        edit_game.setFixedSize(180, 48)
        remove_game.setFixedSize(180, 48)
        launch_game.setFixedHeight(48)
        bottom.addWidget(add_game)
        bottom.addWidget(favorite_game)
        bottom.addWidget(details_game)
        bottom.addWidget(edit_game)
        bottom.addWidget(remove_game)
        bottom.addStretch()
        bottom.addWidget(launch_game, 1)
        layout.addLayout(bottom)

        return content

    def build_details_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("detailsPanel")
        panel.setFixedHeight(138)

        self.details_collapse_button = QPushButton("-")
        self.details_collapse_button.setObjectName("detailsCollapseButton")
        self.details_collapse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_collapse_button.setToolTip("Collapse selected game details")
        self.details_collapse_button.clicked.connect(self.toggle_details_panel)

        self.details_title_label = QLabel("No game selected")
        self.details_title_label.setObjectName("detailsTitle")
        self.details_category_label = QLabel("Category: -")
        self.details_category_label.setObjectName("detailsMeta")
        self.details_status_label = QLabel("Status: -")
        self.details_status_label.setObjectName("detailsMeta")
        self.details_favorite_label = QLabel("Favorite: -")
        self.details_favorite_label.setObjectName("detailsMeta")
        self.details_last_played_label = QLabel("Last played: -")
        self.details_last_played_label.setObjectName("detailsMeta")
        self.details_playtime_label = QLabel("Playtime: -")
        self.details_playtime_label.setObjectName("detailsMeta")
        self.details_launches_label = QLabel("Launches: -")
        self.details_launches_label.setObjectName("detailsMeta")
        self.details_average_label = QLabel("Average: -")
        self.details_average_label.setObjectName("detailsMeta")
        self.details_notes_label = QLabel("Notes: -")
        self.details_notes_label.setObjectName("detailsMeta")
        self.details_notes_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details_path_label = QLabel("Executable: -")
        self.details_path_label.setObjectName("detailsPath")
        self.details_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(18)
        top_row.addWidget(self.details_title_label, 1)
        top_row.addWidget(self.details_collapse_button)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(18)
        meta_row.addWidget(self.details_category_label)
        meta_row.addWidget(self.details_favorite_label)
        meta_row.addWidget(self.details_last_played_label)
        meta_row.addStretch()

        stats_row = QHBoxLayout()
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(18)
        stats_row.addWidget(self.details_status_label)
        stats_row.addWidget(self.details_playtime_label)
        stats_row.addWidget(self.details_launches_label)
        stats_row.addWidget(self.details_average_label)
        stats_row.addStretch()

        self.details_content_widget = QWidget()
        content_layout = QVBoxLayout(self.details_content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)
        content_layout.addLayout(meta_row)
        content_layout.addLayout(stats_row)
        content_layout.addWidget(self.details_notes_label)
        content_layout.addWidget(self.details_path_label)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(6)
        layout.addLayout(top_row)
        layout.addWidget(self.details_content_widget)

        return panel

    def toggle_details_panel(self) -> None:
        self.details_collapsed = not self.details_collapsed
        if self.details_content_widget is not None:
            self.details_content_widget.setVisible(not self.details_collapsed)
        if self.details_collapse_button is not None:
            self.details_collapse_button.setText("+" if self.details_collapsed else "-")
            self.details_collapse_button.setToolTip(
                "Expand selected game details" if self.details_collapsed else "Collapse selected game details"
            )
        if self.details_panel is not None:
            self.details_panel.setFixedHeight(48 if self.details_collapsed else 138)

    def build_playtime_page(self) -> QWidget:
        scroll = SmoothScrollArea()
        scroll.setObjectName("statisticsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        page.setObjectName("playtimePage")

        title = QLabel("Playtime Tracking")
        title.setObjectName("emptyTitle")

        self.playtime_game_combo = QComboBox()
        self.playtime_game_combo.setMinimumWidth(220)
        self.playtime_game_combo.currentIndexChanged.connect(self.set_playtime_focus_from_combo)

        refresh_button = HoverButton("Refresh")
        refresh_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh_button.clicked.connect(self.refresh_playtime_page)
        view_all_sessions_button = HoverButton("View All Sessions")
        view_all_sessions_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        view_all_sessions_button.clicked.connect(self.view_all_play_sessions)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.addWidget(title)
        header_row.addWidget(self.playtime_game_combo)
        header_row.addStretch()
        header_row.addWidget(self.build_tracking_status())
        header_row.addWidget(refresh_button)
        header_row.addWidget(view_all_sessions_button)

        self.playtime_cover_label = QLabel()
        self.playtime_cover_label.setObjectName("detailCover")
        self.playtime_cover_label.setFixedSize(110, 150)
        self.playtime_cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.playtime_title_label = QLabel("No game selected")
        self.playtime_title_label.setObjectName("detailHeroTitle")
        stars_label = QLabel("*****")
        stars_label.setObjectName("detailStars")
        self.playtime_meta_label = QLabel("-")
        self.playtime_meta_label.setObjectName("settingsNote")

        play_button = HoverButton("Launch")
        play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        play_button.clicked.connect(self.launch_focused_playtime_game)
        open_folder_button = HoverButton("Open Folder")
        open_folder_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        open_folder_button.clicked.connect(self.open_focused_playtime_folder)
        more_button = HoverButton("More")
        more_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        more_button.clicked.connect(self.open_focused_playtime_more_menu)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)
        action_row.addWidget(play_button)
        action_row.addWidget(open_folder_button)
        action_row.addWidget(more_button)
        action_row.addStretch()

        hero_text = QVBoxLayout()
        hero_text.setContentsMargins(0, 0, 0, 0)
        hero_text.setSpacing(8)
        hero_text.addWidget(self.playtime_title_label)
        hero_text.addWidget(stars_label)
        hero_text.addWidget(self.playtime_meta_label)
        hero_text.addLayout(action_row)
        hero_text.addStretch()

        hero_row = QHBoxLayout()
        hero_row.setContentsMargins(0, 0, 0, 0)
        hero_row.setSpacing(18)
        hero_row.addWidget(self.playtime_cover_label)
        hero_row.addLayout(hero_text, 1)

        stats_row = QHBoxLayout()
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(12)

        self.playtime_total_label = QLabel("0s")
        self.playtime_launches_label = QLabel("0")
        self.playtime_recent_label = QLabel("-")
        self.playtime_average_label = QLabel("-")

        stats_row.addWidget(
            self.playtime_stat_card(
                "Total Playtime",
                self.playtime_total_label,
                "assets/playtime/total_playtime.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Last Played",
                self.playtime_recent_label,
                "assets/playtime/recently_played.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Launch Count",
                self.playtime_launches_label,
                "assets/playtime/total_launches.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Average Session",
                self.playtime_average_label,
                "assets/playtime/average_session.png",
            )
        )

        self.playtime_line_chart = LineChart()
        self.playtime_line_chart.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_month_chart = DonutChart()
        self.playtime_month_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.playtime_month_table = self.statistics_table(["Month", "Playtime", "Share"])
        self.playtime_weekly_heatmap = WeeklyActivityHeatmap()
        self.playtime_weekly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_monthly_heatmap = MonthlyActivityHeatmap()
        self.playtime_monthly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_heatmap_period_label = QLabel("")
        self.playtime_heatmap_period_label.setObjectName("detailsMeta")
        self.playtime_activity_mode_combo = QComboBox()
        self.playtime_activity_mode_combo.addItems(["Weekly", "Monthly"])
        self.playtime_activity_mode_combo.setFixedWidth(105)
        self.playtime_activity_mode_combo.currentTextChanged.connect(self.set_playtime_activity_mode)
        self.playtime_heatmap_period_combo = QComboBox()
        self.playtime_heatmap_period_combo.setFixedWidth(165)
        self.playtime_heatmap_period_combo.currentIndexChanged.connect(self.set_playtime_heatmap_period)
        self.playtime_activity_stack = QStackedWidget()
        self.playtime_activity_stack.addWidget(self.playtime_weekly_heatmap)
        self.playtime_activity_stack.addWidget(self.playtime_monthly_heatmap)
        self.playtime_notes_label = QLabel("No notes yet.")
        self.playtime_notes_label.setObjectName("detailBodyText")
        self.playtime_notes_label.setWordWrap(True)

        self.playtime_sessions_table = QTableWidget(0, 4)
        self.playtime_sessions_table.setObjectName("gameList")
        self.playtime_sessions_table.setHorizontalHeaderLabels(["Date", "Start", "End", "Duration"])
        self.playtime_sessions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.playtime_sessions_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.playtime_sessions_table.verticalHeader().setVisible(False)
        self.playtime_sessions_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.playtime_sessions_table.horizontalHeader().setStretchLastSection(False)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.playtime_sessions_table.setIconSize(QSize(22, 22))
        self.playtime_sessions_table.itemDoubleClicked.connect(self.open_playtime_session_game)

        charts_row = QHBoxLayout()
        charts_row.setContentsMargins(0, 0, 0, 0)
        charts_row.setSpacing(12)
        charts_row.addWidget(self.playtime_table_panel("Playtime Over Time", self.playtime_line_chart), 3)
        charts_row.addWidget(self.playtime_month_panel(), 2)

        lower_row = QHBoxLayout()
        lower_row.setContentsMargins(0, 0, 0, 0)
        lower_row.setSpacing(12)
        lower_row.addWidget(self.playtime_table_panel("Recent Sessions", self.playtime_sessions_table), 3)
        lower_row.addWidget(self.playtime_activity_panel(), 4)
        lower_row.addWidget(self.playtime_table_panel("Notes Preview", self.playtime_notes_label), 1)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(14)
        layout.addLayout(header_row)
        layout.addLayout(hero_row)
        layout.addLayout(stats_row)
        layout.addLayout(charts_row)
        layout.addLayout(lower_row)

        scroll.setWidget(page)
        return scroll

    def build_tracking_status(self) -> QWidget:
        status = QFrame()
        status.setObjectName("trackingStatus")

        dot = QLabel("●")
        dot.setObjectName("trackingDot")
        dot.setProperty("active", False)

        icon = QLabel()
        icon.setObjectName("trackingIcon")
        icon.setFixedSize(14, 14)

        text = QLabel("Idle")
        text.setObjectName("trackingText")
        text.setMinimumWidth(44)
        text.setMaximumWidth(230)

        layout = QHBoxLayout(status)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        layout.addWidget(dot)
        layout.addWidget(icon)
        layout.addWidget(text)

        self.tracking_status = status
        self.tracking_dot_label = dot
        self.tracking_icon_label = icon
        self.tracking_text_label = text
        self.update_tracking_status()

        return status

    def playtime_stat_card(
        self,
        title: str,
        value_label: QLabel,
        icon_path: str,
    ) -> QWidget:
        card = QFrame()
        card.setObjectName("playtimeCard")

        icon_label = QLabel()
        icon_label.setObjectName("playtimeIcon")
        pixmap = QPixmap(str(resource_path(icon_path)))
        if pixmap.isNull():
            pixmap = tinted_icon(
                self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
                ACTION_GREEN,
                size=20,
            ).pixmap(20, 20)
        else:
            pixmap = pixmap.scaled(
                22,
                22,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        icon_label.setPixmap(pixmap)

        title_label = QLabel(title)
        title_label.setObjectName("detailsMeta")
        value_label.setObjectName("playtimeValue")
        value_label.setWordWrap(True)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(4)
        text_layout.addWidget(title_label)
        text_layout.addWidget(value_label)

        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(icon_label)
        layout.addLayout(text_layout, 1)

        return card

    def playtime_table_panel(
        self,
        title: str,
        content: QWidget,
    ) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel(title)
        title_label.setObjectName("detailsTitle")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addWidget(content)

        return panel

    def playtime_month_panel(self) -> QWidget:
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.playtime_month_chart, 1)
        row.addWidget(self.playtime_month_table, 1)
        return self.playtime_table_panel("Playtime by Month", content)

    def playtime_activity_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Activity Heatmap")
        title_label.setObjectName("detailsTitle")

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(title_label)
        header.addWidget(self.playtime_heatmap_period_label, 1)
        header.addWidget(self.playtime_activity_mode_combo)
        header.addWidget(self.playtime_heatmap_period_combo)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.playtime_activity_stack, 1)

        return panel

    def build_empty_state(self) -> QWidget:
        empty = QWidget()
        empty.setObjectName("emptyState")

        self.empty_title_label = QLabel("No games found")
        self.empty_title_label.setObjectName("emptyTitle")
        self.empty_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_description_label = QLabel("")
        self.empty_description_label.setObjectName("emptyDescription")
        self.empty_description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_description_label.setWordWrap(True)
        self.empty_description_label.setFixedWidth(520)

        layout = QVBoxLayout(empty)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch()
        layout.addWidget(self.empty_title_label, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_description_label, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()

        return empty

    def build_statistics_page(self) -> QWidget:
        scroll = SmoothScrollArea()
        scroll.setObjectName("statisticsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        page.setObjectName("statisticsPage")

        title = QLabel("Statistics")
        title.setObjectName("emptyTitle")

        subtitle = QLabel("Overview of your game library and historical playtime")
        subtitle.setObjectName("emptyDescription")

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(4)
        title_layout.addWidget(title)
        title_layout.addWidget(subtitle)

        refresh_button = HoverButton("Refresh")
        refresh_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh_button.setFixedSize(120, 38)
        refresh_button.clicked.connect(lambda: self.refresh_statistics_page(force=True))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)
        header.addLayout(title_layout, 1)
        header.addWidget(refresh_button, 0, Qt.AlignmentFlag.AlignTop)

        self.statistics_total_games_label = QLabel("0")
        self.statistics_total_playtime_label = QLabel("0s")
        self.statistics_average_playtime_label = QLabel("0s")
        self.statistics_completed_games_label = QLabel("0")

        stats_row = QHBoxLayout()
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(12)
        stats_row.addWidget(
            self.playtime_stat_card(
                "Total Games",
                self.statistics_total_games_label,
                "assets/playtime/total_launches.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Total Playtime",
                self.statistics_total_playtime_label,
                "assets/playtime/total_playtime.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Average Playtime",
                self.statistics_average_playtime_label,
                "assets/playtime/average_session.png",
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Completed Games",
                self.statistics_completed_games_label,
                "assets/playtime/most_played.png",
            )
        )

        self.statistics_category_table = self.statistics_table(["Category", "Games", "Playtime"])
        self.configure_category_playtime_table()
        self.statistics_category_chart = DonutChart()
        self.statistics_category_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.statistics_playtime_over_time_chart = LineChart()
        self.statistics_playtime_over_time_chart.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.statistics_status_chart = DonutChart()
        self.statistics_status_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.statistics_status_chart.label_clicked.connect(self.open_statistics_status_games_by_status)
        self.statistics_status_table = self.statistics_table(["Status", "Games", "Percent"])
        self.configure_completion_status_table()
        self.statistics_status_table.itemClicked.connect(self.open_statistics_status_games)
        self.statistics_most_played_chart = PlaytimeBarChart()
        self.statistics_most_played_chart.set_accent_color(accent_tokens(self.settings)["main"])
        self.statistics_most_played_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
        )
        self.statistics_most_played_table = self.statistics_table(["Game", "Playtime", "Launches"])
        self.statistics_recent_table = self.statistics_table(["Game", "Date", "Duration"])
        self.statistics_weekly_heatmap = WeeklyActivityHeatmap()
        self.statistics_weekly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.statistics_monthly_heatmap = MonthlyActivityHeatmap()
        self.statistics_monthly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )

        upper_row = QHBoxLayout()
        upper_row.setContentsMargins(0, 0, 0, 0)
        upper_row.setSpacing(12)
        upper_row.addWidget(self.category_playtime_panel(), 1)
        upper_row.addWidget(self.completion_status_panel(), 1)

        lower_row = QHBoxLayout()
        lower_row.setContentsMargins(0, 0, 0, 0)
        lower_row.setSpacing(12)
        lower_row.addWidget(self.most_played_statistics_panel(), 1)
        lower_row.addWidget(self.weekly_activity_panel(), 1)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(14)
        layout.addLayout(header)
        layout.addLayout(stats_row)
        layout.addWidget(
            self.playtime_table_panel(
                "Playtime Over Time",
                self.statistics_playtime_over_time_chart,
            ),
            1,
        )
        layout.addLayout(upper_row, 1)
        layout.addLayout(lower_row, 1)

        scroll.setWidget(page)
        return scroll

    def statistics_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setIconSize(QSize(22, 22))
        return table

    def configure_completion_status_table(self) -> None:
        if self.statistics_status_table is None:
            return

        table = self.statistics_status_table
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setMinimumSectionSize(42)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().setDefaultSectionSize(34)
        table.setFixedHeight(226)
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def configure_category_playtime_table(self) -> None:
        if self.statistics_category_table is None:
            return

        table = self.statistics_category_table
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setWordWrap(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setMinimumSectionSize(42)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

    def category_playtime_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Playtime by Category")
        title_label.setObjectName("detailsTitle")

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(6)
        content_row.addWidget(self.statistics_category_chart, 3)
        content_row.addWidget(self.statistics_category_table, 4)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addLayout(content_row, 1)

        return panel

    def completion_status_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Completion Status")
        title_label.setObjectName("detailsTitle")

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(6)
        content_row.addWidget(self.statistics_status_chart, 3)
        content_row.addWidget(self.statistics_status_table, 4)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addLayout(content_row, 1)

        return panel

    def most_played_statistics_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Most Played Games")
        title_label.setObjectName("detailsTitle")

        view_all_button = QPushButton("View All")
        view_all_button.setObjectName("textLinkButton")
        view_all_button.setCursor(Qt.CursorShape.PointingHandCursor)
        view_all_button.clicked.connect(self.view_all_most_played_chart)

        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.addStretch()
        button_row.addWidget(view_all_button)
        button_row.addStretch()

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addWidget(self.statistics_most_played_chart, 1)
        layout.addLayout(button_row)

        return panel

    def weekly_activity_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Activity Heatmap")
        title_label.setObjectName("detailsTitle")

        self.statistics_heatmap_week_label = QLabel("")
        self.statistics_heatmap_week_label.setObjectName("detailsMeta")

        mode_combo = QComboBox()
        mode_combo.addItems(["Weekly", "Monthly"])
        mode_combo.setFixedWidth(105)
        mode_combo.currentTextChanged.connect(self.set_statistics_activity_mode)
        self.statistics_activity_mode_combo = mode_combo

        week_combo = QComboBox()
        week_combo.setFixedWidth(165)
        week_combo.currentIndexChanged.connect(self.set_statistics_heatmap_week)
        self.statistics_heatmap_week_combo = week_combo

        self.statistics_activity_stack = QStackedWidget()
        self.statistics_activity_stack.addWidget(self.statistics_weekly_heatmap)
        self.statistics_activity_stack.addWidget(self.statistics_monthly_heatmap)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(title_label)
        header.addWidget(self.statistics_heatmap_week_label, 1)
        header.addWidget(mode_combo)
        header.addWidget(week_combo)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.statistics_activity_stack, 1)

        return panel

    def set_view_mode(self, mode: str) -> None:
        self.current_view_mode = mode
        if self.view_stack is None:
            return

        if mode == "list":
            self.view_stack.setCurrentIndex(1)
            active_button = self.list_button
            inactive_button = self.grid_button
            if self.game_list is not None and self.selected_game is not None:
                self.game_list.select_game(self.selected_game)
        else:
            self.view_stack.setCurrentIndex(0)
            active_button = self.grid_button
            inactive_button = self.list_button
            if self.game_grid is not None and self.selected_game is not None:
                self.game_grid.select_game(self.selected_game)

        if active_button is not None:
            active_button.setObjectName("toolbarActive")
            active_button.style().unpolish(active_button)
            active_button.style().polish(active_button)
        if inactive_button is not None:
            inactive_button.setObjectName("")
            inactive_button.style().unpolish(inactive_button)
            inactive_button.style().polish(inactive_button)

    def categories(self) -> list[str]:
        game_categories = {game.category for game in self.games if game.category}
        hidden_categories = set(self.settings.get("hidden_categories", []))
        return self.sorted_sidebar_categories(game_categories - hidden_categories)

    def sorted_sidebar_categories(self, categories: set[str]) -> list[str]:
        visible_categories = [category for category in categories if category != "Uncategorized"]
        sort_mode = self.settings.get("category_sort_mode", "Alphabetical A-Z")

        if sort_mode == "Alphabetical Z-A":
            sorted_categories = sorted(visible_categories, key=lambda category: category.casefold(), reverse=True)
        elif sort_mode == "Most Games":
            sorted_categories = sorted(
                visible_categories,
                key=lambda category: (-self.category_count(category), category.casefold()),
            )
        else:
            sorted_categories = sorted(visible_categories, key=lambda category: category.casefold())

        if "Uncategorized" in categories:
            sorted_categories.append("Uncategorized")
        return sorted_categories

    def category_options(self) -> list[str]:
        game_categories = {game.category for game in self.games if game.category}
        return sorted_categories_with_uncategorized_last(set(DEFAULT_CATEGORY_OPTIONS) | game_categories)

    def canonical_category(self, category: str) -> str:
        cleaned_category = category.strip() or "Uncategorized"
        for option in DEFAULT_CATEGORY_OPTIONS:
            if option.casefold() == cleaned_category.casefold():
                return option
        for option in self.categories():
            if option.casefold() == cleaned_category.casefold():
                return option
        return cleaned_category

    def category_count(self, category: str) -> int:
        return sum(1 for game in self.games if game.category == category)

    def recently_played_count(self) -> int:
        return sum(1 for game in self.games if game.last_played)

    def favorite_count(self) -> int:
        return sum(1 for game in self.games if game.favorite)

    def installed_count(self) -> int:
        return sum(1 for game in self.games if game.executable and Path(game.executable).exists())

    def playtime_count(self) -> int:
        return sum(1 for game in self.playtime_source_games() if game.total_play_seconds or game.launch_count)

    def active_filter_key(self) -> str:
        if self.active_category is not None:
            return f"category:{self.active_category}"
        return f"library:{self.active_library_filter}"

    def rebuild_category_rows(self) -> None:
        if self.category_layout is None:
            return

        while self.category_layout.count():
            item = self.category_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.category_count_labels.clear()
        self.filter_rows = {
            key: row for key, row in self.filter_rows.items() if key.startswith("library:")
        }

        for category in self.categories():
            count_label = QLabel(str(self.category_count(category)))
            self.category_count_labels[category] = count_label
            row = self.nav_button(
                None,
                category,
                count_label=count_label,
                active=self.active_filter_key() == f"category:{category}",
                on_click=lambda selected=category: self.set_category_filter(selected),
                filter_key=f"category:{category}",
            )
            row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda position, selected=category, widget=row: self.show_category_context_menu(
                    selected,
                    widget.mapToGlobal(position),
                )
            )
            self.category_layout.addWidget(row)

    def show_category_context_menu(self, category: str, global_pos) -> None:
        menu = QMenu(self)
        rename_action = menu.addAction("Rename Category")
        rename_action.setEnabled(category != "Uncategorized")
        remove_action = menu.addAction("Remove Category")
        remove_action.setEnabled(category != "Uncategorized")

        selected_action = menu.exec(global_pos)
        if selected_action == rename_action:
            self.rename_category(category)
        elif selected_action == remove_action:
            self.remove_category(category)

    def rename_category(self, category: str) -> None:
        if category == "Uncategorized":
            QMessageBox.information(self, "Rename Category", "Uncategorized cannot be renamed.")
            return

        options = self.category_options()
        current_index = options.index(category) if category in options else 0
        new_category, accepted = QInputDialog.getItem(
            self,
            "Rename Category",
            "Category name:",
            options,
            current_index,
            True,
        )
        if not accepted:
            return

        new_category = self.canonical_category(new_category)
        if not new_category or new_category == category:
            return

        if new_category == "Uncategorized":
            QMessageBox.warning(
                self,
                "Rename Category",
                "Use Remove Category if you want to move games to Uncategorized.",
            )
            return

        existing_categories = set(self.categories())
        if new_category in existing_categories:
            answer = QMessageBox.question(
                self,
                "Rename Category",
                f"'{new_category}' already exists. Merge '{category}' into it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        renamed_count = 0
        for game in self.games:
            if game.category == category:
                game.category = new_category
                renamed_count += 1

        if not renamed_count:
            return

        self.invalidate_playtime_source_cache()
        hidden_categories = set(self.settings.get("hidden_categories", []))
        hidden_categories.discard(new_category)
        self.settings["hidden_categories"] = sorted(hidden_categories)
        save_games(self.games)
        save_settings(self.settings)

        if self.active_category == category:
            self.active_category = new_category

        self.rebuild_category_rows()
        self.refresh_library_view()

    def remove_category(self, category: str) -> None:
        if category == "Uncategorized":
            QMessageBox.information(self, "Remove Category", "Uncategorized cannot be removed.")
            return

        affected_count = self.category_count(category)
        message = f"Remove category '{category}'?"
        if affected_count:
            message += f"\n\n{affected_count} game(s) will be moved to Uncategorized."

        answer = QMessageBox.question(
            self,
            "Remove Category",
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        for game in self.games:
            if game.category == category:
                game.category = "Uncategorized"

        self.invalidate_playtime_source_cache()
        hidden_categories = set(self.settings.get("hidden_categories", []))
        hidden_categories.add(category)
        self.settings["hidden_categories"] = sorted(hidden_categories)
        save_games(self.games)
        save_settings(self.settings)

        if self.active_category == category:
            self.active_category = None
            self.active_library_filter = "all"

        self.rebuild_category_rows()
        self.refresh_library_view()

    def filtered_games(self) -> list[Game]:
        query = self.search_text.casefold()
        games = self.games

        if self.active_library_filter == "recent":
            games = [game for game in games if game.last_played]
        elif self.active_library_filter == "favorites":
            games = [game for game in games if game.favorite]
        elif self.active_library_filter == "installed":
            games = [game for game in games if game.executable and Path(game.executable).exists()]
        elif self.active_library_filter == "playtime":
            games = [game for game in games if game.total_play_seconds or game.launch_count]

        if self.active_category is not None:
            games = [game for game in games if game.category == self.active_category]

        if query:
            games = [
                game
                for game in games
                if query in game.title.casefold() or query in game.category.casefold()
            ]

        return self.sorted_games(games)

    def sorted_games(self, games: list[Game]) -> list[Game]:
        if self.sort_mode == "Name (Z-A)":
            return sorted(games, key=lambda game: game.title.casefold(), reverse=True)
        if self.sort_mode == "Recently Added":
            return list(reversed(games))
        if self.sort_mode == "Last Played":
            return sorted(games, key=lambda game: game.last_played, reverse=True)
        if self.sort_mode == "Most Played":
            return sorted(games, key=lambda game: game.total_play_seconds, reverse=True)
        if self.sort_mode == "Launch Count":
            return sorted(games, key=lambda game: game.launch_count, reverse=True)
        return sorted(games, key=lambda game: game.title.casefold())

    def set_search_text(self, text: str) -> None:
        self.search_text = text.strip()
        self.refresh_library_view()

    def set_sort_mode(self, mode: str) -> None:
        self.sort_mode = mode
        self.refresh_library_view()

    def set_category_filter(self, category: str | None) -> None:
        self.active_library_filter = "all"
        self.active_category = category
        self.refresh_library_view()

    def set_library_filter(self, filter_name: str) -> None:
        self.active_library_filter = filter_name
        self.active_category = None
        if (
            filter_name == "recent"
            and self.sort_combo is not None
            and self.sort_combo.currentText() != "Last Played"
        ):
            self.sort_combo.setCurrentText("Last Played")
            return
        if (
            filter_name == "playtime"
            and self.sort_combo is not None
            and self.sort_combo.currentText() != "Most Played"
        ):
            self.sort_combo.setCurrentText("Most Played")
            return
        self.refresh_library_view()

    def refresh_filter_rows(self) -> None:
        active_key = self.active_filter_key()
        for filter_key, row in self.filter_rows.items():
            is_active = filter_key == active_key
            row.setObjectName("navActive" if is_active else "navRow")
            for label in getattr(row, "nav_labels", []):
                label.setProperty("active", is_active)
                label.style().unpolish(label)
                label.style().polish(label)
            row.style().unpolish(row)
            row.style().polish(row)

    def update_main_header(self, visible_games: list[Game]) -> None:
        if self.main_header_title is None or self.main_header_subtitle is None:
            return

        if self.active_library_filter in {"playtime", "statistics"}:
            if self.library_toolbar is not None:
                self.library_toolbar.setVisible(False)
            self.main_header_title.setVisible(False)
            self.main_header_subtitle.setVisible(False)
            return

        if self.library_toolbar is not None:
            self.library_toolbar.setVisible(True)
        self.main_header_title.setVisible(True)
        self.main_header_subtitle.setVisible(True)

        if self.active_category is not None:
            title = self.active_category
            subtitle = f"{len(visible_games)} games in this category"
        elif self.active_library_filter == "favorites":
            title = "Favorites"
            subtitle = f"{len(visible_games)} favorite games"
        elif self.active_library_filter == "recent":
            title = "Recently Played"
            subtitle = f"{len(visible_games)} recently played games"
        elif self.active_library_filter == "installed":
            title = "Installed Games"
            subtitle = f"{len(visible_games)} games with valid executable paths"
        else:
            title = "All Games"
            subtitle = f"{len(visible_games)} games in your library"

        self.main_header_title.setText(title)
        self.main_header_subtitle.setText(subtitle)

    def playtime_games(self) -> list[Game]:
        return [game for game in self.playtime_source_games() if game.total_play_seconds or game.launch_count]

    def playtime_source_games(self) -> list[Game]:
        if self.playtime_source_cache is None:
            self.playtime_source_cache = [*self.games, *load_archived_game_records(self.games)]
        return self.playtime_source_cache

    def invalidate_playtime_source_cache(self) -> None:
        self.playtime_source_cache = None
        self.mark_statistics_dirty()

    def mark_statistics_dirty(self) -> None:
        self.statistics_dirty = True

    def recent_play_sessions(self) -> list[tuple[Game, dict]]:
        sessions: list[tuple[Game, dict]] = []
        for game in self.playtime_source_games():
            for session in game.play_sessions or []:
                sessions.append((game, session))
        return sorted(
            sessions,
            key=lambda item: item[1].get("ended_at") or item[1].get("started_at", ""),
            reverse=True,
        )

    def set_statistics_heatmap_week(self, index: int) -> None:
        if self.statistics_heatmap_week_combo is not None:
            value = self.statistics_heatmap_week_combo.itemData(index)
            selected_period = self.parse_session_time(value) if value else None
            if self.statistics_activity_mode() == "Monthly":
                self.statistics_heatmap_selected_month = selected_period
            else:
                self.statistics_heatmap_selected_week = selected_period
        self.refresh_statistics_page(force=True)

    def set_statistics_activity_mode(self, mode: str) -> None:
        if self.statistics_activity_stack is not None:
            self.statistics_activity_stack.setCurrentIndex(1 if mode == "Monthly" else 0)
        self.refresh_statistics_page(force=True)

    def statistics_activity_mode(self) -> str:
        if self.statistics_activity_mode_combo is None:
            return "Weekly"
        return self.statistics_activity_mode_combo.currentText()

    def current_heatmap_week_start(self) -> datetime:
        today = datetime.now()
        start = today - timedelta(days=today.weekday())
        return start.replace(hour=0, minute=0, second=0, microsecond=0)

    def current_heatmap_month_start(self) -> datetime:
        today = datetime.now()
        return today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def heatmap_week_start_for_time(self, value: datetime) -> datetime:
        start = value - timedelta(days=value.weekday())
        return start.replace(hour=0, minute=0, second=0, microsecond=0)

    def heatmap_week_label(self, week_start: datetime) -> str:
        week_end = week_start + timedelta(days=6)
        return f"{week_start.strftime('%b %d')} - {week_end.strftime('%b %d')}"

    def heatmap_month_label(self, month_start: datetime) -> str:
        return month_start.strftime("%b %Y")

    def session_activity_weeks(self, session: dict) -> set[datetime]:
        started_at = self.parse_session_time(session.get("started_at", ""))
        if started_at is None:
            return set()

        duration_seconds = int(session.get("duration_seconds", 0))
        ended_at = self.parse_session_time(session.get("ended_at", ""))
        if ended_at is None:
            ended_at = started_at + timedelta(seconds=duration_seconds)
        if ended_at < started_at:
            ended_at = started_at

        weeks: set[datetime] = set()
        cursor = self.heatmap_week_start_for_time(started_at)
        end_week = self.heatmap_week_start_for_time(ended_at)
        while cursor <= end_week:
            weeks.add(cursor)
            cursor += timedelta(days=7)
        return weeks

    def heatmap_month_start_for_time(self, value: datetime) -> datetime:
        return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def next_month_start(self, month_start: datetime) -> datetime:
        if month_start.month == 12:
            return month_start.replace(year=month_start.year + 1, month=1)
        return month_start.replace(month=month_start.month + 1)

    def session_activity_months(self, session: dict) -> set[datetime]:
        started_at = self.parse_session_time(session.get("started_at", ""))
        if started_at is None:
            return set()

        duration_seconds = int(session.get("duration_seconds", 0))
        ended_at = self.parse_session_time(session.get("ended_at", ""))
        if ended_at is None:
            ended_at = started_at + timedelta(seconds=duration_seconds)
        if ended_at < started_at:
            ended_at = started_at

        months: set[datetime] = set()
        cursor = self.heatmap_month_start_for_time(started_at)
        end_month = self.heatmap_month_start_for_time(ended_at)
        while cursor <= end_month:
            months.add(cursor)
            cursor = self.next_month_start(cursor)
        return months

    def selected_heatmap_week_start(self, activity_weeks: set[datetime]) -> datetime:
        current_week = self.current_heatmap_week_start()
        available_weeks = set(activity_weeks)
        available_weeks.add(current_week)
        if self.statistics_heatmap_selected_week in available_weeks:
            return self.statistics_heatmap_selected_week
        if current_week in activity_weeks:
            return current_week
        if activity_weeks:
            return max(activity_weeks)
        return current_week

    def selected_heatmap_month_start(self, activity_months: set[datetime]) -> datetime:
        current_month = self.current_heatmap_month_start()
        available_months = set(activity_months)
        available_months.add(current_month)
        if self.statistics_heatmap_selected_month in available_months:
            return self.statistics_heatmap_selected_month
        if current_month in activity_months:
            return current_month
        if activity_months:
            return max(activity_months)
        return current_month

    def rebuild_statistics_heatmap_period_combo(
        self,
        activity_weeks: set[datetime],
        activity_months: set[datetime],
        selected_week: datetime,
        selected_month: datetime,
    ) -> None:
        if self.statistics_heatmap_week_combo is None:
            return

        mode = self.statistics_activity_mode()
        current_week = self.current_heatmap_week_start()
        current_month = self.current_heatmap_month_start()
        periods = (
            sorted(set(activity_months) | {current_month}, reverse=True)
            if mode == "Monthly"
            else sorted(set(activity_weeks) | {current_week}, reverse=True)
        )
        selected_period = selected_month if mode == "Monthly" else selected_week

        combo = self.statistics_heatmap_week_combo
        combo.blockSignals(True)
        combo.clear()
        for period in periods:
            if mode == "Monthly":
                if period == current_month:
                    label = "This Month"
                    if period not in activity_months:
                        label += " (No Activity)"
                else:
                    label = self.heatmap_month_label(period)
            else:
                if period == current_week:
                    label = "This Week"
                    if period not in activity_weeks:
                        label += " (No Activity)"
                else:
                    label = self.heatmap_week_label(period)
            combo.addItem(label, period.isoformat(timespec="seconds"))

        selected_index = combo.findData(selected_period.isoformat(timespec="seconds"))
        combo.setCurrentIndex(max(0, selected_index))
        combo.blockSignals(False)

    def heatmap_day_labels(self, week_start: datetime) -> list[str]:
        return [
            f"{day_name}\n{(week_start + timedelta(days=index)).strftime('%b %d')}"
            for index, day_name in enumerate(WeeklyActivityHeatmap.DAYS)
        ]

    def weekly_activity_heatmap_data(
        self,
        sessions: list[tuple[Game, dict]],
        week_start: datetime,
    ) -> dict[tuple[int, int], int]:
        heatmap_data: dict[tuple[int, int], int] = {}
        for _game, session in sessions:
            self.add_session_to_weekly_heatmap(heatmap_data, session, week_start)
        return heatmap_data

    def add_session_to_weekly_heatmap(
        self,
        heatmap_data: dict[tuple[int, int], int],
        session: dict,
        week_start: datetime,
    ) -> None:
        week_end = week_start + timedelta(days=7)
        started_at = self.parse_session_time(session.get("started_at", ""))
        if started_at is None:
            return

        ended_at = self.parse_session_time(session.get("ended_at", ""))
        duration_seconds = int(session.get("duration_seconds", 0))
        if ended_at is None:
            ended_at = started_at + timedelta(seconds=duration_seconds)
        if ended_at <= started_at:
            return

        cursor = max(started_at, week_start)
        clipped_end = min(ended_at, week_end)
        if clipped_end <= cursor:
            return

        while cursor < clipped_end:
            block_end_hour = ((cursor.hour // 4) + 1) * 4
            if block_end_hour >= 24:
                next_boundary = (cursor + timedelta(days=1)).replace(
                    hour=0,
                    minute=0,
                    second=0,
                    microsecond=0,
                )
            else:
                next_boundary = cursor.replace(
                    hour=block_end_hour,
                    minute=0,
                    second=0,
                    microsecond=0,
                )

            segment_end = min(clipped_end, next_boundary)
            segment_seconds = max(0, int((segment_end - cursor).total_seconds()))
            if segment_seconds:
                day_index = cursor.weekday()
                block_index = cursor.hour // 4
                heatmap_data[(day_index, block_index)] = (
                    heatmap_data.get((day_index, block_index), 0) + segment_seconds
                )
            cursor = segment_end

    def monthly_activity_heatmap_data(
        self,
        sessions: list[tuple[Game, dict]],
        month_start: datetime,
    ) -> dict[int, int]:
        heatmap_data: dict[int, int] = {}
        month_end = self.next_month_start(month_start)
        for _game, session in sessions:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is None:
                continue

            duration_seconds = int(session.get("duration_seconds", 0))
            ended_at = self.parse_session_time(session.get("ended_at", ""))
            if ended_at is None:
                ended_at = started_at + timedelta(seconds=duration_seconds)
            if ended_at <= started_at:
                continue

            cursor = max(started_at, month_start)
            clipped_end = min(ended_at, month_end)
            if clipped_end <= cursor:
                continue

            while cursor < clipped_end:
                next_day = (cursor + timedelta(days=1)).replace(
                    hour=0,
                    minute=0,
                    second=0,
                    microsecond=0,
                )
                segment_end = min(clipped_end, next_day)
                segment_seconds = max(0, int((segment_end - cursor).total_seconds()))
                if segment_seconds:
                    heatmap_data[cursor.day] = heatmap_data.get(cursor.day, 0) + segment_seconds
                cursor = segment_end
        return heatmap_data

    def playtime_period_start(self) -> datetime | None:
        now = datetime.now()
        if self.playtime_period_filter == "Today":
            return now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.playtime_period_filter == "This Week":
            start = now - timedelta(days=now.weekday())
            return start.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.playtime_period_filter == "This Month":
            return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return None

    def filtered_play_sessions(self) -> list[tuple[Game, dict]]:
        sessions = self.recent_play_sessions()
        period_start = self.playtime_period_start()
        if period_start is None:
            return sessions

        filtered_sessions: list[tuple[Game, dict]] = []
        for game, session in sessions:
            session_time = self.parse_session_time(
                session.get("ended_at", "") or session.get("started_at", "")
            )
            if session_time is not None and session_time >= period_start:
                filtered_sessions.append((game, session))
        return filtered_sessions

    def playtime_rows_for_period(self, sessions: list[tuple[Game, dict]]) -> list[tuple[Game, int, int]]:
        if self.playtime_period_filter == "All Time":
            return sorted(
                [
                    (game, game.total_play_seconds, game.launch_count)
                    for game in self.playtime_source_games()
                    if game.total_play_seconds or game.launch_count
                ],
                key=lambda row: row[1],
                reverse=True,
            )

        totals: dict[int, list] = {}
        for game, session in sessions:
            duration_seconds = int(session.get("duration_seconds", 0))
            if duration_seconds <= 0:
                continue
            row = totals.setdefault(id(game), [game, 0, 0])
            row[1] += duration_seconds
            row[2] += 1

        return sorted(
            [(row[0], row[1], row[2]) for row in totals.values()],
            key=lambda row: row[1],
            reverse=True,
        )

    def set_playtime_period_filter(self, period: str) -> None:
        self.playtime_period_filter = period
        self.refresh_playtime_page()

    def set_playtime_heatmap_period(self, index: int) -> None:
        if self.playtime_heatmap_period_combo is not None:
            value = self.playtime_heatmap_period_combo.itemData(index)
            selected_period = self.parse_session_time(value) if value else None
            if self.playtime_activity_mode() == "Monthly":
                self.playtime_heatmap_selected_month = selected_period
            else:
                self.playtime_heatmap_selected_week = selected_period
        self.refresh_playtime_page()

    def set_playtime_activity_mode(self, mode: str) -> None:
        if self.playtime_activity_stack is not None:
            self.playtime_activity_stack.setCurrentIndex(1 if mode == "Monthly" else 0)
        self.refresh_playtime_page()

    def playtime_activity_mode(self) -> str:
        if self.playtime_activity_mode_combo is None:
            return "Weekly"
        return self.playtime_activity_mode_combo.currentText()

    def selected_playtime_heatmap_week_start(self, activity_weeks: set[datetime]) -> datetime:
        current_week = self.current_heatmap_week_start()
        available_weeks = set(activity_weeks)
        available_weeks.add(current_week)
        if self.playtime_heatmap_selected_week in available_weeks:
            return self.playtime_heatmap_selected_week
        if current_week in activity_weeks:
            return current_week
        if activity_weeks:
            return max(activity_weeks)
        return current_week

    def selected_playtime_heatmap_month_start(self, activity_months: set[datetime]) -> datetime:
        current_month = self.current_heatmap_month_start()
        available_months = set(activity_months)
        available_months.add(current_month)
        if self.playtime_heatmap_selected_month in available_months:
            return self.playtime_heatmap_selected_month
        if current_month in activity_months:
            return current_month
        if activity_months:
            return max(activity_months)
        return current_month

    def rebuild_playtime_heatmap_period_combo(
        self,
        activity_weeks: set[datetime],
        activity_months: set[datetime],
        selected_week: datetime,
        selected_month: datetime,
    ) -> None:
        if self.playtime_heatmap_period_combo is None:
            return

        mode = self.playtime_activity_mode()
        current_week = self.current_heatmap_week_start()
        current_month = self.current_heatmap_month_start()
        periods = (
            sorted(set(activity_months) | {current_month}, reverse=True)
            if mode == "Monthly"
            else sorted(set(activity_weeks) | {current_week}, reverse=True)
        )
        selected_period = selected_month if mode == "Monthly" else selected_week

        combo = self.playtime_heatmap_period_combo
        combo.blockSignals(True)
        combo.clear()
        for period in periods:
            if mode == "Monthly":
                if period == current_month:
                    label = "This Month"
                    if period not in activity_months:
                        label += " (No Activity)"
                else:
                    label = self.heatmap_month_label(period)
            else:
                if period == current_week:
                    label = "This Week"
                    if period not in activity_weeks:
                        label += " (No Activity)"
                else:
                    label = self.heatmap_week_label(period)
            combo.addItem(label, period.isoformat(timespec="seconds"))

        selected_index = combo.findData(selected_period.isoformat(timespec="seconds"))
        combo.setCurrentIndex(max(0, selected_index))
        combo.blockSignals(False)

    def playtime_focus_candidates(self) -> list[Game]:
        return sorted(
            self.playtime_source_games(),
            key=lambda game: (game.total_play_seconds, game.last_played, game.title.casefold()),
            reverse=True,
        )

    def playtime_game_key(self, game: Game) -> str:
        title = " ".join((game.title or "").split()).casefold()
        executable = str(Path(game.executable)).replace("\\", "/").casefold() if game.executable else ""
        return f"{executable}|{title}"

    def set_playtime_focus_from_combo(self) -> None:
        if self.playtime_game_combo is None:
            return

        game_key = self.playtime_game_combo.currentData()
        if not game_key:
            return

        self.playtime_focus_key = str(game_key)
        for game in self.playtime_focus_candidates():
            if self.playtime_game_key(game) == self.playtime_focus_key:
                self.playtime_focus_game = game
                self.refresh_playtime_page()
                return

    def sync_playtime_game_combo(self, candidates: list[Game]) -> None:
        if self.playtime_game_combo is None:
            return

        current_key = self.playtime_focus_key
        if current_key is None and self.playtime_focus_game is not None:
            current_key = self.playtime_game_key(self.playtime_focus_game)

        current_game = next(
            (game for game in candidates if self.playtime_game_key(game) == current_key),
            None,
        )
        if current_game is None and self.selected_game is not None:
            selected_key = self.playtime_game_key(self.selected_game)
            current_game = next(
                (game for game in candidates if self.playtime_game_key(game) == selected_key),
                None,
            )
        if current_game is None and candidates:
            current_game = candidates[0]

        self.playtime_focus_game = current_game
        self.playtime_focus_key = self.playtime_game_key(current_game) if current_game is not None else None

        self.playtime_game_combo.blockSignals(True)
        self.playtime_game_combo.clear()
        for game in candidates:
            self.playtime_game_combo.addItem(game.title, self.playtime_game_key(game))
        if self.playtime_focus_key is not None:
            selected_index = self.playtime_game_combo.findData(self.playtime_focus_key)
            if selected_index >= 0:
                self.playtime_game_combo.setCurrentIndex(selected_index)
        self.playtime_game_combo.blockSignals(False)

    def focused_playtime_sessions(self, game: Game) -> list[dict]:
        return sorted(
            list(game.play_sessions or []),
            key=lambda session: session.get("ended_at") or session.get("started_at", ""),
            reverse=True,
        )

    def refresh_playtime_page(self) -> None:
        candidates = self.playtime_focus_candidates()
        self.sync_playtime_game_combo(candidates)
        game = self.playtime_focus_game
        if game is None:
            return

        sessions = self.focused_playtime_sessions(game)
        session_rows = [(game, session) for session in sessions]
        session_durations = [int(session.get("duration_seconds", 0)) for session in sessions]
        average_session = game.total_play_seconds // game.launch_count if game.launch_count else 0
        last_played = format_last_played(game.last_played) or "Never"

        if self.playtime_title_label is not None:
            self.playtime_title_label.setText(game.title)
        if self.playtime_meta_label is not None:
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            self.playtime_meta_label.setText(f"{game.category or 'Uncategorized'}  |  {status}")
        if self.playtime_cover_label is not None:
            self.playtime_cover_label.clear()
            self.playtime_cover_label.setText(game.category or "No Cover")
            if game.cover and Path(game.cover).exists():
                pixmap = QPixmap(game.cover)
                if not pixmap.isNull():
                    self.playtime_cover_label.setText("")
                    self.playtime_cover_label.setPixmap(
                        pixmap.scaled(
                            self.playtime_cover_label.size(),
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )

        if self.playtime_total_label is not None:
            self.playtime_total_label.setText(format_duration(game.total_play_seconds))
        if self.playtime_launches_label is not None:
            self.playtime_launches_label.setText(str(game.launch_count))
        if self.playtime_recent_label is not None:
            self.playtime_recent_label.setText(last_played)
        if self.playtime_average_label is not None:
            self.playtime_average_label.setText(format_duration(average_session) if average_session else "-")

        self.refresh_focused_playtime_charts(game, session_rows)

        if self.playtime_sessions_table is not None:
            recent_sessions = session_rows[:10]
            self.playtime_session_rows = recent_sessions
            self.playtime_session_games = [game for _game, _session in recent_sessions]
            self.playtime_sessions_table.setRowCount(len(recent_sessions))
            for row, (_game, session) in enumerate(recent_sessions):
                started_at = session.get("started_at", "")
                ended_at = session.get("ended_at", "")
                duration_seconds = session.get("duration_seconds", 0)
                start_time = self.parse_session_time(started_at)
                end_time = self.parse_session_time(ended_at)
                self.playtime_sessions_table.setItem(row, 0, QTableWidgetItem(start_time.strftime("%Y-%m-%d") if start_time else ""))
                self.playtime_sessions_table.setItem(row, 1, QTableWidgetItem(start_time.strftime("%I:%M %p") if start_time else ""))
                self.playtime_sessions_table.setItem(row, 2, QTableWidgetItem(end_time.strftime("%I:%M %p") if end_time else ""))
                duration_item = QTableWidgetItem(format_duration(duration_seconds))
                duration_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.playtime_sessions_table.setItem(row, 3, duration_item)
            self.playtime_sessions_table.resizeRowsToContents()

        if self.playtime_notes_label is not None:
            self.playtime_notes_label.setText(game.notes or "No notes yet.")

    def refresh_focused_playtime_charts(self, game: Game, session_rows: list[tuple[Game, dict]]) -> None:
        current_year = datetime.now().year
        monthly_totals = {month: 0 for month in range(1, 13)}
        for _game, session in session_rows:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is None or started_at.year != current_year:
                continue
            monthly_totals[started_at.month] += int(session.get("duration_seconds", 0))

        if self.playtime_line_chart is not None:
            self.playtime_line_chart.set_data(
                [
                    (datetime(current_year, month, 1).strftime("%b"), seconds)
                    for month, seconds in monthly_totals.items()
                ]
            )

        month_rows = [
            (datetime(current_year, month, 1).strftime("%b"), seconds)
            for month, seconds in monthly_totals.items()
            if seconds > 0
        ]
        total_month_seconds = sum(seconds for _month, seconds in month_rows)
        colors = ["#2377b9", "#22c55e", "#f97316", "#a855f7", "#06b6d4", "#ef4444"]
        if self.playtime_month_chart is not None:
            self.playtime_month_chart.set_data(
                [
                    (month, seconds, colors[index % len(colors)])
                    for index, (month, seconds) in enumerate(month_rows)
                ],
                center_title="Total",
            )
            self.playtime_month_chart.center_value = format_duration(total_month_seconds) if total_month_seconds else "0s"
            self.playtime_month_chart.update()

        if self.playtime_month_table is not None:
            self.playtime_month_table.setRowCount(len(month_rows))
            for row, (month, seconds) in enumerate(month_rows):
                share = (seconds / total_month_seconds * 100) if total_month_seconds else 0
                self.playtime_month_table.setItem(row, 0, QTableWidgetItem(month))
                self.playtime_month_table.setItem(row, 1, QTableWidgetItem(format_duration(seconds)))
                self.playtime_month_table.setItem(row, 2, QTableWidgetItem(f"{share:.0f}%"))
            self.playtime_month_table.resizeColumnsToContents()

        if self.playtime_weekly_heatmap is not None:
            activity_weeks: set[datetime] = set()
            activity_months: set[datetime] = set()
            for _game, session in session_rows:
                activity_weeks.update(self.session_activity_weeks(session))
                activity_months.update(self.session_activity_months(session))

            week_start = self.selected_playtime_heatmap_week_start(activity_weeks)
            month_start = self.selected_playtime_heatmap_month_start(activity_months)
            self.playtime_heatmap_selected_week = week_start
            self.playtime_heatmap_selected_month = month_start
            self.rebuild_playtime_heatmap_period_combo(
                activity_weeks,
                activity_months,
                week_start,
                month_start,
            )

            now = datetime.now()
            is_current_week = week_start == self.current_heatmap_week_start()
            highlight_day = now.weekday() if is_current_week else None
            highlight_block = now.hour // 4 if is_current_week else None
            self.playtime_weekly_heatmap.set_week_context(
                self.heatmap_day_labels(week_start),
                highlight_day,
                highlight_block,
            )
            self.playtime_weekly_heatmap.set_data(self.weekly_activity_heatmap_data(session_rows, week_start))
            if self.playtime_monthly_heatmap is not None:
                is_current_month = month_start == self.current_heatmap_month_start()
                highlight_month_day = now.day if is_current_month else None
                self.playtime_monthly_heatmap.set_month_context(month_start, highlight_month_day)
                self.playtime_monthly_heatmap.set_data(self.monthly_activity_heatmap_data(session_rows, month_start))
            if self.playtime_heatmap_period_label is not None:
                if self.playtime_activity_mode() == "Monthly":
                    self.playtime_heatmap_period_label.setText(self.heatmap_month_label(month_start))
                else:
                    self.playtime_heatmap_period_label.setText(self.heatmap_week_label(week_start))

    def set_tracking_active(self, game: Game) -> None:
        self.active_tracking_games[id(game)] = game
        self.update_tracking_status()

    def clear_tracking_active(self, game: Game) -> None:
        self.active_tracking_games.pop(id(game), None)
        self.update_tracking_status()

    def update_tracking_status(self) -> None:
        if (
            self.tracking_dot_label is None
            or self.tracking_icon_label is None
            or self.tracking_text_label is None
        ):
            return

        active_games = list(self.active_tracking_games.values())
        is_active = bool(active_games)
        self.tracking_dot_label.setProperty("active", is_active)
        self.tracking_dot_label.style().unpolish(self.tracking_dot_label)
        self.tracking_dot_label.style().polish(self.tracking_dot_label)

        if not is_active:
            self.tracking_icon_label.clear()
            self.tracking_icon_label.setVisible(False)
            self.tracking_text_label.setText("Idle")
            self.tracking_text_label.setToolTip("No game is currently being tracked.")
            return

        game = active_games[0]
        icon = executable_icon(game.executable)
        self.tracking_icon_label.setVisible(not icon.isNull())
        self.tracking_icon_label.setPixmap(icon.pixmap(14, 14) if not icon.isNull() else QIcon().pixmap(14, 14))
        suffix = f" + {len(active_games) - 1} more" if len(active_games) > 1 else ""
        self.tracking_text_label.setText(f"Active: {game.title}{suffix}")
        self.tracking_text_label.setToolTip(self.tracking_text_label.text())

    def open_playtime_top_game(self, item: QTableWidgetItem) -> None:
        row = item.row()
        if 0 <= row < len(self.playtime_top_games):
            self.open_single_game_playtime_details(self.playtime_top_games[row])

    def open_playtime_session_game(self, item: QTableWidgetItem) -> None:
        row = item.row()
        if 0 <= row < len(self.playtime_session_rows):
            game, session = self.playtime_session_rows[row]
            dialog = SessionDetailsDialog(game, session, self)
            dialog.exec()

    def view_all_play_sessions(self) -> None:
        dialog = PlaySessionsDialog(None, self, sessions=self.filtered_play_sessions())
        dialog.exec()

    def view_all_most_played_chart(self) -> None:
        dialog = MostPlayedChartDialog(self.playtime_games(), self.settings, self)
        dialog.exec()

    def open_statistics_status_games(self, item: QTableWidgetItem) -> None:
        status = self.statistics_status_table.item(item.row(), 0).text() if self.statistics_status_table else ""
        self.open_statistics_status_games_by_status(status)

    def open_statistics_status_games_by_status(self, status: str) -> None:
        if status not in GAME_STATUS_OPTIONS:
            return

        active_game_ids = {id(game) for game in self.games}
        game_rows: list[tuple[Game, bool]] = []
        for game in self.playtime_source_games():
            game_status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            if game_status == status:
                game_rows.append((game, id(game) not in active_game_ids))

        game_rows.sort(
            key=lambda row: (
                row[1],
                -row[0].total_play_seconds,
                row[0].title.casefold(),
            )
        )
        dialog = StatusGamesDialog(status, game_rows, self.change_archived_game_status, self)
        dialog.exec()

    def change_archived_game_status(self, game: Game, status: str) -> None:
        if status not in GAME_STATUS_OPTIONS:
            return

        archived_games = load_archived_games()
        for archived_game in archived_games:
            if not archived_game_matches(game, archived_game):
                continue

            archived_game["status"] = status
            save_archived_games(archived_games)
            self.invalidate_playtime_source_cache()
            self.statistics_dirty = True
            self.refresh_statistics_page(force=True)
            return

        QMessageBox.warning(
            self,
            "Change Status",
            f"Could not find archived data for '{game.title}'.",
        )

    def open_single_game_playtime_details(self, game: Game | None = None) -> None:
        game = game or self.selected_game
        if game is None:
            QMessageBox.information(self, "Playtime Details", "Select a game first.")
            return

        self.playtime_focus_game = game
        if game in self.games:
            self.select_game(game)
        self.set_library_filter("playtime")

    def launch_focused_playtime_game(self) -> None:
        if self.playtime_focus_game is None:
            return
        if self.playtime_focus_game not in self.games:
            QMessageBox.information(self, "Launch Game", "This game is archived and cannot be launched.")
            return
        self.select_game(self.playtime_focus_game)
        self.launch_selected_game()

    def open_focused_playtime_folder(self) -> None:
        if self.playtime_focus_game is None:
            return
        if self.playtime_focus_game not in self.games:
            QMessageBox.information(self, "Open Game Folder", "This game is archived.")
            return
        self.select_game(self.playtime_focus_game)
        self.open_selected_game_folder()

    def open_focused_playtime_more_menu(self) -> None:
        if self.playtime_focus_game is None:
            return
        if self.playtime_focus_game in self.games:
            self.select_game(self.playtime_focus_game)

        menu = QMenu(self)
        details_action = menu.addAction("Game Details")
        sessions_action = menu.addAction("All Sessions")
        notes_action = menu.addAction("Edit Notes")
        notes_action.setEnabled(self.playtime_focus_game in self.games)
        selected = menu.exec(QCursor.pos())
        if selected == details_action:
            if self.playtime_focus_game in self.games:
                self.open_selected_game_details()
            else:
                GameDetailsDialog(self.playtime_focus_game, self).exec()
        elif selected == sessions_action:
            PlaySessionsDialog(self.playtime_focus_game, self).exec()
        elif selected == notes_action:
            self.edit_selected_game_notes()

    def statistics_snapshot(self) -> dict:
        current_year = datetime.now().year
        playtime_games: list[Game] = []
        sessions: list[tuple[Game, dict]] = []
        monthly_totals = {month: 0 for month in range(1, 13)}
        activity_weeks: set[datetime] = set()
        activity_months: set[datetime] = set()
        category_totals: dict[str, list[int]] = {}
        status_counts = {status: 0 for status in GAME_STATUS_OPTIONS}
        total_seconds = 0

        for game in self.playtime_source_games():
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            status_counts[status] += 1

            if game.total_play_seconds or game.launch_count:
                playtime_games.append(game)
                total_seconds += game.total_play_seconds
                category_row = category_totals.setdefault(game.category or "Uncategorized", [0, 0])
                category_row[0] += 1
                category_row[1] += game.total_play_seconds

            for session in game.play_sessions or []:
                sessions.append((game, session))
                started_at = self.parse_session_time(session.get("started_at", ""))
                if started_at is not None and started_at.year == current_year:
                    monthly_totals[started_at.month] += int(session.get("duration_seconds", 0))
                activity_weeks.update(self.session_activity_weeks(session))
                activity_months.update(self.session_activity_months(session))

        week_start = self.selected_heatmap_week_start(activity_weeks)
        month_start = self.selected_heatmap_month_start(activity_months)
        self.statistics_heatmap_selected_week = week_start
        self.statistics_heatmap_selected_month = month_start
        weekly_heatmap = self.weekly_activity_heatmap_data(sessions, week_start)
        monthly_heatmap = self.monthly_activity_heatmap_data(sessions, month_start)

        sessions.sort(
            key=lambda item: item[1].get("ended_at") or item[1].get("started_at", ""),
            reverse=True,
        )
        category_rows = sorted(
            category_totals.items(),
            key=lambda item: item[1][1],
            reverse=True,
        )
        most_played = sorted(
            playtime_games,
            key=lambda game: game.total_play_seconds,
            reverse=True,
        )[:8]

        return {
            "playtime_games": playtime_games,
            "sessions": sessions,
            "monthly_totals": monthly_totals,
            "weekly_heatmap": weekly_heatmap,
            "monthly_heatmap": monthly_heatmap,
            "activity_weeks": activity_weeks,
            "activity_months": activity_months,
            "category_rows": category_rows,
            "status_counts": status_counts,
            "most_played": most_played,
            "total_games": len(self.games),
            "status_total_games": sum(status_counts.values()),
            "total_seconds": total_seconds,
            "average_seconds": total_seconds // len(playtime_games) if playtime_games else 0,
            "completed_games": status_counts.get("Completed", 0),
            "week_start": week_start,
            "month_start": month_start,
        }

    def refresh_statistics_page(self, force: bool = False) -> None:
        if not force and self.active_library_filter != "statistics":
            return
        if not force and not self.statistics_dirty:
            return

        snapshot = self.statistics_snapshot()
        playtime_games = snapshot["playtime_games"]
        sessions = snapshot["sessions"]
        status_total_games = snapshot["status_total_games"]

        if self.statistics_total_games_label is not None:
            self.statistics_total_games_label.setText(str(snapshot["total_games"]))
        if self.statistics_total_playtime_label is not None:
            self.statistics_total_playtime_label.setText(format_duration(snapshot["total_seconds"]))
        if self.statistics_average_playtime_label is not None:
            self.statistics_average_playtime_label.setText(format_duration(snapshot["average_seconds"]))
        if self.statistics_completed_games_label is not None:
            self.statistics_completed_games_label.setText(str(snapshot["completed_games"]))

        if self.statistics_playtime_over_time_chart is not None:
            current_year = datetime.now().year
            self.statistics_playtime_over_time_chart.set_data(
                [
                    (datetime(current_year, month, 1).strftime("%b"), snapshot["monthly_totals"][month])
                    for month in range(1, 13)
                ]
            )

        if self.statistics_weekly_heatmap is not None:
            week_start = snapshot["week_start"]
            month_start = snapshot["month_start"]
            self.rebuild_statistics_heatmap_period_combo(
                snapshot["activity_weeks"],
                snapshot["activity_months"],
                week_start,
                month_start,
            )
            now = datetime.now()
            is_current_week = week_start == self.current_heatmap_week_start()
            highlight_day = now.weekday() if is_current_week else None
            highlight_block = now.hour // 4 if is_current_week else None
            self.statistics_weekly_heatmap.set_week_context(
                self.heatmap_day_labels(week_start),
                highlight_day,
                highlight_block,
            )
            self.statistics_weekly_heatmap.set_data(snapshot["weekly_heatmap"])
            if self.statistics_monthly_heatmap is not None:
                is_current_month = month_start == self.current_heatmap_month_start()
                highlight_month_day = now.day if is_current_month else None
                self.statistics_monthly_heatmap.set_month_context(month_start, highlight_month_day)
                self.statistics_monthly_heatmap.set_data(snapshot["monthly_heatmap"])
            if self.statistics_heatmap_week_label is not None:
                if self.statistics_activity_mode() == "Monthly":
                    self.statistics_heatmap_week_label.setText(self.heatmap_month_label(month_start))
                else:
                    self.statistics_heatmap_week_label.setText(self.heatmap_week_label(week_start))

        if self.statistics_category_table is not None:
            category_rows = snapshot["category_rows"]
            category_chart_rows = [
                (
                    category,
                    values[1],
                    category_color(category),
                )
                for category, values in category_rows
            ]
            if self.statistics_category_chart is not None:
                self.statistics_category_chart.set_data(category_chart_rows, center_title="Categories")
                self.statistics_category_chart.center_value = str(len(category_rows))
                self.statistics_category_chart.update()
            self.statistics_category_table.setRowCount(len(category_rows))
            for row, (category, values) in enumerate(category_rows):
                category_item = QTableWidgetItem(category)
                category_item.setIcon(color_dot_icon(category_color(category)))
                category_item.setToolTip(category)
                games_item = QTableWidgetItem(str(values[0]))
                games_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                playtime_item = QTableWidgetItem(format_duration(values[1]))
                playtime_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.statistics_category_table.setItem(row, 0, category_item)
                self.statistics_category_table.setItem(row, 1, games_item)
                self.statistics_category_table.setItem(row, 2, playtime_item)

        if self.statistics_status_table is not None:
            status_counts = snapshot["status_counts"]
            table_status_rows = [(status, status_counts.get(status, 0)) for status in GAME_STATUS_OPTIONS]
            chart_status_rows = [(status, count) for status, count in table_status_rows if count]
            if self.statistics_status_chart is not None:
                self.statistics_status_chart.set_data(
                    [
                        (status, count, STATUS_COLORS.get(status, "#64748b"))
                        for status, count in chart_status_rows
                    ],
                    center_title="Games",
                )
            self.statistics_status_table.setRowCount(len(table_status_rows))
            for row, (status, count) in enumerate(table_status_rows):
                percent = (count / status_total_games * 100) if status_total_games else 0
                status_item = QTableWidgetItem(status)
                status_item.setIcon(color_dot_icon(STATUS_COLORS.get(status, "#64748b")))
                status_item.setToolTip(status)
                count_item = QTableWidgetItem(str(count))
                count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                percent_item = QTableWidgetItem(f"{percent:.1f}%")
                percent_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.statistics_status_table.setItem(row, 0, status_item)
                self.statistics_status_table.setItem(row, 1, count_item)
                self.statistics_status_table.setItem(row, 2, percent_item)

        if self.statistics_most_played_table is not None:
            most_played = snapshot["most_played"]
            if self.statistics_most_played_chart is not None:
                self.statistics_most_played_chart.set_data(
                    [
                        (game.title, game.total_play_seconds, game.executable)
                        for game in most_played
                    ]
                )
            self.statistics_most_played_table.setRowCount(len(most_played))
            for row, game in enumerate(most_played):
                game_item = QTableWidgetItem(game.title)
                game_item.setIcon(executable_icon(game.executable))
                self.statistics_most_played_table.setItem(row, 0, game_item)
                self.statistics_most_played_table.setItem(row, 1, QTableWidgetItem(format_duration(game.total_play_seconds)))
                self.statistics_most_played_table.setItem(row, 2, QTableWidgetItem(str(game.launch_count)))
            self.statistics_most_played_table.resizeColumnsToContents()

        if self.statistics_recent_table is not None:
            recent_sessions = sessions[:8]
            self.statistics_recent_table.setRowCount(len(recent_sessions))
            for row, (game, session) in enumerate(recent_sessions):
                started_at = self.parse_session_time(session.get("started_at", ""))
                duration_seconds = int(session.get("duration_seconds", 0))
                game_item = QTableWidgetItem(game.title)
                game_item.setIcon(executable_icon(game.executable))
                self.statistics_recent_table.setItem(row, 0, game_item)
                self.statistics_recent_table.setItem(
                    row,
                    1,
                    QTableWidgetItem(started_at.strftime("%Y-%m-%d") if started_at else ""),
                )
                self.statistics_recent_table.setItem(row, 2, QTableWidgetItem(format_duration(duration_seconds)))
            self.statistics_recent_table.resizeColumnsToContents()

        self.statistics_dirty = False

    def jump_to_game_from_playtime(self, game: Game) -> None:
        if game not in self.games:
            return

        self.active_category = None
        self.active_library_filter = "all"
        if self.sort_combo is not None and self.sort_combo.currentText() != "Name (A-Z)":
            self.sort_combo.setCurrentText("Name (A-Z)")
        else:
            self.refresh_library_view()

        if self.content_stack is not None:
            self.content_stack.setCurrentIndex(0)
        if self.view_stack is not None:
            self.view_stack.setCurrentIndex(0 if self.current_view_mode == "grid" else 1)

        self.select_game(game)
        if self.game_grid is not None:
            self.game_grid.select_game(game)
        if self.game_list is not None:
            self.game_list.select_game(game)

    def parse_session_time(self, value: str) -> datetime | None:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    def refresh_counts(self) -> None:
        self.all_games_count.setText(str(len(self.games)))
        self.favorite_games_count.setText(str(self.favorite_count()))
        self.recent_games_count.setText(str(self.recently_played_count()))
        self.installed_games_count.setText(str(self.installed_count()))
        self.playtime_games_count.setText(str(self.playtime_count()))
        for category, label in self.category_count_labels.items():
            label.setText(str(self.category_count(category)))

    def empty_state_text(self) -> tuple[str, str]:
        if self.search_text:
            return ("No games found", "Try a different search term or clear the search box.")

        if self.active_category is not None:
            return (
                "No games in this category",
                f"Add or edit a game and set its category to {self.active_category}.",
            )

        if self.active_library_filter == "favorites":
            return ("No favorite games yet", "Select a game and click Add Favorite.")

        if self.active_library_filter == "recent":
            return ("No recently played games yet", "Launch a game and it will appear here.")

        if self.active_library_filter == "installed":
            return ("No installed games found", "Add a game with a valid executable path.")

        if self.active_library_filter == "playtime":
            return ("No playtime tracked yet", "Launch and close a game to record playtime.")

        return ("No games in your library", "Click Add Game to start building your library.")

    def update_empty_state(self, visible_games: list[Game]) -> None:
        if self.content_stack is None:
            return

        self.update_main_header(visible_games)

        if self.active_library_filter == "playtime":
            self.refresh_playtime_page()
            if self.details_panel is not None:
                self.details_panel.setVisible(False)
            self.content_stack.setCurrentIndex(2)
            return

        if self.active_library_filter == "statistics":
            self.refresh_statistics_page()
            if self.details_panel is not None:
                self.details_panel.setVisible(False)
            self.content_stack.setCurrentIndex(3)
            return

        if self.details_panel is not None:
            self.details_panel.setVisible(True)

        has_games = bool(visible_games)
        self.content_stack.setCurrentIndex(0 if has_games else 1)
        if has_games:
            return

        title, description = self.empty_state_text()
        if self.empty_title_label is not None:
            self.empty_title_label.setText(title)
        if self.empty_description_label is not None:
            self.empty_description_label.setText(description)

    def refresh_library_view(self) -> None:
        visible_games = self.filtered_games()
        self.refresh_filter_rows()
        self.refresh_counts()
        self.update_empty_state(visible_games)

        if self.selected_game not in visible_games:
            self.clear_selection()

        if self.game_grid is not None:
            self.game_grid.set_games(visible_games)
            if self.selected_game is not None:
                self.game_grid.select_game(self.selected_game)
        if self.game_list is not None:
            self.game_list.set_games(visible_games)
            if self.selected_game is not None:
                self.game_list.select_game(self.selected_game)

    def select_game(self, game: Game) -> None:
        self.selected_game = game
        self.update_favorite_button()
        self.update_details_panel()
        if self.favorite_button is not None:
            self.favorite_button.setEnabled(True)
        if self.details_button is not None:
            self.details_button.setEnabled(True)
        if self.edit_button is not None:
            self.edit_button.setEnabled(True)
        if self.remove_button is not None:
            self.remove_button.setEnabled(True)
        if self.launch_button is not None:
            self.launch_button.setEnabled(bool(game.executable))

    def launch_game_from_double_click(self, game: Game) -> None:
        self.select_game(game)
        self.launch_selected_game()

    def show_game_context_menu(self, game: Game, global_pos) -> None:
        self.select_game(game)

        menu = QMenu(self)
        launch_action = menu.addAction("Launch")
        launch_action.setEnabled(bool(game.executable))

        open_menu = menu.addMenu("Open")
        open_folder_action = open_menu.addAction("Game Folder")
        open_folder_action.setEnabled(bool(game.executable))
        open_cover_action = open_menu.addAction("Cover")
        open_cover_action.setEnabled(bool(game.cover and Path(game.cover).exists()))

        view_menu = menu.addMenu("View")
        details_action = view_menu.addAction("Game Details")
        playtime_details_action = view_menu.addAction("Playtime Details")
        view_sessions_action = view_menu.addAction("Play Sessions")
        view_sessions_action.setEnabled(bool(game.play_sessions))

        edit_menu = menu.addMenu("Edit")
        edit_action = edit_menu.addAction("Game")
        edit_notes_action = edit_menu.addAction("Notes")
        change_cover_action = edit_menu.addAction("Change Cover")
        remove_cover_action = edit_menu.addAction("Remove Cover")
        remove_cover_action.setEnabled(bool(game.cover))

        status_menu = menu.addMenu("Set Status")
        status_actions = {
            status: status_menu.addAction(status)
            for status in GAME_STATUS_OPTIONS
        }
        for status, action in status_actions.items():
            action.setCheckable(True)
            action.setChecked(game.status == status)

        favorite_text = "Remove Favorite" if game.favorite else "Add Favorite"
        favorite_action = menu.addAction(favorite_text)

        menu.addSeparator()
        danger_menu = menu.addMenu("Danger Zone")
        clear_playtime_action = danger_menu.addAction("Clear Playtime Data")
        clear_playtime_action.setEnabled(bool(game.total_play_seconds or game.launch_count or game.play_sessions))
        remove_action = danger_menu.addAction("Remove Game")

        selected_action = menu.exec(global_pos)
        if selected_action == launch_action:
            self.launch_selected_game()
        elif selected_action == open_folder_action:
            self.open_selected_game_folder()
        elif selected_action == details_action:
            self.open_selected_game_details()
        elif selected_action == playtime_details_action:
            self.open_single_game_playtime_details()
        elif selected_action == edit_action:
            self.edit_selected_game()
        elif selected_action == edit_notes_action:
            self.edit_selected_game_notes()
        elif selected_action in status_actions.values():
            for status, action in status_actions.items():
                if selected_action == action:
                    self.set_selected_game_status(status)
                    break
        elif selected_action == view_sessions_action:
            self.view_selected_game_sessions()
        elif selected_action == change_cover_action:
            self.change_selected_game_cover()
        elif selected_action == open_cover_action:
            self.open_selected_game_cover()
        elif selected_action == remove_cover_action:
            self.remove_selected_game_cover()
        elif selected_action == clear_playtime_action:
            self.clear_selected_game_playtime()
        elif selected_action == favorite_action:
            self.toggle_selected_favorite()
        elif selected_action == remove_action:
            self.remove_selected_game()

    def view_selected_game_sessions(self) -> None:
        if self.selected_game is None:
            return

        dialog = PlaySessionsDialog(self.selected_game, self)
        dialog.exec()

    def edit_selected_game_notes(self) -> None:
        if self.selected_game is None:
            return

        dialog = EditNotesDialog(self.selected_game, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self.selected_game.notes = dialog.notes()
        save_games(self.games)
        self.update_details_panel()

    def set_selected_game_status(self, status: str) -> None:
        if self.selected_game is None or status not in GAME_STATUS_OPTIONS:
            return

        self.selected_game.status = status
        self.mark_statistics_dirty()
        save_games(self.games)
        self.update_details_panel()
        self.refresh_library_view()

    def add_game(self) -> None:
        dialog = GameDialog(self, categories=self.category_options())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        new_game = dialog.game()
        new_game.category = self.canonical_category(new_game.category)
        restore_archived_game_data(new_game)
        self.unhide_category(new_game.category)
        self.games.append(new_game)
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.rebuild_category_rows()
        self.search_text = ""
        if self.search_input is not None:
            self.search_input.clear()
        if self.sort_combo is not None:
            self.sort_combo.setCurrentText("Recently Added")
        self.set_library_filter("installed")

    def unhide_category(self, category: str) -> None:
        hidden_categories = set(self.settings.get("hidden_categories", []))
        if category not in hidden_categories:
            return

        hidden_categories.remove(category)
        self.settings["hidden_categories"] = sorted(hidden_categories)
        save_settings(self.settings)

    def open_settings_dialog(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.imported_backup:
            self.settings = load_settings()
        else:
            self.settings = dialog.settings()
            save_settings(self.settings)
        HoverButton.animations_enabled = self.settings.get("show_animations", True)
        SmoothScrollArea.set_smooth_scrolling_enabled(self.settings.get("smooth_scrolling", False))
        self.apply_appearance_settings()

        if dialog.should_reload_library:
            self.reload_library()

    def apply_appearance_settings(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self.settings))
        HoverButton.accent_color = self.settings.get("accent_color", "Blue")
        self.apply_card_settings()
        if self.statistics_most_played_chart is not None:
            self.statistics_most_played_chart.set_accent_color(accent_tokens(self.settings)["main"])
            self.statistics_most_played_chart.set_text_colors(
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
            )
        if self.statistics_status_chart is not None:
            self.statistics_status_chart.set_text_colors(
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["panel_bg"],
            )
        if self.statistics_category_chart is not None:
            self.statistics_category_chart.set_text_colors(
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["panel_bg"],
            )
        if self.statistics_playtime_over_time_chart is not None:
            self.statistics_playtime_over_time_chart.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        if self.statistics_weekly_heatmap is not None:
            self.statistics_weekly_heatmap.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        if self.statistics_monthly_heatmap is not None:
            self.statistics_monthly_heatmap.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        if self.playtime_line_chart is not None:
            self.playtime_line_chart.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        if self.playtime_month_chart is not None:
            self.playtime_month_chart.set_text_colors(
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["panel_bg"],
            )
        if self.playtime_weekly_heatmap is not None:
            self.playtime_weekly_heatmap.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        if self.playtime_monthly_heatmap is not None:
            self.playtime_monthly_heatmap.set_colors(
                accent_tokens(self.settings)["main"],
                theme_tokens(self.settings)["text"],
                theme_tokens(self.settings)["text_muted"],
                theme_tokens(self.settings)["gridline"],
            )
        self.style().unpolish(self)
        self.style().polish(self)
        self.rebuild_category_rows()
        self.refresh_library_view()

    def apply_card_settings(self) -> None:
        GameCard.set_cover_size(self.settings.get("cover_size", "Medium"))
        GameCard.set_show_titles(self.settings.get("show_card_titles", True))
        GameGrid.set_spacing(
            int(self.settings.get("card_column_spacing", 26)),
            int(self.settings.get("card_row_spacing", 34)),
        )

    def reload_library(self) -> None:
        self.games = load_games()
        self.selected_game = None
        self.invalidate_playtime_source_cache()
        self.rebuild_category_rows()
        self.refresh_library_view()
        self.clear_selection()

    def edit_selected_game(self) -> None:
        if self.selected_game is None:
            return

        selected_index = self.games.index(self.selected_game)
        dialog = GameDialog(self, self.selected_game, categories=self.category_options())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        updated_game = dialog.game()
        updated_game.category = self.canonical_category(updated_game.category)
        self.unhide_category(updated_game.category)
        self.games[selected_index] = updated_game
        self.selected_game = updated_game
        self.invalidate_playtime_source_cache()
        save_games(self.games)

        self.rebuild_category_rows()
        self.refresh_library_view()
        if self.game_grid is not None and updated_game in self.filtered_games():
            self.game_grid.select_game(updated_game)
            self.select_game(updated_game)
        else:
            self.clear_selection()

    def remove_selected_game(self) -> None:
        if self.selected_game is None:
            return

        answer = QMessageBox.question(
            self,
            "Remove Game",
            f"Remove '{self.selected_game.title}' from the library?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        archive_removed_game(self.selected_game)
        self.games.remove(self.selected_game)
        self.selected_game = None
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.rebuild_category_rows()
        self.refresh_library_view()
        self.clear_selection()

    def clear_selection(self) -> None:
        self.selected_game = None
        self.update_details_panel()
        if self.game_list is not None:
            self.game_list.clearSelection()
        if self.favorite_button is not None:
            self.favorite_button.setEnabled(False)
            self.favorite_button.setText("Add Favorite")
        if self.details_button is not None:
            self.details_button.setEnabled(False)
        if self.edit_button is not None:
            self.edit_button.setEnabled(False)
        if self.remove_button is not None:
            self.remove_button.setEnabled(False)
        if self.launch_button is not None:
            self.launch_button.setEnabled(False)

    def open_selected_game_details(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Game Details", "Select a game first.")
            return

        dialog = GameDetailsDialog(self.selected_game, self)
        dialog.exec()

    def open_selected_game_folder(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Open Game Folder", "Select a game first.")
            return

        if not self.selected_game.executable:
            QMessageBox.warning(self, "Open Game Folder", "This game has no executable path.")
            return

        executable = Path(self.selected_game.executable)
        folder = executable.parent
        if not folder.exists():
            QMessageBox.warning(
                self,
                "Open Game Folder",
                f"Game folder not found:\n{folder}",
            )
            return

        try:
            subprocess.Popen(["explorer", str(folder)])
        except OSError as error:
            QMessageBox.critical(self, "Open Game Folder", f"Could not open folder:\n{error}")

    def change_selected_game_cover(self) -> None:
        if self.selected_game is None:
            return

        cover, _ = QFileDialog.getOpenFileName(
            self,
            "Select Cover Image",
            str(Path.home()),
            "Image Files (*.png *.jpg *.jpeg *.bmp *.webp);;All Files (*.*)",
        )
        if not cover:
            return

        self.selected_game.cover = cover
        save_games(self.games)
        self.refresh_library_view()
        self.select_game(self.selected_game)

    def open_selected_game_cover(self) -> None:
        if self.selected_game is None:
            return

        cover = Path(self.selected_game.cover)
        if not cover.exists():
            QMessageBox.warning(self, "Open Cover", "Cover image not found.")
            return

        try:
            subprocess.Popen(["explorer", str(cover)])
        except OSError as error:
            QMessageBox.critical(self, "Open Cover", f"Could not open cover:\n{error}")

    def remove_selected_game_cover(self) -> None:
        if self.selected_game is None or not self.selected_game.cover:
            return

        answer = QMessageBox.question(
            self,
            "Remove Cover",
            f"Remove cover from '{self.selected_game.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.selected_game.cover = ""
        save_games(self.games)
        self.refresh_library_view()
        self.select_game(self.selected_game)

    def clear_selected_game_playtime(self) -> None:
        if self.selected_game is None:
            return

        answer = QMessageBox.question(
            self,
            "Clear Playtime Data",
            f"Clear all playtime data for '{self.selected_game.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.selected_game.total_play_seconds = 0
        self.selected_game.launch_count = 0
        self.selected_game.play_sessions = []
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.update_details_panel()
        self.refresh_library_view()
        if self.selected_game in self.filtered_games():
            self.select_game(self.selected_game)

    def update_favorite_button(self) -> None:
        if self.favorite_button is None or self.selected_game is None:
            return

        if self.selected_game.favorite:
            self.favorite_button.setText("Remove Favorite")
        else:
            self.favorite_button.setText("Add Favorite")

    def update_details_panel(self) -> None:
        if self.selected_game is None:
            if self.details_title_label is not None:
                self.details_title_label.setText("No game selected")
            if self.details_category_label is not None:
                self.details_category_label.setText("Category: -")
            if self.details_status_label is not None:
                self.details_status_label.setText("Status: -")
            if self.details_favorite_label is not None:
                self.details_favorite_label.setText("Favorite: -")
            if self.details_last_played_label is not None:
                self.details_last_played_label.setText("Last played: -")
            if self.details_playtime_label is not None:
                self.details_playtime_label.setText("Playtime: -")
            if self.details_launches_label is not None:
                self.details_launches_label.setText("Launches: -")
            if self.details_average_label is not None:
                self.details_average_label.setText("Average: -")
            if self.details_notes_label is not None:
                self.details_notes_label.setText("Notes: -")
                self.details_notes_label.setToolTip("")
            if self.details_path_label is not None:
                self.details_path_label.setText("Executable: -")
            return

        game = self.selected_game
        if self.details_title_label is not None:
            self.details_title_label.setText(game.title)
        if self.details_category_label is not None:
            self.details_category_label.setText(f"Category: {game.category}")
        if self.details_status_label is not None:
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            self.details_status_label.setText(f"Status: {status}")
        if self.details_favorite_label is not None:
            self.details_favorite_label.setText(f"Favorite: {'Yes' if game.favorite else 'No'}")
        if self.details_last_played_label is not None:
            last_played = format_last_played(game.last_played) or "Never"
            self.details_last_played_label.setText(f"Last played: {last_played}")
        if self.details_playtime_label is not None:
            self.details_playtime_label.setText(
                f"Playtime: {format_duration(game.total_play_seconds)}"
            )
        if self.details_launches_label is not None:
            self.details_launches_label.setText(f"Launches: {game.launch_count}")
        if self.details_average_label is not None:
            average_seconds = game.total_play_seconds // game.launch_count if game.launch_count else 0
            average_text = format_duration(average_seconds) if game.launch_count else "Never"
            self.details_average_label.setText(f"Average: {average_text}")
        if self.details_notes_label is not None:
            note_text = " ".join((game.notes or "").split())
            if note_text:
                preview = note_text if len(note_text) <= 120 else f"{note_text[:117]}..."
                self.details_notes_label.setText(f"Notes: {preview}")
                self.details_notes_label.setToolTip(game.notes)
            else:
                self.details_notes_label.setText("Notes: No notes")
                self.details_notes_label.setToolTip("Right-click this game and choose Edit Notes.")
        if self.details_path_label is not None:
            executable = game.executable or "Not set"
            self.details_path_label.setText(f"Executable: {executable}")

    def toggle_selected_favorite(self) -> None:
        if self.selected_game is None:
            return

        self.selected_game.favorite = not self.selected_game.favorite
        save_games(self.games)
        self.update_favorite_button()
        self.update_details_panel()
        self.refresh_library_view()

    def launch_selected_game(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Launch Game", "Select a game first.")
            return

        executable = Path(self.selected_game.executable)
        if not executable.exists():
            QMessageBox.warning(
                self,
                "Launch Game",
                f"Executable not found:\n{self.selected_game.executable}",
            )
            return

        try:
            launch_args = shlex.split(self.selected_game.launch_args)
        except ValueError as error:
            QMessageBox.warning(self, "Launch Game", f"Invalid launch arguments:\n{error}")
            return

        started_at = datetime.now()
        if self.selected_game.run_as_admin:
            process_handle = self.launch_as_admin(executable, self.selected_game.launch_args, ask=False)
            if process_handle is not None:
                self.mark_selected_game_played(started_at)
                self.track_admin_play_session(self.selected_game, started_at, process_handle)
            return

        try:
            process = subprocess.Popen([str(executable), *launch_args], cwd=str(executable.parent))
            self.mark_selected_game_played(started_at)
            self.track_play_session(self.selected_game, started_at, process)
        except OSError as error:
            if getattr(error, "winerror", None) == 740 and sys.platform == "win32":
                process_handle = self.launch_as_admin(executable, self.selected_game.launch_args)
                if process_handle is not None:
                    self.mark_selected_game_played(started_at)
                    self.track_admin_play_session(self.selected_game, started_at, process_handle)
                return

            QMessageBox.critical(self, "Launch Game", f"Could not launch game:\n{error}")

    def mark_selected_game_played(self, played_at: datetime | None = None) -> None:
        if self.selected_game is None:
            return

        self.selected_game.last_played = (played_at or datetime.now()).isoformat(timespec="seconds")
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.update_details_panel()
        self.refresh_library_view()

    def track_play_session(self, game: Game, started_at: datetime, process: subprocess.Popen) -> None:
        self.set_tracking_active(game)

        def wait_for_exit() -> None:
            process.wait()
            ended_at = datetime.now()
            duration_seconds = max(0, int((ended_at - started_at).total_seconds()))
            self.play_session_finished.emit(
                game,
                started_at.isoformat(timespec="seconds"),
                ended_at.isoformat(timespec="seconds"),
                duration_seconds,
            )

        threading.Thread(target=wait_for_exit, daemon=True).start()

    def track_admin_play_session(self, game: Game, started_at: datetime, process_handle: int) -> None:
        self.set_tracking_active(game)

        def wait_for_exit() -> None:
            ctypes.windll.kernel32.WaitForSingleObject(process_handle, 0xFFFFFFFF)
            ctypes.windll.kernel32.CloseHandle(process_handle)
            ended_at = datetime.now()
            duration_seconds = max(0, int((ended_at - started_at).total_seconds()))
            self.play_session_finished.emit(
                game,
                started_at.isoformat(timespec="seconds"),
                ended_at.isoformat(timespec="seconds"),
                duration_seconds,
            )

        threading.Thread(target=wait_for_exit, daemon=True).start()

    def finish_play_session(
        self,
        game: Game,
        started_at: str,
        ended_at: str,
        duration_seconds: int,
    ) -> None:
        if game not in self.games:
            self.clear_tracking_active(game)
            return

        self.clear_tracking_active(game)
        game.total_play_seconds += duration_seconds
        game.launch_count += 1
        if game.play_sessions is None:
            game.play_sessions = []
        game.play_sessions.append(
            {
                "started_at": started_at,
                "ended_at": ended_at,
                "duration_seconds": duration_seconds,
            }
        )
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        if self.selected_game == game:
            self.update_details_panel()
        self.refresh_library_view()

    def launch_as_admin(self, executable: Path, arguments: str = "", ask: bool = True) -> int | None:
        if ask:
            answer = QMessageBox.question(
                self,
                "Administrator Required",
                "This game requires administrator permission. Launch as administrator?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None

        class ShellExecuteInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("fMask", wintypes.ULONG),
                ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR),
                ("lpFile", wintypes.LPCWSTR),
                ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR),
                ("nShow", ctypes.c_int),
                ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", wintypes.LPVOID),
                ("lpClass", wintypes.LPCWSTR),
                ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD),
                ("hIcon", wintypes.HANDLE),
                ("hProcess", wintypes.HANDLE),
            ]

        execute_info = ShellExecuteInfo(
            cbSize=ctypes.sizeof(ShellExecuteInfo),
            fMask=0x00000040,
            hwnd=None,
            lpVerb="runas",
            lpFile=str(executable),
            lpParameters=arguments or None,
            lpDirectory=str(executable.parent),
            nShow=1,
        )

        if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(execute_info)):
            QMessageBox.critical(self, "Launch Game", "Could not launch with administrator permission.")
            return None

        return execute_info.hProcess
