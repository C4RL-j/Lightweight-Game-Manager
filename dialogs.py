import json
import re
import webbrowser
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from html import escape
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from PySide6.QtCore import QObject, QDate, QRunnable, QSize, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QHeaderView,
    QInputDialog,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from models import (
    DEFAULT_GAME_STATUS,
    GAME_STATUS_COLORS,
    GAME_STATUS_EMOJI,
    GAME_STATUS_OPTIONS,
    Game,
)
from styles import accent_tokens, theme_tokens
from utils import format_duration, format_last_played, populate_rating_combo, rating_stars_text
from widgets import (
    DonutChart,
    HoverButton,
    LineChart,
    PlaytimeBarChart,
    StatusBadgeLabel,
    WeeklyActivityHeatmap,
    executable_icon,
    status_badge_cell,
)


def square_question_icon(size: int = 22) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#475569"))
    painter.setPen(QPen(QColor("#cbd5e1"), max(1, size // 14)))
    painter.drawRoundedRect(1, 1, size - 2, size - 2, 4, 4)

    font = QFont()
    font.setBold(True)
    font.setPointSize(max(8, size // 2))
    painter.setFont(font)
    painter.setPen(QColor("#f8fafc"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "?")
    painter.end()

    return QIcon(pixmap)


def game_icon_or_question(executable: str, size: int = 22, cached_icon_path: str = "") -> QIcon:
    icon = executable_icon(executable, cached_icon_path)
    return icon if not icon.isNull() else square_question_icon(size)


def status_color_icon(status: str, size: int = 12) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(GAME_STATUS_COLORS.get(status, "#64748b")))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()

    return QIcon(pixmap)


def game_rows_summary(game_rows: list[tuple[Game, bool]]) -> str:
    active_count = sum(1 for _game, is_archived in game_rows if not is_archived)
    archived_count = sum(1 for _game, is_archived in game_rows if is_archived)
    total_playtime = sum(int(game.total_play_seconds or 0) for game, _is_archived in game_rows)
    total_launches = sum(int(game.launch_count or 0) for game, _is_archived in game_rows)
    return (
        f"{len(game_rows)} game(s) | "
        f"Active: {active_count} | "
        f"Archived: {archived_count} | "
        f"Playtime: {format_duration(total_playtime)} | "
        f"Launches: {total_launches}"
    )


def format_session_datetime(value: str, date_format: str) -> str:
    if not value:
        return ""

    try:
        session_time = datetime.fromisoformat(value)
    except ValueError:
        return value

    return session_time.strftime(date_format)


def fetch_json(url: str) -> object:
    request = Request(
        url,
        headers={
            "User-Agent": "LightweightGameManager/0.1 (game metadata lookup)",
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def wikidata_api(params: dict) -> dict:
    return fetch_json(f"https://www.wikidata.org/w/api.php?{urlencode(params)}")


def wikidata_claim_value(entity: dict, property_id: str) -> str:
    claims = entity.get("claims", {}).get(property_id, [])
    if not claims:
        return ""

    value = claims[0].get("mainsnak", {}).get("datavalue", {}).get("value")
    if isinstance(value, dict) and "id" in value:
        return value["id"]
    if isinstance(value, dict) and "time" in value:
        return value["time"].lstrip("+").split("T", 1)[0]
    return str(value or "")


def wikidata_entity_labels(entity_ids: list[str]) -> dict[str, str]:
    if not entity_ids:
        return {}

    data = wikidata_api(
        {
            "action": "wbgetentities",
            "ids": "|".join(entity_ids),
            "props": "labels",
            "languages": "en",
            "format": "json",
        }
    )
    entities = data.get("entities", {})
    return {
        entity_id: entity.get("labels", {}).get("en", {}).get("value", "")
        for entity_id, entity in entities.items()
    }


def fetch_game_info_from_wikidata(title: str) -> dict[str, str]:
    search_data = wikidata_api(
        {
            "action": "wbsearchentities",
            "search": title,
            "language": "en",
            "format": "json",
            "limit": 1,
        }
    )
    results = search_data.get("search", [])
    if not results:
        return {}

    entity_id = results[0].get("id", "")
    if not entity_id:
        return {}

    entity_data = wikidata_api(
        {
            "action": "wbgetentities",
            "ids": entity_id,
            "props": "claims|descriptions|labels",
            "languages": "en",
            "format": "json",
        }
    )
    entity = entity_data.get("entities", {}).get(entity_id, {})
    developer_id = wikidata_claim_value(entity, "P178")
    publisher_id = wikidata_claim_value(entity, "P123")
    labels = wikidata_entity_labels([value for value in [developer_id, publisher_id] if value])
    description = entity.get("descriptions", {}).get("en", {}).get("value", "")

    return {
        "developer": labels.get(developer_id, ""),
        "publisher": labels.get(publisher_id, ""),
        "release_date": wikidata_claim_value(entity, "P577"),
        "description": description,
        "source": "Wikidata",
    }


def metadata_title_score(query: str, candidate: str) -> float:
    normalize = lambda value: re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
    query_text = normalize(query)
    candidate_text = normalize(candidate)
    if not query_text or not candidate_text:
        return 0.0
    ratio = SequenceMatcher(None, query_text, candidate_text).ratio()
    if query_text in candidate_text or candidate_text in query_text:
        ratio = max(ratio, 0.82)
    query_words = set(query_text.split())
    candidate_words = set(candidate_text.split())
    overlap = len(query_words & candidate_words) / max(1, len(query_words))
    return max(ratio, overlap * 0.8)


def normalize_release_date(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = re.sub(r"\[\[(?:[^]|]+\|)?([^\]]+)\]\]", r"\1", value)
    value = value.strip()
    iso_date = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", value)
    if iso_date:
        try:
            return datetime(*(int(part) for part in iso_date.groups())).strftime("%Y-%m-%d")
        except ValueError:
            return ""
    for date_format in ("%d %b, %Y", "%b %d, %Y", "%B %d, %Y", "%d %B %Y", "%b %Y"):
        try:
            return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def search_steam_metadata(title: str) -> list[dict]:
    search_url = "https://store.steampowered.com/api/storesearch/?" + urlencode(
        {"term": title, "l": "english", "cc": "US"}
    )
    data = fetch_json(search_url)
    items = data.get("items", []) if isinstance(data, dict) else []
    matches = [
        item for item in items
        if item.get("id") and item.get("name")
        and item.get("type", "game") == "game"
        and metadata_title_score(title, item["name"]) >= 0.42
    ]
    matches.sort(key=lambda item: metadata_title_score(title, item["name"]), reverse=True)
    candidates = []
    # Keep the serial detail requests short so Auto mode can fall back quickly.
    for item in matches[:3]:
        app_url = "https://store.steampowered.com/api/appdetails?" + urlencode(
            {"appids": item["id"], "l": "english"}
        )
        app_result = fetch_json(app_url)
        app_result = app_result.get(str(item["id"]), {}) if isinstance(app_result, dict) else {}
        details = app_result.get("data", {}) if app_result.get("success") else {}
        release = details.get("release_date", {}).get("date", "")
        candidates.append(
            {
                "title": item["name"],
                "score": metadata_title_score(title, item["name"]),
                "info": {
                    "developer": ", ".join(details.get("developers", []) or []),
                    "publisher": ", ".join(details.get("publishers", []) or []),
                    "release_date": normalize_release_date(release),
                    "description": details.get("short_description", ""),
                    "source": "Steam",
                },
            }
        )
    return candidates


def pcgamingwiki_field(wikitext: str, names: tuple[str, ...]) -> str:
    name_pattern = "|".join(re.escape(name) for name in names)
    match = re.search(
        rf"^\s*\|\s*(?:{name_pattern})\s*=\s*(.*?)(?=^\s*\||^\s*\}}\}})",
        wikitext,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    if not match:
        return ""
    value = match.group(1)
    value = re.sub(r"<!--.*?-->|<ref\b[^>]*>.*?</ref>", " ", value, flags=re.I | re.S)
    value = re.sub(r"\[\[(?:[^]|]+\|)?([^\]]+)\]\]", r"\1", value)
    value = re.sub(r"\[https?://[^ ]+\s+([^\]]+)\]", r"\1", value)
    value = re.sub(r"<[^>]+>|'''|''|\{\{[^{}]*\}\}", " ", value)
    return " ".join(value.replace("*", " ").replace("<br>", " ").split()).strip()


def search_pcgamingwiki_metadata(title: str) -> list[dict]:
    search_url = "https://www.pcgamingwiki.com/w/api.php?" + urlencode(
        {
            "action": "opensearch",
            "search": title,
            "redirects": "resolve",
            "format": "json",
        }
    )
    search_data = fetch_json(search_url)
    page_titles = search_data[1] if isinstance(search_data, list) and len(search_data) > 1 else []
    matches = [
        (page_title, metadata_title_score(title, page_title))
        for page_title in page_titles
        if metadata_title_score(title, page_title) >= 0.42
    ]
    matches.sort(key=lambda result: result[1], reverse=True)
    candidates = []
    for page_title, score in matches[:3]:
        parse_url = "https://www.pcgamingwiki.com/w/api.php?" + urlencode(
            {"action": "parse", "page": page_title, "redirects": 1, "prop": "wikitext", "format": "json"}
        )
        parsed = fetch_json(parse_url)
        wikitext = parsed.get("parse", {}).get("wikitext", {}).get("*", "") if isinstance(parsed, dict) else ""
        if not wikitext:
            continue
        candidates.append(
            {
                "title": page_title,
                "score": score,
                "info": {
                    "developer": pcgamingwiki_field(wikitext, ("developer", "developers")),
                    "publisher": pcgamingwiki_field(wikitext, ("publisher", "publishers")),
                    "release_date": normalize_release_date(
                        pcgamingwiki_field(wikitext, ("released", "release date", "release_date"))
                    ),
                    "description": "",
                    "source": "PCGamingWiki",
                },
            }
        )
    return candidates


def fetch_metadata_candidates(title: str, source: str) -> list[dict]:
    providers = {
        "Steam": search_steam_metadata,
        "PCGamingWiki": search_pcgamingwiki_metadata,
    }
    if source == "Wikidata":
        info = fetch_game_info_from_wikidata(title)
        return [{"title": title, "score": 1.0, "info": info}] if info else []
    if source in providers:
        return providers[source](title)

    try:
        candidates = search_steam_metadata(title)
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        candidates = []
    source_name = "Steam"
    if candidates:
        pcgw_candidates = []
        if any(not candidate["info"].get(key) for key in ("developer", "publisher", "release_date") for candidate in candidates):
            try:
                pcgw_candidates = search_pcgamingwiki_metadata(title)
            except (OSError, URLError, TimeoutError, json.JSONDecodeError):
                pass
        wikidata_info: dict[str, str] = {}
        if any(
            not candidate["info"].get(key)
            for candidate in candidates
            for key in ("developer", "publisher", "release_date", "description")
        ):
            try:
                wikidata_info = fetch_game_info_from_wikidata(title)
            except (OSError, URLError, TimeoutError, json.JSONDecodeError):
                pass
        for candidate in candidates:
            info = candidate["info"]
            pcgw = max(
                pcgw_candidates,
                key=lambda result: metadata_title_score(candidate["title"], result["title"]),
                default=None,
            )
            if pcgw and metadata_title_score(candidate["title"], pcgw["title"]) >= 0.62:
                for key in ("developer", "publisher", "release_date"):
                    if not info.get(key):
                        info[key] = pcgw["info"].get(key, "")
            same_game = metadata_title_score(title, candidate["title"]) >= 0.62
            for key in ("developer", "publisher", "release_date", "description"):
                if same_game and not info.get(key):
                    info[key] = wikidata_info.get(key, "")
            info["source"] = source_name
        return candidates

    try:
        candidates = search_pcgamingwiki_metadata(title)
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        candidates = []
    if candidates:
        try:
            wikidata_info = fetch_game_info_from_wikidata(title)
        except (OSError, URLError, TimeoutError, json.JSONDecodeError):
            wikidata_info = {}
        for candidate in candidates:
            info = candidate["info"]
            same_game = metadata_title_score(title, candidate["title"]) >= 0.62
            for key in ("developer", "publisher", "release_date", "description"):
                if same_game and not info.get(key):
                    info[key] = wikidata_info.get(key, "")
        return candidates

    info = fetch_game_info_from_wikidata(title)
    return [{"title": title, "score": 1.0, "info": info}] if info else []


class MetadataFetchSignals(QObject):
    completed = Signal(object)


class MetadataFetchTask(QRunnable):
    def __init__(self, title: str, source: str) -> None:
        super().__init__()
        self.title = title
        self.source = source
        self.signals = MetadataFetchSignals()

    def run(self) -> None:
        try:
            candidates = fetch_metadata_candidates(self.title, self.source)
            self.signals.completed.emit({"title": self.title, "candidates": candidates})
        except (OSError, URLError, TimeoutError, json.JSONDecodeError, ValueError) as error:
            self.signals.completed.emit({"title": self.title, "candidates": [], "error": str(error)})


def fallback_game_icon(size: int = 24) -> QIcon:
    return square_question_icon(size)


class BackupMetricButton(QPushButton):
    """Clickable backup summary card with explicitly positioned text."""

    def __init__(self, label: str, value: object, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.metric_label = label
        self.metric_value = str(value)
        self.setAccessibleName(f"Show {label} in this backup: {self.metric_value}")
        self.setFixedHeight(68)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        label_font = QFont(self.font())
        label_font.setPixelSize(12)
        label_font.setWeight(QFont.Weight.Normal)
        painter.setFont(label_font)
        painter.setPen(QColor("#9aa8b6"))
        label_metrics = QFontMetrics(label_font)
        label_height = label_metrics.height()

        value_font = QFont(self.font())
        value_font.setPixelSize(18)
        value_font.setWeight(QFont.Weight.Bold)
        painter.setFont(value_font)
        painter.setPen(QColor("#f7fbff"))
        value_metrics = QFontMetrics(value_font)

        # Center the two text lines as a group using the button's actual
        # rendered height, so the number stays visible even if a style or
        # platform constrains the card shorter than its preferred height.
        gap = 3
        total_text_height = label_height + gap + value_metrics.height()
        top = max(1, (self.height() - total_text_height) // 2)
        painter.setFont(label_font)
        painter.setPen(QColor("#9aa8b6"))
        painter.drawText(12, top + label_metrics.ascent(), self.metric_label)
        painter.setFont(value_font)
        painter.setPen(QColor("#f7fbff"))
        value_baseline = top + label_height + gap + value_metrics.ascent()
        painter.drawText(12, value_baseline, self.metric_value)


class ValidateBackupDialog(QDialog):
    def __init__(self, summary: dict, backup_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.summary = summary
        self.backup_path = backup_path
        self.is_valid = bool(summary.get("valid"))
        self.technical_details_visible = False
        self.setObjectName("validateBackupDialog")
        self.setWindowTitle("Validate Backup")
        if parent is not None and not parent.windowIcon().isNull():
            self.setWindowIcon(parent.windowIcon())
        self.setFixedWidth(560)

        hero = QFrame()
        self.warning_flash_target = hero
        hero.setObjectName("validateHeroValid" if self.is_valid else "validateHeroInvalid")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(16, 12, 14, 12)
        hero_layout.setSpacing(12)

        status_icon = QLabel()
        status_icon.setObjectName("validateStatusIcon")
        status_icon.setPixmap(self.shield_icon(self.is_valid))
        status_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_icon.setFixedSize(40, 40)
        hero_layout.addWidget(status_icon)

        hero_text_layout = QVBoxLayout()
        hero_text_layout.setContentsMargins(0, 0, 0, 0)
        hero_text_layout.setSpacing(3)
        hero_title = QLabel("Backup File is Healthy" if self.is_valid else "Backup File is Invalid")
        hero_title.setObjectName("validateHeroTitle")
        if self.summary.get("error"):
            subtitle_text = "The selected file could not be read as a backup."
        else:
            backup_kind = "Full Library" if summary.get("backup_type") == "full_library" else "Selected Games"
            readiness = "Safe to restore" if self.is_valid else "Not ready to restore"
            subtitle_text = f"{backup_kind}  •  {self.format_size(int(summary.get('size', 0)))}  •  {readiness}"
        hero_subtitle = QLabel(subtitle_text)
        hero_subtitle.setObjectName("validateHeroSubtitle")
        hero_text_layout.addWidget(hero_title)
        hero_text_layout.addWidget(hero_subtitle)
        hero_layout.addLayout(hero_text_layout, 1)

        status_pill = QLabel("● Valid" if self.is_valid else "● Invalid")
        status_pill.setObjectName("validateStatusPillValid" if self.is_valid else "validateStatusPillInvalid")
        status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_pill.setFixedHeight(26)
        hero_layout.addWidget(status_pill)

        metrics = QGridLayout()
        metrics.setContentsMargins(0, 0, 0, 0)
        metrics.setHorizontalSpacing(10)
        metrics.setVerticalSpacing(10)
        metric_values = (
            ("Active Games", summary.get("active_total", 0)),
            ("Archived Records", summary.get("archived_total", 0)),
            ("Cover Files", summary.get("covers", 0)),
            ("Save Files", summary.get("save_files", 0)),
        )
        for index, (label_text, value) in enumerate(metric_values):
            metric = BackupMetricButton(label_text, value)
            metric.setObjectName("validateMetricButton")
            metric.setToolTip(f"Click to view {label_text.lower()} in this backup.")
            metrics.addWidget(metric, index // 2, index % 2)
            metric.clicked.connect(lambda _checked=False, section=label_text: self.show_backup_contents(section))

        self.details_toggle = QPushButton("▸ Show Technical Details")
        self.details_toggle.setObjectName("validateDetailsToggle")
        self.details_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.details_toggle.clicked.connect(self.toggle_technical_details)
        toggle_row = QWidget()
        toggle_row_layout = QHBoxLayout(toggle_row)
        toggle_row_layout.setContentsMargins(0, 0, 10, 0)
        toggle_row_layout.setSpacing(8)
        toggle_row_layout.addWidget(self.details_toggle, 1)
        folder_icon_label = QLabel()
        folder_icon_label.setPixmap(self.folder_icon())
        folder_icon_label.setFixedSize(18, 18)
        folder_icon_label.setToolTip("Technical details are available below.")
        folder_icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        toggle_row_layout.addWidget(folder_icon_label, 0, Qt.AlignmentFlag.AlignCenter)

        details = QFrame()
        details.setObjectName("validateDetailsPanel")
        details_layout = QGridLayout(details)
        details_layout.setContentsMargins(12, 10, 12, 10)
        details_layout.setHorizontalSpacing(10)
        details_layout.setVerticalSpacing(7)
        details_layout.setColumnMinimumWidth(0, 84)
        details_layout.setColumnStretch(1, 1)

        self.add_detail_row(details_layout, 0, "File Name", backup_path.name, copy_text=str(backup_path))
        self.add_detail_row(details_layout, 1, "Location", str(backup_path.parent))
        self.add_detail_row(
            details_layout, 2, "Settings File",
            "Included" if summary.get("has_settings") else "Not included",
            on_click=lambda _checked=False: self.show_backup_contents("Settings"),
        )
        self.add_detail_row(
            details_layout, 3, "Archived History",
            "Included" if summary.get("has_archived") else "Not included",
            on_click=lambda _checked=False: self.show_backup_contents("Archived History"),
        )
        if summary.get("error"):
            integrity_text = str(summary["error"])
        else:
            missing_ids = int(summary.get("missing_game_ids", 0))
            if not self.is_valid:
                integrity_text = "Failed"
            elif missing_ids:
                integrity_text = f"Warning ({missing_ids} missing game_id records)"
            else:
                integrity_text = "Passed (0 missing game_id records)"
        self.add_detail_row(details_layout, 4, "Integrity Check", integrity_text)
        details.setVisible(False)
        self.details_panel = details
        details_container = QFrame()
        details_container.setObjectName("validateDetailsContainer")
        details_container_layout = QVBoxLayout(details_container)
        details_container_layout.setContentsMargins(0, 0, 0, 0)
        details_container_layout.setSpacing(0)
        details_container_layout.addWidget(toggle_row)
        details_container_layout.addWidget(details)
        self.details_container = details_container

        footer = QFrame()
        footer.setObjectName("validateFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 8, 14, 10)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)
        close_button = QPushButton("Close")
        close_button.setObjectName("validateCloseButton")
        close_button.setFixedSize(76, 32)
        close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_button.clicked.connect(self.reject)
        footer_layout.addWidget(close_button)
        if self.is_valid:
            restore_button = QPushButton("Restore Now")
            restore_button.setObjectName("validateRestoreButton")
            restore_button.setFixedSize(142, 32)
            restore_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            restore_button.clicked.connect(self.accept)
            footer_layout.addWidget(restore_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(hero)
        body = QWidget()
        body.setObjectName("validateBody")
        body.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(14, 14, 14, 12)
        body_layout.setSpacing(10)
        body_layout.addLayout(metrics)
        body_layout.addWidget(details_container)
        layout.addWidget(body, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(footer)
        self.apply_dialog_style()
        self.adjustSize()
        self.collapsed_height = self.height()
        self.expanded_height: int | None = None
        self.setFixedHeight(self.collapsed_height)
        self.warning_flash_state = False
        self.warning_flash_timer = QTimer(self)
        self.warning_flash_timer.setInterval(450)
        self.warning_flash_timer.timeout.connect(self.toggle_warning_flash)
        self.finished.connect(self.stop_warning_flash)

    def start_warning_flash(self) -> None:
        if not self.warning_flash_timer.isActive():
            self.warning_flash_state = False
            self.toggle_warning_flash()
            self.warning_flash_timer.start()

    def toggle_warning_flash(self) -> None:
        self.warning_flash_state = not self.warning_flash_state
        if self.warning_flash_state:
            self.warning_flash_target.setStyleSheet("background: #7f1d1d; border: 2px solid #ef4444;")
        else:
            self.warning_flash_target.setStyleSheet("")

    def stop_warning_flash(self, *_args) -> None:
        self.warning_flash_timer.stop()
        self.warning_flash_state = False
        self.warning_flash_target.setStyleSheet("")

    @staticmethod
    def shield_icon(valid: bool) -> QPixmap:
        pixmap = QPixmap(42, 42)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shield = QPainterPath()
        shield.moveTo(21, 1)
        shield.lineTo(39, 8)
        shield.lineTo(37, 24)
        shield.cubicTo(35, 32, 28, 38, 21, 41)
        shield.cubicTo(14, 38, 7, 32, 5, 24)
        shield.lineTo(3, 8)
        shield.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#4dc98b" if valid else "#f87171"))
        painter.drawPath(shield)
        painter.setPen(QPen(QColor("#123b2c" if valid else "#4a1d24"), 3.2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if valid:
            painter.drawLine(12, 21, 18, 27)
            painter.drawLine(18, 27, 30, 14)
        else:
            painter.drawLine(21, 12, 21, 24)
            painter.drawPoint(21, 30)
        painter.end()
        return pixmap

    @staticmethod
    def folder_icon() -> QPixmap:
        pixmap = QPixmap(18, 18)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#38bdf8"))
        folder = QPainterPath()
        folder.moveTo(2, 4)
        folder.lineTo(7, 4)
        folder.lineTo(9, 6)
        folder.lineTo(16, 6)
        folder.lineTo(16, 14)
        folder.lineTo(2, 14)
        folder.closeSubpath()
        painter.drawPath(folder)
        painter.setBrush(QColor("#7dd3fc"))
        painter.drawRect(3, 7, 12, 1)
        painter.end()
        return pixmap

    @staticmethod
    def format_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{value:.1f} GB"

    def show_backup_contents(self, section: str) -> None:
        self.display_backup_contents(self.backup_path, section, self)

    @staticmethod
    def display_backup_contents(backup_path: Path, section: str, parent: QWidget) -> None:
        try:
            with ZipFile(backup_path, "r") as backup:
                members = list(dict.fromkeys(name for name in backup.namelist() if not name.endswith("/")))

                def read_games(member: str) -> list[dict]:
                    if member not in members:
                        return []
                    data = json.loads(backup.read(member).decode("utf-8"))
                    return data if isinstance(data, list) else []

                active_games = read_games("games.json")
                archived_games = read_games("archived_games.json")
                all_games = active_games + archived_games
                rows: list[list[str]] = []
                thumbnails: dict[int, bytes] = {}

                if section in {"Active Games", "Archived Records", "Archived History"}:
                    show_active = section == "Active Games"
                    games = active_games if show_active else archived_games
                    headers = ["Game", "Category", "Status", "Rating", "Executable"]
                    for game in games:
                        rating = float(game.get("rating", 0) or 0)
                        rows.append([
                            str(game.get("title") or "Untitled"),
                            str(game.get("category") or "Uncategorized"),
                            str(game.get("status") or "—"),
                            f"★ {rating:.1f}" if rating > 0 else "Not rated",
                            Path(str(game.get("executable") or "")).name or "—",
                        ])
                    title = "Active Games" if show_active else "Archived Records"
                elif section == "Cover Files":
                    headers = ["Preview", "Cover File", "Game", "Size"]
                    cover_owners: dict[str, str] = {}
                    for game in all_games:
                        cover_member = str(game.get("cover", ""))
                        if cover_member.startswith("covers/"):
                            cover_owners.setdefault(cover_member, str(game.get("title") or "Unknown game"))
                    cover_members = [name for name in members if name.startswith("covers/")]
                    for member in cover_members:
                        row_index = len(rows)
                        rows.append([
                            "",
                            Path(member).name,
                            cover_owners.get(member, "—"),
                            ValidateBackupDialog.format_size(backup.getinfo(member).file_size),
                        ])
                        thumbnails[row_index] = backup.read(member)
                    title = "Cover Files"
                elif section == "Save Files":
                    headers = ["File", "Game", "Size"]
                    save_members = [name for name in members if name.startswith("saves/")]
                    for member in save_members:
                        owner = "—"
                        relative_name = member
                        for game in all_games:
                            save_root = str(game.get("save_folder", "")).rstrip("/")
                            if save_root and member.startswith(f"{save_root}/"):
                                owner = str(game.get("title") or "Unknown game")
                                relative_name = member[len(save_root) + 1:]
                                break
                        rows.append([relative_name, owner, ValidateBackupDialog.format_size(backup.getinfo(member).file_size)])
                    title = "Save Files"
                elif section == "Settings":
                    headers = ["Setting", "Value"]
                    if "settings.json" in members:
                        settings = json.loads(backup.read("settings.json").decode("utf-8"))
                        if isinstance(settings, dict):
                            rows = [
                                [str(key), json.dumps(value, ensure_ascii=False)]
                                for key, value in settings.items()
                            ]
                    title = "Settings"
                elif section == "Missing Game IDs":
                    headers = ["Library", "Game", "Category", "Status"]
                    for library_name, games in (("Active", active_games), ("Archived", archived_games)):
                        for game in games:
                            if not game.get("game_id"):
                                rows.append([
                                    library_name,
                                    str(game.get("title") or "Untitled"),
                                    str(game.get("category") or "Uncategorized"),
                                    str(game.get("status") or "—"),
                                ])
                    title = "Records Missing Game IDs"
                else:
                    return
        except (OSError, BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            QMessageBox.warning(parent, "Backup Contents", f"Could not read this backup section:\n{error}")
            return

        BackupContentsDialog(title, headers, rows, thumbnails, parent).exec()

    def add_detail_row(
        self,
        layout: QGridLayout,
        row: int,
        key: str,
        value: str,
        copy_text: str | None = None,
        on_click=None,
    ) -> None:
        key_label = QLabel(key)
        key_label.setObjectName("validateDetailKey")
        value_label = QLabel(value)
        value_label.setObjectName("validateDetailValue")
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        value_label.setWordWrap(False)
        value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        value_label.setToolTip(value)
        layout.addWidget(key_label, row, 0)
        layout.addWidget(value_label, row, 1)
        if copy_text is not None:
            copy_button = QPushButton("Copy")
            copy_button.setObjectName("validateCopyPathButton")
            copy_button.setFixedSize(42, 22)
            copy_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            copy_button.setToolTip("Copy backup file path")
            copy_button.clicked.connect(lambda _checked=False, text=copy_text: QApplication.clipboard().setText(text))
            layout.addWidget(copy_button, row, 2)
        elif on_click is not None:
            view_button = QPushButton("View")
            view_button.setObjectName("validateCopyPathButton")
            view_button.setFixedSize(42, 22)
            view_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            view_button.setToolTip(f"View {key.lower()} contents")
            view_button.clicked.connect(on_click)
            layout.addWidget(view_button, row, 2)

    def toggle_technical_details(self) -> None:
        self.technical_details_visible = not self.technical_details_visible
        self.details_panel.setVisible(self.technical_details_visible)
        self.details_toggle.setText(
            "▾ Hide Technical Details" if self.technical_details_visible else "▸ Show Technical Details"
        )
        if self.layout() is not None:
            self.layout().activate()
        if self.technical_details_visible:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            if self.expanded_height is None:
                self.adjustSize()
                self.expanded_height = self.height()
            else:
                self.resize(self.width(), self.expanded_height)
            self.setFixedHeight(self.expanded_height)
        else:
            self.setFixedHeight(self.collapsed_height)

    def apply_dialog_style(self) -> None:
        self.setStyleSheet(f"""
            #validateBackupDialog {{ background: #0b141d; color: #e5edf5; }}
            #validateHeroValid {{ background: #102b25; border-top: 1px solid #245744; border-bottom: 1px solid #245744; }}
            #validateHeroInvalid {{ background: #2b1a20; border-top: 1px solid #70404a; border-bottom: 1px solid #70404a; }}
            #validateHeroTitle {{ color: #f7fbff; font-size: 17px; font-weight: 750; }}
            #validateHeroSubtitle {{ color: #b5c0cc; font-size: 12px; }}
            #validateStatusPillValid {{ background: #174b39; border: 1px solid #276749; border-radius: 12px; color: #86efac; padding: 3px 10px; font-size: 12px; font-weight: 650; }}
            #validateStatusPillInvalid {{ background: #52282e; border: 1px solid #7f3b43; border-radius: 12px; color: #fca5a5; padding: 3px 10px; font-size: 12px; font-weight: 650; }}
            #validateMetricButton {{ background: #111d28; border: 1px solid #2c3b4b; border-radius: 7px; text-align: left; padding: 0; }}
            #validateMetricButton:hover {{ background: #172635; border-color: #3b7898; }}
            #validateMetricButton:pressed {{ background: #1c2e3f; }}
            #validateDetailsContainer {{ background: #111d28; border: 1px solid #2c3b4b; border-radius: 7px; }}
            #validateDetailsPanel {{ background: transparent; border: none; border-top: 1px solid #2c3b4b; }}
            #validateMetricLabel, #validateDetailKey {{ color: #9aa8b6; font-size: 12px; }}
            #validateMetricValue {{ color: #f7fbff; font-size: 19px; font-weight: 750; }}
            #validateDetailsToggle {{ background: transparent; border: none; border-radius: 6px; color: #58b9e8; text-align: left; padding: 4px 12px; min-height: 30px; font-weight: 650; outline: none; }}
            #validateDetailsToggle:hover {{ background: #162635; }}
            #validateDetailsToggle:focus {{ outline: none; }}
            #validateDetailValue {{ color: #e5edf5; font-size: 12px; }}
            #validateFooter {{ background: #0b141d; border-top: 1px solid #243241; }}
            #validateCloseButton, #validateRestoreButton {{ background: #1a2937; border: 1px solid #34485a; border-radius: 5px; color: #e5edf5; padding: 4px 10px; min-height: 20px; }}
            #validateCopyPathButton {{ background: transparent; border: none; border-radius: 0; color: #9aa8b6; padding: 0; min-height: 0; }}
            #validateCopyPathButton:hover {{ color: #cbd5e1; }}
            #validateCloseButton:hover {{ background: #243747; }}
            #validateRestoreButton {{ background: #33495b; border-color: #465d70; color: #f2f6fa; font-weight: 650; }}
            #validateRestoreButton:hover {{ background: #425c72; }}
        """)


class BackupContentsDialog(QDialog):
    def __init__(
        self,
        title: str,
        headers: list[str],
        rows: list[list[str]],
        thumbnails: dict[int, bytes] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{title} in Backup")
        self.setObjectName("backupContentsDialog")
        self.setMinimumSize(620, 320)

        heading = QLabel(title)
        heading.setObjectName("settingsAboutTitle")
        summary = QLabel(f"{len(rows)} item(s) found in this backup.")
        summary.setObjectName("settingsNote")

        table = QTableWidget(len(rows), len(headers))
        table.setObjectName("backupContentsTable")
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(28)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        if thumbnails:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            if len(headers) > 1:
                header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            for column_index in range(2, len(headers)):
                header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.ResizeToContents)
        else:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            for column_index in range(1, len(headers)):
                header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.ResizeToContents)

        thumbnails = thumbnails or {}
        for row_index, values in enumerate(rows):
            for column_index, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column_index == len(values) - 1 and column_index > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(row_index, column_index, item)
            image_data = thumbnails.get(row_index)
            if image_data:
                preview = QLabel()
                preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
                preview.setFixedSize(48, 60)
                pixmap = QPixmap()
                if pixmap.loadFromData(image_data):
                    preview.setPixmap(pixmap.scaled(
                        42,
                        54,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    ))
                else:
                    preview.setText("—")
                table.setCellWidget(row_index, 0, preview)
                table.setRowHeight(row_index, 64)

        empty_state = QLabel("No matching items are stored in this backup.")
        empty_state.setObjectName("settingsNote")
        empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_state.setVisible(not rows)
        table.setVisible(bool(rows))

        close_button = QPushButton("Close")
        close_button.setFixedSize(86, 32)
        close_button.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(close_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        layout.addWidget(heading)
        layout.addWidget(summary)
        layout.addWidget(table, 1)
        layout.addWidget(empty_state, 1)
        layout.addLayout(footer)
        height = min(640, max(320, 184 + min(len(rows), 14) * 28))
        self.resize(760, height)
        self.setStyleSheet("""
            #backupContentsDialog { background: #0b141d; color: #e5edf5; }
            #backupContentsTable { background: #111d28; alternate-background-color: #14212e; border: 1px solid #2c3b4b; gridline-color: #253543; }
            #backupContentsTable::item { padding: 4px 6px; }
            QPushButton { background: #1a2937; border: 1px solid #34485a; border-radius: 5px; color: #e5edf5; padding: 4px 10px; }
            QPushButton:hover { background: #243747; }
        """)


class ImportLibraryChoiceDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice: str | None = None
        self.setObjectName("importLibraryChoiceDialog")
        self.setWindowTitle("Import Backup")
        app_icon = parent.windowIcon() if parent is not None else self.windowIcon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.setFixedSize(410, 180)

        heading = QLabel("Choose how to import this backup")
        heading.setObjectName("importChoiceHeading")
        description = QLabel(
            "Merge adds backup data to your library.\n"
            "Overwrite replaces your library and settings."
        )
        description.setObjectName("importChoiceDescription")
        description.setWordWrap(True)

        merge_button = QPushButton("Merge")
        merge_button.setObjectName("importChoiceMerge")
        merge_button.setFixedSize(82, 32)
        merge_button.setDefault(True)
        merge_button.clicked.connect(lambda: self.choose("merge"))
        overwrite_button = QPushButton("Overwrite")
        overwrite_button.setObjectName("importChoiceOverwrite")
        overwrite_button.setFixedSize(96, 32)
        overwrite_button.clicked.connect(lambda: self.choose("overwrite"))
        cancel_button = QPushButton("Cancel")
        cancel_button.setObjectName("importChoiceCancel")
        cancel_button.setFixedSize(78, 32)
        cancel_button.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(merge_button)
        buttons.addWidget(overwrite_button)
        buttons.addWidget(cancel_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(heading)
        layout.addWidget(description, 1)
        layout.addLayout(buttons)
        self.setStyleSheet("""
            #importLibraryChoiceDialog { background: #0d1725; color: #f4f7fb; }
            #importChoiceHeading { color: #f6f8fb; font-size: 15px; font-weight: 650; }
            #importChoiceDescription { color: #9aa8bb; font-size: 12px; }
            #importChoiceMerge, #importChoiceOverwrite, #importChoiceCancel { border-radius: 5px; font-size: 12px; font-weight: 600; }
            #importChoiceMerge { background: #169f7e; border: 1px solid #169f7e; color: #f8fffc; }
            #importChoiceMerge:hover { background: #1caf8b; }
            #importChoiceOverwrite { background: #392129; border: 1px solid #873c46; color: #f09a9f; }
            #importChoiceOverwrite:hover { background: #4a2931; }
            #importChoiceCancel { background: #1a2839; border: 1px solid #3a4b60; color: #e2e8f0; }
            #importChoiceCancel:hover { background: #25364a; }
        """)

    def choose(self, choice: str) -> None:
        self.choice = choice
        self.accept()


class PlaySessionsDialog(QDialog):
    def __init__(
        self,
        game: Game | None,
        parent: QWidget | None = None,
        sessions: list[tuple[Game, dict]] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Play Sessions - {game.title}" if game else "All Play Sessions")
        self.setMinimumSize(760, 420)

        title = QLabel(game.title if game else "All Play Sessions")
        title.setObjectName("settingsAboutTitle")

        has_game_column = game is None
        table = QTableWidget(0, 7 if has_game_column else 6)
        if has_game_column:
            table.setHorizontalHeaderLabels(["Game", "Date", "Start", "End", "Duration", "Active", "Idle"])
        else:
            table.setHorizontalHeaderLabels(["Date", "Start", "End", "Duration", "Active", "Idle"])
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)

        if sessions is None and game is not None:
            sessions = [(game, session) for session in (game.play_sessions or [])]
            sessions.reverse()
        sessions = sessions or []
        table.setRowCount(len(sessions))

        for row, (session_game, session) in enumerate(sessions):
            started_at = session.get("started_at", "")
            ended_at = session.get("ended_at", "")
            duration = session.get("duration_seconds", 0)
            column_offset = 1 if has_game_column else 0
            if has_game_column:
                table.setItem(row, 0, QTableWidgetItem(session_game.title))
            table.setItem(row, column_offset, QTableWidgetItem(format_session_datetime(started_at, "%Y-%m-%d")))
            table.setItem(row, column_offset + 1, QTableWidgetItem(format_session_datetime(started_at, "%I:%M %p")))
            table.setItem(row, column_offset + 2, QTableWidgetItem(format_session_datetime(ended_at, "%I:%M %p")))
            table.setItem(row, column_offset + 3, QTableWidgetItem(format_duration(duration)))
            if session.get("activity_tracking") == "foreground":
                active = format_duration(int(session.get("active_seconds", 0) or 0))
                idle = format_duration(int(session.get("idle_seconds", 0) or 0))
            else:
                active = idle = "—"
            table.setItem(row, column_offset + 4, QTableWidgetItem(active))
            table.setItem(row, column_offset + 5, QTableWidgetItem(idle))

        table.resizeColumnsToContents()

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(title)
        if sessions:
            layout.addWidget(table)
        else:
            empty = QLabel("No play sessions recorded yet.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        layout.addWidget(close_button)


class StatusGamesDialog(QDialog):
    def __init__(
        self,
        status: str,
        game_rows: list[tuple[Game, bool]],
        status_change_callback=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{status} Games")
        self.setMinimumSize(820, 420)
        self.game_rows = game_rows
        self.status_change_callback = status_change_callback

        title = QLabel(f"{status} Games")
        title.setObjectName("settingsAboutTitle")
        subtitle = QLabel(game_rows_summary(game_rows))
        subtitle.setObjectName("settingsNote")

        table = QTableWidget(0, 7)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(
            ["Game", "Library", "Category", "Playtime", "Launches", "Last Played", "Executable"]
        )
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.itemDoubleClicked.connect(self.open_game_details)
        table.customContextMenuRequested.connect(lambda position: self.open_context_menu(table, position))
        table.setIconSize(QPixmap(22, 22).size())
        table.setRowCount(len(game_rows))

        for row, (game, is_archived) in enumerate(game_rows):
            title_item = QTableWidgetItem(game.title)
            title_item.setIcon(game_icon_or_question(game.executable, cached_icon_path=game.icon_path))
            library_item = QTableWidgetItem("Archived" if is_archived else "Active")
            playtime_item = QTableWidgetItem(format_duration(game.total_play_seconds))
            playtime_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            launches_item = QTableWidgetItem(str(game.launch_count))
            launches_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row, 0, title_item)
            table.setItem(row, 1, library_item)
            table.setItem(row, 2, QTableWidgetItem(game.category or "Uncategorized"))
            table.setItem(row, 3, playtime_item)
            table.setItem(row, 4, launches_item)
            table.setItem(row, 5, QTableWidgetItem(format_last_played(game.last_played) or "Never"))
            table.setItem(row, 6, QTableWidgetItem(game.executable or ""))

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        if game_rows:
            layout.addWidget(table, 1)
        else:
            empty = QLabel("No games found for this status.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        layout.addWidget(close_button)

    def open_game_details(self, item: QTableWidgetItem) -> None:
        row = item.row()
        if 0 <= row < len(self.game_rows):
            GameDetailsDialog(self.game_rows[row][0], self).exec()

    def open_context_menu(self, table: QTableWidget, position) -> None:
        item = table.itemAt(position)
        if item is None:
            return

        row = item.row()
        if not 0 <= row < len(self.game_rows):
            return

        game, is_archived = self.game_rows[row]
        menu = QMenu(self)
        details_action = menu.addAction("View Details")
        status_menu = menu.addMenu("Change Status")
        status_menu.setEnabled(is_archived and self.status_change_callback is not None)
        status_actions = {
            status: status_menu.addAction(f"{GAME_STATUS_EMOJI.get(status, '•')}  {status}")
            for status in GAME_STATUS_OPTIONS
        }
        for status, action in status_actions.items():
            action.setIcon(status_color_icon(status))
            action.setCheckable(True)
            action.setChecked(game.status == status)

        selected_action = menu.exec(table.viewport().mapToGlobal(position))
        if selected_action == details_action:
            GameDetailsDialog(game, self).exec()
            return

        for status, action in status_actions.items():
            if selected_action == action and self.status_change_callback is not None:
                self.status_change_callback(game, status)
                self.accept()
                return


class CompletionStatusSummaryDialog(QDialog):
    def __init__(
        self,
        game_rows: list[tuple[Game, bool]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Completion Status Summary")
        self.setMinimumSize(860, 460)
        self.game_rows = game_rows

        title = QLabel("Completion Status Summary")
        title.setObjectName("settingsAboutTitle")
        subtitle = QLabel(game_rows_summary(game_rows))
        subtitle.setObjectName("settingsNote")

        table = QTableWidget(0, 8)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(
            ["Status", "Game", "Library", "Category", "Playtime", "Launches", "Last Played", "Executable"]
        )
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        table.itemDoubleClicked.connect(self.open_game_details)
        table.setIconSize(QPixmap(22, 22).size())
        table.setRowCount(len(game_rows))

        for row, (game, is_archived) in enumerate(game_rows):
            status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
            status_item = QTableWidgetItem(status)
            status_item.setIcon(status_color_icon(status))
            status_item.setToolTip(status)
            title_item = QTableWidgetItem(game.title)
            title_item.setIcon(game_icon_or_question(game.executable, cached_icon_path=game.icon_path))
            library_item = QTableWidgetItem("Archived" if is_archived else "Active")
            playtime_item = QTableWidgetItem(format_duration(game.total_play_seconds))
            playtime_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            launches_item = QTableWidgetItem(str(game.launch_count))
            launches_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row, 0, status_item)
            table.setCellWidget(row, 0, status_badge_cell(status, table))
            table.setItem(row, 1, title_item)
            table.setItem(row, 2, library_item)
            table.setItem(row, 3, QTableWidgetItem(game.category or "Uncategorized"))
            table.setItem(row, 4, playtime_item)
            table.setItem(row, 5, launches_item)
            table.setItem(row, 6, QTableWidgetItem(format_last_played(game.last_played) or "Never"))
            table.setItem(row, 7, QTableWidgetItem(game.executable or ""))

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        if game_rows:
            layout.addWidget(table, 1)
        else:
            empty = QLabel("No completion status data yet.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        layout.addWidget(close_button)

    def open_game_details(self, item: QTableWidgetItem) -> None:
        row = item.row()
        if 0 <= row < len(self.game_rows):
            GameDetailsDialog(self.game_rows[row][0], self).exec()


class CategoryGamesDialog(QDialog):
    def __init__(
        self,
        category: str,
        game_rows: list[tuple[Game, bool]],
        category_options: list[str] | None = None,
        category_change_callback=None,
        archive_remove_callback=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{category} Games")
        self.setMinimumSize(820, 420)
        self.game_rows = game_rows
        self.category_options = category_options or []
        for game, _is_archived in game_rows:
            game_category = game.category or "Uncategorized"
            if game_category not in self.category_options:
                self.category_options.append(game_category)
        self.category_options = sorted(
            (option for option in self.category_options if option != "Uncategorized"),
            key=lambda option: option.casefold(),
        ) + (["Uncategorized"] if "Uncategorized" in self.category_options else [])
        self.category_change_callback = category_change_callback
        self.archive_remove_callback = archive_remove_callback

        title = QLabel(f"{category} Games")
        title.setObjectName("settingsAboutTitle")
        subtitle = QLabel(game_rows_summary(game_rows))
        subtitle.setObjectName("settingsNote")

        table = QTableWidget(0, 7)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(
            ["Game", "Library", "Status", "Playtime", "Launches", "Last Played", "Executable"]
        )
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.itemDoubleClicked.connect(self.open_game_details)
        table.customContextMenuRequested.connect(lambda position: self.open_context_menu(table, position))
        table.setIconSize(QPixmap(22, 22).size())
        table.setRowCount(len(game_rows))

        for row, (game, is_archived) in enumerate(game_rows):
            title_item = QTableWidgetItem(game.title)
            title_item.setIcon(game_icon_or_question(game.executable, cached_icon_path=game.icon_path))
            status = game.status or DEFAULT_GAME_STATUS
            status_item = QTableWidgetItem(status)
            status_item.setIcon(status_color_icon(status))
            playtime_item = QTableWidgetItem(format_duration(game.total_play_seconds))
            playtime_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            launches_item = QTableWidgetItem(str(game.launch_count))
            launches_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row, 0, title_item)
            table.setItem(row, 1, QTableWidgetItem("Archived" if is_archived else "Active"))
            table.setItem(row, 2, status_item)
            table.setItem(row, 3, playtime_item)
            table.setItem(row, 4, launches_item)
            table.setItem(row, 5, QTableWidgetItem(format_last_played(game.last_played) or "Never"))
            table.setItem(row, 6, QTableWidgetItem(game.executable or ""))

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        if game_rows:
            layout.addWidget(table, 1)
        else:
            empty = QLabel("No games found for this category.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        layout.addWidget(close_button)

    def open_game_details(self, item: QTableWidgetItem) -> None:
        row = item.row()
        if 0 <= row < len(self.game_rows):
            GameDetailsDialog(self.game_rows[row][0], self).exec()

    def open_context_menu(self, table: QTableWidget, position) -> None:
        item = table.itemAt(position)
        if item is None:
            return

        row = item.row()
        if not 0 <= row < len(self.game_rows):
            return

        game, is_archived = self.game_rows[row]
        menu = QMenu(self)
        details_action = menu.addAction("View Details")
        category_menu = menu.addMenu("Change Category")
        category_menu.setEnabled(
            is_archived
            and self.category_change_callback is not None
            and bool(self.category_options)
        )
        category_actions = {
            category: category_menu.addAction(category)
            for category in self.category_options
        }
        for category, action in category_actions.items():
            action.setCheckable(True)
            action.setChecked((game.category or "Uncategorized") == category)
        menu.addSeparator()
        remove_archive_action = menu.addAction("Remove Archived Record")
        remove_archive_action.setEnabled(is_archived and self.archive_remove_callback is not None)

        selected_action = menu.exec(table.viewport().mapToGlobal(position))
        if selected_action == details_action:
            GameDetailsDialog(game, self).exec()
            return
        if selected_action == remove_archive_action and self.archive_remove_callback is not None:
            self.archive_remove_callback(game)
            self.accept()
            return
        for category, action in category_actions.items():
            if selected_action == action and self.category_change_callback is not None:
                self.category_change_callback(game, category)
                self.accept()
                return


class SingleGamePlaytimeDialog(QDialog):
    def __init__(
        self,
        game: Game,
        settings: dict,
        parent: QWidget | None = None,
        launch_callback=None,
        open_folder_callback=None,
        view_details_callback=None,
        edit_notes_callback=None,
    ) -> None:
        super().__init__(parent)
        self.game = game
        self.settings = settings
        self.launch_callback = launch_callback
        self.open_folder_callback = open_folder_callback
        self.view_details_callback = view_details_callback
        self.edit_notes_callback = edit_notes_callback
        self.setWindowTitle(f"Playtime Tracking - {game.title}")
        self.setMinimumSize(920, 620)
        self.resize(1040, 700)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addLayout(self.header_layout())
        layout.addLayout(self.stats_row())

        main_row = QHBoxLayout()
        main_row.setContentsMargins(0, 0, 0, 0)
        main_row.setSpacing(12)
        main_row.addWidget(self.playtime_over_time_panel(), 3)
        main_row.addWidget(self.month_breakdown_panel(), 2)
        layout.addLayout(main_row, 2)

        lower_row = QHBoxLayout()
        lower_row.setContentsMargins(0, 0, 0, 0)
        lower_row.setSpacing(12)
        lower_row.addWidget(self.recent_sessions_panel(), 2)
        lower_row.addWidget(self.weekly_activity_panel(), 2)
        lower_row.addWidget(self.notes_panel(), 2)
        layout.addLayout(lower_row, 2)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_text = "Tracking Status: Active" if parent and getattr(parent, "active_tracking_games", None) and game in parent.active_tracking_games.values() else "Tracking Status: Idle"
        status_label = QLabel(status_text)
        status_label.setObjectName("trackingText")
        status_row.addWidget(status_label)
        status_row.addStretch()
        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)
        status_row.addWidget(close_button)
        layout.addLayout(status_row)

    def header_layout(self) -> QHBoxLayout:
        cover = QLabel()
        cover.setObjectName("detailCover")
        cover.setFixedSize(110, 150)
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self.game.cover and Path(self.game.cover).exists():
            pixmap = QPixmap(self.game.cover)
            if not pixmap.isNull():
                cover.setPixmap(
                    pixmap.scaled(
                        cover.size(),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                cover.setText(self.game.category or "No Cover")
        else:
            cover.setText(self.game.category or "No Cover")

        title = QLabel(self.game.title)
        title.setObjectName("detailHeroTitle")
        stars = QLabel(rating_stars_text(self.game.rating))
        stars.setObjectName("detailStars")
        stars.setProperty("rated", bool(self.game.rating))
        status = self.game.status if self.game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
        status_badge = StatusBadgeLabel(status)
        meta = QLabel(f"{self.game.category or 'Uncategorized'}  |  {'Favorite' if self.game.favorite else 'Not Favorite'}")
        meta.setObjectName("settingsNote")

        play_button = HoverButton("Launch")
        play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        play_button.setEnabled(bool(self.game.executable))
        play_button.clicked.connect(self.launch_game)
        folder_button = HoverButton("Open Folder")
        folder_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        folder_button.setEnabled(bool(self.game.executable))
        folder_button.clicked.connect(self.open_folder)
        more_button = HoverButton("More")
        more_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        more_button.clicked.connect(self.open_more_menu)

        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)
        button_row.addWidget(play_button)
        button_row.addWidget(folder_button)
        button_row.addWidget(more_button)
        button_row.addStretch()

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(8)
        text_layout.addWidget(title)
        text_layout.addWidget(stars)
        text_layout.addWidget(meta)
        text_layout.addLayout(button_row)
        text_layout.addStretch()

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(18)
        header.addWidget(cover)
        header.addLayout(text_layout, 1)
        return header

    def stats_row(self) -> QHBoxLayout:
        average_seconds = self.game.total_play_seconds // self.game.launch_count if self.game.launch_count else 0
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(self.stat_card("Total Playtime", format_duration(self.game.total_play_seconds), "All Time"))
        row.addWidget(self.stat_card("Last Played", format_session_datetime(self.game.last_played, "%Y-%m-%d") or "Never", "Most Recent"))
        row.addWidget(self.stat_card("Launch Count", str(self.game.launch_count), "All Time"))
        row.addWidget(self.stat_card("Average Session", format_duration(average_seconds) if average_seconds else "Never", "Per Session"))
        return row

    def stat_card(self, title: str, value: str, subtitle: str) -> QWidget:
        card = QFrame()
        card.setObjectName("playtimeCard")
        title_label = QLabel(title)
        title_label.setObjectName("detailsMeta")
        value_label = QLabel(value)
        value_label.setObjectName("playtimeValue")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("settingsNote")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(subtitle_label)
        return card

    def panel(self, title: str, content: QWidget) -> QWidget:
        panel = QFrame()
        panel.setObjectName("playtimeCard")
        title_label = QLabel(title)
        title_label.setObjectName("detailsTitle")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addWidget(content, 1)
        return panel

    def playtime_over_time_panel(self) -> QWidget:
        chart = LineChart()
        chart.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        current_year = datetime.now().year
        monthly_totals = {month: 0 for month in range(1, 13)}
        for session in self.game.play_sessions or []:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is None or started_at.year != current_year:
                continue
            monthly_totals[started_at.month] += int(session.get("duration_seconds", 0))
        chart.set_data([(datetime(current_year, month, 1).strftime("%b"), seconds) for month, seconds in monthly_totals.items()])
        return self.panel("Playtime Over Time", chart)

    def month_breakdown_panel(self) -> QWidget:
        chart = DonutChart()
        chart.set_text_colors(
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["panel_bg"],
        )
        table = QTableWidget(0, 3)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Month", "Playtime", "Share"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        current_year = datetime.now().year
        monthly_totals: dict[str, int] = {}
        for session in self.game.play_sessions or []:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is None or started_at.year != current_year:
                continue
            label = started_at.strftime("%b")
            monthly_totals[label] = monthly_totals.get(label, 0) + int(session.get("duration_seconds", 0))
        rows = sorted(monthly_totals.items(), key=lambda item: datetime.strptime(item[0], "%b").month)
        total_seconds = sum(seconds for _month, seconds in rows)
        colors = ["#2377b9", "#22c55e", "#f97316", "#a855f7", "#06b6d4", "#ef4444"]
        chart.set_data(
            [
                (month, seconds, colors[index % len(colors)])
                for index, (month, seconds) in enumerate(rows)
            ],
            center_title="Total",
        )
        chart.center_value = format_duration(total_seconds) if total_seconds else "0s"
        chart.update()
        table.setRowCount(len(rows))
        for row, (month, seconds) in enumerate(rows):
            share = (seconds / total_seconds * 100) if total_seconds else 0
            table.setItem(row, 0, QTableWidgetItem(month))
            table.setItem(row, 1, QTableWidgetItem(format_duration(seconds)))
            table.setItem(row, 2, QTableWidgetItem(f"{share:.0f}%"))
        table.resizeColumnsToContents()

        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(chart, 1)
        layout.addWidget(table, 1)
        return self.panel("Playtime by Month", content)

    def recent_sessions_panel(self) -> QWidget:
        table = QTableWidget(0, 4)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Date", "Start", "End", "Duration"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        sessions = list(self.game.play_sessions or [])
        sessions.reverse()
        table.setRowCount(len(sessions[:8]))
        for row, session in enumerate(sessions[:8]):
            started_at = session.get("started_at", "")
            ended_at = session.get("ended_at", "")
            duration = int(session.get("duration_seconds", 0))
            table.setItem(row, 0, QTableWidgetItem(format_session_datetime(started_at, "%Y-%m-%d")))
            table.setItem(row, 1, QTableWidgetItem(format_session_datetime(started_at, "%I:%M %p")))
            table.setItem(row, 2, QTableWidgetItem(format_session_datetime(ended_at, "%I:%M %p")))
            table.setItem(row, 3, QTableWidgetItem(format_duration(duration)))
        table.resizeColumnsToContents()
        return self.panel("Recent Sessions", table)

    def weekly_activity_panel(self) -> QWidget:
        heatmap = WeeklyActivityHeatmap()
        heatmap.set_colors(
            accent_tokens(self.settings)["main"],
            theme_tokens(self.settings)["text"],
            theme_tokens(self.settings)["text_muted"],
            theme_tokens(self.settings)["gridline"],
        )
        week_start = self.current_week_start()
        heatmap.set_week_context(
            [
                f"{day}\n{(week_start + timedelta(days=index)).strftime('%b %d')}"
                for index, day in enumerate(WeeklyActivityHeatmap.DAYS)
            ],
            datetime.now().weekday(),
            datetime.now().hour // 4,
        )
        heatmap.set_data(self.weekly_activity_data(week_start))
        return self.panel("Weekly Activity", heatmap)

    def notes_panel(self) -> QWidget:
        notes = QTextEdit()
        notes.setObjectName("detailNotes")
        notes.setReadOnly(True)
        notes.setPlainText(self.game.notes or "No notes yet.")
        return self.panel("Notes Preview", notes)

    def parse_session_time(self, value: str) -> datetime | None:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    def current_week_start(self) -> datetime:
        now = datetime.now()
        return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)

    def weekly_activity_data(self, week_start: datetime) -> dict[tuple[int, int], int]:
        data: dict[tuple[int, int], int] = {}
        week_end = week_start + timedelta(days=7)
        for session in self.game.play_sessions or []:
            started_at = self.parse_session_time(session.get("started_at", ""))
            if started_at is None:
                continue
            ended_at = self.parse_session_time(session.get("ended_at", ""))
            duration_seconds = int(session.get("duration_seconds", 0))
            if ended_at is None:
                ended_at = started_at + timedelta(seconds=duration_seconds)
            cursor = max(started_at, week_start)
            clipped_end = min(ended_at, week_end)
            while cursor < clipped_end:
                block_end_hour = ((cursor.hour // 4) + 1) * 4
                if block_end_hour >= 24:
                    next_boundary = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                else:
                    next_boundary = cursor.replace(hour=block_end_hour, minute=0, second=0, microsecond=0)
                segment_end = min(clipped_end, next_boundary)
                seconds = max(0, int((segment_end - cursor).total_seconds()))
                if seconds:
                    key = (cursor.weekday(), cursor.hour // 4)
                    data[key] = data.get(key, 0) + seconds
                cursor = segment_end
        return data

    def launch_game(self) -> None:
        if self.launch_callback is not None:
            self.launch_callback()

    def open_folder(self) -> None:
        if self.open_folder_callback is not None:
            self.open_folder_callback()

    def open_more_menu(self) -> None:
        menu = QMenu(self)
        details_action = menu.addAction("Game Details")
        sessions_action = menu.addAction("All Sessions")
        notes_action = menu.addAction("Edit Notes")
        selected = menu.exec(QCursor.pos())
        if selected == details_action and self.view_details_callback is not None:
            self.view_details_callback()
        elif selected == sessions_action:
            PlaySessionsDialog(self.game, self).exec()
        elif selected == notes_action and self.edit_notes_callback is not None:
            self.edit_notes_callback()


class MostPlayedChartDialog(QDialog):
    def __init__(
        self,
        games: list[Game],
        settings: dict,
        open_game_callback=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("All Most Played Games")
        self.setMinimumSize(820, 560)
        self.games = sorted(games, key=lambda game: game.total_play_seconds, reverse=True)
        self.open_game_callback = open_game_callback

        title = QLabel("All Most Played Games")
        title.setObjectName("settingsAboutTitle")

        subtitle = QLabel("Full playtime ranking from your active and archived game history.")
        subtitle.setObjectName("settingsNote")

        chart = PlaytimeBarChart()
        chart.set_display_limit(None)
        chart.set_accent_color(accent_tokens(settings)["main"])
        chart.set_text_colors(
            theme_tokens(settings)["text"],
            theme_tokens(settings)["text_muted"],
        )
        chart.bar_clicked.connect(self.open_game_from_chart)
        chart.set_data(
            [
                (game.title, game.total_play_seconds, game.executable)
                for game in self.games
            ]
        )

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(chart)

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        if games:
            layout.addWidget(scroll, 1)
        else:
            empty = QLabel("No playtime data yet.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        layout.addWidget(close_button)

    def open_game_from_chart(self, index: int) -> None:
        if self.open_game_callback is None:
            return
        if not 0 <= index < len(self.games):
            return

        game = self.games[index]
        self.accept()
        self.open_game_callback(game)


class SessionDetailsDialog(QDialog):
    def __init__(self, game: Game, session: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Session Details")
        self.setMinimumWidth(520)

        icon_label = QLabel()
        icon = executable_icon(game.executable, game.icon_path)
        if not icon.isNull():
            icon_label.setPixmap(icon.pixmap(28, 28))
        icon_label.setFixedSize(32, 32)

        title_label = QLabel(game.title)
        title_label.setObjectName("settingsAboutTitle")

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(10)
        title_row.addWidget(icon_label)
        title_row.addWidget(title_label, 1)

        started_at = session.get("started_at", "")
        ended_at = session.get("ended_at", "")
        duration = int(session.get("duration_seconds", 0))

        form = QFormLayout()
        form.addRow("Date", QLabel(format_session_datetime(started_at, "%Y-%m-%d") or "-"))
        form.addRow("Started", QLabel(format_session_datetime(started_at, "%I:%M %p") or "-"))
        form.addRow("Ended", QLabel(format_session_datetime(ended_at, "%I:%M %p") or "-"))
        form.addRow("Duration", QLabel(format_duration(duration)))

        path_label = QLabel(game.executable or "Not set")
        path_label.setObjectName("settingsNote")
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("Executable", path_label)

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addLayout(title_row)
        layout.addLayout(form)
        layout.addWidget(close_button)


class EditNotesDialog(QDialog):
    def __init__(self, game: Game, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Edit Notes - {game.title}")
        self.setMinimumSize(560, 360)

        title = QLabel(game.title)
        title.setObjectName("settingsAboutTitle")

        self.notes_input = QTextEdit()
        self.notes_input.setPlaceholderText("Add install notes, mod notes, account reminders, or personal tags...")
        self.notes_input.setPlainText(game.notes)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(self.notes_input, 1)
        layout.addWidget(buttons)

    def notes(self) -> str:
        return self.notes_input.toPlainText().strip()


class ManualPlaytimeDialog(QDialog):
    def __init__(self, game: Game, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Manual Playtime - {game.title}")
        self.setMinimumWidth(420)

        description = QLabel("Add a dated manual session for time you forgot to track.")
        description.setObjectName("settingsNote")
        description.setWordWrap(True)

        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")

        self.hours_input = QSpinBox()
        self.hours_input.setRange(0, 999)
        self.hours_input.setSuffix(" h")

        self.minutes_input = QSpinBox()
        self.minutes_input.setRange(0, 59)
        self.minutes_input.setSuffix(" m")

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Optional note")

        form = QFormLayout()
        form.addRow("Date", self.date_input)
        form.addRow("Hours", self.hours_input)
        form.addRow("Minutes", self.minutes_input)
        form.addRow("Note", self.note_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add Playtime")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(description)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def duration_seconds(self) -> int:
        return (self.hours_input.value() * 3600) + (self.minutes_input.value() * 60)

    def session_start(self) -> datetime:
        date = self.date_input.date()
        return datetime(date.year(), date.month(), date.day(), 12, 0)

    def note(self) -> str:
        return self.note_input.text().strip()


class GameDetailsDialog(QDialog):
    def __init__(self, game: Game, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Game Details")
        self.setMinimumSize(700, 560)

        cover_label = QLabel()
        cover_label.setObjectName("detailCover")
        cover_label.setFixedSize(144, 197)
        cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover_label.setTextFormat(Qt.TextFormat.RichText)
        cover_label.setWordWrap(True)
        if game.cover and Path(game.cover).exists():
            pixmap = QPixmap(game.cover)
            if not pixmap.isNull():
                cover_label.setPixmap(
                    pixmap.scaled(
                        cover_label.size(),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                cover_label.setText(self.cover_placeholder_text(game))
        else:
            cover_label.setText(self.cover_placeholder_text(game))

        title = QLabel(game.title)
        title.setObjectName("detailHeroTitle")
        title.setWordWrap(True)

        stars = QLabel(rating_stars_text(game.rating))
        stars.setObjectName("detailStars")
        stars.setProperty("rated", bool(game.rating))

        status = game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS
        status_badge = StatusBadgeLabel(status)
        subtitle = QLabel(f"{game.category or 'Uncategorized'}  |  {'Favorite' if game.favorite else 'Not Favorite'}")
        subtitle.setObjectName("settingsNote")
        subtitle.setWordWrap(True)

        description = " ".join((game.description or "No description yet.").split())
        self.header_description_full = description
        header_description = QLabel(description)
        self.header_description_label = header_description
        header_description.setObjectName("detailHeaderDescription")
        header_description.setWordWrap(False)
        header_description.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        header_description.setToolTip(game.description or "No description yet.")

        header_text = QVBoxLayout()
        header_text.setContentsMargins(0, 0, 0, 0)
        header_text.setSpacing(7)
        header_text.addWidget(title)
        header_text.addWidget(stars)
        header_text.addWidget(status_badge, 0, Qt.AlignmentFlag.AlignLeft)
        header_text.addWidget(subtitle)
        header_text.addWidget(header_description)
        header_text.addStretch(1)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(20)
        header.addWidget(cover_label)
        header.addLayout(header_text, 1)

        tabs = QTabWidget()
        tabs.setObjectName("detailTabs")
        tabs.addTab(self.overview_tab(game), "Overview")
        tabs.addTab(self.activity_tab(game), "Activity")
        tabs.addTab(self.notes_tab(game), "Notes")

        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(tabs, 1)
        layout.addWidget(close_button)
        self.fit_to_screen()

    def cover_placeholder_text(self, game: Game) -> str:
        title = escape(game.title.strip() or "Untitled Game")
        category = escape(game.category.strip() or "Uncategorized")
        return (
            "<div align='center' style='padding:8px;'>"
            f"<div style='font-size:15px; font-weight:700;'>{title}</div>"
            f"<div style='font-size:12px; font-weight:400; margin-top:10px;'>{category}</div>"
            "</div>"
        )

    def fit_to_screen(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            self.resize(1000, 720)
            return

        available = screen.availableGeometry()
        width = min(820, max(700, available.width() - 96))
        height = min(720, max(560, available.height() - 48))
        self.resize(width, height)
        description_width = max(240, width - 144 - 20 - 56)
        self.header_description_label.setText(
            QFontMetrics(self.header_description_label.font()).elidedText(
                self.header_description_full,
                Qt.TextElideMode.ElideRight,
                description_width,
            )
        )
        self.move(available.center() - self.rect().center())

    def overview_tab(self, game: Game) -> QWidget:
        tab = QWidget()
        tab.setObjectName("detailTabPage")
        last_played = format_session_datetime(game.last_played, "%Y-%m-%d %I:%M %p") or "Never"
        average_seconds = game.total_play_seconds // game.launch_count if game.launch_count else 0

        sessions = list(game.play_sessions or [])
        latest_session = max(
            sessions,
            key=lambda session: str(session.get("started_at", "")),
            default={},
        )
        last_session = format_duration(int(latest_session.get("duration_seconds", 0))) if latest_session else "Never"
        tracking_status = "Enabled"
        playtime_status = "Active" if game.launch_count or game.total_play_seconds else "Not started"

        layout = QHBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 6)
        layout.setSpacing(20)

        def add_column(title: str, rows: list[tuple[str, str, bool]]) -> QWidget:
            column = QWidget()
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(10)
            heading = QLabel(title)
            heading.setObjectName("detailSectionTitle")
            column_layout.addWidget(heading)

            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(9)
            grid.setColumnMinimumWidth(0, 122)
            grid.setColumnStretch(1, 1)
            for row, (name, value, selectable) in enumerate(rows):
                field = QLabel(name)
                field.setObjectName("detailFieldLabel")
                field.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                value_label = self.detail_value(value)
                value_label.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse if selectable else Qt.TextInteractionFlag.NoTextInteraction
                )
                grid.addWidget(field, row, 0)
                grid.addWidget(value_label, row, 1)
            column_layout.addLayout(grid)
            column_layout.addStretch(1)
            return column

        left_rows = [
            ("Title", game.title, False),
            ("Developer", game.developer or "—", False),
            ("Publisher", game.publisher or "—", False),
            ("Release date", game.release_date or "—", False),
            ("My Rating", rating_stars_text(game.rating), False),
            ("Source", game.source or "Local", False),
            ("Executable", game.executable or "Not set", True),
            ("Save folder", game.save_folder or "Not set", True),
        ]
        right_rows = [
            ("Last played", last_played, False),
            ("Total playtime", format_duration(game.total_play_seconds), False),
            (
                "Active time (tracked)",
                format_duration(game.active_play_seconds)
                if any(session.get("activity_tracking") == "foreground" for session in sessions)
                else "Not tracked",
                False,
            ),
            (
                "Idle time (tracked)",
                format_duration(game.idle_play_seconds)
                if any(session.get("activity_tracking") == "foreground" for session in sessions)
                else "Not tracked",
                False,
            ),
            ("Launches", str(game.launch_count), False),
            ("Average session", format_duration(average_seconds) if game.launch_count else "Never", False),
            ("Last session", last_session, False),
            ("Session count", f"{len(sessions)} sessions", False),
            ("Tracking status", tracking_status, False),
            ("Playtime status", playtime_status, False),
        ]
        layout.addWidget(add_column("Game Information", left_rows), 1)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setObjectName("detailColumnDivider")
        layout.addWidget(divider)
        layout.addWidget(add_column("Tracking Data", right_rows), 1)
        return tab

    def detail_value(self, value: str) -> QLabel:
        label = QLabel(value)
        label.setObjectName("detailValue")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def activity_tab(self, game: Game) -> QWidget:
        tab = QWidget()
        tab.setObjectName("detailTabPage")
        sessions = list(game.play_sessions or [])
        sessions.reverse()

        table = QTableWidget(0, 6)
        table.setObjectName("gameList")
        table.setHorizontalHeaderLabels(["Date", "Start", "End", "Duration", "Active", "Idle"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setRowCount(len(sessions[:12]))
        for row, session in enumerate(sessions[:12]):
            started_at = session.get("started_at", "")
            ended_at = session.get("ended_at", "")
            duration = int(session.get("duration_seconds", 0))
            table.setItem(row, 0, QTableWidgetItem(format_session_datetime(started_at, "%Y-%m-%d")))
            table.setItem(row, 1, QTableWidgetItem(format_session_datetime(started_at, "%I:%M %p")))
            table.setItem(row, 2, QTableWidgetItem(format_session_datetime(ended_at, "%I:%M %p")))
            table.setItem(row, 3, QTableWidgetItem(format_duration(duration)))
            if session.get("activity_tracking") == "foreground":
                active = format_duration(int(session.get("active_seconds", 0) or 0))
                idle = format_duration(int(session.get("idle_seconds", 0) or 0))
            else:
                active = idle = "—"
            table.setItem(row, 4, QTableWidgetItem(active))
            table.setItem(row, 5, QTableWidgetItem(idle))
        table.resizeColumnsToContents()

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)
        section_title = QLabel("Recent Sessions")
        section_title.setObjectName("detailSectionTitle")
        layout.addWidget(section_title)
        if sessions:
            layout.addWidget(table, 1)
        else:
            empty = QLabel("No play sessions recorded yet.")
            empty.setObjectName("settingsNote")
            layout.addWidget(empty)
            layout.addStretch()
        return tab

    def notes_tab(self, game: Game) -> QWidget:
        tab = QWidget()
        tab.setObjectName("detailTabPage")
        notes = QTextEdit()
        notes.setObjectName("detailNotes")
        notes.setReadOnly(True)
        notes.setPlainText(game.notes or "No notes yet.")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.addWidget(notes)
        return tab


class GameDialog(QDialog):
    _active_metadata_tasks: set[MetadataFetchTask] = set()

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
        self.setMinimumSize(620, 520)
        self.resize(720, 700)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Game title")

        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        self.category_input.addItems(categories or [])
        self.category_input.lineEdit().setPlaceholderText("Action, Strategy, Simulation...")

        self.status_input = QComboBox()
        self.status_input.addItems(GAME_STATUS_OPTIONS)

        self.developer_input = QLineEdit()
        self.developer_input.setPlaceholderText("Developer")

        self.publisher_input = QLineEdit()
        self.publisher_input.setPlaceholderText("Publisher")

        self.release_date_input = QLineEdit()
        self.release_date_input.setPlaceholderText("Release date, e.g. 2004-10-26")

        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText("Local, Steam, GOG, Epic, etc.")

        self.exe_input = QLineEdit()
        self.exe_input.setPlaceholderText("Select game executable")

        self.cover_input = QLineEdit()
        self.cover_input.setPlaceholderText("Optional cover image")

        self.save_folder_input = QLineEdit()
        self.save_folder_input.setPlaceholderText("Optional game save folder")

        self.launch_args_input = QLineEdit()
        self.launch_args_input.setPlaceholderText("-fullscreen, -windowed, --skip-launcher...")

        self.description_input = QTextEdit()
        self.description_input.setPlaceholderText("Short game description, story summary, install context, or personal overview...")
        self.description_input.setFixedHeight(92)
        self.rating_input = QComboBox()
        populate_rating_combo(self.rating_input)

        self.run_as_admin_checkbox = QCheckBox("Run as administrator")
        self.track_restarts_checkbox = QCheckBox("Track game restart/reopen")
        self.restart_grace_input = QSpinBox()
        self.restart_grace_input.setRange(3, 60)
        self.restart_grace_input.setSuffix("")
        self.restart_grace_input.setValue(10)
        self.restart_grace_input.setEnabled(False)
        self.track_restarts_checkbox.toggled.connect(self.restart_grace_input.setEnabled)

        if game is not None:
            self.title_input.setText(game.title)
            self.category_input.setCurrentText(game.category)
            self.status_input.setCurrentText(game.status if game.status in GAME_STATUS_OPTIONS else DEFAULT_GAME_STATUS)
            self.developer_input.setText(game.developer)
            self.publisher_input.setText(game.publisher)
            self.release_date_input.setText(game.release_date)
            self.source_input.setText(game.source)
            self.exe_input.setText(game.executable)
            self.cover_input.setText(game.cover)
            self.save_folder_input.setText(game.save_folder)
            self.launch_args_input.setText(game.launch_args)
            self.description_input.setPlainText(game.description)
            populate_rating_combo(self.rating_input, game.rating)
            self.run_as_admin_checkbox.setChecked(game.run_as_admin)
            self.track_restarts_checkbox.setChecked(game.track_restarts)
            self.restart_grace_input.setValue(int(game.restart_grace_seconds or 10))
            self.restart_grace_input.setEnabled(game.track_restarts)

        browse_button = HoverButton("Browse")
        browse_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        browse_button.clicked.connect(self.browse_executable)

        exe_row = QWidget()
        exe_layout = QHBoxLayout(exe_row)
        exe_layout.setContentsMargins(0, 0, 0, 0)
        exe_layout.setSpacing(8)
        exe_layout.addWidget(self.exe_input, 1)
        exe_layout.addWidget(browse_button)

        cover_button = HoverButton("Browse")
        cover_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
        cover_button.clicked.connect(self.browse_cover)
        search_cover_button = HoverButton("Search Web")
        search_cover_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView))
        search_cover_button.clicked.connect(self.search_cover_web)

        cover_row = QWidget()
        cover_layout = QHBoxLayout(cover_row)
        cover_layout.setContentsMargins(0, 0, 0, 0)
        cover_layout.setSpacing(8)
        cover_layout.addWidget(self.cover_input, 1)
        cover_layout.addWidget(cover_button)
        cover_layout.addWidget(search_cover_button)

        save_folder_button = HoverButton("Browse")
        save_folder_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        save_folder_button.clicked.connect(self.browse_save_folder)

        save_folder_row = QWidget()
        save_folder_layout = QHBoxLayout(save_folder_row)
        save_folder_layout.setContentsMargins(0, 0, 0, 0)
        save_folder_layout.setSpacing(8)
        save_folder_layout.addWidget(self.save_folder_input, 1)
        save_folder_layout.addWidget(save_folder_button)

        fetch_info_button = HoverButton("Fetch Info")
        fetch_info_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        fetch_info_button.clicked.connect(self.fetch_game_info)
        self.fetch_info_button = fetch_info_button
        self.info_source_combo = QComboBox()
        for source_label, source_value in (
            ("Auto (Best Match)", "Auto"),
            ("Steam", "Steam"),
            ("PCGamingWiki", "PCGamingWiki"),
            ("Wikidata", "Wikidata"),
        ):
            self.info_source_combo.addItem(source_label, source_value)
        self.info_loading_bar = QProgressBar()
        self.info_loading_bar.setRange(0, 0)
        self.info_loading_bar.setTextVisible(False)
        self.info_loading_bar.setFixedHeight(6)
        self.info_loading_bar.hide()
        self.info_loading_label = QLabel()
        self.info_loading_label.setObjectName("settingsNote")
        self.info_loading_label.hide()
        self._metadata_task: MetadataFetchTask | None = None
        self._metadata_busy = False

        def field(label_text: str, control: QWidget) -> QWidget:
            container = QWidget()
            field_layout = QVBoxLayout(container)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(5)
            label = QLabel(label_text)
            label.setObjectName("gameDialogFieldLabel")
            field_layout.addWidget(label)
            field_layout.addWidget(control)
            return container

        def section(title_text: str) -> tuple[QFrame, QGridLayout]:
            frame = QFrame()
            frame.setObjectName("gameDialogSection")
            section_layout = QVBoxLayout(frame)
            section_layout.setContentsMargins(16, 14, 16, 14)
            section_layout.setSpacing(10)
            title_label = QLabel(title_text)
            title_label.setObjectName("gameDialogSectionTitle")
            section_layout.addWidget(title_label)
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(10)
            section_layout.addLayout(grid)
            return frame, grid

        game_content = QWidget()
        game_content.setObjectName("gameEditContent")
        game_layout = QVBoxLayout(game_content)
        game_layout.setContentsMargins(12, 12, 12, 12)
        game_layout.setSpacing(12)

        game_section, game_grid = section("GAME & EXECUTABLE")
        game_grid.addWidget(field("Title", self.title_input), 0, 0, 1, 2)
        game_grid.addWidget(field("Executable", exe_row), 1, 0, 1, 2)
        game_grid.addWidget(field("Category", self.category_input), 2, 0)
        game_grid.addWidget(field("Status", self.status_input), 2, 1)
        game_grid.setColumnStretch(0, 1)
        game_grid.setColumnStretch(1, 1)
        game_layout.addWidget(game_section)

        media_section, media_grid = section("MEDIA & SAVES")
        media_grid.addWidget(field("Cover image", cover_row), 0, 0)
        media_grid.addWidget(field("Save folder", save_folder_row), 1, 0)
        media_grid.addWidget(field("Launch arguments", self.launch_args_input), 2, 0)
        media_grid.setColumnStretch(0, 1)
        game_layout.addWidget(media_section)

        tracking_section, tracking_grid = section("LAUNCH & TRACKING")
        tracking_grid.addWidget(self.run_as_admin_checkbox, 0, 0, 1, 2)
        tracking_grid.addWidget(self.track_restarts_checkbox, 1, 0, 1, 2)
        grace_row = QWidget()
        grace_layout = QHBoxLayout(grace_row)
        grace_layout.setContentsMargins(0, 0, 0, 0)
        grace_layout.setSpacing(8)
        grace_label = QLabel("Restart grace")
        grace_label.setObjectName("gameDialogFieldLabel")
        grace_explanation = QLabel("seconds (grace period before tracking resumes)")
        grace_explanation.setObjectName("settingsNote")
        grace_layout.addWidget(grace_label)
        grace_layout.addWidget(self.restart_grace_input)
        grace_layout.addWidget(grace_explanation)
        grace_layout.addStretch()
        tracking_grid.addWidget(grace_row, 2, 0, 1, 2)
        game_layout.addWidget(tracking_section)
        game_layout.addStretch(1)

        game_tab = QScrollArea()
        game_tab.setObjectName("gameEditScroll")
        game_tab.setWidgetResizable(True)
        game_tab.setFrameShape(QFrame.Shape.NoFrame)
        game_tab.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        game_tab.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        game_tab.setWidget(game_content)

        info_tab = QWidget()
        info_layout = QVBoxLayout(info_tab)
        info_layout.setContentsMargins(12, 12, 12, 12)
        info_layout.setSpacing(10)
        info_note = QLabel("Fetch optional online metadata, then adjust the result before saving.")
        info_note.setObjectName("settingsNote")
        info_note.setWordWrap(True)
        fetch_row = QHBoxLayout()
        fetch_row.setContentsMargins(0, 0, 0, 0)
        fetch_row.addWidget(info_note, 1)
        fetch_row.addWidget(self.info_source_combo)
        fetch_row.addWidget(fetch_info_button)
        info_form = QFormLayout()
        info_form.setSpacing(10)
        info_form.addRow("Developer", self.developer_input)
        info_form.addRow("Publisher", self.publisher_input)
        info_form.addRow("Release date", self.release_date_input)
        info_form.addRow("Source", self.source_input)
        info_form.addRow("My Rating", self.rating_input)
        info_form.addRow("Description", self.description_input)
        info_layout.addLayout(fetch_row)
        info_layout.addWidget(self.info_loading_label)
        info_layout.addWidget(self.info_loading_bar)
        info_layout.addLayout(info_form)

        tabs = QTabWidget()
        tabs.addTab(game_tab, "Game")
        tabs.addTab(info_tab, "Info Lookup")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.dialog_buttons = buttons

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addWidget(tabs)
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
            game_id=self.original_game.game_id if self.original_game else "",
            cover=self.cover_input.text().strip(),
            icon_path=self.original_game.icon_path if self.original_game else "",
            icon_source=self.original_game.icon_source if self.original_game else "",
            save_folder=self.save_folder_input.text().strip(),
            last_played=self.original_game.last_played if self.original_game else "",
            favorite=self.original_game.favorite if self.original_game else False,
            launch_args=self.launch_args_input.text().strip(),
            run_as_admin=self.run_as_admin_checkbox.isChecked(),
            track_restarts=self.track_restarts_checkbox.isChecked(),
            restart_grace_seconds=int(self.restart_grace_input.value()),
            total_play_seconds=self.original_game.total_play_seconds if self.original_game else 0,
            active_play_seconds=self.original_game.active_play_seconds if self.original_game else 0,
            idle_play_seconds=self.original_game.idle_play_seconds if self.original_game else 0,
            launch_count=self.original_game.launch_count if self.original_game else 0,
            play_sessions=self.original_game.play_sessions if self.original_game else [],
            developer=self.developer_input.text().strip(),
            publisher=self.publisher_input.text().strip(),
            release_date=self.release_date_input.text().strip(),
            source=self.source_input.text().strip() or "Local",
            description=self.description_input.toPlainText().strip(),
            rating=float(self.rating_input.currentData() or 0),
            notes=self.original_game.notes if self.original_game else "",
            status=self.status_input.currentText() or DEFAULT_GAME_STATUS,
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

    def browse_save_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Game Save Folder",
            str(Path.home()),
        )
        if folder:
            self.save_folder_input.setText(folder)

    def search_cover_web(self) -> None:
        title = self.title_input.text().strip()
        if not title:
            QMessageBox.information(self, "Search Web", "Enter a game title first.")
            return

        query = quote_plus(f"{title} game cover image")
        webbrowser.open(f"https://www.google.com/search?tbm=isch&q={query}")

    def fetch_game_info(self) -> None:
        title = self.title_input.text().strip()
        if not title:
            QMessageBox.information(self, "Fetch Info", "Enter a game title first.")
            return

        source = self.info_source_combo.currentData() or "Auto"
        task = MetadataFetchTask(title, source)
        task.signals.completed.connect(self.finish_game_info_fetch)
        task.signals.completed.connect(
            lambda _result, running_task=task: GameDialog._active_metadata_tasks.discard(running_task)
        )
        GameDialog._active_metadata_tasks.add(task)
        self._metadata_task = task
        self._metadata_busy = True
        self.fetch_info_button.setEnabled(False)
        self.info_source_combo.setEnabled(False)
        self.title_input.setEnabled(False)
        self.dialog_buttons.setEnabled(False)
        self.info_loading_label.setText(f"Searching {source} metadata…")
        self.info_loading_label.show()
        self.info_loading_bar.show()
        QThreadPool.globalInstance().start(task)

    def finish_game_info_fetch(self, result: dict) -> None:
        self._metadata_busy = False
        self._metadata_task = None
        self.fetch_info_button.setEnabled(True)
        self.info_source_combo.setEnabled(True)
        self.title_input.setEnabled(True)
        self.dialog_buttons.setEnabled(True)
        self.info_loading_bar.hide()
        self.info_loading_label.hide()

        candidates = result.get("candidates", [])
        if not candidates:
            error = result.get("error", "")
            if error:
                QMessageBox.warning(self, "Fetch Info", f"Could not fetch game info:\n{error}")
            else:
                QMessageBox.information(self, "Fetch Info", "No matching game metadata was found.")
            return

        candidates.sort(key=lambda candidate: candidate.get("score", 0), reverse=True)
        selected_candidate = candidates[0]
        if (
            len(candidates) > 1
            and candidates[1].get("score", 0) >= 0.5
            and candidates[0].get("score", 0) - candidates[1].get("score", 0) <= 0.18
        ):
            candidate_labels = [
                f"{candidate['title']}  —  {candidate['info'].get('source', '')}"
                + (f" ({candidate['info'].get('developer')})" if candidate["info"].get("developer") else "")
                for candidate in candidates
            ]
            chosen, accepted = QInputDialog.getItem(
                self,
                "Choose Game Match",
                "Several close title matches were found:",
                candidate_labels,
                0,
                False,
            )
            if not accepted:
                return
            selected_candidate = candidates[candidate_labels.index(chosen)]

        info = selected_candidate.get("info", {})
        if not any(info.get(key) for key in ("developer", "publisher", "release_date", "description")):
            QMessageBox.information(self, "Fetch Info", "The selected match did not provide metadata fields.")
            return

        preview_lines = [
            f"Developer: {info.get('developer') or '-'}",
            f"Publisher: {info.get('publisher') or '-'}",
            f"Release date: {info.get('release_date') or '-'}",
            f"Source: {info.get('source') or '-'}",
            "",
            f"Description: {info.get('description') or '-'}",
        ]
        answer = QMessageBox.question(
            self,
            "Apply Fetched Info",
            "\n".join(preview_lines),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.apply_fetched_info(info)

    def apply_fetched_info(self, info: dict[str, str]) -> None:
        if info.get("developer"):
            self.developer_input.setText(info["developer"])
        if info.get("publisher"):
            self.publisher_input.setText(info["publisher"])
        if info.get("release_date"):
            self.release_date_input.setText(info["release_date"])
        if info.get("source"):
            self.source_input.setText(info["source"])
        if info.get("description"):
            self.description_input.setPlainText(info["description"])

    def accept(self) -> None:
        if not self.title_input.text().strip() or not self.exe_input.text().strip():
            return
        super().accept()


class SettingsDialog(QDialog):
    card_spacing_preview = Signal(int, int)

    def __init__(self, settings: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsDialog")
        self.setWindowTitle("Settings")
        self.setFixedSize(430, 550)
        self.should_open_data_folder = False
        self.should_reload_library = False
        self.imported_backup = False
        self.original_settings = settings.copy()

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["System", "Light", "Dark"])
        self.theme_combo.setCurrentText(settings.get("theme", "System"))

        self.accent_combo = QComboBox()
        self.accent_combo.addItems(["Blue", "Purple", "Green", "Orange", "Red"])
        self.accent_combo.setCurrentText(settings.get("accent_color", "Blue"))

        self.cover_size_combo = QComboBox()
        self.cover_size_combo.addItems(["Compact", "Small", "Medium", "Large"])
        self.cover_size_combo.setCurrentText(settings.get("cover_size", "Medium"))

        self.window_mode_combo = QComboBox()
        self.window_mode_combo.addItems(["Windowed", "Fullscreen"])
        self.window_mode_combo.setCurrentText(settings.get("window_mode", "Windowed"))

        self.card_column_spacing_input = self.slider(0, 80, int(settings.get("card_column_spacing", 26)))
        self.card_column_spacing_label = self.slider_value_label(self.card_column_spacing_input)
        self.card_column_spacing_input.valueChanged.connect(
            lambda value: self.card_column_spacing_label.setText(f"{value} px")
        )
        self.card_column_spacing_input.valueChanged.connect(self.preview_card_spacing)
        self.card_column_spacing_input.sliderPressed.connect(self.begin_spacing_adjustment)
        self.card_column_spacing_input.sliderReleased.connect(self.end_spacing_adjustment)

        self.card_row_spacing_input = self.slider(0, 100, int(settings.get("card_row_spacing", 34)))
        self.card_row_spacing_label = self.slider_value_label(self.card_row_spacing_input)
        self.card_row_spacing_input.valueChanged.connect(
            lambda value: self.card_row_spacing_label.setText(f"{value} px")
        )
        self.card_row_spacing_input.valueChanged.connect(self.preview_card_spacing)
        self.card_row_spacing_input.sliderPressed.connect(self.begin_spacing_adjustment)
        self.card_row_spacing_input.sliderReleased.connect(self.end_spacing_adjustment)

        self.show_card_titles_checkbox = QCheckBox("Show game title under each card")
        self.show_card_titles_checkbox.setChecked(settings.get("show_card_titles", True))
        self.show_card_ratings_checkbox = QCheckBox("Show star rating under each card")
        self.show_card_ratings_checkbox.setChecked(settings.get("show_card_ratings", False))
        self.show_playtime_rating_checkbox = QCheckBox("Show My Rating in Playtime Tracking")
        self.show_playtime_rating_checkbox.setChecked(settings.get("show_playtime_rating", True))
        self.show_cover_border_checkbox = QCheckBox("Show cover border")
        self.show_cover_border_checkbox.setChecked(settings.get("show_cover_border", True))
        self.rounded_card_corners_checkbox = QCheckBox("Use rounded card corners")
        self.rounded_card_corners_checkbox.setChecked(settings.get("rounded_card_corners", True))
        self.smooth_scrolling_checkbox = QCheckBox("Smooth scrolling")
        self.smooth_scrolling_checkbox.setChecked(settings.get("smooth_scrolling", False))
        self.show_animations_checkbox = QCheckBox("Animate card and button hover effects")
        self.show_animations_checkbox.setChecked(settings.get("show_animations", True))
        self.animate_activity_log_checkbox = QCheckBox("Slide activity messages in and out")
        self.animate_activity_log_checkbox.setChecked(settings.get("animate_activity_log", True))
        self.card_hover_scale_checkbox = QCheckBox("Enlarge game cards on hover")
        self.card_hover_scale_checkbox.setChecked(settings.get("show_card_hover_scale", True))
        self.card_hover_outline_checkbox = QCheckBox("Show green outline on hover")
        self.card_hover_outline_checkbox.setChecked(settings.get("show_card_hover_outline", True))
        self.category_sort_combo = QComboBox()
        self.category_sort_combo.addItems(["Alphabetical A-Z", "Alphabetical Z-A", "Most Games"])
        self.category_sort_combo.setCurrentText(settings.get("category_sort_mode", "Alphabetical A-Z"))

        tabs = QTabWidget()
        tabs.addTab(self.build_appearance_tab(), "Appearance")
        tabs.addTab(self.build_about_tab(), "About")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        save_button.setObjectName("settingsSaveButton")
        cancel_button.setObjectName("settingsCancelButton")
        save_button.setFixedSize(70, 30)
        cancel_button.setFixedSize(70, 30)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(7)
        layout.addWidget(tabs)
        layout.addWidget(buttons)
        self.setStyleSheet(self.settings_stylesheet(settings))

    def settings_stylesheet(self, settings: dict) -> str:
        theme = theme_tokens(settings)
        accent = accent_tokens(settings)
        return f"""
            #settingsDialog {{ background: {theme['app_bg']}; color: {theme['text']}; }}
            QTabWidget::pane {{ border: none; border-top: 1px solid {theme['border']}; }}
            QTabBar::tab {{ color: {theme['text_meta']}; background: transparent; padding: 7px 12px; border: none; }}
            QTabBar::tab:selected {{ color: {accent['main']}; border-bottom: 2px solid {accent['main']}; }}
            QScrollArea#settingsAppearanceScroll {{ background: transparent; border: none; }}
            QScrollArea#settingsAppearanceScroll QWidget {{ background: transparent; }}
            QFrame#settingsSectionCard {{ background: {theme['panel_bg']}; border: 1px solid {theme['border']}; border-radius: 6px; }}
            QLabel#settingsSectionTitle {{ color: {theme['text']}; font-size: 12px; font-weight: 650; }}
            QLabel#settingsFormLabel {{ color: {theme['text_meta']}; font-size: 10px; }}
            QLabel#settingsNote {{ color: {theme['text_muted']}; font-size: 10px; }}
            QLabel#settingsValueBadge {{ color: {theme['text_meta']}; background: {theme['control_bg']}; border-radius: 8px; padding: 2px 5px; font-size: 9px; }}
            QComboBox {{ color: {theme['text']}; background: {theme['control_bg']}; border: 1px solid {theme['border']}; border-radius: 4px; padding: 3px 7px; min-height: 20px; font-size: 10px; }}
            QComboBox QAbstractItemView {{ color: {theme['text']}; background: {theme['panel_bg']}; selection-background-color: {accent['main']}; }}
            QCheckBox {{ color: {theme['text']}; spacing: 6px; font-size: 10px; }}
            QCheckBox::indicator {{ width: 12px; height: 12px; }}
            QCheckBox::indicator:checked {{ background: {accent['main']}; border: 1px solid {accent['main']}; border-radius: 2px; }}
            QSlider::groove:horizontal {{ height: 4px; background: {theme['gridline']}; border-radius: 2px; }}
            QSlider::sub-page:horizontal {{ background: {accent['main']}; border-radius: 2px; }}
            QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: {accent['main']}; }}
            QPushButton#settingsCancelButton {{ color: {theme['text']}; background: {theme['control_bg']}; border: 1px solid {theme['border']}; border-radius: 5px; }}
            QPushButton#settingsSaveButton {{ color: #ffffff; background: {accent['main']}; border: none; border-radius: 5px; font-weight: 650; }}
        """

    def slider(self, minimum: int, maximum: int, value: int) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(max(minimum, min(maximum, value)))
        slider.setTickPosition(QSlider.TickPosition.NoTicks)
        return slider

    def slider_value_label(self, slider: QSlider) -> QLabel:
        label = QLabel(f"{slider.value()} px")
        label.setObjectName("settingsValueBadge")
        label.setFixedWidth(42)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return label

    def slider_row(self, slider: QSlider, value_label: QLabel) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        return row

    def build_appearance_tab(self) -> QWidget:
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setObjectName("settingsAppearanceScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(6, 8, 6, 6)
        content_layout.setSpacing(6)

        interface_card, interface_layout = self.section_card("Interface & Display")
        interface_form = self.settings_form()
        for label, control in (
            ("Theme", self.theme_combo),
            ("Accent Color", self.accent_combo),
            ("Window Mode", self.window_mode_combo),
            ("Cover Size", self.cover_size_combo),
            ("Category Sort", self.category_sort_combo),
        ):
            interface_form.addRow(self.form_label(label), control)
        interface_layout.addLayout(interface_form)
        content_layout.addWidget(interface_card)

        spacing_card, spacing_layout = self.section_card("Grid Spacing")
        spacing_form = self.settings_form()
        spacing_form.addRow(
            self.form_label("Card column spacing"),
            self.slider_row(self.card_column_spacing_input, self.card_column_spacing_label),
        )
        spacing_form.addRow(
            self.form_label("Card row spacing"),
            self.slider_row(self.card_row_spacing_input, self.card_row_spacing_label),
        )
        spacing_layout.addLayout(spacing_form)
        content_layout.addWidget(spacing_card)

        options_card, options_layout = self.section_card("Card Options")
        options_form = self.settings_form()
        for label, checkbox in (
            ("Card titles", self.show_card_titles_checkbox),
            ("Card ratings", self.show_card_ratings_checkbox),
            ("Cover border", self.show_cover_border_checkbox),
            ("Card corners", self.rounded_card_corners_checkbox),
            ("Playtime rating", self.show_playtime_rating_checkbox),
        ):
            options_form.addRow(self.form_label(label), checkbox)
        options_layout.addLayout(options_form)
        content_layout.addWidget(options_card)

        behavior_card, behavior_layout = self.section_card("Behavior & Animation")
        behavior_form = self.settings_form()
        for label, checkbox in (
            ("Scrolling", self.smooth_scrolling_checkbox),
            ("Animations", self.show_animations_checkbox),
            ("Activity log", self.animate_activity_log_checkbox),
            ("Card hover size", self.card_hover_scale_checkbox),
            ("Card hover outline", self.card_hover_outline_checkbox),
        ):
            behavior_form.addRow(self.form_label(label), checkbox)
        behavior_layout.addLayout(behavior_form)
        content_layout.addWidget(behavior_card)

        note = QLabel("Appearance values are saved and applied when you press Save.")
        note.setWordWrap(True)
        note.setObjectName("settingsNote")
        content_layout.addWidget(note)
        content_layout.addStretch(1)
        scroll.setWidget(content)

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)

        return tab

    def section_card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("settingsSectionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        heading = QLabel(title)
        heading.setObjectName("settingsSectionTitle")
        layout.addWidget(heading)
        return card, layout

    def settings_form(self) -> QFormLayout:
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(3)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        return form

    def form_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("settingsFormLabel")
        return label

    def build_about_tab(self) -> QWidget:
        tab = QWidget()

        title = QLabel("Lightweight Game Manager")
        title.setObjectName("settingsAboutTitle")
        version = QLabel("Version 1.4.1")
        description = QLabel(
            "A local-first desktop game library manager for organizing games, "
            "launching titles, tracking playtime, viewing statistics, and keeping "
            "archived game history without cloud accounts."
        )
        description.setWordWrap(True)

        details = QLabel(
            "Includes categories, favorites, covers, notes, status tracking, "
            "weekly/monthly activity heatmaps, and backup/import tools."
        )
        details.setWordWrap(True)
        details.setObjectName("settingsNote")

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(version)
        layout.addWidget(description)
        layout.addWidget(details)
        layout.addStretch()

        return tab

    def preview_card_spacing(self, _value: int = 0) -> None:
        self.card_spacing_preview.emit(
            self.card_column_spacing_input.value(),
            self.card_row_spacing_input.value(),
        )

    def begin_spacing_adjustment(self) -> None:
        self.setWindowOpacity(0.72)

    def end_spacing_adjustment(self) -> None:
        self.setWindowOpacity(1.0)

    def settings(self) -> dict:
        return self.original_settings | {
            "theme": self.theme_combo.currentText(),
            "accent_color": self.accent_combo.currentText(),
            "window_mode": self.window_mode_combo.currentText(),
            "cover_size": self.cover_size_combo.currentText(),
            "card_column_spacing": self.card_column_spacing_input.value(),
            "card_row_spacing": self.card_row_spacing_input.value(),
            "show_card_titles": self.show_card_titles_checkbox.isChecked(),
            "show_card_ratings": self.show_card_ratings_checkbox.isChecked(),
            "rounded_card_corners": self.rounded_card_corners_checkbox.isChecked(),
            "show_playtime_rating": self.show_playtime_rating_checkbox.isChecked(),
            "show_cover_border": self.show_cover_border_checkbox.isChecked(),
            "card_border_thickness": 0,
            "smooth_scrolling": self.smooth_scrolling_checkbox.isChecked(),
            "show_animations": self.show_animations_checkbox.isChecked(),
            "animate_activity_log": self.animate_activity_log_checkbox.isChecked(),
            "show_card_hover_scale": self.card_hover_scale_checkbox.isChecked(),
            "show_card_hover_outline": self.card_hover_outline_checkbox.isChecked(),
            "category_sort_mode": self.category_sort_combo.currentText(),
        }
