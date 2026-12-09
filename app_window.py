import ctypes
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

from ctypes import wintypes

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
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
    QSystemTrayIcon,
    QApplication,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from dialogs import (
    CategoryGamesDialog,
    CompletionStatusSummaryDialog,
    EditNotesDialog,
    GameDialog,
    GameDetailsDialog,
    ManualPlaytimeDialog,
    MostPlayedChartDialog,
    PlaySessionsDialog,
    SessionDetailsDialog,
    SettingsDialog,
    StatusGamesDialog,
    game_icon_or_question,
)
from models import (
    DEFAULT_GAME_STATUS,
    GAME_STATUS_COLORS,
    GAME_STATUS_EMOJI,
    GAME_STATUS_OPTIONS,
    Game,
)
from storage import (
    ARCHIVE_FILE,
    BACKUPS_DIR,
    DATA_DIR,
    LIBRARY_FILE,
    add_backup_history,
    archive_removed_game,
    archived_game_matches,
    backup_game_preview,
    export_backup,
    export_game_backup,
    game_from_dict,
    import_backup,
    load_tracking_checkpoints,
    load_archived_game_records,
    load_archived_games,
    load_backup_history,
    load_games,
    load_settings,
    restore_archived_game_data,
    restore_game_dict,
    restore_game_backup,
    save_archived_games,
    save_games,
    save_settings,
    clear_tracking_checkpoints,
    remove_tracking_checkpoint,
    upsert_tracking_checkpoint,
    validate_backup,
)
from styles import accent_tokens, build_stylesheet, theme_tokens
from utils import build_app_icon, build_gear_icon, build_heart_icon, build_tracking_icon, format_duration, format_last_played, format_short_date, format_rating_value, populate_rating_combo, rating_color, rating_stars_text, resource_path, tinted_icon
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
    StatusBadgeLabel,
    WeeklyActivityHeatmap,
    executable_icon,
)


