import ctypes
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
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
    QVBoxLayout,
    QWidget,
)

from dialogs import GameDialog, SettingsDialog
from models import Game
from storage import load_games, load_settings, save_games, save_settings
from styles import build_stylesheet
from utils import build_app_icon, build_gear_icon, build_heart_icon, format_last_played, tinted_icon
from widgets import GameCard, GameGrid, GameGridScrollArea, GameList, HoverButton, NavRow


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


def sorted_categories_with_uncategorized_last(categories: set[str]) -> list[str]:
    sorted_categories = sorted(
        (category for category in categories if category != "Uncategorized"),
        key=lambda category: category.casefold(),
    )
    if "Uncategorized" in categories:
        sorted_categories.append("Uncategorized")
    return sorted_categories


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.games = load_games()
        self.settings = load_settings()
        HoverButton.animations_enabled = self.settings.get("show_animations", True)
        HoverButton.accent_color = self.settings.get("accent_color", "Blue")
        GameCard.set_cover_size(self.settings.get("cover_size", "Medium"))
        self.selected_game: Game | None = None
        self.active_library_filter = "all"
        self.active_category: str | None = None
        self.search_text = ""
        self.sort_mode = "Name (A-Z)"
        self.all_games_count = QLabel(str(len(self.games)))
        self.favorite_games_count = QLabel(str(self.favorite_count()))
        self.recent_games_count = QLabel(str(self.recently_played_count()))
        self.installed_games_count = QLabel(str(self.installed_count()))
        self.category_count_labels: dict[str, QLabel] = {}
        self.filter_rows: dict[str, QFrame] = {}
        self.category_layout: QVBoxLayout | None = None
        self.search_input: QLineEdit | None = None
        self.sort_combo: QComboBox | None = None
        self.game_grid: GameGrid | None = None
        self.game_list: GameList | None = None
        self.content_stack: QStackedWidget | None = None
        self.view_stack: QStackedWidget | None = None
        self.current_view_mode = "grid"
        self.empty_title_label: QLabel | None = None
        self.empty_description_label: QLabel | None = None
        self.details_title_label: QLabel | None = None
        self.details_category_label: QLabel | None = None
        self.details_favorite_label: QLabel | None = None
        self.details_last_played_label: QLabel | None = None
        self.details_path_label: QLabel | None = None
        self.grid_button: QPushButton | None = None
        self.list_button: QPushButton | None = None
        self.favorite_button: QPushButton | None = None
        self.edit_button: QPushButton | None = None
        self.remove_button: QPushButton | None = None
        self.launch_button: QPushButton | None = None

        self.setWindowTitle("Lightweight Game Manager")
        self.setWindowIcon(build_app_icon())
        self.resize(1180, 760)
        self.setMinimumSize(960, 620)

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
        self.category_layout = QVBoxLayout()
        self.category_layout.setContentsMargins(0, 0, 0, 0)
        self.category_layout.setSpacing(10)
        layout.addLayout(self.category_layout)
        self.rebuild_category_rows()
        layout.addStretch()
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

        toolbar = QHBoxLayout()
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
        sort.addItems(["Name (A-Z)", "Name (Z-A)", "Recently Added", "Last Played"])
        sort.setFixedWidth(160)
        sort.currentTextChanged.connect(self.set_sort_mode)
        self.sort_combo = sort

        toolbar.addWidget(search)
        toolbar.addStretch()
        toolbar.addWidget(grid_button)
        toolbar.addWidget(list_button)
        toolbar.addWidget(sort)
        layout.addLayout(toolbar)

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
        layout.addWidget(self.content_stack, 1)
        self.update_empty_state(self.filtered_games())

        layout.addWidget(self.build_details_panel())

        bottom = QHBoxLayout()
        add_game = HoverButton("Add Game")
        add_game.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogNewFolder))
        add_game.clicked.connect(self.add_game)
        favorite_game = HoverButton("Add Favorite")
        favorite_game.setIcon(build_heart_icon())
        favorite_game.clicked.connect(self.toggle_selected_favorite)
        favorite_game.setEnabled(False)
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
        self.edit_button = edit_game
        self.remove_button = remove_game
        self.launch_button = launch_game
        add_game.setFixedSize(180, 48)
        favorite_game.setFixedSize(180, 48)
        edit_game.setFixedSize(180, 48)
        remove_game.setFixedSize(180, 48)
        launch_game.setFixedHeight(48)
        bottom.addWidget(add_game)
        bottom.addWidget(favorite_game)
        bottom.addWidget(edit_game)
        bottom.addWidget(remove_game)
        bottom.addStretch()
        bottom.addWidget(launch_game, 1)
        layout.addLayout(bottom)

        return content

    def build_details_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("detailsPanel")
        panel.setFixedHeight(92)

        self.details_title_label = QLabel("No game selected")
        self.details_title_label.setObjectName("detailsTitle")
        self.details_category_label = QLabel("Category: -")
        self.details_category_label.setObjectName("detailsMeta")
        self.details_favorite_label = QLabel("Favorite: -")
        self.details_favorite_label.setObjectName("detailsMeta")
        self.details_last_played_label = QLabel("Last played: -")
        self.details_last_played_label.setObjectName("detailsMeta")
        self.details_path_label = QLabel("Executable: -")
        self.details_path_label.setObjectName("detailsPath")
        self.details_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(18)
        top_row.addWidget(self.details_title_label, 1)
        top_row.addWidget(self.details_category_label)
        top_row.addWidget(self.details_favorite_label)
        top_row.addWidget(self.details_last_played_label)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(6)
        layout.addLayout(top_row)
        layout.addWidget(self.details_path_label)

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
        return sorted_categories_with_uncategorized_last(game_categories - hidden_categories)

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

    def refresh_counts(self) -> None:
        self.all_games_count.setText(str(len(self.games)))
        self.favorite_games_count.setText(str(self.favorite_count()))
        self.recent_games_count.setText(str(self.recently_played_count()))
        self.installed_games_count.setText(str(self.installed_count()))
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

        return ("No games in your library", "Click Add Game to start building your library.")

    def update_empty_state(self, visible_games: list[Game]) -> None:
        if self.content_stack is None:
            return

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
        open_folder_action = menu.addAction("Open game folder")
        open_folder_action.setEnabled(bool(game.executable))
        menu.addSeparator()
        edit_action = menu.addAction("Edit")
        change_cover_action = menu.addAction("Change Cover")
        open_cover_action = menu.addAction("Open Cover")
        open_cover_action.setEnabled(bool(game.cover and Path(game.cover).exists()))
        remove_cover_action = menu.addAction("Remove Cover")
        remove_cover_action.setEnabled(bool(game.cover))
        favorite_text = "Remove Favorite" if game.favorite else "Add Favorite"
        favorite_action = menu.addAction(favorite_text)
        menu.addSeparator()
        remove_action = menu.addAction("Remove")

        selected_action = menu.exec(global_pos)
        if selected_action == launch_action:
            self.launch_selected_game()
        elif selected_action == open_folder_action:
            self.open_selected_game_folder()
        elif selected_action == edit_action:
            self.edit_selected_game()
        elif selected_action == change_cover_action:
            self.change_selected_game_cover()
        elif selected_action == open_cover_action:
            self.open_selected_game_cover()
        elif selected_action == remove_cover_action:
            self.remove_selected_game_cover()
        elif selected_action == favorite_action:
            self.toggle_selected_favorite()
        elif selected_action == remove_action:
            self.remove_selected_game()

    def add_game(self) -> None:
        dialog = GameDialog(self, categories=self.category_options())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        new_game = dialog.game()
        new_game.category = self.canonical_category(new_game.category)
        self.unhide_category(new_game.category)
        self.games.append(new_game)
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
        self.apply_appearance_settings()

        if dialog.should_reload_library:
            self.reload_library()

    def apply_appearance_settings(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self.settings))
        HoverButton.accent_color = self.settings.get("accent_color", "Blue")
        GameCard.set_cover_size(self.settings.get("cover_size", "Medium"))
        self.style().unpolish(self)
        self.style().polish(self)
        self.refresh_library_view()

    def reload_library(self) -> None:
        self.games = load_games()
        self.selected_game = None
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

        self.games.remove(self.selected_game)
        self.selected_game = None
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
        if self.edit_button is not None:
            self.edit_button.setEnabled(False)
        if self.remove_button is not None:
            self.remove_button.setEnabled(False)
        if self.launch_button is not None:
            self.launch_button.setEnabled(False)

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
            if self.details_favorite_label is not None:
                self.details_favorite_label.setText("Favorite: -")
            if self.details_last_played_label is not None:
                self.details_last_played_label.setText("Last played: -")
            if self.details_path_label is not None:
                self.details_path_label.setText("Executable: -")
            return

        game = self.selected_game
        if self.details_title_label is not None:
            self.details_title_label.setText(game.title)
        if self.details_category_label is not None:
            self.details_category_label.setText(f"Category: {game.category}")
        if self.details_favorite_label is not None:
            self.details_favorite_label.setText(f"Favorite: {'Yes' if game.favorite else 'No'}")
        if self.details_last_played_label is not None:
            last_played = format_last_played(game.last_played) or "Never"
            self.details_last_played_label.setText(f"Last played: {last_played}")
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

        if self.selected_game.run_as_admin:
            self.launch_as_admin(executable, self.selected_game.launch_args, ask=False)
            return

        try:
            subprocess.Popen([str(executable), *launch_args], cwd=str(executable.parent))
            self.mark_selected_game_played()
        except OSError as error:
            if getattr(error, "winerror", None) == 740 and sys.platform == "win32":
                self.launch_as_admin(executable, self.selected_game.launch_args)
                return

            QMessageBox.critical(self, "Launch Game", f"Could not launch game:\n{error}")

    def mark_selected_game_played(self) -> None:
        if self.selected_game is None:
            return

        self.selected_game.last_played = datetime.now().isoformat(timespec="seconds")
        save_games(self.games)
        self.update_details_panel()
        self.refresh_library_view()

    def launch_as_admin(self, executable: Path, arguments: str = "", ask: bool = True) -> None:
        if ask:
            answer = QMessageBox.question(
                self,
                "Administrator Required",
                "This game requires administrator permission. Launch as administrator?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        result = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            str(executable),
            arguments or None,
            str(executable.parent),
            1,
        )
        if result <= 32:
            QMessageBox.critical(self, "Launch Game", "Could not launch with administrator permission.")
            return

        self.mark_selected_game_played()
