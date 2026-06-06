import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QStyle,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from models import Game
from storage import DATA_DIR, LIBRARY_FILE
from widgets import HoverButton


class GameDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        game: Game | None = None,
        categories: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.original_game = game
        self.setWindowTitle("Edit Game" if game else "Add Game")
        self.setModal(True)
        self.setMinimumWidth(520)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Game title")

        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        self.category_input.addItems(categories or [])
        self.category_input.lineEdit().setPlaceholderText("Action, Shooter, Racing...")

        self.exe_input = QLineEdit()
        self.exe_input.setPlaceholderText("Select game executable")

        self.cover_input = QLineEdit()
        self.cover_input.setPlaceholderText("Optional cover image")

        if game is not None:
            self.title_input.setText(game.title)
            self.category_input.setCurrentText(game.category)
            self.exe_input.setText(game.executable)
            self.cover_input.setText(game.cover)

        browse_button = HoverButton("Browse")
        browse_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        browse_button.clicked.connect(self.browse_executable)

        exe_row = QHBoxLayout()
        exe_row.addWidget(self.exe_input, 1)
        exe_row.addWidget(browse_button)

        cover_button = HoverButton("Browse")
        cover_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
        cover_button.clicked.connect(self.browse_cover)
        search_cover_button = HoverButton("Search Web")
        search_cover_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView))
        search_cover_button.clicked.connect(self.search_cover_web)

        cover_row = QHBoxLayout()
        cover_row.addWidget(self.cover_input, 1)
        cover_row.addWidget(cover_button)
        cover_row.addWidget(search_cover_button)

        form = QFormLayout()
        form.addRow("Title", self.title_input)
        form.addRow("Category", self.category_input)
        form.addRow("Executable", exe_row)
        form.addRow("Cover", cover_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def browse_executable(self) -> None:
        executable, _ = QFileDialog.getOpenFileName(
            self,
            "Select Game Executable",
            str(Path.home()),
            "Executable Files (*.exe);;All Files (*.*)",
        )
        if not executable:
            return

        self.exe_input.setText(executable)
        if not self.title_input.text().strip():
            self.title_input.setText(Path(executable).stem)

    def game(self) -> Game:
        return Game(
            title=self.title_input.text().strip(),
            category=self.category_input.currentText().strip() or "Uncategorized",
            executable=self.exe_input.text().strip(),
            cover=self.cover_input.text().strip(),
            last_played=self.original_game.last_played if self.original_game else "",
            favorite=self.original_game.favorite if self.original_game else False,
        )

    def browse_cover(self) -> None:
        cover, _ = QFileDialog.getOpenFileName(
            self,
            "Select Cover Image",
            str(Path.home()),
            "Image Files (*.png *.jpg *.jpeg *.bmp *.webp);;All Files (*.*)",
        )
        if cover:
            self.cover_input.setText(cover)

    def search_cover_web(self) -> None:
        title = self.title_input.text().strip()
        if not title:
            QMessageBox.information(self, "Search Web", "Enter a game title first.")
            return

        query = quote_plus(f"{title} game cover image")
        webbrowser.open(f"https://www.google.com/search?tbm=isch&q={query}")

    def accept(self) -> None:
        if not self.title_input.text().strip() or not self.exe_input.text().strip():
            return
        super().accept()


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(620, 420)
        self.should_open_data_folder = False
        self.should_reload_library = False

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["System", "Light", "Dark"])
        self.theme_combo.setCurrentText(settings.get("theme", "System"))

        self.accent_combo = QComboBox()
        self.accent_combo.addItems(["Blue", "Purple", "Green", "Orange", "Red"])
        self.accent_combo.setCurrentText(settings.get("accent_color", "Blue"))

        self.cover_size_combo = QComboBox()
        self.cover_size_combo.addItems(["Small", "Medium", "Large"])
        self.cover_size_combo.setCurrentText(settings.get("cover_size", "Medium"))

        self.animations_checkbox = QCheckBox("Show animations")
        self.animations_checkbox.setChecked(settings.get("show_animations", True))

        tabs = QTabWidget()
        tabs.addTab(self.build_library_tab(), "Library")
        tabs.addTab(self.build_appearance_tab(), "Appearance")
        tabs.addTab(self.build_about_tab(), "About")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    def build_library_tab(self) -> QWidget:
        tab = QWidget()

        data_folder_label = QLabel(str(DATA_DIR))
        data_folder_label.setTextInteractionFlags(
            data_folder_label.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse
        )

        library_file_label = QLabel(str(LIBRARY_FILE))
        library_file_label.setTextInteractionFlags(
            library_file_label.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse
        )

        open_data_folder_button = HoverButton("Open Data Folder")
        open_data_folder_button.clicked.connect(self.request_open_data_folder)

        reload_library_button = HoverButton("Reload Library")
        reload_library_button.clicked.connect(self.request_reload_library)

        actions = QHBoxLayout()
        actions.addWidget(open_data_folder_button)
        actions.addWidget(reload_library_button)
        actions.addStretch()

        form = QFormLayout()
        form.addRow("Data folder", data_folder_label)
        form.addRow("Library file", library_file_label)

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addLayout(actions)
        layout.addStretch()

        return tab

    def build_appearance_tab(self) -> QWidget:
        tab = QWidget()

        form = QFormLayout()
        form.addRow("Theme", self.theme_combo)
        form.addRow("Accent color", self.accent_combo)
        form.addRow("Cover size", self.cover_size_combo)
        form.addRow("Animations", self.animations_checkbox)

        note = QLabel("Appearance values are saved now. Full live theme changes will be added in the appearance feature pass.")
        note.setWordWrap(True)
        note.setObjectName("settingsNote")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addStretch()

        return tab

    def build_about_tab(self) -> QWidget:
        tab = QWidget()

        title = QLabel("Lightweight Game Manager")
        title.setObjectName("settingsAboutTitle")
        version = QLabel("Version 0.1")
        description = QLabel("A lightweight desktop game library manager built with Python and PySide6.")
        description.setWordWrap(True)

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(version)
        layout.addWidget(description)
        layout.addStretch()

        return tab

    def request_open_data_folder(self) -> None:
        try:
            subprocess.Popen(["explorer", str(DATA_DIR)])
        except OSError as error:
            QMessageBox.critical(self, "Open Data Folder", f"Could not open data folder:\n{error}")

    def request_reload_library(self) -> None:
        self.should_reload_library = True
        self.accept()

    def settings(self) -> dict:
        return {
            "theme": self.theme_combo.currentText(),
            "accent_color": self.accent_combo.currentText(),
            "cover_size": self.cover_size_combo.currentText(),
            "show_animations": self.animations_checkbox.isChecked(),
        }