FILTER_SENTINEL = object()
ACTION_GREEN = "#22c55e"
RESTART_TRACKING_POLL_SECONDS = 2
class SortableTableWidgetItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key: object | None = None) -> None:
        super().__init__(text)
        self.sort_key = sort_key if sort_key is not None else text.casefold()

    def __lt__(self, other: QTableWidgetItem) -> bool:
        other_key = getattr(other, "sort_key", other.text().casefold())
        return self.sort_key < other_key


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
        self.playtime_refresh_button: QPushButton | None = None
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
        self.playtime_stars_label: QLabel | None = None
        self.playtime_meta_label: QLabel | None = None
        self.playtime_line_chart: LineChart | None = None
        self.playtime_line_context_label: QLabel | None = None
        self.playtime_line_mode_value = "Monthly"
        self.playtime_line_monthly_button: QPushButton | None = None
        self.playtime_line_daily_button: QPushButton | None = None
        self.playtime_line_month_combo: QComboBox | None = None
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
        self.tray_icon: QSystemTrayIcon | None = None
        self.auto_hidden_for_tracking = False
        self.force_quit_requested = False
        self.tracking_checkpoint_timers: dict[int, QTimer] = {}
        self.tracking_checkpoint_starts: dict[int, str] = {}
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
        self.statistics_most_played_games: list[Game] = []
        self.statistics_recent_table: QTableWidget | None = None
        self.statistics_refresh_button: QPushButton | None = None
        self.backup_active_count_label: QLabel | None = None
        self.backup_archived_count_label: QLabel | None = None
        self.backup_save_folder_count_label: QLabel | None = None
        self.backup_missing_exe_label: QLabel | None = None
        self.backup_data_size_label: QLabel | None = None
        self.backup_last_at_label: QLabel | None = None
        self.backup_last_size_label: QLabel | None = None
        self.backup_health_label: QLabel | None = None
        self.backup_health_icon_label: QLabel | None = None
        self.backup_library_path_label: QLabel | None = None
        self.backup_archive_path_label: QLabel | None = None
        self.backup_data_folder_label: QLabel | None = None
        self.backup_last_path_label: QLabel | None = None
        self.backup_protected_games_table: QTableWidget | None = None
        self.backup_history_table: QTableWidget | None = None
        self.backup_refresh_button: QPushButton | None = None
        self.statistics_dirty = True
        self.current_view_mode = "grid"
        self.empty_title_label: QLabel | None = None
        self.empty_description_label: QLabel | None = None
        self.details_title_label: QLabel | None = None
        self.details_category_label: QLabel | None = None
        self.details_status_label: QLabel | None = None
        self.details_rating_label: QLabel | None = None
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
        self.fullscreen_exit_button: QPushButton | None = None
        self.favorite_button: QPushButton | None = None
        self.details_button: QPushButton | None = None
        self._game_details_dialog_open = False
        self.edit_button: QPushButton | None = None
        self.locate_exe_button: QPushButton | None = None
        self.remove_button: QPushButton | None = None
        self.launch_button: QPushButton | None = None

        self.setWindowTitle("Lightweight Game Manager")
        self.setWindowIcon(build_app_icon())
        self.setup_tray_icon()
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
        QTimer.singleShot(0, self.recover_interrupted_play_sessions)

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
                self.sidebar_icon("all games.png"),
                "All Games",
                active=True,
                count_label=self.all_games_count,
                on_click=lambda: self.set_library_filter("all"),
                filter_key="library:all",
            )
        )
        layout.addWidget(
            self.nav_button(
                self.sidebar_icon("favorites.png"),
                "Favorites",
                count_label=self.favorite_games_count,
                on_click=lambda: self.set_library_filter("favorites"),
                filter_key="library:favorites",
            )
        )
        layout.addWidget(
            self.nav_button(
                self.sidebar_icon("recently played.png"),
                "Recently Played",
                count_label=self.recent_games_count,
                on_click=lambda: self.set_library_filter("recent"),
                filter_key="library:recent",
            )
        )
        layout.addWidget(
            self.nav_button(
                self.sidebar_icon("installed.png"),
                "Installed",
                count_label=self.installed_games_count,
                on_click=lambda: self.set_library_filter("installed"),
                filter_key="library:installed",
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
                self.sidebar_icon("playtime tracking.png"),
                "Playtime Tracking",
                count_label=self.playtime_games_count,
                on_click=lambda: self.set_library_filter("playtime"),
                filter_key="library:playtime",
            )
        )
        layout.addWidget(
            self.nav_button(
                self.sidebar_icon("statistics.png"),
                "Statistics",
                on_click=lambda: self.set_library_filter("statistics"),
                filter_key="library:statistics",
            )
        )
        layout.addWidget(
            self.nav_button(
                QIcon(str(resource_path("assets/backup&restore/Backup size.png"))),
                "Backup & Restore",
                on_click=lambda: self.set_library_filter("backup"),
                filter_key="library:backup",
            )
        )
        layout.addWidget(
            self.nav_button(
                self.sidebar_icon("settings.png"),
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

    def sidebar_icon(self, filename: str) -> QIcon:
        icon_path = resource_path(f"assets/sidebar ico/{filename}")
        return QIcon(str(icon_path)) if icon_path.exists() else QIcon()

    def favorite_state_icon(self, favorite: bool) -> QIcon:
        icon = self.sidebar_icon("unfavorite.png" if favorite else "favorites.png")
        return icon if not icon.isNull() else build_heart_icon()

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
        dot_color: str | None = None,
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
        elif dot_color is not None:
            dot_label = QLabel()
            dot_label.setObjectName("navColorDot")
            dot_label.setPixmap(color_dot_icon(dot_color, 10).pixmap(10, 10))
            dot_label.setFixedSize(18, 18)
            dot_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(dot_label)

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
            [
                "Name (A-Z)",
                "Name (Z-A)",
                "Recently Added",
                "Last Played",
                "Most Played",
                "Launch Count",
                "My Rating (High-Low)",
                "My Rating (Low-High)",
            ]
        )
        sort.setFixedWidth(160)
        sort.currentTextChanged.connect(self.set_sort_mode)
        self.sort_combo = sort
        fullscreen_exit = HoverButton("Exit Fullscreen")
        fullscreen_exit.setObjectName("fullscreenExitButton")
        fullscreen_exit.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarNormalButton))
        fullscreen_exit.setFixedHeight(40)
        fullscreen_exit.clicked.connect(self.exit_fullscreen_mode)
        fullscreen_exit.setVisible(False)
        self.fullscreen_exit_button = fullscreen_exit

        toolbar.addWidget(search)
        toolbar.addStretch()
        toolbar.addWidget(grid_button)
        toolbar.addWidget(list_button)
        toolbar.addWidget(sort)
        toolbar.addWidget(fullscreen_exit)
        self.library_toolbar = toolbar_container
        layout.addWidget(toolbar_container)

        self.main_header_icon = QLabel()
        self.main_header_icon.setObjectName("mainHeaderIcon")
        self.main_header_icon.setFixedSize(24, 24)
        self.main_header_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main_header_title = QLabel("All Games")
        self.main_header_title.setObjectName("mainHeaderTitle")
        self.main_header_subtitle = QLabel("0 games in your library")
        self.main_header_subtitle.setObjectName("mainHeaderSubtitle")

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        title_row.addWidget(self.main_header_icon)
        title_row.addWidget(self.main_header_title)
        title_row.addStretch()
        header.addLayout(title_row)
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
        self.game_list.rating_clicked.connect(self.open_game_details_for)
        self.game_list.missing_executable_requested.connect(self.locate_game_executable)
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
        self.content_stack.addWidget(self.build_backup_page())
        layout.addWidget(self.content_stack, 1)
        self.update_empty_state(self.filtered_games())

        self.details_panel = self.build_details_panel()
        layout.addWidget(self.details_panel)

        bottom = QHBoxLayout()
        add_game = HoverButton("Add Game")
        add_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogNewFolder))
        add_game.clicked.connect(self.add_game)
        launch_game = HoverButton("Launch Game")
        launch_game.setIcon(
            tinted_icon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay), ACTION_GREEN)
        )
        launch_game.clicked.connect(self.launch_selected_game)
        launch_game.setEnabled(False)
        self.launch_button = launch_game
        add_game.setFixedSize(140, 48)
        launch_game.setFixedHeight(48)
        launch_game.setMinimumWidth(180)
        bottom.addWidget(add_game)
        bottom.addStretch()
        bottom.addWidget(launch_game)
        layout.addLayout(bottom)

        return content

    def details_action_button(
        self,
        icon: QStyle.StandardPixmap | QIcon,
        tooltip: str,
        callback,
    ) -> QPushButton:
        button = QPushButton()
        button.setObjectName("detailsActionButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tooltip)
        button.setIcon(icon if isinstance(icon, QIcon) else self.style().standardIcon(icon))
        button.setIconSize(QSize(16, 16))
        button.setEnabled(False)
        button.clicked.connect(callback)
        return button

    def build_details_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("detailsPanel")
        panel.setFixedHeight(92)

        self.details_collapse_button = QPushButton("▲")
        self.details_collapse_button.setObjectName("detailsCollapseButton")
        self.details_collapse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_collapse_button.setToolTip("Hide quick stats")
        self.details_collapse_button.clicked.connect(self.toggle_details_panel)

        self.favorite_button = self.details_action_button(
            self.favorite_state_icon(False),
            "Add favorite",
            self.toggle_selected_favorite,
        )
        self.details_button = self.details_action_button(
            QStyle.StandardPixmap.SP_FileDialogInfoView,
            "View details",
            self.open_selected_game_details,
        )
        self.edit_button = self.details_action_button(
            QStyle.StandardPixmap.SP_FileDialogDetailedView,
            "Edit game",
            self.edit_selected_game,
        )
        self.locate_exe_button = self.details_action_button(
            QStyle.StandardPixmap.SP_FileDialogContentsView,
            "Locate executable",
            self.locate_selected_game_executable,
        )
        self.remove_button = self.details_action_button(
            QStyle.StandardPixmap.SP_TrashIcon,
            "Remove game",
            self.remove_selected_game,
        )

        self.details_title_label = QLabel("No game selected")
        self.details_title_label.setObjectName("detailsTitle")
        self.details_category_label = QLabel("Category: -")
        self.details_category_label.setObjectName("detailsMeta")
        self.details_status_label = StatusBadgeLabel()
        self.details_rating_label = QLabel("My Rating: -")
        self.details_rating_label.setObjectName("detailsRating")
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
        self.details_path_label.setWordWrap(True)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)
        top_row.addWidget(self.details_title_label, 1)
        top_row.addWidget(self.favorite_button)
        top_row.addWidget(self.details_button)
        top_row.addWidget(self.edit_button)
        top_row.addWidget(self.locate_exe_button)
        top_row.addWidget(self.remove_button)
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
        stats_row.addWidget(self.details_rating_label)
        stats_row.addWidget(self.details_playtime_label)
        stats_row.addWidget(self.details_launches_label)
        stats_row.addWidget(self.details_average_label)
        stats_row.addStretch()

        self.details_content_widget = QWidget()
        content_layout = QVBoxLayout(self.details_content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(4)
        content_layout.addLayout(meta_row)
        content_layout.addLayout(stats_row)
        content_layout.addWidget(self.details_path_label)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(5)
        layout.addLayout(top_row)
        layout.addWidget(self.details_content_widget)

        return panel

    def toggle_details_panel(self) -> None:
        self.details_collapsed = not self.details_collapsed
        if self.details_content_widget is not None:
            self.details_content_widget.setVisible(not self.details_collapsed)
        if self.details_collapse_button is not None:
            self.details_collapse_button.setText("▼" if self.details_collapsed else "▲")
            self.details_collapse_button.setToolTip(
                "Show quick stats" if self.details_collapsed else "Hide quick stats"
            )
        if self.details_panel is not None:
            self.details_panel.setFixedHeight(44 if self.details_collapsed else 92)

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
        refresh_button.clicked.connect(
            lambda: self.animate_refresh_button(refresh_button, self.refresh_playtime_page)
        )
        self.playtime_refresh_button = refresh_button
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
        self.playtime_cover_label.setTextFormat(Qt.TextFormat.RichText)
        self.playtime_cover_label.setWordWrap(True)
        self.playtime_title_label = QLabel("No game selected")
        self.playtime_title_label.setObjectName("detailHeroTitle")
        self.playtime_stars_label = QLabel(rating_stars_text(0))
        self.playtime_stars_label.setObjectName("detailStars")
        self.playtime_stars_label.setProperty("rated", False)
        self.playtime_meta_label = QLabel("-")
        self.playtime_meta_label.setObjectName("settingsNote")
        self.playtime_notes_label = QLabel("No notes yet.")
        self.playtime_notes_label.setObjectName("detailBodyText")
        self.playtime_notes_label.setWordWrap(True)
        self.playtime_notes_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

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
        hero_text.addWidget(self.playtime_stars_label)
        hero_text.addWidget(self.playtime_meta_label)
        hero_text.addLayout(action_row)
        hero_text.addStretch()

        hero_row = QHBoxLayout()
        hero_row.setContentsMargins(0, 0, 0, 0)
        hero_row.setSpacing(18)
        hero_row.addWidget(self.playtime_cover_label)
        hero_row.addLayout(hero_text, 1)
        hero_row.addWidget(self.playtime_notes_panel(), 1)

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
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Last Played",
                self.playtime_recent_label,
                "assets/playtime/recently_played.png",
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Launch Count",
                self.playtime_launches_label,
                "assets/playtime/total_launches.png",
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Average Session",
                self.playtime_average_label,
                "assets/playtime/average_session.png",
                icon_size=40,
            )
        )

        self.playtime_line_chart = LineChart()
        self.playtime_line_chart.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_line_chart.point_clicked.connect(self.open_playtime_line_chart_details)
        self.playtime_line_context_label = QLabel("")
        self.playtime_line_context_label.setObjectName("detailsMeta")
        self.playtime_line_monthly_button = QPushButton("Monthly")
        self.playtime_line_monthly_button.setObjectName("segmentButton")
        self.playtime_line_monthly_button.setCheckable(True)
        self.playtime_line_monthly_button.setChecked(True)
        self.playtime_line_monthly_button.clicked.connect(lambda: self.set_playtime_line_mode("Monthly"))
        self.playtime_line_daily_button = QPushButton("Daily")
        self.playtime_line_daily_button.setObjectName("segmentButton")
        self.playtime_line_daily_button.setCheckable(True)
        self.playtime_line_daily_button.clicked.connect(lambda: self.set_playtime_line_mode("Daily"))
        self.playtime_line_month_combo = QComboBox()
        self.playtime_line_month_combo.setFixedWidth(145)
        self.playtime_line_month_combo.currentIndexChanged.connect(self.set_playtime_line_month)
        self.playtime_line_month_combo.setVisible(False)
        playtime_line_mode_segment = QWidget()
        playtime_line_mode_segment.setObjectName("segmentedControl")
        playtime_line_mode_layout = QHBoxLayout(playtime_line_mode_segment)
        playtime_line_mode_layout.setContentsMargins(2, 2, 2, 2)
        playtime_line_mode_layout.setSpacing(2)
        playtime_line_mode_layout.addWidget(self.playtime_line_monthly_button)
        playtime_line_mode_layout.addWidget(self.playtime_line_daily_button)
        playtime_line_controls = QWidget()
        playtime_line_controls_layout = QHBoxLayout(playtime_line_controls)
        playtime_line_controls_layout.setContentsMargins(0, 0, 0, 0)
        playtime_line_controls_layout.setSpacing(8)
        playtime_line_controls_layout.addWidget(self.playtime_line_context_label)
        playtime_line_controls_layout.addWidget(self.playtime_line_month_combo)
        playtime_line_controls_layout.addWidget(playtime_line_mode_segment)
        self.playtime_month_chart = DonutChart()
        self.playtime_month_chart.set_empty_message("No monthly playtime yet")
        self.playtime_month_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.playtime_month_table = self.statistics_table(["Month", "Playtime", "Share"])
        self.configure_playtime_month_table()
        self.playtime_weekly_heatmap = WeeklyActivityHeatmap()
        self.playtime_weekly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_weekly_heatmap.cell_clicked.connect(self.open_playtime_weekly_activity_details)
        self.playtime_monthly_heatmap = MonthlyActivityHeatmap()
        self.playtime_monthly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.playtime_monthly_heatmap.cell_clicked.connect(self.open_playtime_monthly_activity_details)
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
        self.playtime_sessions_table = QTableWidget(0, 4)
        self.playtime_sessions_table.setObjectName("gameList")
        self.playtime_sessions_table.setHorizontalHeaderLabels(["Date", "Start", "End", "Duration"])
        self.playtime_sessions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.playtime_sessions_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.playtime_sessions_table.verticalHeader().setVisible(False)
        self.playtime_sessions_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.playtime_sessions_table.horizontalHeader().setStretchLastSection(False)
        self.playtime_sessions_table.horizontalHeader().setMinimumSectionSize(48)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.playtime_sessions_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.playtime_sessions_table.verticalHeader().setDefaultSectionSize(26)
        self.playtime_sessions_table.setIconSize(QSize(22, 22))
        self.playtime_sessions_table.itemDoubleClicked.connect(self.open_playtime_session_game)

        charts_row = QHBoxLayout()
        charts_row.setContentsMargins(0, 0, 0, 0)
        charts_row.setSpacing(12)
        charts_row.addWidget(
            self.playtime_table_panel(
                "Playtime Over Time",
                self.playtime_line_chart,
                playtime_line_controls,
            ),
            3,
        )
        charts_row.addWidget(self.playtime_month_panel(), 2)

        lower_row = QHBoxLayout()
        lower_row.setContentsMargins(0, 0, 0, 0)
        lower_row.setSpacing(12)
        lower_row.addWidget(self.playtime_table_panel("Recent Sessions", self.playtime_sessions_table), 1)
        lower_row.addWidget(self.playtime_activity_panel(), 1)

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
        icon_size: int = 22,
        icon_label_attr: str | None = None,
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
                icon_size,
                icon_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        icon_label.setPixmap(pixmap)
        icon_label.setFixedSize(icon_size + 4, icon_size + 4)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_label_attr is not None:
            setattr(self, icon_label_attr, icon_label)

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
        header_widget: QWidget | None = None,
    ) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel(title)
        title_label.setObjectName("detailsTitle")

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title_label)
        header.addStretch()
        if header_widget is not None:
            header.addWidget(header_widget)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(content)

        return panel

    def playtime_month_panel(self) -> QWidget:
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.playtime_month_chart, 5)
        row.addWidget(self.playtime_month_table, 4)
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

    def playtime_notes_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")
        panel.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        panel.customContextMenuRequested.connect(
            lambda position, widget=panel: self.open_playtime_notes_context_menu(widget.mapToGlobal(position))
        )

        title_label = QLabel("Notes Preview")
        title_label.setObjectName("detailsTitle")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        layout.addWidget(title_label)
        layout.addWidget(self.playtime_notes_label, 1)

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

    def build_backup_page(self) -> QWidget:
        scroll = SmoothScrollArea()
        scroll.setObjectName("statisticsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        page.setObjectName("statisticsPage")

        title = QLabel("Backup & Restore")
        title.setObjectName("emptyTitle")
        subtitle = QLabel("Protect your local library data, covers, settings, and archived history.")
        subtitle.setObjectName("emptyDescription")
        subtitle.setWordWrap(True)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(4)
        title_layout.addWidget(title)
        title_layout.addWidget(subtitle)

        refresh_button = HoverButton("Refresh")
        refresh_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh_button.setFixedSize(120, 38)
        refresh_button.clicked.connect(
            lambda: self.animate_refresh_button(refresh_button, self.refresh_backup_page)
        )
        self.backup_refresh_button = refresh_button

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)
        header.addLayout(title_layout, 1)
        header.addWidget(refresh_button, 0, Qt.AlignmentFlag.AlignTop)

        self.backup_active_count_label = QLabel("0")
        self.backup_archived_count_label = QLabel("0")
        self.backup_save_folder_count_label = QLabel("0")
        self.backup_missing_exe_label = QLabel("0")
        self.backup_data_size_label = QLabel("0 KB")
        self.backup_last_at_label = QLabel("Never")
        self.backup_last_size_label = QLabel("-")
        self.backup_health_label = QLabel("Needs Backup")

        overview_row = QHBoxLayout()
        overview_row.setContentsMargins(0, 0, 0, 0)
        overview_row.setSpacing(12)
        overview_row.addWidget(
            self.playtime_stat_card(
                "Last Backup",
                self.backup_last_at_label,
                "assets/backup&restore/Last Backup.png",
                icon_size=40,
            )
        )
        overview_row.addWidget(
            self.playtime_stat_card(
                "Backup Size",
                self.backup_last_size_label,
                "assets/backup&restore/Backup size.png",
                icon_size=40,
            )
        )
        overview_row.addWidget(
            self.playtime_stat_card(
                "Health Status",
                self.backup_health_label,
                "assets/backup&restore/Health Status bad.png",
                icon_size=40,
                icon_label_attr="backup_health_icon_label",
            )
        )
        overview_row.addWidget(
            self.playtime_stat_card(
                "Missing EXE",
                self.backup_missing_exe_label,
                "assets/backup&restore/Missing EXE.png",
                icon_size=40,
            )
        )

        library_row = QHBoxLayout()
        library_row.setContentsMargins(0, 0, 0, 0)
        library_row.setSpacing(12)
        library_row.addWidget(
            self.playtime_stat_card(
                "Active Games",
                self.backup_active_count_label,
                "assets/backup&restore/Active Games.png",
                icon_size=40,
            )
        )
        archive_records_card = self.playtime_stat_card(
            "Archived Records",
            self.backup_archived_count_label,
            "assets/backup&restore/Archived Records.png",
            icon_size=40,
        )
        archive_records_card.setCursor(Qt.CursorShape.PointingHandCursor)
        archive_records_card.setToolTip("Open archived game records.")
        archive_records_card.mousePressEvent = lambda event: self.open_backup_archive_records_dialog()
        library_row.addWidget(archive_records_card)
        library_row.addWidget(
            self.playtime_stat_card(
                "Save Folders",
                self.backup_save_folder_count_label,
                "assets/backup&restore/Save Folders.png",
                icon_size=40,
            )
        )
        library_row.addWidget(
            self.playtime_stat_card(
                "Data Size",
                self.backup_data_size_label,
                "assets/backup&restore/Data Size.png",
                icon_size=40,
            )
        )

        export_button = HoverButton("Export Full Library")
        export_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton))
        export_button.clicked.connect(self.export_library_backup)

        restore_point_button = HoverButton("Create Restore Point")
        restore_point_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton))
        restore_point_button.clicked.connect(self.create_restore_point)

        import_button = HoverButton("Import Full Library")
        import_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton))
        import_button.clicked.connect(self.import_library_backup)

        restore_game_button = HoverButton("Restore Games")
        restore_game_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton))
        restore_game_button.clicked.connect(self.restore_game_backup_from_file)

        validate_button = HoverButton("Validate File")
        validate_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton))
        validate_button.clicked.connect(self.validate_library_backup)

        validate_last_button = HoverButton("Validate Last")
        validate_last_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton))
        validate_last_button.clicked.connect(self.validate_last_backup)

        open_last_button = HoverButton("Open Last Backup")
        open_last_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        open_last_button.clicked.connect(self.open_last_backup_folder)

        open_folder_button = HoverButton("Open Data Folder")
        open_folder_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        open_folder_button.clicked.connect(self.open_data_folder)

        reload_button = HoverButton("Reload Library")
        reload_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        reload_button.clicked.connect(self.reload_library_from_backup_page)

        action_panel = self.backup_actions_panel(
            [
                (
                    "Primary",
                    [
                        (
                            "Create Restore Point",
                            "Quick local safety backup before risky changes.",
                            restore_point_button,
                        ),
                        (
                            "Export Full Library",
                            "Create a portable full-library zip with games, covers, settings, and history.",
                            export_button,
                        ),
                        (
                            "Import Full Library",
                            "Merge or overwrite your whole library from a full-library backup.",
                            import_button,
                        ),
                        (
                            "Restore Games",
                            "Restore one or more games from a selected-games backup zip.",
                            restore_game_button,
                        ),
                    ],
                ),
                (
                    "Validation",
                    [
                        (
                            "Validate Backup File",
                            "Inspect any backup zip without importing or restoring.",
                            validate_button,
                        ),
                        (
                            "Validate Last Backup",
                            "Check the most recently exported backup.",
                            validate_last_button,
                        ),
                    ],
                ),
                (
                    "Locations",
                    [
                        (
                            "Open Last Backup Folder",
                            "Open the folder containing the latest exported backup.",
                            open_last_button,
                        ),
                        (
                            "Open Data Folder",
                            "Open the local app data folder.",
                            open_folder_button,
                        ),
                    ],
                ),
                (
                    "Maintenance",
                    [
                        (
                            "Reload Library",
                            "Reload games and archived records from disk.",
                            reload_button,
                        ),
                    ],
                ),
            ]
        )

        self.backup_data_folder_label = self.backup_path_label(str(DATA_DIR))
        self.backup_library_path_label = self.backup_path_label(str(LIBRARY_FILE))
        self.backup_archive_path_label = self.backup_path_label(str(ARCHIVE_FILE))
        self.backup_last_path_label = self.backup_path_label("No backup exported yet.")
        self.backup_history_table = self.statistics_table(["Date", "Action", "Status"])
        self.configure_backup_history_table()

        details_panel = self.backup_details_panel()
        self.backup_protected_games_table = self.statistics_table(["Game", "Executable", "Cover", "Save Folder"])
        self.configure_backup_protected_games_table()

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(12)
        content_row.addWidget(action_panel, 1)
        content_row.addWidget(details_panel, 1)

        note = QLabel(
            "Tip: use Merge when moving between PCs. It keeps current data and combines matching games by game_id first."
        )
        note.setObjectName("settingsNote")
        note.setWordWrap(True)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(14)
        layout.addLayout(header)
        layout.addLayout(overview_row)
        layout.addLayout(library_row)
        layout.addLayout(content_row, 1)
        layout.addWidget(self.playtime_table_panel("Protected Games", self.backup_protected_games_table), 1)
        layout.addWidget(note)

        scroll.setWidget(page)
        return scroll

    def backup_path_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("detailBodyText")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def configure_backup_protected_games_table(self) -> None:
        if self.backup_protected_games_table is None:
            return

        table = self.backup_protected_games_table
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

    def configure_backup_history_table(self) -> None:
        if self.backup_history_table is None:
            return

        table = self.backup_history_table
        table.setMinimumHeight(190)
        table.setMaximumHeight(220)
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Date", "Action", "Status"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.setMinimumHeight(220)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self.open_backup_history_context_menu)
        table.itemDoubleClicked.connect(lambda item: self.show_backup_history_details(item.row()))

    def backup_actions_panel(
        self,
        sections: list[tuple[str, list[tuple[str, str, QPushButton]]]],
    ) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Backup Actions")
        title_label.setObjectName("detailsTitle")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)

        for section_title, actions in sections:
            section_label = QLabel(section_title.upper())
            section_label.setObjectName("sectionLabel")
            layout.addWidget(section_label)

            for title, description, button in actions:
                row = QFrame()
                row.setObjectName("detailsPanel")
                row.setMinimumHeight(64)

                row_title = QLabel(title)
                row_title.setObjectName("detailsTitle")
                row_description = QLabel(description)
                row_description.setObjectName("detailsMeta")
                row_description.setWordWrap(True)

                text_layout = QVBoxLayout()
                text_layout.setContentsMargins(0, 0, 0, 0)
                text_layout.setSpacing(2)
                text_layout.addWidget(row_title)
                text_layout.addWidget(row_description)

                button.setFixedHeight(34)
                button.setMinimumWidth(132)

                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(12, 8, 12, 8)
                row_layout.setSpacing(12)
                row_layout.addLayout(text_layout, 1)
                row_layout.addWidget(button)
                layout.addWidget(row)

        layout.addStretch()
        return panel

    def backup_details_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")

        title_label = QLabel("Local Data")
        title_label.setObjectName("detailsTitle")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        data_folder_title = QLabel("Data folder")
        data_folder_title.setObjectName("detailsMeta")
        library_title = QLabel("Library file")
        library_title.setObjectName("detailsMeta")
        archive_title = QLabel("Archived history file")
        archive_title.setObjectName("detailsMeta")
        last_backup_title = QLabel("Last backup file")
        last_backup_title.setObjectName("detailsMeta")
        history_title = QLabel("Backup activity")
        history_title.setObjectName("detailsMeta")
        view_all_history_button = HoverButton("View All")
        view_all_history_button.setFixedSize(82, 30)
        view_all_history_button.clicked.connect(self.open_backup_history_dialog)
        history_header = QWidget()
        history_header_layout = QHBoxLayout(history_header)
        history_header_layout.setContentsMargins(0, 0, 0, 0)
        history_header_layout.setSpacing(8)
        history_header_layout.addWidget(history_title)
        history_header_layout.addStretch()
        history_header_layout.addWidget(view_all_history_button)

        layout.addWidget(data_folder_title)
        layout.addWidget(self.backup_data_folder_label)
        layout.addWidget(library_title)
        layout.addWidget(self.backup_library_path_label)
        layout.addWidget(archive_title)
        layout.addWidget(self.backup_archive_path_label)
        layout.addWidget(last_backup_title)
        layout.addWidget(self.backup_last_path_label)
        layout.addWidget(history_header)
        layout.addWidget(self.backup_history_table)
        layout.addStretch()
        return panel

    def animate_refresh_button(self, button: QPushButton, callback) -> None:
        if button.property("refreshing"):
            return

        original_icon = button.icon()
        original_text = button.text()
        base_pixmap = original_icon.pixmap(18, 18)
        button.setProperty("refreshing", True)
        button.setEnabled(False)
        button.setText("Refreshing...")

        callback()

        if base_pixmap.isNull():
            button.setText("Updated")

            def reset_plain_button() -> None:
                button.setText(original_text)
                button.setIcon(original_icon)
                button.setEnabled(True)
                button.setProperty("refreshing", False)

            QTimer.singleShot(700, reset_plain_button)
            return

        frame = {"index": 0}
        total_frames = 14
        timer = QTimer(self)
        timer.setInterval(28)

        def tick() -> None:
            frame["index"] += 1
            angle = (360 / total_frames) * frame["index"]
            rotated = base_pixmap.transformed(
                QTransform().rotate(angle),
                Qt.TransformationMode.SmoothTransformation,
            )
            button.setIcon(QIcon(rotated))

            if frame["index"] >= total_frames:
                timer.stop()
                timer.deleteLater()
                button.setIcon(original_icon)
                button.setText("Updated")

                def reset_button() -> None:
                    button.setText(original_text)
                    button.setIcon(original_icon)
                    button.setEnabled(True)
                    button.setProperty("refreshing", False)

                QTimer.singleShot(700, reset_button)

        timer.timeout.connect(tick)
        timer.start()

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
        refresh_button.clicked.connect(
            lambda: self.animate_refresh_button(
                refresh_button,
                lambda: self.refresh_statistics_page(force=True),
            )
        )
        self.statistics_refresh_button = refresh_button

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
                "assets/statistics/total playgames.png",
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Total Playtime",
                self.statistics_total_playtime_label,
                "assets/statistics/total playtime.png",
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Average Playtime",
                self.statistics_average_playtime_label,
                "assets/statistics/average playtime.png",
                icon_size=40,
            )
        )
        stats_row.addWidget(
            self.playtime_stat_card(
                "Completed Games",
                self.statistics_completed_games_label,
                "assets/statistics/games completed.png",
                icon_size=40,
            )
        )

        self.statistics_category_table = self.statistics_table(["Category", "Games", "Playtime"])
        self.configure_category_playtime_table()
        self.statistics_category_table.itemClicked.connect(self.open_statistics_category_games)
        self.statistics_category_chart = DonutChart()
        self.statistics_category_chart.set_empty_message("No category playtime yet")
        self.statistics_category_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.statistics_category_chart.label_clicked.connect(self.open_statistics_category_games_by_category)
        self.statistics_playtime_over_time_chart = LineChart()
        self.statistics_playtime_over_time_chart.set_empty_message("No playtime data yet")
        self.statistics_playtime_over_time_chart.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.statistics_playtime_over_time_chart.point_clicked.connect(self.open_statistics_month_details)
        self.statistics_status_chart = DonutChart()
        self.statistics_status_chart.set_empty_message("No completion status data yet")
        self.statistics_status_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        self.statistics_status_chart.label_clicked.connect(self.open_statistics_status_games_by_status)
        self.statistics_status_chart.center_clicked.connect(self.open_statistics_status_summary)
        self.statistics_status_table = self.statistics_table(["Status", "Games", "Percent"])
        self.configure_completion_status_table()
        self.statistics_status_table.itemClicked.connect(self.open_statistics_status_games)
        self.statistics_most_played_chart = PlaytimeBarChart()
        self.statistics_most_played_chart.set_accent_color(accent_tokens(self.settings)["main"])
        self.statistics_most_played_chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
        )
        self.statistics_most_played_chart.bar_clicked.connect(self.open_statistics_most_played_game)
        self.statistics_most_played_table = self.statistics_table(["Game", "Playtime", "Launches"])
        self.statistics_most_played_table.itemDoubleClicked.connect(self.open_statistics_most_played_table_game)
        self.statistics_recent_table = self.statistics_table(["Game", "Date", "Duration"])
        self.statistics_weekly_heatmap = WeeklyActivityHeatmap()
        self.statistics_weekly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.statistics_weekly_heatmap.cell_clicked.connect(self.open_statistics_weekly_activity_details)
        self.statistics_monthly_heatmap = MonthlyActivityHeatmap()
        self.statistics_monthly_heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        self.statistics_monthly_heatmap.cell_clicked.connect(self.open_statistics_monthly_activity_details)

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

    def set_statistics_empty_row(self, table: QTableWidget, title: str, helper: str = "Launch a game to start tracking") -> None:
        table.setRowCount(1)
        item = QTableWidgetItem(f"{title} - {helper}")
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        table.setItem(0, 0, item)
        table.setSpan(0, 0, 1, table.columnCount())

    def clear_statistics_empty_span(self, table: QTableWidget) -> None:
        if table.rowCount():
            table.setSpan(0, 0, 1, 1)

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

    def configure_playtime_month_table(self) -> None:
        if self.playtime_month_table is None:
            return

        table = self.playtime_month_table
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setWordWrap(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setMinimumSectionSize(36)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().setDefaultSectionSize(24)
        table.setMinimumWidth(190)
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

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
                dot_color=category_color(category),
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
        if self.sort_mode in {"Rating (High-Low)", "My Rating (High-Low)"}:
            return sorted(games, key=lambda game: (-float(game.rating or 0), game.title.casefold()))
        if self.sort_mode in {"Rating (Low-High)", "My Rating (Low-High)"}:
            return sorted(games, key=lambda game: (float(game.rating or 0), game.title.casefold()))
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

        if self.active_library_filter in {"playtime", "statistics", "backup"}:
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
            icon = color_dot_icon(category_color(self.active_category), 18)
        elif self.active_library_filter == "favorites":
            title = "Favorites"
            subtitle = f"{len(visible_games)} favorite games"
            icon = self.sidebar_icon("favorites.png")
        elif self.active_library_filter == "recent":
            title = "Recently Played"
            subtitle = f"{len(visible_games)} recently played games"
            icon = self.sidebar_icon("recently played.png")
        elif self.active_library_filter == "installed":
            title = "Installed Games"
            subtitle = f"{len(visible_games)} games with valid executable paths"
            icon = self.sidebar_icon("installed.png")
        else:
            title = "All Games"
            subtitle = f"{len(visible_games)} games in your library"
            icon = self.sidebar_icon("all games.png")

        self.main_header_icon.setPixmap(icon.pixmap(22, 22))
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

    def set_playtime_line_mode(self, mode: str) -> None:
        self.playtime_line_mode_value = "Daily" if mode == "Daily" else "Monthly"
        if self.playtime_line_monthly_button is not None:
            self.playtime_line_monthly_button.blockSignals(True)
            self.playtime_line_monthly_button.setChecked(self.playtime_line_mode_value == "Monthly")
            self.playtime_line_monthly_button.blockSignals(False)
        if self.playtime_line_daily_button is not None:
            self.playtime_line_daily_button.blockSignals(True)
            self.playtime_line_daily_button.setChecked(self.playtime_line_mode_value == "Daily")
            self.playtime_line_daily_button.blockSignals(False)
        if self.playtime_line_month_combo is not None:
            self.playtime_line_month_combo.setVisible(self.playtime_line_mode_value == "Daily")
        self.refresh_playtime_page()

    def playtime_line_mode(self) -> str:
        return self.playtime_line_mode_value

    def set_playtime_line_month(self, index: int) -> None:
        if self.playtime_line_month_combo is None:
            return

        value = self.playtime_line_month_combo.itemData(index)
        selected_month = self.parse_session_time(value) if value else None
        if selected_month is None:
            return

        self.playtime_heatmap_selected_month = selected_month
        self.refresh_playtime_page()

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

    def rebuild_playtime_line_month_combo(
        self,
        activity_months: set[datetime],
        selected_month: datetime,
    ) -> None:
        if self.playtime_line_month_combo is None:
            return

        current_month = self.current_heatmap_month_start()
        periods = sorted(set(activity_months) | {current_month}, reverse=True)
        combo = self.playtime_line_month_combo
        combo.blockSignals(True)
        combo.clear()
        for period in periods:
            label = "This Month" if period == current_month else self.heatmap_month_label(period)
            if period == current_month and period not in activity_months:
                label += " (No Activity)"
            combo.addItem(label, period.isoformat(timespec="seconds"))

        selected_index = combo.findData(selected_month.isoformat(timespec="seconds"))
        combo.setCurrentIndex(max(0, selected_index))
        combo.setVisible(self.playtime_line_mode() == "Daily")
        combo.blockSignals(False)

    def playtime_focus_candidates(self) -> list[Game]:
        games = sorted(self.playtime_source_games(), key=lambda game: game.title.casefold())
        games = sorted(games, key=lambda game: game.total_play_seconds, reverse=True)
        return sorted(games, key=lambda game: game.last_played or "", reverse=True)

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
        last_played = format_short_date(game.last_played) or "Never"

        if self.playtime_title_label is not None:
            self.playtime_title_label.setText(game.title)
        if self.playtime_stars_label is not None:
            self.playtime_stars_label.setText(rating_stars_text(game.rating))
            self.playtime_stars_label.setProperty("rated", bool(game.rating))
            self.playtime_stars_label.setVisible(self.settings.get("show_playtime_rating", True))
            self.playtime_stars_label.style().unpolish(self.playtime_stars_label)
            self.playtime_stars_label.style().polish(self.playtime_stars_label)
        if self.playtime_meta_label is not None:
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            self.playtime_meta_label.setText(f"{game.category or 'Uncategorized'}  |  {status}")
        if self.playtime_cover_label is not None:
            self.playtime_cover_label.clear()
            self.playtime_cover_label.setText(self.playtime_cover_placeholder_text(game))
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
                date_item = QTableWidgetItem(start_time.strftime("%m/%d/%y") if start_time else "")
                start_item = QTableWidgetItem(start_time.strftime("%I:%M %p") if start_time else "")
                end_item = QTableWidgetItem(end_time.strftime("%I:%M %p") if end_time else "")
                for table_item in (date_item, start_item, end_item):
                    table_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.playtime_sessions_table.setItem(row, 0, date_item)
                self.playtime_sessions_table.setItem(row, 1, start_item)
                self.playtime_sessions_table.setItem(row, 2, end_item)
                duration_item = QTableWidgetItem(format_duration(duration_seconds))
                duration_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.playtime_sessions_table.setItem(row, 3, duration_item)
                self.playtime_sessions_table.setRowHeight(row, 26)

        if self.playtime_notes_label is not None:
            self.playtime_notes_label.setText(game.notes or "No notes yet.")

    def playtime_cover_placeholder_text(self, game: Game) -> str:
        title = escape(game.title.strip() or "Untitled Game")
        category = escape(game.category.strip() or "Uncategorized")
        return (
            "<div align='center' style='padding:6px;'>"
            f"<div style='font-size:14px; font-weight:700;'>{title}</div>"
            f"<div style='font-size:11px; font-weight:400; margin-top:8px;'>{category}</div>"
            "</div>"
        )

    def refresh_focused_playtime_charts(self, game: Game, session_rows: list[tuple[Game, dict]]) -> None:
        current_year = datetime.now().year
        monthly_totals = {month: 0 for month in range(1, 13)}
        activity_weeks: set[datetime] = set()
        activity_months: set[datetime] = set()
        for _game, session in session_rows:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is not None and started_at.year == current_year:
                monthly_totals[started_at.month] += int(session.get("duration_seconds", 0))
            activity_weeks.update(self.session_activity_weeks(session))
            activity_months.update(self.session_activity_months(session))

        week_start = self.selected_playtime_heatmap_week_start(activity_weeks)
        month_start = self.selected_playtime_heatmap_month_start(activity_months)
        self.playtime_heatmap_selected_week = week_start
        self.playtime_heatmap_selected_month = month_start
        self.rebuild_playtime_line_month_combo(activity_months, month_start)

        if self.playtime_line_chart is not None:
            if self.playtime_line_mode() == "Daily":
                month_label = month_start.strftime("%B %Y")
                if self.playtime_line_context_label is not None:
                    self.playtime_line_context_label.setText("Daily")
                self.playtime_line_chart.set_empty_message(f"No sessions recorded for {month_label}")
                day_totals = self.monthly_activity_heatmap_data(session_rows, month_start)
                days_in_month = (self.next_month_start(month_start) - month_start).days
                self.playtime_line_chart.set_data(
                    [
                        (str(day), day_totals.get(day, 0))
                        for day in range(1, days_in_month + 1)
                    ]
                )
            else:
                if self.playtime_line_context_label is not None:
                    self.playtime_line_context_label.setText(f"Monthly - {current_year}")
                self.playtime_line_chart.set_empty_message(f"No playtime recorded in {current_year}")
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
                month_item = QTableWidgetItem(month)
                playtime_item = QTableWidgetItem(format_duration(seconds))
                share_item = QTableWidgetItem(f"{share:.0f}%")
                for item in (month_item, playtime_item, share_item):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.playtime_month_table.setItem(row, 0, month_item)
                self.playtime_month_table.setItem(row, 1, playtime_item)
                self.playtime_month_table.setItem(row, 2, share_item)
                self.playtime_month_table.setRowHeight(row, 24)

        if self.playtime_weekly_heatmap is not None:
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

    def focus_playtime_game(self, game: Game, refresh: bool = True) -> None:
        self.playtime_focus_game = game
        self.playtime_focus_key = self.playtime_game_key(game)
        if refresh and self.active_library_filter == "playtime":
            self.refresh_playtime_page()

    def set_tracking_active(self, game: Game) -> None:
        self.active_tracking_games[id(game)] = game
        self.focus_playtime_game(game)
        self.update_tracking_status()

    def clear_tracking_active(self, game: Game) -> None:
        self.active_tracking_games.pop(id(game), None)
        self.update_tracking_status()

    def start_tracking_checkpoint(self, game: Game, started_at: datetime) -> None:
        started_text = started_at.isoformat(timespec="seconds")
        self.tracking_checkpoint_starts[id(game)] = started_text

        def write_checkpoint() -> None:
            upsert_tracking_checkpoint(
                {
                    "game_id": game.game_id,
                    "title": game.title,
                    "started_at": started_text,
                    "last_seen_at": datetime.now().isoformat(timespec="seconds"),
                }
            )

        write_checkpoint()
        existing_timer = self.tracking_checkpoint_timers.pop(id(game), None)
        if existing_timer is not None:
            existing_timer.stop()
            existing_timer.deleteLater()

        timer = QTimer(self)
        timer.setInterval(60000)
        timer.timeout.connect(write_checkpoint)
        timer.start()
        self.tracking_checkpoint_timers[id(game)] = timer

    def stop_tracking_checkpoint(self, game: Game, started_at: str) -> None:
        timer = self.tracking_checkpoint_timers.pop(id(game), None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        self.tracking_checkpoint_starts.pop(id(game), None)
        remove_tracking_checkpoint(game.game_id, started_at)

    def recover_interrupted_play_sessions(self) -> None:
        checkpoints = load_tracking_checkpoints()
        if not checkpoints:
            return

        games_by_id = {game.game_id: game for game in self.games}
        recoverable: list[tuple[Game, dict, int]] = []
        for checkpoint in checkpoints:
            game = games_by_id.get(checkpoint.get("game_id", ""))
            if game is None:
                continue
            try:
                started_at = datetime.fromisoformat(checkpoint.get("started_at", ""))
                last_seen_at = datetime.fromisoformat(checkpoint.get("last_seen_at", ""))
            except ValueError:
                continue
            duration_seconds = max(0, int((last_seen_at - started_at).total_seconds()))
            if duration_seconds <= 0:
                continue
            recoverable.append((game, checkpoint, duration_seconds))

        if not recoverable:
            clear_tracking_checkpoints()
            return

        preview = "\n".join(
            f"- {game.title}: {format_duration(duration_seconds)}"
            for game, _checkpoint, duration_seconds in recoverable[:6]
        )
        if len(recoverable) > 6:
            preview += f"\n...and {len(recoverable) - 6} more."

        answer = QMessageBox.question(
            self,
            "Recover Playtime Session",
            "An unfinished tracked session was found, possibly from a crash, blackout, or forced shutdown.\n\n"
            f"{preview}\n\n"
            "Recover this playtime using the last saved checkpoint?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )

        if answer != QMessageBox.StandardButton.Yes:
            clear_tracking_checkpoints()
            return

        recovered_count = 0
        recovered_seconds = 0
        for game, checkpoint, duration_seconds in recoverable:
            started_at = checkpoint.get("started_at", "")
            ended_at = checkpoint.get("last_seen_at", "")
            if not started_at or not ended_at:
                continue
            if game.play_sessions is None:
                game.play_sessions = []
            duplicate = any(
                session.get("started_at") == started_at and session.get("ended_at") == ended_at
                for session in game.play_sessions
            )
            if duplicate:
                continue
            game.play_sessions.append(
                {
                    "started_at": started_at,
                    "ended_at": ended_at,
                    "duration_seconds": duration_seconds,
                    "recovered": True,
                }
            )
            game.total_play_seconds += duration_seconds
            game.launch_count += 1
            game.last_played = ended_at
            recovered_count += 1
            recovered_seconds += duration_seconds

        clear_tracking_checkpoints()
        if recovered_count:
            self.invalidate_playtime_source_cache()
            self.mark_statistics_dirty()
            save_games(self.games)
            self.refresh_library_view()
            self.refresh_playtime_page()
            self.show_recovery_message(recovered_count, recovered_seconds)

    def show_recovery_message(self, recovered_count: int, recovered_seconds: int) -> None:
        message = (
            f"Recovered {recovered_count} interrupted play session(s) "
            f"({format_duration(recovered_seconds)})."
        )
        if self.tray_icon is not None:
            self.tray_icon.show()
            self.tray_icon.showMessage(
                "Playtime recovered",
                message,
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )
            return

        QMessageBox.information(self, "Playtime Recovered", message)

    def update_tracking_status(self) -> None:
        if (
            self.tracking_dot_label is None
            or self.tracking_icon_label is None
            or self.tracking_text_label is None
        ):
            return

        active_games = list(self.active_tracking_games.values())
        is_active = bool(active_games)
        self.update_tray_tracking_icon(is_active)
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
        icon = executable_icon(game.executable, game.icon_path)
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
        dialog = MostPlayedChartDialog(
            self.playtime_games(),
            self.settings,
            self.open_single_game_playtime_details,
            self,
        )
        dialog.exec()

    def open_statistics_month_details(self, month_label: str, _seconds: int) -> None:
        try:
            month_number = datetime.strptime(month_label, "%b").month
        except ValueError:
            return

        current_year = datetime.now().year
        month_start = datetime(current_year, month_number, 1)
        month_title = month_start.strftime("%B %Y")
        rows: list[tuple[Game, int, int, int]] = []
        total_seconds = 0
        total_sessions = 0

        for game in self.playtime_source_games():
            game_total = 0
            session_count = 0
            longest_session = 0
            for session in game.play_sessions or []:
                started_at = self.parse_session_time(session.get("started_at", ""))
                if started_at is None or started_at.year != current_year or started_at.month != month_number:
                    continue
                duration_seconds = int(session.get("duration_seconds", 0))
                game_total += duration_seconds
                session_count += 1
                longest_session = max(longest_session, duration_seconds)

            if session_count:
                rows.append((game, game_total, session_count, longest_session))
                total_seconds += game_total
                total_sessions += session_count

        rows.sort(key=lambda row: (-row[1], row[0].title.casefold()))

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Playtime Details - {month_title}")
        dialog.setMinimumSize(720, 460)

        title = QLabel(month_title)
        title.setObjectName("emptyTitle")
        subtitle = QLabel(
            f"{format_duration(total_seconds)} total playtime across {total_sessions} session(s)."
        )
        subtitle.setObjectName("emptyDescription")
        subtitle.setWordWrap(True)

        table = QTableWidget(len(rows), 4)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Game", "Playtime", "Sessions", "Longest"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setIconSize(QSize(22, 22))
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        for row_index, (game, game_total, session_count, longest_session) in enumerate(rows):
            game_item = QTableWidgetItem(game.title)
            game_item.setIcon(game_icon_or_question(game.executable, cached_icon_path=game.icon_path))
            playtime_item = QTableWidgetItem(format_duration(game_total))
            sessions_item = QTableWidgetItem(str(session_count))
            longest_item = QTableWidgetItem(format_duration(longest_session))
            for item in (playtime_item, sessions_item, longest_item):
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row_index, 0, game_item)
            table.setItem(row_index, 1, playtime_item)
            table.setItem(row_index, 2, sessions_item)
            table.setItem(row_index, 3, longest_item)

        if not rows:
            table.setRowCount(1)
            empty_item = QTableWidgetItem("No sessions recorded for this month.")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(0, 0, empty_item)
            table.setSpan(0, 0, 1, 4)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(table, 1)
        layout.addWidget(buttons)

        dialog.exec()

    def session_interval(self, session: dict) -> tuple[datetime, datetime] | None:
        started_at = self.parse_session_time(session.get("started_at", ""))
        if started_at is None:
            return None

        duration_seconds = int(session.get("duration_seconds", 0))
        ended_at = self.parse_session_time(session.get("ended_at", ""))
        if ended_at is None:
            ended_at = started_at + timedelta(seconds=duration_seconds)
        if ended_at <= started_at:
            return None
        return started_at, ended_at

    def sessions_overlapping_interval(
        self,
        sessions: list[tuple[Game, dict]],
        interval_start: datetime,
        interval_end: datetime,
    ) -> list[tuple[Game, dict]]:
        rows: list[tuple[Game, dict]] = []
        for game, session in sessions:
            interval = self.session_interval(session)
            if interval is None:
                continue
            started_at, ended_at = interval
            if started_at < interval_end and ended_at > interval_start:
                rows.append((game, session))

        rows.sort(key=lambda row: row[1].get("started_at", ""))
        return rows

    def show_activity_session_details(
        self,
        title_text: str,
        subtitle_text: str,
        rows: list[tuple[Game, dict]],
    ) -> None:
        total_seconds = sum(int(session.get("duration_seconds", 0)) for _game, session in rows)

        dialog = QDialog(self)
        dialog.setWindowTitle(title_text)
        dialog.setMinimumSize(780, 440)

        title = QLabel(title_text)
        title.setObjectName("emptyTitle")
        subtitle = QLabel(
            f"{subtitle_text}\n{format_duration(total_seconds)} across {len(rows)} session(s)."
        )
        subtitle.setObjectName("emptyDescription")
        subtitle.setWordWrap(True)

        table = QTableWidget(len(rows), 6)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Game", "Date", "Start", "End", "Duration", "Type"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setIconSize(QSize(22, 22))
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)

        for row_index, (game, session) in enumerate(rows):
            started_at = self.parse_session_time(session.get("started_at", ""))
            ended_at = self.parse_session_time(session.get("ended_at", ""))
            duration_seconds = int(session.get("duration_seconds", 0))
            if ended_at is None and started_at is not None:
                ended_at = started_at + timedelta(seconds=duration_seconds)

            game_item = QTableWidgetItem(game.title)
            game_item.setIcon(game_icon_or_question(game.executable, cached_icon_path=game.icon_path))
            date_item = QTableWidgetItem(started_at.strftime("%Y-%m-%d") if started_at else "-")
            start_item = QTableWidgetItem(started_at.strftime("%I:%M %p") if started_at else "-")
            end_item = QTableWidgetItem(ended_at.strftime("%I:%M %p") if ended_at else "-")
            duration_item = QTableWidgetItem(format_duration(duration_seconds))
            type_item = QTableWidgetItem("Manual" if session.get("manual") else "Tracked")
            for item in (date_item, start_item, end_item, duration_item, type_item):
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row_index, 0, game_item)
            table.setItem(row_index, 1, date_item)
            table.setItem(row_index, 2, start_item)
            table.setItem(row_index, 3, end_item)
            table.setItem(row_index, 4, duration_item)
            table.setItem(row_index, 5, type_item)

        if not rows:
            table.setRowCount(1)
            empty_item = QTableWidgetItem("No sessions recorded for this selected activity cell.")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(0, 0, empty_item)
            table.setSpan(0, 0, 1, 6)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(table, 1)
        layout.addWidget(buttons)
        dialog.exec()

    def heatmap_weekly_block_interval(self, week_start: datetime, day_index: int, block_index: int) -> tuple[datetime, datetime]:
        start = week_start + timedelta(days=day_index, hours=block_index * 4)
        return start, start + timedelta(hours=4)

    def open_statistics_weekly_activity_details(self, day_index: int, block_index: int) -> None:
        if self.statistics_heatmap_selected_week is None:
            return

        interval_start, interval_end = self.heatmap_weekly_block_interval(
            self.statistics_heatmap_selected_week,
            day_index,
            block_index,
        )
        sessions = [
            (game, session)
            for game in self.playtime_source_games()
            for session in (game.play_sessions or [])
        ]
        rows = self.sessions_overlapping_interval(sessions, interval_start, interval_end)
        self.show_activity_session_details(
            f"Activity - {interval_start.strftime('%A, %b %d')}",
            f"{interval_start.strftime('%I:%M %p')} to {interval_end.strftime('%I:%M %p')}",
            rows,
        )

    def open_statistics_monthly_activity_details(self, day: int) -> None:
        if self.statistics_heatmap_selected_month is None:
            return

        interval_start = self.statistics_heatmap_selected_month.replace(day=day)
        interval_end = interval_start + timedelta(days=1)
        sessions = [
            (game, session)
            for game in self.playtime_source_games()
            for session in (game.play_sessions or [])
        ]
        rows = self.sessions_overlapping_interval(sessions, interval_start, interval_end)
        self.show_activity_session_details(
            f"Activity - {interval_start.strftime('%B %d, %Y')}",
            "All sessions recorded on this date",
            rows,
        )

    def focused_playtime_session_rows(self) -> list[tuple[Game, dict]]:
        if self.playtime_focus_game is None:
            return []
        return [
            (self.playtime_focus_game, session)
            for session in (self.playtime_focus_game.play_sessions or [])
        ]

    def open_playtime_weekly_activity_details(self, day_index: int, block_index: int) -> None:
        if self.playtime_heatmap_selected_week is None or self.playtime_focus_game is None:
            return

        interval_start, interval_end = self.heatmap_weekly_block_interval(
            self.playtime_heatmap_selected_week,
            day_index,
            block_index,
        )
        rows = self.sessions_overlapping_interval(
            self.focused_playtime_session_rows(),
            interval_start,
            interval_end,
        )
        self.show_activity_session_details(
            f"{self.playtime_focus_game.title} - {interval_start.strftime('%A, %b %d')}",
            f"{interval_start.strftime('%I:%M %p')} to {interval_end.strftime('%I:%M %p')}",
            rows,
        )

    def open_playtime_monthly_activity_details(self, day: int) -> None:
        if self.playtime_heatmap_selected_month is None or self.playtime_focus_game is None:
            return

        interval_start = self.playtime_heatmap_selected_month.replace(day=day)
        interval_end = interval_start + timedelta(days=1)
        rows = self.sessions_overlapping_interval(
            self.focused_playtime_session_rows(),
            interval_start,
            interval_end,
        )
        self.show_activity_session_details(
            f"{self.playtime_focus_game.title} - {interval_start.strftime('%B %d, %Y')}",
            "All sessions recorded on this date",
            rows,
        )

    def open_playtime_line_chart_details(self, label: str, _seconds: int) -> None:
        if self.playtime_focus_game is None:
            return

        if self.playtime_line_mode() == "Daily":
            if self.playtime_heatmap_selected_month is None:
                return
            try:
                day = int(label)
            except ValueError:
                return
            self.open_playtime_monthly_activity_details(day)
            return

        try:
            month_number = datetime.strptime(label, "%b").month
        except ValueError:
            return

        month_start = datetime(datetime.now().year, month_number, 1)
        month_end = self.next_month_start(month_start)
        rows = self.sessions_overlapping_interval(
            self.focused_playtime_session_rows(),
            month_start,
            month_end,
        )
        self.show_activity_session_details(
            f"{self.playtime_focus_game.title} - {month_start.strftime('%B %Y')}",
            "All sessions recorded in this month",
            rows,
        )

    def open_statistics_category_games(self, item: QTableWidgetItem) -> None:
        category = self.statistics_category_table.item(item.row(), 0).text() if self.statistics_category_table else ""
        self.open_statistics_category_games_by_category(category)

    def open_statistics_category_games_by_category(self, category: str) -> None:
        if not category:
            return

        active_game_ids = {id(game) for game in self.games}
        game_rows: list[tuple[Game, bool]] = []
        for game in self.playtime_source_games():
            game_category = game.category or "Uncategorized"
            if game_category == category and (game.total_play_seconds or game.launch_count):
                game_rows.append((game, id(game) not in active_game_ids))

        game_rows.sort(
            key=lambda row: (
                row[1],
                -row[0].total_play_seconds,
                row[0].title.casefold(),
            )
        )
        dialog = CategoryGamesDialog(
            category,
            game_rows,
            self.category_options(),
            self.change_archived_game_category,
            self.remove_archived_game_record,
            self,
        )
        dialog.exec()

    def change_archived_game_category(self, game: Game, category: str) -> None:
        new_category = self.canonical_category(category)
        archived_games = load_archived_games()
        for archived_game in archived_games:
            if not archived_game_matches(game, archived_game):
                continue

            archived_game["category"] = new_category
            save_archived_games(archived_games)
            self.invalidate_playtime_source_cache()
            self.statistics_dirty = True
            self.refresh_statistics_page(force=True)
            return

        QMessageBox.warning(
            self,
            "Change Category",
            f"Could not find archived data for '{game.title}'.",
        )

    def remove_archived_game_record(self, game: Game) -> None:
        answer = QMessageBox.question(
            self,
            "Remove Archived Record",
            f"Remove archived history for '{game.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        archived_games = load_archived_games()
        remaining_games = [
            archived_game
            for archived_game in archived_games
            if not archived_game_matches(game, archived_game)
        ]
        if len(remaining_games) == len(archived_games):
            QMessageBox.warning(
                self,
                "Remove Archived Record",
                f"Could not find archived data for '{game.title}'.",
            )
            return

        save_archived_games(remaining_games)
        self.invalidate_playtime_source_cache()
        self.statistics_dirty = True
        self.refresh_statistics_page(force=True)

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

    def open_statistics_status_summary(self) -> None:
        active_game_ids = {id(game) for game in self.games}
        status_order = {status: index for index, status in enumerate(GAME_STATUS_OPTIONS)}
        game_rows: list[tuple[Game, bool]] = []
        for game in self.playtime_source_games():
            game_rows.append((game, id(game) not in active_game_ids))

        game_rows.sort(
            key=lambda row: (
                status_order.get(
                    row[0].status if row[0].status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS,
                    len(status_order),
                ),
                row[1],
                row[0].title.casefold(),
            )
        )
        dialog = CompletionStatusSummaryDialog(game_rows, self)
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

        self.focus_playtime_game(game, refresh=False)
        if game in self.games:
            self.select_game(game)
        self.set_library_filter("playtime")
        self.refresh_playtime_page()

    def open_statistics_most_played_game(self, index: int) -> None:
        if 0 <= index < len(self.statistics_most_played_games):
            self.open_single_game_playtime_details(self.statistics_most_played_games[index])

    def open_statistics_most_played_table_game(self, item: QTableWidgetItem) -> None:
        self.open_statistics_most_played_game(item.row())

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

    def open_playtime_notes_context_menu(self, global_pos) -> None:
        if self.playtime_focus_game is None:
            return

        menu = QMenu(self)
        edit_action = menu.addAction("Edit Notes")
        edit_action.setEnabled(self.playtime_focus_game in self.games)
        details_action = menu.addAction("View Game Details")
        selected = menu.exec(global_pos)
        if selected == edit_action:
            self.edit_focused_playtime_notes()
        elif selected == details_action:
            if self.playtime_focus_game in self.games:
                self.select_game(self.playtime_focus_game)
                self.open_selected_game_details()
            else:
                GameDetailsDialog(self.playtime_focus_game, self).exec()

    def edit_focused_playtime_notes(self) -> None:
        if self.playtime_focus_game is None:
            return
        if self.playtime_focus_game not in self.games:
            QMessageBox.information(self, "Edit Notes", "Archived game notes cannot be edited here.")
            return

        self.select_game(self.playtime_focus_game)
        self.edit_selected_game_notes()
        self.refresh_playtime_page()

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
            self.clear_statistics_empty_span(self.statistics_category_table)
            self.statistics_category_table.setRowCount(len(category_rows))
            if not category_rows:
                self.set_statistics_empty_row(self.statistics_category_table, "No category playtime yet")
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
                        (status, count, GAME_STATUS_COLORS.get(status, "#64748b"))
                        for status, count in chart_status_rows
                    ],
                    center_title="Games",
                )
            self.statistics_status_table.setRowCount(len(table_status_rows))
            for row, (status, count) in enumerate(table_status_rows):
                percent = (count / status_total_games * 100) if status_total_games else 0
                status_item = QTableWidgetItem(f"{GAME_STATUS_EMOJI.get(status, '•')}  {status}")
                status_item.setIcon(color_dot_icon(GAME_STATUS_COLORS.get(status, "#64748b")))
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
            self.statistics_most_played_games = most_played
            if self.statistics_most_played_chart is not None:
                self.statistics_most_played_chart.set_data(
                    [
                        (game.title, game.total_play_seconds, game.executable)
                        for game in most_played
                    ]
                )
            self.clear_statistics_empty_span(self.statistics_most_played_table)
            self.statistics_most_played_table.setRowCount(len(most_played))
            if not most_played:
                self.set_statistics_empty_row(self.statistics_most_played_table, "No playtime data yet")
            for row, game in enumerate(most_played):
                game_item = QTableWidgetItem(game.title)
                game_item.setIcon(executable_icon(game.executable, game.icon_path))
                self.statistics_most_played_table.setItem(row, 0, game_item)
                self.statistics_most_played_table.setItem(row, 1, QTableWidgetItem(format_duration(game.total_play_seconds)))
                self.statistics_most_played_table.setItem(row, 2, QTableWidgetItem(str(game.launch_count)))
            self.statistics_most_played_table.resizeColumnsToContents()

        if self.statistics_recent_table is not None:
            recent_sessions = sessions[:8]
            self.clear_statistics_empty_span(self.statistics_recent_table)
            self.statistics_recent_table.setRowCount(len(recent_sessions))
            if not recent_sessions:
                self.set_statistics_empty_row(self.statistics_recent_table, "No recent sessions yet")
            for row, (game, session) in enumerate(recent_sessions):
                started_at = self.parse_session_time(session.get("started_at", ""))
                duration_seconds = int(session.get("duration_seconds", 0))
                game_item = QTableWidgetItem(game.title)
                game_item.setIcon(executable_icon(game.executable, game.icon_path))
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

    def refresh_backup_page(self) -> None:
        if self.backup_active_count_label is not None:
            self.backup_active_count_label.setText(str(len(self.games)))
        if self.backup_archived_count_label is not None:
            self.backup_archived_count_label.setText(str(len(load_archived_games())))
        if self.backup_save_folder_count_label is not None:
            self.backup_save_folder_count_label.setText(str(self.save_folder_count()))
        if self.backup_missing_exe_label is not None:
            self.backup_missing_exe_label.setText(str(len(self.games_with_missing_executables())))
        if self.backup_data_size_label is not None:
            self.backup_data_size_label.setText(self.format_file_size(self.folder_size(DATA_DIR)))
        if self.backup_last_at_label is not None:
            self.backup_last_at_label.setText(self.format_backup_timestamp(self.settings.get("last_backup_at", "")))
        if self.backup_last_size_label is not None:
            self.backup_last_size_label.setText(
                self.format_file_size(int(self.settings.get("last_backup_size", 0)))
                if self.settings.get("last_backup_size", 0)
                else "-"
            )
        if self.backup_health_label is not None:
            health, detail = self.backup_health_status()
            self.backup_health_label.setText(health)
            self.backup_health_label.setToolTip(detail)
            self.set_backup_health_icon(health)
        if self.backup_data_folder_label is not None:
            self.backup_data_folder_label.setText(str(DATA_DIR))
        if self.backup_library_path_label is not None:
            self.backup_library_path_label.setText(str(LIBRARY_FILE))
        if self.backup_archive_path_label is not None:
            archive_status = str(ARCHIVE_FILE) if ARCHIVE_FILE.exists() else f"{ARCHIVE_FILE} (not created yet)"
            self.backup_archive_path_label.setText(archive_status)
        if self.backup_last_path_label is not None:
            self.backup_last_path_label.setText(self.settings.get("last_backup_path", "") or "No backup exported yet.")
        self.refresh_backup_history_table()
        self.refresh_backup_protected_games_table()

    def set_backup_health_icon(self, health: str) -> None:
        if self.backup_health_icon_label is None:
            return

        icon_name = "Health Status good.png" if health == "Good" else "Health Status bad.png"
        pixmap = QPixmap(str(resource_path(f"assets/backup&restore/{icon_name}")))
        if pixmap.isNull():
            return

        self.backup_health_icon_label.setPixmap(
            pixmap.scaled(
                40,
                40,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def save_folder_count(self) -> int:
        return sum(1 for game in self.games if game.save_folder and Path(game.save_folder).exists())

    def refresh_backup_protected_games_table(self) -> None:
        if self.backup_protected_games_table is None:
            return

        table = self.backup_protected_games_table
        table.setRowCount(len(self.games))
        for row, game in enumerate(sorted(self.games, key=lambda item: item.title.casefold())):
            title_item = QTableWidgetItem(game.title)
            title_item.setIcon(executable_icon(game.executable, game.icon_path))
            table.setItem(row, 0, title_item)
            table.setItem(row, 1, self.backup_status_item(game.executable, file_expected=True))
            table.setItem(row, 2, self.backup_status_item(game.cover, file_expected=True, optional=True))
            table.setItem(row, 3, self.backup_status_item(game.save_folder, folder_expected=True, optional=True))
        table.resizeColumnsToContents()

    def datetime_sort_key(self, value: str) -> float:
        if not isinstance(value, str) or not value:
            return float("-inf")
        parsed = self.parse_session_time(value)
        if parsed is None:
            return float("-inf")
        try:
            return parsed.timestamp()
        except (OSError, OverflowError, ValueError):
            return float("-inf")

    def sorted_archived_records(self) -> list[dict]:
        return sorted(
            load_archived_games(),
            key=lambda item: (
                self.datetime_sort_key(item.get("removed_at", "")),
                (item.get("title") or "").casefold(),
            ),
            reverse=True,
        )

    def populate_backup_archive_records_table(self, table: QTableWidget, records: list[dict]) -> None:
        sorting_was_enabled = table.isSortingEnabled()
        sort_section = table.horizontalHeader().sortIndicatorSection()
        sort_order = table.horizontalHeader().sortIndicatorOrder()
        table.setSortingEnabled(False)
        table.clearSpans()
        table.setRowCount(len(records))

        for row, record in enumerate(records):
            title = record.get("title", "Untitled Game")
            status = record.get("status", DEFAULT_GAME_STATUS)
            category = record.get("category", "Uncategorized") or "Uncategorized"

            title_item = SortableTableWidgetItem(title, title.casefold())
            title_item.setIcon(
                game_icon_or_question(
                    record.get("executable", ""),
                    cached_icon_path=record.get("icon_path", ""),
                )
            )
            title_item.setData(Qt.ItemDataRole.UserRole, record)

            status_item = SortableTableWidgetItem(
                f"{GAME_STATUS_EMOJI.get(status, '•')}  {status}", status.casefold()
            )
            status_item.setToolTip(status)
            status_item.setData(Qt.ItemDataRole.UserRole, record)

            playtime_seconds = int(record.get("total_play_seconds", 0) or 0)
            playtime_item = SortableTableWidgetItem(
                format_duration(playtime_seconds), playtime_seconds
            )
            playtime_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            playtime_item.setData(Qt.ItemDataRole.UserRole, record)

            launch_count = int(record.get("launch_count", 0) or 0)
            launches_item = SortableTableWidgetItem(str(launch_count), launch_count)
            launches_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            launches_item.setData(Qt.ItemDataRole.UserRole, record)

            last_played = record.get("last_played", "")
            last_played_item = SortableTableWidgetItem(
                format_last_played(last_played) or "Never",
                self.datetime_sort_key(last_played),
            )
            last_played_item.setData(Qt.ItemDataRole.UserRole, record)

            removed_at = record.get("removed_at", "")
            removed_item = SortableTableWidgetItem(
                self.format_backup_timestamp(removed_at), self.datetime_sort_key(removed_at)
            )
            removed_item.setData(Qt.ItemDataRole.UserRole, record)

            category_item = SortableTableWidgetItem(category, category.casefold())
            category_item.setData(Qt.ItemDataRole.UserRole, record)

            table.setItem(row, 0, title_item)
            table.setItem(row, 1, status_item)
            table.setItem(row, 2, category_item)
            table.setItem(row, 3, playtime_item)
            table.setItem(row, 4, launches_item)
            table.setItem(row, 5, last_played_item)
            table.setItem(row, 6, removed_item)

        if not records:
            table.setRowCount(1)
            empty_item = QTableWidgetItem("No archived games yet.")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            empty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(0, 0, empty_item)
            table.setSpan(0, 0, 1, table.columnCount())

        if sorting_was_enabled:
            table.setSortingEnabled(True)
            table.sortItems(
                sort_section if sort_section >= 0 else 0,
                sort_order,
            )

    def backup_archive_record_for_table_row(self, table: QTableWidget, row: int) -> dict | None:
        if row < 0:
            return None

        item = table.item(row, 0)
        if item is None:
            return None

        record = item.data(Qt.ItemDataRole.UserRole)
        return record if isinstance(record, dict) else None

    def show_backup_archive_record_details_from_table(self, table: QTableWidget, row: int) -> None:
        record = self.backup_archive_record_for_table_row(table, row)
        if not record:
            return

        GameDetailsDialog(game_from_dict(record), self).exec()

    def save_archive_record_changes(self, original_record: dict, changes: dict) -> bool:
        original_game = game_from_dict(original_record)
        archived_games = load_archived_games()
        for archived_game in archived_games:
            if not archived_game_matches(original_game, archived_game):
                continue

            archived_game.update(changes)
            save_archived_games(archived_games)
            self.after_archive_records_changed()
            return True

        QMessageBox.warning(
            self,
            "Edit Archive Record",
            f"Could not find archived data for '{original_game.title}'.",
        )
        return False

    def remove_archive_record_from_backup(self, record: dict) -> bool:
        game = game_from_dict(record)
        answer = QMessageBox.question(
            self,
            "Remove Record",
            f"Remove archive record for '{game.title}'?\n\nThis removes the archived history record from this app.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        archived_games = load_archived_games()
        remaining_games = [
            archived_game
            for archived_game in archived_games
            if not archived_game_matches(game, archived_game)
        ]
        if len(remaining_games) == len(archived_games):
            QMessageBox.warning(
                self,
                "Remove Record",
                f"Could not find archived data for '{game.title}'.",
            )
            return False

        save_archived_games(remaining_games)
        self.after_archive_records_changed()
        return True

    def merge_archive_record_to_library(self, record: dict) -> bool:
        archived_game = game_from_dict(record)
        match_index = next(
            (
                index
                for index, game in enumerate(self.games)
                if archived_game_matches(game, record)
            ),
            None,
        )
        if match_index is None:
            QMessageBox.information(
                self,
                "Merge To Library",
                "No matching active game was found.\n\nAdd the game to your library first, then merge this archive record.",
            )
            return False

        active_game = self.games[match_index]
        answer = QMessageBox.question(
            self,
            "Merge To Library",
            (
                f"Merge archived history from '{archived_game.title}' into '{active_game.title}'?\n\n"
                "This combines playtime sessions and updates status, category, My Rating, and notes. "
                "The active executable path will stay unchanged."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        before_playtime = int(active_game.total_play_seconds or 0)
        before_launches = int(active_game.launch_count or 0)
        restored_data, stats = restore_game_dict(
            asdict(active_game),
            record,
            {
                "metadata": False,
                "cover": False,
                "save_files": False,
                "playtime": True,
                "playtime_mode": "merge",
                "notes_status": True,
                "executable": False,
            },
        )
        restored_data["category"] = self.canonical_category(record.get("category", active_game.category))
        restored_data["rating"] = float(record.get("rating", active_game.rating) or 0)
        restored_data["notes"] = record.get("notes", active_game.notes)
        status = record.get("status", active_game.status)
        restored_data["status"] = status if status in GAME_STATUS_OPTIONS else active_game.status

        merged_game = game_from_dict(restored_data)
        after_playtime = int(merged_game.total_play_seconds or 0)
        after_launches = int(merged_game.launch_count or 0)
        self.games[match_index] = merged_game
        if self.selected_game is active_game:
            self.selected_game = merged_game

        self.unhide_category(merged_game.category)
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.rebuild_category_rows()
        self.refresh_library_view()
        self.update_details_panel()
        if self.active_library_filter == "backup":
            self.refresh_backup_page()
        if self.active_library_filter == "playtime":
            self.focus_playtime_game(merged_game, refresh=False)
            self.refresh_playtime_page()
        if self.active_library_filter == "statistics":
            self.refresh_statistics_page(force=True)

        sessions_added = stats.get("sessions_added", 0)
        sessions_skipped = stats.get("sessions_skipped", 0)
        if sessions_added == 0 and before_playtime == after_playtime and before_launches == after_launches:
            summary = (
                f"Archive record checked for '{merged_game.title}'.\n\n"
                "No visible playtime change was made because the archived play session is already in the active game "
                "or the active game already has a higher total.\n\n"
            )
        else:
            summary = f"Merged archive record into '{merged_game.title}'.\n\n"

        QMessageBox.information(
            self,
            "Merge To Library",
            (
                summary +
                f"Playtime: {format_duration(before_playtime)} -> {format_duration(after_playtime)}\n"
                f"Launches: {before_launches} -> {after_launches}\n"
                f"Sessions added: {sessions_added}\n"
                f"Duplicate sessions skipped: {sessions_skipped}"
            ),
        )
        return True

    def after_archive_records_changed(self) -> None:
        self.invalidate_playtime_source_cache()
        self.statistics_dirty = True
        self.refresh_backup_page()
        if self.active_library_filter == "statistics":
            self.refresh_statistics_page(force=True)

    def edit_backup_archive_record(self, record: dict) -> bool:
        game = game_from_dict(record)
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Edit Archive Record - {game.title}")
        dialog.setMinimumSize(520, 420)

        title = QLabel(game.title)
        title.setObjectName("settingsAboutTitle")
        subtitle = QLabel("Edit archived metadata without restoring the game to your active library.")
        subtitle.setObjectName("settingsNote")
        subtitle.setWordWrap(True)

        status_input = QComboBox()
        status_input.addItems(GAME_STATUS_OPTIONS)
        status_input.setCurrentText(game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS)

        category_input = QComboBox()
        category_input.setEditable(True)
        category_input.addItems(self.category_options())
        category_input.setCurrentText(game.category or "Uncategorized")

        rating_input = QComboBox()
        populate_rating_combo(rating_input, game.rating)

        notes_input = QTextEdit()
        notes_input.setMinimumHeight(120)
        notes_input.setPlainText(game.notes or "")

        form = QFormLayout()
        form.addRow("Status", status_input)
        form.addRow("Category", category_input)
        form.addRow("My Rating", rating_input)
        form.addRow("Notes", notes_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(form)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        changes = {
            "status": status_input.currentText() if status_input.currentText() in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS,
            "category": self.canonical_category(category_input.currentText()),
            "rating": float(rating_input.currentData() or 0),
            "notes": notes_input.toPlainText().strip(),
        }
        return self.save_archive_record_changes(record, changes)

    def open_backup_archive_records_dialog(self) -> None:
        records = self.sorted_archived_records()
        dialog = QDialog(self)
        dialog.setWindowTitle("Archive Records")
        dialog.setMinimumSize(900, 520)

        title = QLabel("Archive Records")
        title.setObjectName("settingsAboutTitle")
        subtitle = QLabel(
            f"{len(records)} archived game record(s). Double-click a row to view details."
            if records
            else "No archived games yet."
        )
        subtitle.setObjectName("settingsNote")
        subtitle.setWordWrap(True)

        table = self.statistics_table(["Game", "Status", "Category", "Playtime", "Launches", "Last Played", "Removed"])
        table.setMinimumHeight(360)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        table.itemDoubleClicked.connect(
            lambda item: self.show_backup_archive_record_details_from_table(table, item.row())
        )
        self.populate_backup_archive_records_table(table, records)
        table.setSortingEnabled(True)
        table.sortItems(6, Qt.SortOrder.DescendingOrder)

        def selected_record() -> dict | None:
            selected_rows = table.selectionModel().selectedRows()
            if not selected_rows:
                return None
            return self.backup_archive_record_for_table_row(table, selected_rows[0].row())

        def refresh_archive_window() -> None:
            refreshed_records = self.sorted_archived_records()
            subtitle.setText(
                f"{len(refreshed_records)} archived game record(s). Double-click a row to view details."
                if refreshed_records
                else "No archived games yet."
            )
            self.populate_backup_archive_records_table(table, refreshed_records)

        def view_selected_record() -> None:
            record = selected_record()
            if record is None:
                QMessageBox.information(dialog, "Archive Records", "Select an archive record first.")
                return
            GameDetailsDialog(game_from_dict(record), dialog).exec()

        def edit_selected_record() -> None:
            record = selected_record()
            if record is None:
                QMessageBox.information(dialog, "Edit Record", "Select an archive record first.")
                return
            if self.edit_backup_archive_record(record):
                refresh_archive_window()

        def remove_selected_record() -> None:
            record = selected_record()
            if record is None:
                QMessageBox.information(dialog, "Remove Record", "Select an archive record first.")
                return
            if self.remove_archive_record_from_backup(record):
                refresh_archive_window()

        def merge_selected_record() -> None:
            record = selected_record()
            if record is None:
                QMessageBox.information(dialog, "Merge To Library", "Select an archive record first.")
                return
            self.merge_archive_record_to_library(record)

        view_button = HoverButton("View Details")
        view_button.clicked.connect(view_selected_record)
        edit_button = HoverButton("Edit Record")
        edit_button.clicked.connect(edit_selected_record)
        merge_button = HoverButton("Merge To Library")
        merge_button.clicked.connect(merge_selected_record)
        remove_button = HoverButton("Remove Record")
        remove_button.clicked.connect(remove_selected_record)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)
        action_row.addWidget(view_button)
        action_row.addWidget(edit_button)
        action_row.addWidget(merge_button)
        action_row.addWidget(remove_button)
        action_row.addStretch()

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(table, 1)
        layout.addLayout(action_row)
        layout.addWidget(close_button)
        dialog.exec()

    def refresh_backup_history_table(self) -> None:
        if self.backup_history_table is None:
            return

        history = load_backup_history()[:10]
        table = self.backup_history_table
        table.clearSpans()
        table.setRowCount(len(history))
        for row, entry in enumerate(history):
            date_item = QTableWidgetItem(self.format_backup_timestamp(entry.get("time", "")))
            action_item = QTableWidgetItem(entry.get("action", "Backup Action"))
            status_item = QTableWidgetItem(entry.get("status", "Success"))
            target = entry.get("target", "")
            detail = entry.get("detail", "")
            for item in (date_item, action_item, status_item):
                item.setData(Qt.ItemDataRole.UserRole, entry)
            tooltip = "\n".join(value for value in (target, detail) if value)
            if tooltip:
                date_item.setToolTip(tooltip)
                action_item.setToolTip(tooltip)
                status_item.setToolTip(tooltip)
            if entry.get("status") == "Failed":
                status_item.setForeground(QColor("#ef4444"))
            elif entry.get("status") == "Success":
                status_item.setForeground(QColor("#22c55e"))
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 0, date_item)
            table.setItem(row, 1, action_item)
            table.setItem(row, 2, status_item)

        if not history:
            table.setRowCount(1)
            empty_item = QTableWidgetItem("No backup activity yet.")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(0, 0, empty_item)
            table.setSpan(0, 0, 1, 3)

    def backup_history_entry_for_row(self, row: int) -> dict | None:
        if self.backup_history_table is None or row < 0:
            return None
        item = self.backup_history_table.item(row, 0)
        if item is None:
            return None
        entry = item.data(Qt.ItemDataRole.UserRole)
        return entry if isinstance(entry, dict) else None

    def show_backup_history_details(self, row: int) -> None:
        entry = self.backup_history_entry_for_row(row)
        if not entry:
            return

        self.show_backup_history_entry_details(entry)

    def show_backup_history_entry_details(self, entry: dict) -> None:
        target = entry.get("target", "") or "No target path recorded."
        detail = entry.get("detail", "") or "No extra detail."
        QMessageBox.information(
            self,
            "Backup Activity",
            "Backup activity details:\n\n"
            f"Date: {self.format_backup_timestamp(entry.get('time', ''))}\n"
            f"Action: {entry.get('action', 'Backup Action')}\n"
            f"Status: {entry.get('status', 'Success')}\n"
            f"Target: {target}\n"
            f"Detail: {detail}",
        )

    def backup_history_table_item(
        self,
        text: str,
        entry: dict,
        align_center: bool = False,
        color_status: bool = False,
    ) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, entry)
        tooltip = "\n".join(value for value in (entry.get("target", ""), entry.get("detail", "")) if value)
        if tooltip:
            item.setToolTip(tooltip)
        if align_center:
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if color_status and entry.get("status") == "Failed":
            item.setForeground(QColor("#ef4444"))
        elif color_status and entry.get("status") == "Success":
            item.setForeground(QColor("#22c55e"))
        return item

    def open_backup_history_dialog(self) -> None:
        history = load_backup_history()
        dialog = QDialog(self)
        dialog.setWindowTitle("Backup Activity History")
        dialog.setMinimumSize(820, 480)

        title = QLabel("Backup Activity History")
        title.setObjectName("emptyTitle")
        description = QLabel("Recent backup, restore, import, and validation actions recorded on this PC.")
        description.setObjectName("emptyDescription")
        description.setWordWrap(True)

        table = QTableWidget(len(history), 4)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Date", "Action", "Status", "Target"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        for row, entry in enumerate(history):
            table.setItem(row, 0, self.backup_history_table_item(self.format_backup_timestamp(entry.get("time", "")), entry))
            table.setItem(row, 1, self.backup_history_table_item(entry.get("action", "Backup Action"), entry))
            table.setItem(
                row,
                2,
                self.backup_history_table_item(
                    entry.get("status", "Success"),
                    entry,
                    align_center=True,
                    color_status=True,
                ),
            )
            table.setItem(row, 3, self.backup_history_table_item(entry.get("target", ""), entry))

        if not history:
            table.setRowCount(1)
            empty_item = QTableWidgetItem("No backup activity yet.")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(0, 0, empty_item)
            table.setSpan(0, 0, 1, 4)

        table.itemDoubleClicked.connect(
            lambda item: self.show_backup_history_entry_details(
                item.data(Qt.ItemDataRole.UserRole)
            )
            if isinstance(item.data(Qt.ItemDataRole.UserRole), dict)
            else None
        )

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(table, 1)
        layout.addWidget(buttons)

        dialog.exec()

    def open_backup_history_context_menu(self, position) -> None:
        if self.backup_history_table is None:
            return

        row = self.backup_history_table.rowAt(position.y())
        entry = self.backup_history_entry_for_row(row)
        if not entry:
            return

        menu = QMenu(self)
        details_action = menu.addAction("View Details")
        open_folder_action = menu.addAction("Open Target Folder")
        copy_path_action = menu.addAction("Copy Target Path")
        target = entry.get("target", "")
        if not target:
            open_folder_action.setEnabled(False)
            copy_path_action.setEnabled(False)

        selected_action = menu.exec(self.backup_history_table.viewport().mapToGlobal(position))
        if selected_action == details_action:
            self.show_backup_history_details(row)
        elif selected_action == open_folder_action:
            self.open_backup_history_target_folder(target)
        elif selected_action == copy_path_action:
            QApplication.clipboard().setText(target)

    def open_backup_history_target_folder(self, target: str) -> None:
        if not target:
            return

        target_path = Path(target)
        folder = target_path if target_path.is_dir() else target_path.parent
        if not folder.exists():
            QMessageBox.warning(self, "Open Target Folder", f"Folder not found:\n{folder}")
            return

        try:
            subprocess.Popen(["explorer", str(folder)])
        except OSError as error:
            QMessageBox.critical(self, "Open Target Folder", f"Could not open folder:\n{error}")

    def backup_status_item(
        self,
        path_value: str,
        file_expected: bool = False,
        folder_expected: bool = False,
        optional: bool = False,
    ) -> QTableWidgetItem:
        if not path_value:
            text = "Not set" if optional else "Missing"
        else:
            path = Path(path_value)
            is_valid = (file_expected and path.is_file()) or (folder_expected and path.is_dir())
            text = "OK" if is_valid else "Missing"

        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setToolTip(path_value or text)
        return item

    def backup_health_status(self) -> tuple[str, str]:
        backup_path = self.last_backup_path()
        if backup_path is None:
            return ("Needs Backup", "No backup has been exported yet.")
        if not backup_path.exists():
            return ("Missing", f"Last backup file was not found:\n{backup_path}")

        try:
            summary = validate_backup(backup_path)
        except (OSError, ValueError) as error:
            return ("Invalid", f"Last backup could not be validated:\n{error}")

        if not summary.get("valid"):
            return ("Invalid", "Last backup is missing the required games.json file.")
        if summary.get("missing_game_ids", 0):
            return (
                "Needs Attention",
                f"{summary.get('missing_game_ids', 0)} record(s) in the backup are missing game_id.",
            )
        return ("Good", "Last backup exists and validates successfully.")

    def folder_size(self, folder: Path) -> int:
        if not folder.exists():
            return 0
        return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())

    def format_file_size(self, size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{value:.1f} GB"

    def format_backup_timestamp(self, value: str) -> str:
        if not value:
            return "Never"
        try:
            return datetime.fromisoformat(value).strftime("%b %d, %Y %I:%M %p")
        except ValueError:
            return value

    def open_data_folder(self) -> None:
        try:
            DATA_DIR.mkdir(exist_ok=True)
            subprocess.Popen(["explorer", str(DATA_DIR)])
        except OSError as error:
            QMessageBox.critical(self, "Open Data Folder", f"Could not open data folder:\n{error}")

    def reload_library_from_backup_page(self) -> None:
        self.reload_library()
        self.refresh_backup_page()
        self.warn_about_missing_executables()

    def export_library_backup(self) -> None:
        default_name = f"LightweightGameManager-backup-{datetime.now():%Y%m%d-%H%M%S}.zip"
        destination, _ = QFileDialog.getSaveFileName(
            self,
            "Export Library Backup",
            str(Path.home() / default_name),
            "Zip Files (*.zip)",
        )
        if not destination:
            return

        destination_path = Path(destination)
        if destination_path.suffix.lower() != ".zip":
            destination_path = destination_path.with_suffix(".zip")

        try:
            export_backup(destination_path)
        except OSError as error:
            add_backup_history("Export Backup", str(destination_path), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Export Backup", f"Could not export backup:\n{error}")
            return

        self.record_backup_metadata(destination_path)
        add_backup_history("Export Backup", str(destination_path))
        self.refresh_backup_page()
        QMessageBox.information(self, "Export Backup", f"Backup exported:\n{destination_path}")

    def create_restore_point(self, show_message: bool = True) -> Path | None:
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        destination_path = BACKUPS_DIR / f"restore-point-{datetime.now():%Y%m%d-%H%M%S}.zip"

        try:
            export_backup(destination_path)
        except OSError as error:
            add_backup_history("Create Restore Point", str(destination_path), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Create Restore Point", f"Could not create restore point:\n{error}")
            return None

        self.record_backup_metadata(destination_path)
        add_backup_history("Create Restore Point", str(destination_path))
        self.refresh_backup_page()
        if show_message:
            QMessageBox.information(
                self,
                "Create Restore Point",
                f"Restore point created:\n{destination_path}",
            )
        return destination_path

    def create_safety_restore_point(self, reason: str) -> Path | None:
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        destination_path = BACKUPS_DIR / f"safety-restore-point-{datetime.now():%Y%m%d-%H%M%S}.zip"

        try:
            export_backup(destination_path)
        except OSError as error:
            add_backup_history(f"Safety Restore Point: {reason}", str(destination_path), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(
                self,
                "Safety Restore Point",
                f"Could not create a safety restore point, so the action was cancelled:\n{error}",
            )
            return None

        add_backup_history(f"Safety Restore Point: {reason}", str(destination_path))
        self.refresh_backup_page()
        return destination_path

    def record_backup_metadata(self, backup_path: Path) -> None:
        self.settings["last_backup_at"] = datetime.now().isoformat(timespec="seconds")
        self.settings["last_backup_path"] = str(backup_path)
        self.settings["last_backup_size"] = backup_path.stat().st_size if backup_path.exists() else 0
        save_settings(self.settings)

    def backup_selected_game(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Backup Game", "Select a game first.")
            return

        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        title_slug = self.backup_filename_slug(self.selected_game.title)
        destination_path = BACKUPS_DIR / f"game-backup-{title_slug}-{datetime.now():%Y%m%d-%H%M%S}.zip"

        try:
            export_game_backup(destination_path, self.selected_game)
        except OSError as error:
            add_backup_history(f"Backup Game: {self.selected_game.title}", str(destination_path), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Backup Game", f"Could not back up game:\n{error}")
            return

        add_backup_history(f"Backup Game: {self.selected_game.title}", str(destination_path))
        self.refresh_backup_page()
        QMessageBox.information(
            self,
            "Backup Game",
            f"Game backup created:\n{destination_path}",
        )

    def backup_filename_slug(self, title: str) -> str:
        cleaned = "".join(
            character.lower() if character.isalnum() else "-"
            for character in title.strip()
        ).strip("-")
        while "--" in cleaned:
            cleaned = cleaned.replace("--", "-")
        return cleaned or "game"

    def restore_game_backup_from_file(self) -> None:
        source, _ = QFileDialog.getOpenFileName(
            self,
            "Restore Selected Games",
            str(Path.home()),
            "Zip Files (*.zip);;All Files (*.*)",
        )
        if not source:
            return

        try:
            preview = backup_game_preview(Path(source), self.games)
        except (OSError, ValueError) as error:
            add_backup_history("Read Restore Backup", str(source), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Restore Selected Games", f"Could not read backup:\n{error}")
            return

        options = self.game_restore_options()
        if options is None:
            return

        selected_games = self.confirm_game_restore_preview(preview, options)
        if selected_games is None:
            return
        if not selected_games:
            QMessageBox.information(self, "Restore Selected Games", "Choose at least one game to restore.")
            return
        options = options | {
            "selected_game_ids": [game.get("game_id", "") for game in selected_games],
            "selected_game_titles": [game.get("title", "") for game in selected_games],
        }

        if self.create_safety_restore_point("Before Restore Selected Games") is None:
            return

        try:
            result = restore_game_backup(Path(source), self.games, options)
        except (OSError, ValueError) as error:
            add_backup_history("Restore Selected Games", str(source), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Restore Selected Games", f"Could not restore backup:\n{error}")
            return

        save_games(result["games"])
        add_backup_history("Restore Selected Games", str(source))
        self.reload_library()
        self.refresh_backup_page()
        QMessageBox.information(
            self,
            "Restore Selected Games",
            self.restore_game_backup_summary_text(result["summary"]),
        )
        self.warn_about_missing_executables()

    def confirm_game_restore_preview(self, preview: dict, options: dict) -> list[dict] | None:
        rows = preview.get("rows", [])
        dialog = QDialog(self)
        dialog.setWindowTitle("Restore Preview")
        dialog.setMinimumSize(820, 460)

        title = QLabel("Restore Preview")
        title.setObjectName("emptyTitle")
        summary = QLabel(
            f"{preview.get('total', 0)} game(s) found: "
            f"{preview.get('updated', 0)} update, {preview.get('added', 0)} add."
        )
        summary.setObjectName("emptyDescription")
        summary.setWordWrap(True)

        playtime_mode = options.get("playtime_mode", "merge") if options.get("playtime") else "Not restored"
        options_text = QLabel(
            "Restore choices: "
            f"metadata {'on' if options.get('metadata') else 'off'}, "
            f"cover {'on' if options.get('cover') else 'off'}, "
            f"save files {'on' if options.get('save_files') else 'off'}, "
            f"playtime {playtime_mode}, "
            f"notes/status {'on' if options.get('notes_status') else 'off'}, "
            f"executable path {'on' if options.get('executable') else 'off'}."
        )
        options_text.setObjectName("detailsMeta")
        options_text.setWordWrap(True)

        asset_text = QLabel(
            f"Backup contains {preview.get('covers', 0)} cover file(s) and "
            f"{preview.get('save_files', 0)} save file(s)."
        )
        asset_text.setObjectName("detailsMeta")

        table = QTableWidget(len(rows), 8)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Restore", "Game", "Action", "Category", "Status", "Playtime", "Cover", "Saves"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)

        for row_index, row in enumerate(rows):
            action_text = "Update existing" if row.get("mode") == "updated" else "Add new"
            playtime_text = format_duration(row.get("total_play_seconds", 0))
            if row.get("sessions", 0) or row.get("launch_count", 0):
                playtime_text = f"{playtime_text} / {row.get('sessions', 0)} sessions"

            check_item = QTableWidgetItem("")
            check_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            check_item.setCheckState(Qt.CheckState.Checked)
            check_item.setData(Qt.ItemDataRole.UserRole, row)
            check_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row_index, 0, check_item)

            values = [
                row.get("title", "Untitled Game"),
                action_text,
                row.get("category", "Uncategorized"),
                row.get("status", DEFAULT_GAME_STATUS),
                playtime_text,
                "Yes" if row.get("has_cover") else "No",
                str(row.get("save_files", 0)),
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, row)
                if column in {1, 5, 6}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip(
                    f"{row.get('title', 'Untitled Game')}\n"
                    f"Action: {action_text}\n"
                    f"Playtime mode: {playtime_mode}"
                )
                table.setItem(row_index, column + 1, item)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Continue Restore")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(summary)
        layout.addWidget(options_text)
        layout.addWidget(asset_text)
        layout.addWidget(table, 1)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        selected_rows: list[dict] = []
        for row_index in range(table.rowCount()):
            item = table.item(row_index, 0)
            if item is None or item.checkState() != Qt.CheckState.Checked:
                continue
            row_data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(row_data, dict):
                selected_rows.append(row_data)
        return selected_rows

    def game_restore_options(self) -> dict | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Restore Selected Games Options")
        dialog.setMinimumWidth(420)

        description = QLabel("Choose which parts of the selected backup to restore.")
        description.setObjectName("settingsNote")
        description.setWordWrap(True)

        metadata = QCheckBox("Metadata")
        metadata.setToolTip("Title, category, favorite flag, launch options, developer, publisher, source, and description.")
        metadata.setChecked(True)
        cover = QCheckBox("Cover")
        cover.setChecked(True)
        save_files = QCheckBox("Save files")
        save_files.setChecked(True)
        playtime = QCheckBox("Playtime history")
        playtime.setChecked(True)
        playtime_mode = QComboBox()
        playtime_mode.addItems(["Merge", "Overwrite"])
        playtime_mode.setCurrentText("Merge")
        playtime_mode.setToolTip("Merge combines sessions and removes duplicates. Overwrite replaces current playtime.")
        playtime.toggled.connect(playtime_mode.setEnabled)
        playtime_mode_row = QWidget()
        playtime_mode_layout = QHBoxLayout(playtime_mode_row)
        playtime_mode_layout.setContentsMargins(24, 0, 0, 0)
        playtime_mode_layout.setSpacing(10)
        playtime_mode_label = QLabel("Playtime mode")
        playtime_mode_label.setObjectName("detailsMeta")
        playtime_mode_layout.addWidget(playtime_mode_label)
        playtime_mode_layout.addWidget(playtime_mode, 1)
        notes_status = QCheckBox("Notes and status")
        notes_status.setChecked(True)
        executable = QCheckBox("Executable path")
        executable.setToolTip("Usually leave this unchecked when restoring from another PC.")
        executable.setChecked(False)

        warning = QLabel("Executable path is off by default because backup paths may not exist on this PC.")
        warning.setObjectName("settingsNote")
        warning.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Restore")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(description)
        for checkbox in (metadata, cover, save_files, playtime):
            layout.addWidget(checkbox)
        layout.addWidget(playtime_mode_row)
        for checkbox in (notes_status, executable):
            layout.addWidget(checkbox)
        layout.addWidget(warning)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        return {
            "metadata": metadata.isChecked(),
            "cover": cover.isChecked(),
            "save_files": save_files.isChecked(),
            "playtime": playtime.isChecked(),
            "playtime_mode": playtime_mode.currentText().lower(),
            "notes_status": notes_status.isChecked(),
            "executable": executable.isChecked(),
        }

    def restore_game_backup_summary_text(self, summary: dict) -> str:
        cover_text = "Yes" if summary.get("cover_restored") else "No"
        executable_text = "Yes" if summary.get("executable_restored") else "No"
        playtime_mode = summary.get("playtime_mode", "merge")
        if isinstance(playtime_mode, str):
            playtime_mode = playtime_mode.title()
        return (
            f"Restored games: {summary.get('total', 0)}\n"
            f"Updated: {summary.get('updated', 0)}\n"
            f"Added: {summary.get('added', 0)}\n"
            f"Playtime mode: {playtime_mode}\n"
            f"New sessions added: {summary.get('sessions_added', 0)}\n"
            f"Duplicate sessions skipped: {summary.get('sessions_skipped', 0)}\n"
            f"Cover restored: {cover_text}\n"
            f"Save files restored: {summary.get('save_files_restored', 0)}\n"
            f"Executable path restored: {executable_text}"
        )

    def confirm_library_import_preview(self, summary: dict, merge: bool) -> bool:
        dialog = QDialog(self)
        dialog.setWindowTitle("Import Full Library Preview")
        dialog.setMinimumSize(620, 420)

        title = QLabel("Import Full Library Preview")
        title.setObjectName("emptyTitle")
        mode_text = "Merge with current library" if merge else "Overwrite current library"
        description = QLabel(
            f"Mode: {mode_text}. Review what this backup contains before importing."
        )
        description.setObjectName("emptyDescription")
        description.setWordWrap(True)

        table = QTableWidget(0, 2)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Item", "Value"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        settings_text = "Included" if summary.get("has_settings") else "Not included"
        archived_text = "Included" if summary.get("has_archived") else "Not included"
        backup_type_text = self.backup_type_label(summary.get("backup_type", "unknown"))
        rows = [
            ("Backup status", "Valid" if summary.get("valid") else "Incomplete"),
            ("Backup type", backup_type_text),
            ("File size", self.format_file_size(int(summary.get("size", 0)))),
            ("Active games", str(summary.get("active_total", 0))),
            ("Archived records", str(summary.get("archived_total", 0))),
            ("Cover files", str(summary.get("covers", 0))),
            ("Save files", str(summary.get("save_files", 0))),
            ("Settings", settings_text),
            ("Archived history", archived_text),
            ("Missing game IDs", str(summary.get("missing_game_ids", 0))),
        ]
        table.setRowCount(len(rows))
        for row_index, (label, value) in enumerate(rows):
            label_item = QTableWidgetItem(label)
            value_item = QTableWidgetItem(value)
            value_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row_index, 0, label_item)
            table.setItem(row_index, 1, value_item)

        warning = QLabel(
            "Overwrite replaces current library data. Merge keeps current data and combines matching records."
        )
        warning.setObjectName("settingsNote")
        warning.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Continue Import")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(table, 1)
        layout.addWidget(warning)
        layout.addWidget(buttons)

        return dialog.exec() == QDialog.DialogCode.Accepted

    def import_library_backup(self) -> None:
        source, _ = QFileDialog.getOpenFileName(
            self,
            "Import Full Library",
            str(Path.home()),
            "Zip Files (*.zip);;All Files (*.*)",
        )
        if not source:
            return

        try:
            preview_summary = validate_backup(Path(source))
        except (OSError, ValueError) as error:
            add_backup_history("Read Full Library Backup", str(source), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Import Full Library", f"Could not read backup:\n{error}")
            return

        if not preview_summary.get("valid"):
            add_backup_history("Read Full Library Backup", str(source), "Failed", "Backup is missing games.json.")
            self.refresh_backup_page()
            QMessageBox.warning(self, "Import Full Library", "This backup is incomplete and cannot be imported.")
            return

        if preview_summary.get("backup_type") == "selected_games":
            add_backup_history(
                "Read Full Library Backup",
                str(source),
                "Failed",
                "Selected-games backup was opened with Import Full Library.",
            )
            self.refresh_backup_page()
            QMessageBox.information(
                self,
                "Import Full Library",
                "This backup contains selected game data, not a full library.\n\n"
                "Use Restore Games instead.",
            )
            return

        prompt = QMessageBox(self)
        prompt.setWindowTitle("Import Full Library")
        prompt.setIcon(QMessageBox.Icon.Question)
        prompt.setText("How do you want to import this backup?")
        prompt.setInformativeText(
            "Merge keeps your current library and adds/combines backup data. "
            "Overwrite replaces your current library and settings."
        )
        merge_button = prompt.addButton("Merge", QMessageBox.ButtonRole.AcceptRole)
        overwrite_button = prompt.addButton("Overwrite", QMessageBox.ButtonRole.DestructiveRole)
        prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.setDefaultButton(merge_button)
        prompt.exec()

        clicked_button = prompt.clickedButton()
        if clicked_button not in {merge_button, overwrite_button}:
            return
        merge = clicked_button == merge_button

        if not self.confirm_library_import_preview(preview_summary, merge):
            return

        if clicked_button == overwrite_button:
            confirm = QMessageBox.warning(
                self,
                "Overwrite Backup",
                "Overwrite will replace your current library and settings. "
                "A safety restore point will be created automatically before import. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        if self.create_safety_restore_point(
            f"Before Import Full Library ({'Merge' if merge else 'Overwrite'})"
        ) is None:
            return

        try:
            summary = import_backup(Path(source), merge=merge)
        except (OSError, ValueError) as error:
            add_backup_history(f"Import Full Library ({'Merge' if merge else 'Overwrite'})", str(source), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Import Full Library", f"Could not import backup:\n{error}")
            return

        if not merge:
            self.settings = load_settings()
            self.apply_appearance_settings()
        self.reload_library()
        add_backup_history(f"Import Full Library ({'Merge' if merge else 'Overwrite'})", str(source))
        self.refresh_backup_page()
        QMessageBox.information(self, "Import Full Library", self.import_summary_text(summary))
        self.warn_about_missing_executables()

    def validate_library_backup(self) -> None:
        source, _ = QFileDialog.getOpenFileName(
            self,
            "Validate Library Backup",
            str(Path.home()),
            "Zip Files (*.zip);;All Files (*.*)",
        )
        if not source:
            return

        try:
            summary = validate_backup(Path(source))
        except (OSError, ValueError) as error:
            add_backup_history("Validate Backup", str(source), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Validate Backup", f"Could not validate backup:\n{error}")
            return

        add_backup_history("Validate Backup", str(source))
        self.refresh_backup_page()
        QMessageBox.information(self, "Validate Backup", self.validate_backup_summary_text(summary))

    def last_backup_path(self) -> Path | None:
        path_text = self.settings.get("last_backup_path", "")
        if not path_text:
            return None
        return Path(path_text)

    def validate_last_backup(self) -> None:
        backup_path = self.last_backup_path()
        if backup_path is None:
            QMessageBox.information(self, "Validate Last Backup", "No backup has been exported yet.")
            return
        if not backup_path.exists():
            QMessageBox.warning(
                self,
                "Validate Last Backup",
                f"Last backup file was not found:\n{backup_path}",
            )
            return

        try:
            summary = validate_backup(backup_path)
        except (OSError, ValueError) as error:
            add_backup_history("Validate Last Backup", str(backup_path), "Failed", str(error))
            self.refresh_backup_page()
            QMessageBox.critical(self, "Validate Last Backup", f"Could not validate backup:\n{error}")
            return

        add_backup_history("Validate Last Backup", str(backup_path))
        self.refresh_backup_page()
        QMessageBox.information(self, "Validate Last Backup", self.validate_backup_summary_text(summary))

    def open_last_backup_folder(self) -> None:
        backup_path = self.last_backup_path()
        if backup_path is None:
            QMessageBox.information(self, "Open Last Backup Folder", "No backup has been exported yet.")
            return

        folder = backup_path.parent
        if not folder.exists():
            QMessageBox.warning(
                self,
                "Open Last Backup Folder",
                f"Backup folder was not found:\n{folder}",
            )
            return

        try:
            subprocess.Popen(["explorer", str(folder)])
        except OSError as error:
            QMessageBox.critical(self, "Open Last Backup Folder", f"Could not open folder:\n{error}")

    def backup_type_label(self, backup_type: str) -> str:
        labels = {
            "full_library": "Full Library",
            "selected_games": "Selected Games",
        }
        return labels.get(backup_type, "Unknown")

    def validate_backup_summary_text(self, summary: dict) -> str:
        status = "Valid" if summary.get("valid") else "Incomplete"
        settings_text = "Included" if summary.get("has_settings") else "Not included"
        archived_text = "Included" if summary.get("has_archived") else "Not included"
        return (
            f"Backup status: {status}\n\n"
            f"Backup type: {self.backup_type_label(summary.get('backup_type', 'unknown'))}\n"
            f"File: {summary.get('file', '')}\n"
            f"Size: {self.format_file_size(int(summary.get('size', 0)))}\n\n"
            "Contents:\n"
            f"Active games: {summary.get('active_total', 0)}\n"
            f"Archived records: {summary.get('archived_total', 0)}\n"
            f"Cover files: {summary.get('covers', 0)}\n"
            f"Save files: {summary.get('save_files', 0)}\n"
            f"Settings: {settings_text}\n"
            f"Archived history file: {archived_text}\n\n"
            f"Records missing game_id: {summary.get('missing_game_ids', 0)}"
        )

    def import_summary_text(self, summary: dict) -> str:
        mode = "merged" if summary.get("mode") == "merge" else "imported"
        settings_text = "Yes" if summary.get("settings_imported") else "No"
        return (
            f"Backup {mode} successfully.\n\n"
            "Active library:\n"
            f"Added: {summary.get('active_added', 0)}\n"
            f"Updated: {summary.get('active_updated', 0)}\n"
            f"Total: {summary.get('active_total', 0)}\n\n"
            "Archived history:\n"
            f"Added: {summary.get('archived_added', 0)}\n"
            f"Updated: {summary.get('archived_updated', 0)}\n"
            f"Total: {summary.get('archived_total', 0)}\n\n"
            "Other:\n"
            f"Covers restored: {summary.get('covers_restored', 0)}\n"
            f"Save files restored: {summary.get('save_files_restored', 0)}\n"
            f"Missing executable paths: {summary.get('missing_executables', 0)}\n"
            f"Settings imported: {settings_text}"
        )

    def empty_state_text(self) -> tuple[str, str]:
        if self.search_text:
            return ("No games found", "Try a different search term or clear the search box.")

        if self.active_category is not None:
            return (
                "No games in this category",
                f"Add or edit a game and set its category to {self.active_category}.",
            )

        if self.active_library_filter == "favorites":
            return ("No favorite games yet", "Select a game and click the heart button.")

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

        if self.active_library_filter == "backup":
            self.refresh_backup_page()
            if self.details_panel is not None:
                self.details_panel.setVisible(False)
            self.content_stack.setCurrentIndex(4)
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
        if self.locate_exe_button is not None:
            self.locate_exe_button.setEnabled(True)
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
        launch_action = menu.addAction("▶️  Launch")
        launch_action.setEnabled(bool(game.executable))

        menu.addSeparator()
        open_menu = menu.addMenu("📂  Open")
        open_folder_action = open_menu.addAction("Game Folder")
        open_folder_action.setEnabled(bool(game.executable))
        open_save_folder_action = open_menu.addAction("Save Folder")
        open_save_folder_action.setEnabled(bool(game.save_folder and Path(game.save_folder).exists()))
        open_cover_action = open_menu.addAction("Cover")
        open_cover_action.setEnabled(bool(game.cover and Path(game.cover).exists()))

        view_menu = menu.addMenu("👁️  View")
        details_action = view_menu.addAction("Game Details")
        playtime_details_action = view_menu.addAction("Playtime Details")
        view_sessions_action = view_menu.addAction("Play Sessions")
        view_sessions_action.setEnabled(bool(game.play_sessions))

        menu.addSeparator()
        edit_menu = menu.addMenu("🛠️  Edit")
        edit_action = edit_menu.addAction("Game")
        locate_exe_action = edit_menu.addAction("Locate Executable")
        edit_notes_action = edit_menu.addAction("Notes")
        manual_playtime_action = edit_menu.addAction("Manual Playtime")
        change_cover_action = edit_menu.addAction("Change Cover")
        remove_cover_action = edit_menu.addAction("Remove Cover")
        remove_cover_action.setEnabled(bool(game.cover))

        status_menu = menu.addMenu("🏷️  Set Status")
        status_actions = {}
        for status in GAME_STATUS_OPTIONS:
            action = status_menu.addAction(f"{GAME_STATUS_EMOJI.get(status, '•')}  {status}")
            action.setIcon(color_dot_icon(GAME_STATUS_COLORS[status]))
            status_actions[status] = action
        for status, action in status_actions.items():
            action.setCheckable(True)
            action.setChecked(game.status == status)

        favorite_action = menu.addAction("❤️  Add Favorite")

        backup_menu = menu.addMenu("💾  Backup")
        backup_game_action = backup_menu.addAction("Backup This Game")

        menu.addSeparator()
        archive_action = menu.addAction("📦  Archive Game")

        menu.addSeparator()
        danger_menu = menu.addMenu("⚠️  Danger Zone")
        clear_playtime_action = danger_menu.addAction("Clear Playtime Data")
        clear_playtime_action.setEnabled(bool(game.total_play_seconds or game.launch_count or game.play_sessions))
        remove_action = danger_menu.addAction("Remove Game")

        selected_action = menu.exec(global_pos)
        if selected_action == launch_action:
            self.launch_selected_game()
        elif selected_action == open_folder_action:
            self.open_selected_game_folder()
        elif selected_action == open_save_folder_action:
            self.open_selected_save_folder()
        elif selected_action == details_action:
            self.open_selected_game_details()
        elif selected_action == playtime_details_action:
            self.open_single_game_playtime_details()
        elif selected_action == edit_action:
            self.edit_selected_game()
        elif selected_action == locate_exe_action:
            self.locate_selected_game_executable()
        elif selected_action == edit_notes_action:
            self.edit_selected_game_notes()
        elif selected_action == manual_playtime_action:
            self.add_manual_playtime_adjustment()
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
        elif selected_action == backup_game_action:
            self.backup_selected_game()
        elif selected_action == archive_action:
            self.archive_selected_game()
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

    def add_manual_playtime_adjustment(self) -> None:
        if self.selected_game is None:
            return

        dialog = ManualPlaytimeDialog(self.selected_game, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        duration_seconds = dialog.duration_seconds()
        if duration_seconds <= 0:
            QMessageBox.information(self, "Manual Playtime", "Enter at least 1 minute of playtime.")
            return

        started_at = dialog.session_start()
        ended_at = started_at + timedelta(seconds=duration_seconds)
        note = dialog.note()
        session = {
            "started_at": started_at.isoformat(timespec="seconds"),
            "ended_at": ended_at.isoformat(timespec="seconds"),
            "duration_seconds": duration_seconds,
            "manual": True,
        }
        if note:
            session["note"] = note

        if self.selected_game.play_sessions is None:
            self.selected_game.play_sessions = []
        self.selected_game.play_sessions.append(session)
        self.selected_game.total_play_seconds += duration_seconds
        self.selected_game.launch_count += 1
        if not self.selected_game.last_played or ended_at.isoformat(timespec="seconds") > self.selected_game.last_played:
            self.selected_game.last_played = ended_at.isoformat(timespec="seconds")

        self.focus_playtime_game(self.selected_game, refresh=False)
        self.invalidate_playtime_source_cache()
        self.mark_statistics_dirty()
        save_games(self.games)
        self.update_details_panel()
        self.refresh_library_view()
        if self.active_library_filter == "playtime":
            self.refresh_playtime_page()
        if self.active_library_filter == "statistics":
            self.refresh_statistics_page(force=True)
        QMessageBox.information(
            self,
            "Manual Playtime",
            f"Added {format_duration(duration_seconds)} to '{self.selected_game.title}'.",
        )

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
            self.warn_about_missing_executables()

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
        if self.playtime_stars_label is not None:
            self.playtime_stars_label.setVisible(self.settings.get("show_playtime_rating", True))
        self.style().unpolish(self)
        self.style().polish(self)
        self.apply_window_mode()
        self.rebuild_category_rows()
        self.refresh_library_view()

    def apply_window_mode(self) -> None:
        if self.settings.get("window_mode", "Windowed") == "Fullscreen":
            self.showFullScreen()
        else:
            self.showNormal()
        self.update_fullscreen_exit_button()

    def setup_tray_icon(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        tray = QSystemTrayIcon(build_app_icon(), self)
        tray.setToolTip("Lightweight Game Manager")
        menu = QMenu(self)
        restore_action = menu.addAction("Show Lightweight Game Manager")
        restore_action.triggered.connect(self.restore_from_tray)
        menu.addSeparator()
        quit_action = menu.addAction("Exit")
        quit_action.triggered.connect(self.quit_from_tray)
        tray.setContextMenu(menu)
        tray.activated.connect(self.handle_tray_activation)
        self.tray_icon = tray
        self.update_tray_tracking_icon()

    def update_tray_tracking_icon(self, is_tracking: bool | None = None) -> None:
        if self.tray_icon is None:
            return

        if is_tracking is None:
            is_tracking = bool(self.active_tracking_games)
        self.tray_icon.setIcon(build_tracking_icon() if is_tracking else build_app_icon())
        self.tray_icon.setToolTip(
            "Lightweight Game Manager - Tracking"
            if is_tracking
            else "Lightweight Game Manager"
        )

    def handle_tray_activation(self, reason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        }:
            self.restore_from_tray()

    def restore_from_tray(self) -> None:
        self.auto_hidden_for_tracking = False
        if self.settings.get("window_mode", "Windowed") == "Fullscreen":
            self.showFullScreen()
        else:
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        self.update_fullscreen_exit_button()
        tracked_game = self.current_tracked_game()
        if tracked_game is not None:
            self.set_library_filter("playtime")
            self.focus_playtime_game(tracked_game, refresh=True)

    def current_tracked_game(self) -> Game | None:
        active_games = list(self.active_tracking_games.values())
        return active_games[-1] if active_games else None

    def minimize_to_tray_after_launch(self, game: Game) -> None:
        self.auto_hidden_for_tracking = True
        if self.tray_icon is None:
            self.showMinimized()
            return

        self.tray_icon.show()
        self.tray_icon.showMessage(
            "Tracking game",
            f"{game.title} is being tracked in the background.",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )
        self.hide()

    def restore_after_tracking_finished(self) -> None:
        if self.active_tracking_games or not self.auto_hidden_for_tracking:
            return
        self.restore_from_tray()
        if self.tray_icon is not None:
            self.tray_icon.showMessage(
                "Tracking finished",
                "Your game session has ended.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def quit_from_tray(self) -> None:
        if self.active_tracking_games and not self.confirm_exit_while_tracking(allow_minimize=False):
            return
        self.force_quit_requested = True
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event) -> None:
        if self.active_tracking_games and not self.force_quit_requested:
            action = self.tracking_close_action()
            if action == "minimize":
                self.minimize_to_tray_after_launch(self.current_tracked_game() or next(iter(self.active_tracking_games.values())))
                event.ignore()
                return
            if action == "exit":
                self.force_quit_requested = True
            else:
                event.ignore()
                return
        super().closeEvent(event)

    def active_tracking_summary(self) -> str:
        active_games = list(self.active_tracking_games.values())
        if not active_games:
            return "No game is currently being tracked."

        if len(active_games) == 1:
            return f"'{active_games[0].title}' is currently being tracked."

        first_title = active_games[-1].title
        return f"'{first_title}' and {len(active_games) - 1} other game(s) are currently being tracked."

    def tracking_close_action(self) -> str:
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Warning)
        message.setWindowTitle("Game Tracking Active")
        message.setText(self.active_tracking_summary())
        message.setInformativeText(
            "Closing now can interrupt the live session. You can keep tracking in the background "
            "and the app will return when the game closes."
        )

        minimize_button = message.addButton("Keep Tracking in Tray", QMessageBox.ButtonRole.AcceptRole)
        exit_button = message.addButton("Exit Anyway", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = message.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        message.setDefaultButton(minimize_button)
        message.exec()

        clicked_button = message.clickedButton()
        if clicked_button == minimize_button:
            return "minimize"
        if clicked_button == exit_button:
            return "exit"
        if clicked_button == cancel_button:
            return "cancel"
        return "cancel"

    def confirm_exit_while_tracking(self, allow_minimize: bool = True) -> bool:
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Warning)
        message.setWindowTitle("Exit While Tracking?")
        message.setText(self.active_tracking_summary())
        message.setInformativeText(
            "Exiting now stops Lightweight Game Manager from watching the running game. "
            "Use this only if you really want to close the app."
        )

        exit_button = message.addButton("Exit Anyway", QMessageBox.ButtonRole.DestructiveRole)
        minimize_button = None
        if allow_minimize:
            minimize_button = message.addButton("Keep Tracking in Tray", QMessageBox.ButtonRole.AcceptRole)
            message.setDefaultButton(minimize_button)
        cancel_button = message.addButton(QMessageBox.StandardButton.Cancel)
        if not allow_minimize:
            message.setDefaultButton(cancel_button)
        message.exec()
        return message.clickedButton() == exit_button

    def exit_fullscreen_mode(self) -> None:
        self.settings["window_mode"] = "Windowed"
        save_settings(self.settings)
        self.showNormal()
        self.update_fullscreen_exit_button()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self.update_fullscreen_exit_button()

    def update_fullscreen_exit_button(self) -> None:
        if self.fullscreen_exit_button is not None:
            self.fullscreen_exit_button.setVisible(self.isFullScreen())

    def apply_card_settings(self) -> None:
        GameCard.set_cover_size(self.settings.get("cover_size", "Medium"))
        GameCard.set_show_titles(self.settings.get("show_card_titles", True))
        GameCard.set_show_ratings(self.settings.get("show_card_ratings", False))
        GameCard.animations_enabled = self.settings.get("show_animations", True)
        GameCard.hover_scale_enabled = self.settings.get("show_card_hover_scale", True)
        if not GameCard.hover_scale_enabled:
            for card in self.findChildren(GameCard):
                card.clear_card_scale()
        if not GameCard.animations_enabled:
            for card in self.findChildren(GameCard):
                card.hover_animation.stop()
                card.hoverProgress = 0.0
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

    def archive_selected_game(self) -> None:
        if self.selected_game is None:
            return

        game = self.selected_game
        answer = QMessageBox.question(
            self,
            "Archive Game",
            (
                f"Archive '{game.title}'? It will be removed from the active library, "
                "while its play history and saved icon remain in Archive Records."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        archive_removed_game(game)
        self.games.remove(game)
        self.selected_game = None
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        self.rebuild_category_rows()
        self.refresh_library_view()
        self.clear_selection()
        self.after_archive_records_changed()

    def clear_selection(self) -> None:
        self.selected_game = None
        self.update_details_panel()
        if self.game_list is not None:
            self.game_list.clearSelection()
        if self.favorite_button is not None:
            self.favorite_button.setEnabled(False)
            self.favorite_button.setIcon(self.favorite_state_icon(False))
            self.favorite_button.setToolTip("Add favorite")
        if self.details_button is not None:
            self.details_button.setEnabled(False)
        if self.edit_button is not None:
            self.edit_button.setEnabled(False)
        if self.locate_exe_button is not None:
            self.locate_exe_button.setEnabled(False)
        if self.remove_button is not None:
            self.remove_button.setEnabled(False)
        if self.launch_button is not None:
            self.launch_button.setEnabled(False)

    def open_selected_game_details(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Game Details", "Select a game first.")
            return

        self.open_game_details_for(self.selected_game)

    def open_game_details_for(self, game: Game) -> None:
        if self._game_details_dialog_open:
            return

        self._game_details_dialog_open = True
        try:
            GameDetailsDialog(game, self).exec()
        finally:
            self._game_details_dialog_open = False

    def games_with_missing_executables(self) -> list[Game]:
        return [
            game
            for game in self.games
            if not game.executable or not Path(game.executable).exists()
        ]

    def warn_about_missing_executables(self) -> None:
        missing_games = self.games_with_missing_executables()
        if not missing_games:
            return

        preview = "\n".join(f"- {game.title}" for game in missing_games[:8])
        extra = "" if len(missing_games) <= 8 else f"\n...and {len(missing_games) - 8} more."
        message = QMessageBox(self)
        message.setWindowTitle("Missing Executables")
        message.setIcon(QMessageBox.Icon.Warning)
        message.setText(f"{len(missing_games)} game(s) need a valid executable path.")
        message.setInformativeText(
            f"{preview}{extra}\n\n"
            "This usually happens after importing a backup from another PC. "
            "Locate the new .exe path to keep the same tracking data."
        )
        locate_button = message.addButton("Locate First Missing", QMessageBox.ButtonRole.AcceptRole)
        message.addButton(QMessageBox.StandardButton.Close)
        message.exec()

        if message.clickedButton() == locate_button:
            self.select_game(missing_games[0])
            self.locate_selected_game_executable()

    def locate_selected_game_executable(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Locate Executable", "Select a game first.")
            return

        current_path = Path(self.selected_game.executable) if self.selected_game.executable else None
        start_folder = Path.home()
        if current_path is not None and current_path.parent.exists():
            start_folder = current_path.parent

        executable, _ = QFileDialog.getOpenFileName(
            self,
            f"Locate executable for {self.selected_game.title}",
            str(start_folder),
            "Executable Files (*.exe);;All Files (*.*)",
        )
        if not executable:
            return

        self.selected_game.executable = executable
        save_games(self.games)
        self.invalidate_playtime_source_cache()
        self.refresh_library_view()
        self.select_game(self.selected_game)
        QMessageBox.information(
            self,
            "Locate Executable",
            f"Executable updated for '{self.selected_game.title}'.",
        )

    def locate_game_executable(self, game: Game) -> None:
        if self.selected_game is not game:
            self.select_game(game)
        self.locate_selected_game_executable()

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

    def open_selected_save_folder(self) -> None:
        if self.selected_game is None:
            QMessageBox.information(self, "Open Save Folder", "Select a game first.")
            return

        if not self.selected_game.save_folder:
            QMessageBox.warning(self, "Open Save Folder", "This game has no save folder set.")
            return

        folder = Path(self.selected_game.save_folder)
        if not folder.exists():
            QMessageBox.warning(
                self,
                "Open Save Folder",
                f"Save folder not found:\n{folder}",
            )
            return

        try:
            subprocess.Popen(["explorer", str(folder)])
        except OSError as error:
            QMessageBox.critical(self, "Open Save Folder", f"Could not open folder:\n{error}")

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
            self.favorite_button.setIcon(self.favorite_state_icon(True))
            self.favorite_button.setToolTip("Remove favorite")
        else:
            self.favorite_button.setIcon(self.favorite_state_icon(False))
            self.favorite_button.setToolTip("Add favorite")

    def update_details_panel(self) -> None:
        if self.selected_game is None:
            if self.details_title_label is not None:
                self.details_title_label.setText("No game selected")
            if self.details_category_label is not None:
                self.details_category_label.setText("Category: -")
            if self.details_status_label is not None:
                self.details_status_label.set_status(None)
            if self.details_rating_label is not None:
                self.details_rating_label.setText("My Rating: -")
                self.details_rating_label.setStyleSheet(f"color: {rating_color(0)}; font-weight: 800;")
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
                self.details_path_label.setToolTip("")
            return

        game = self.selected_game
        if self.details_title_label is not None:
            self.details_title_label.setText(game.title)
        if self.details_category_label is not None:
            self.details_category_label.setText(f"Category: {game.category}")
        if self.details_status_label is not None:
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            self.details_status_label.set_status(status)
        if self.details_rating_label is not None:
            self.details_rating_label.setText(f"My Rating: {format_rating_value(game.rating)}")
            self.details_rating_label.setStyleSheet(
                f"color: {rating_color(game.rating)}; font-weight: 800;"
            )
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
            executable = (game.executable or "").strip() or "Not set"
            self.details_path_label.setText(f"Executable: {executable}")
            self.details_path_label.setToolTip(executable if executable != "Not set" else "")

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
                self.minimize_to_tray_after_launch(self.selected_game)
            return

        try:
            process = subprocess.Popen([str(executable), *launch_args], cwd=str(executable.parent))
            self.mark_selected_game_played(started_at)
            self.track_play_session(self.selected_game, started_at, process)
            self.minimize_to_tray_after_launch(self.selected_game)
        except OSError as error:
            if getattr(error, "winerror", None) == 740 and sys.platform == "win32":
                process_handle = self.launch_as_admin(executable, self.selected_game.launch_args)
                if process_handle is not None:
                    self.mark_selected_game_played(started_at)
                    self.track_admin_play_session(self.selected_game, started_at, process_handle)
                    self.minimize_to_tray_after_launch(self.selected_game)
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
        self.start_tracking_checkpoint(game, started_at)
        executable_name = Path(game.executable).name
        grace_seconds = int(game.restart_grace_seconds or 10) if game.track_restarts else 0

        def wait_for_exit() -> None:
            process.wait()
            ended_at = self.wait_for_restart_grace_period(executable_name, grace_seconds)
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
        self.start_tracking_checkpoint(game, started_at)
        executable_name = Path(game.executable).name
        grace_seconds = int(game.restart_grace_seconds or 10) if game.track_restarts else 0

        def wait_for_exit() -> None:
            ctypes.windll.kernel32.WaitForSingleObject(process_handle, 0xFFFFFFFF)
            ctypes.windll.kernel32.CloseHandle(process_handle)
            ended_at = self.wait_for_restart_grace_period(executable_name, grace_seconds)
            duration_seconds = max(0, int((ended_at - started_at).total_seconds()))
            self.play_session_finished.emit(
                game,
                started_at.isoformat(timespec="seconds"),
                ended_at.isoformat(timespec="seconds"),
                duration_seconds,
            )

        threading.Thread(target=wait_for_exit, daemon=True).start()

    def process_name_running(self, process_name: str) -> bool:
        if sys.platform != "win32" or not process_name:
            return False

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=creation_flags,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False

        process_marker = f'"{process_name.casefold()}"'
        return any(
            line.strip().casefold().startswith(process_marker)
            for line in result.stdout.splitlines()
        )

    def wait_for_restart_grace_period(self, executable_name: str, grace_seconds: int) -> datetime:
        grace_seconds = max(0, int(grace_seconds or 0))
        if grace_seconds <= 0:
            return datetime.now()

        deadline = time.monotonic() + grace_seconds
        while time.monotonic() < deadline:
            if not self.process_name_running(executable_name):
                time.sleep(RESTART_TRACKING_POLL_SECONDS)
                continue

            # The launched process came back. Keep the same session alive until it fully stops again.
            while self.process_name_running(executable_name):
                time.sleep(RESTART_TRACKING_POLL_SECONDS)
            deadline = time.monotonic() + grace_seconds

        return datetime.now()

    def finish_play_session(
        self,
        game: Game,
        started_at: str,
        ended_at: str,
        duration_seconds: int,
    ) -> None:
        if game not in self.games:
            self.stop_tracking_checkpoint(game, started_at)
            self.clear_tracking_active(game)
            self.restore_after_tracking_finished()
            return

        self.stop_tracking_checkpoint(game, started_at)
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
        self.focus_playtime_game(game, refresh=False)
        self.invalidate_playtime_source_cache()
        save_games(self.games)
        if self.selected_game == game:
            self.update_details_panel()
        self.refresh_library_view()
        self.restore_after_tracking_finished()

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
