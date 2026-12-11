from utils import system_theme_name


ACCENT_COLORS = {
    "Blue": {
        "main": "#2377b9",
        "dark": "#175f9d",
        "soft": "#dcecfb",
        "hover": "#eef6fd",
        "hover_active": "#c9e4fa",
        "selected": "#e7f2fc",
        "border": "#c7dff4",
        "text": "#0f4f83",
    },
    "Purple": {
        "main": "#7c3aed",
        "dark": "#5b21b6",
        "soft": "#ede9fe",
        "hover": "#f5f3ff",
        "hover_active": "#ddd6fe",
        "selected": "#f1edff",
        "border": "#c4b5fd",
        "text": "#4c1d95",
    },
    "Green": {
        "main": "#16a34a",
        "dark": "#15803d",
        "soft": "#dcfce7",
        "hover": "#f0fdf4",
        "hover_active": "#bbf7d0",
        "selected": "#e8f8ee",
        "border": "#86efac",
        "text": "#14532d",
    },
    "Orange": {
        "main": "#f97316",
        "dark": "#c2410c",
        "soft": "#ffedd5",
        "hover": "#fff7ed",
        "hover_active": "#fed7aa",
        "selected": "#fff1e6",
        "border": "#fdba74",
        "text": "#7c2d12",
    },
    "Red": {
        "main": "#ef4444",
        "dark": "#b91c1c",
        "soft": "#fee2e2",
        "hover": "#fef2f2",
        "hover_active": "#fecaca",
        "selected": "#fff0f0",
        "border": "#fca5a5",
        "text": "#7f1d1d",
    },
}


def accent_tokens(settings: dict | None = None) -> dict:
    accent_name = (settings or {}).get("accent_color", "Blue")
    return ACCENT_COLORS.get(accent_name, ACCENT_COLORS["Blue"])


def blend_hex_colors(foreground: str, background: str, foreground_weight: float) -> str:
    foreground_rgb = tuple(int(foreground[index:index + 2], 16) for index in (1, 3, 5))
    background_rgb = tuple(int(background[index:index + 2], 16) for index in (1, 3, 5))
    weight = max(0.0, min(1.0, foreground_weight))
    blended = tuple(round(fg * weight + bg * (1 - weight)) for fg, bg in zip(foreground_rgb, background_rgb))
    return "#" + "".join(f"{channel:02x}" for channel in blended)


THEME_COLORS = {
    "Light": {
        "app_bg": "#f7f8fb",
        "sidebar_bg": "#f9fafc",
        "panel_bg": "#ffffff",
        "content_bg": "#f7f8fb",
        "card_bg": "transparent",
        "cover_bg": "#f1f5f9",
        "control_bg": "#ffffff",
        "control_hover_bg": None,
        "border": "#dce1e8",
        "control_border": "#cfd5de",
        "separator": "#e2e5ea",
        "text": "#172033",
        "text_strong": "#101722",
        "text_muted": "#667085",
        "text_meta": "#475467",
        "disabled_bg": "#eef1f5",
        "disabled_text": "#8b96a6",
        "gridline": "#eef1f5",
        "selection_text": "#172033",
        "cover_start": "#263a59",
        "cover_end": "#d6a333",
    },
    "Dark": {
        "app_bg": "#071018",
        "sidebar_bg": "#0b1620",
        "panel_bg": "#101b26",
        "content_bg": "#0b141d",
        "card_bg": "#0f1a24",
        "cover_bg": "#172330",
        "control_bg": "#111d28",
        "control_hover_bg": "#162635",
        "border": "#243241",
        "control_border": "#2c3b4b",
        "separator": "#23313f",
        "text": "#e5edf5",
        "text_strong": "#f7fbff",
        "text_muted": "#9aa8b6",
        "text_meta": "#b5c0cc",
        "disabled_bg": "#182330",
        "disabled_text": "#657386",
        "gridline": "#1d2a38",
        "selection_text": "#071018",
        "cover_start": "#142233",
        "cover_end": "#684f1d",
    },
}


def theme_tokens(settings: dict | None = None) -> dict:
    theme_name = (settings or {}).get("theme", "System")
    if theme_name == "System":
        theme_name = system_theme_name()
    return THEME_COLORS.get(theme_name, THEME_COLORS["Light"])


def build_stylesheet(settings: dict | None = None) -> str:
    accent = accent_tokens(settings)
    theme = theme_tokens(settings)
    button_hover_bg = theme["control_hover_bg"] or accent["hover"]
    card_border_thickness = 0
    card_corner_radius = 8 if (settings or {}).get("rounded_card_corners", True) else 0
    cover_corner_radius = 6 if (settings or {}).get("rounded_card_corners", True) else 0
    placeholder_cover_bg = blend_hex_colors(accent["soft"], theme["cover_bg"], 0.62)
    cover_border_color = accent["border"] if (settings or {}).get("show_cover_border", True) else "transparent"

    return f"""
QMainWindow {{
    background: {theme["app_bg"]};
}}

QDialog {{
    background: {theme["app_bg"]};
    color: {theme["text"]};
}}

QDialog QScrollArea {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

QDialog QScrollArea QWidget {{
    background: {theme["panel_bg"]};
}}

#gameEditScroll,
#gameEditContent {{
    background: transparent;
    border: none;
}}

#gameDialogSection {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 10px;
}}

#gameDialogSectionTitle {{
    color: {theme["text_muted"]};
    font-size: 12px;
    font-weight: 700;
}}

#gameDialogFieldLabel {{
    color: {theme["text_meta"]};
    font-size: 13px;
}}

QDialog QWidget {{
    color: {theme["text"]};
}}

QTabWidget::pane {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

QTabBar::tab {{
    background: transparent;
    color: {theme["text_muted"]};
    padding: 8px 16px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
}}

QTabBar::tab:selected {{
    color: {accent["main"]};
    border-bottom-color: {accent["main"]};
}}

QTabBar::tab:hover {{
    color: {theme["text"]};
}}

#sidebar {{
    background: {theme["sidebar_bg"]};
    border-right: 1px solid {theme["border"]};
}}

#sectionLabel {{
    color: {theme["text"]};
    font-weight: 700;
    margin-top: 8px;
}}

#categoryScroll,
#categoryScroll QWidget,
#statisticsScroll,
#statisticsScroll QWidget {{
    background: transparent;
}}

#navRow,
#navActive {{
    border-radius: 6px;
}}

#navActive {{
    background: {accent["main"]};
}}

#navText,
#navCount,
#navText[active="false"],
#navCount[active="false"] {{
    color: {theme["text"]};
    font-size: 15px;
}}

#navText[active="true"],
#navCount[active="true"] {{
    color: white;
}}

#navText[compact="true"] {{
    font-size: 12px;
}}

#separator {{
    color: {theme["separator"]};
    margin: 14px 0;
}}

QLineEdit,
QTextEdit,
QComboBox,
QDateEdit,
QSpinBox,
QPushButton {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 6px;
    color: {theme["text"]};
    font-size: 15px;
    min-height: 40px;
    padding: 0 14px;
}}

QComboBox QAbstractItemView,
QAbstractItemView {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["control_border"]};
    color: {theme["text"]};
    outline: none;
    selection-background-color: {accent["soft"]};
    selection-color: {theme["selection_text"]};
}}

QDateEdit::drop-down,
QSpinBox::up-button,
QSpinBox::down-button {{
    background: {theme["control_bg"]};
    border-left: 1px solid {theme["control_border"]};
    width: 22px;
}}

QDateEdit::drop-down:hover,
QSpinBox::up-button:hover,
QSpinBox::down-button:hover {{
    background: {button_hover_bg};
}}

QCalendarWidget QWidget {{
    background: {theme["panel_bg"]};
    color: {theme["text"]};
}}

QCalendarWidget QToolButton {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 5px;
    color: {theme["text"]};
    min-height: 28px;
    padding: 2px 8px;
}}

QCalendarWidget QToolButton:hover {{
    background: {button_hover_bg};
    border-color: {accent["main"]};
}}

QCalendarWidget QMenu {{
    background: {theme["panel_bg"]};
    color: {theme["text"]};
}}

QCalendarWidget QSpinBox {{
    background: {theme["control_bg"]};
    color: {theme["text"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 5px;
    min-height: 26px;
}}

QCalendarWidget QAbstractItemView {{
    background: {theme["panel_bg"]};
    color: {theme["text"]};
    selection-background-color: {accent["main"]};
    selection-color: white;
    outline: none;
}}

QCalendarWidget QAbstractItemView:enabled {{
    color: {theme["text"]};
}}

QCalendarWidget QAbstractItemView:disabled {{
    color: {theme["disabled_text"]};
}}

QComboBox QAbstractItemView::item,
QAbstractItemView::item {{
    min-height: 30px;
    padding: 6px 10px;
}}

QComboBox QAbstractItemView::item:hover,
QAbstractItemView::item:hover {{
    background: {button_hover_bg};
    color: {theme["text"]};
}}

QComboBox QAbstractItemView::item:selected,
QAbstractItemView::item:selected {{
    background: {accent["soft"]};
    color: {theme["selection_text"]};
}}

QMenu {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["control_border"]};
    color: {theme["text"]};
    padding: 6px;
}}

QMenu::item {{
    background: transparent;
    color: {theme["text"]};
    padding: 7px 26px 7px 22px;
    border-radius: 5px;
}}

QMenu::item:selected {{
    background: {accent["soft"]};
    color: {theme["selection_text"]};
}}

QMenu::item:disabled {{
    color: {theme["disabled_text"]};
}}

QMenu::separator {{
    height: 1px;
    background: {theme["border"]};
    margin: 6px 4px;
}}

QPushButton {{
    icon-size: 18px;
}}

QPushButton:hover {{
    background: {button_hover_bg};
    color: {accent["text"]};
}}

QPushButton:pressed {{
    background: {accent["hover_active"]};
    border-color: {accent["dark"]};
}}

QPushButton:disabled {{
    background: {theme["disabled_bg"]};
    border-color: {theme["border"]};
    color: {theme["disabled_text"]};
}}

#textLinkButton {{
    background: transparent;
    border: none;
    color: {accent["main"]};
    font-size: 14px;
    font-weight: 700;
    min-height: 24px;
    padding: 0 4px;
}}

#textLinkButton:hover {{
    background: transparent;
    border: none;
    color: {accent["dark"]};
    text-decoration: underline;
}}

#textLinkButton:pressed {{
    background: transparent;
    border: none;
    color: {accent["text"]};
}}

#toolbarActive {{
    background: {accent["soft"]};
    color: {accent["dark"]};
    border-color: {accent["border"]};
    min-height: 0;
    padding: 0;
}}

#toolbarActive:hover {{
    background: {accent["hover_active"]};
}}

#toolbarViewToggle {{
    min-height: 0;
    padding: 0;
}}

#librarySortButton {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 6px;
    color: {theme["text"]};
    font-size: 13px;
    font-weight: 600;
    padding: 0 10px;
}}

#librarySortButton:hover {{
    background: {button_hover_bg};
    border-color: {accent["border"]};
}}

#librarySortButton:checked {{
    background: {theme["control_bg"]};
    border-color: {accent["border"]};
    color: {theme["text"]};
}}

#librarySortButton:pressed {{
    background: {theme["control_bg"]};
    color: {theme["text"]};
}}

#librarySortMenu {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    padding: 5px;
}}

#librarySortMenu::item {{
    color: {theme["text"]};
    padding: 7px 12px;
}}

#librarySortMenu::item:selected,
#librarySortMenu::item:checked {{
    background: {accent["soft"]};
    color: {accent["text"]};
}}

#librarySortMenu::item:disabled {{
    color: {theme["disabled_text"]};
}}

#librarySortMenu::separator {{
    height: 1px;
    background: {theme["border"]};
    margin: 5px 4px;
}}

#fullscreenExitButton {{
    background: {theme["control_bg"]};
    border: 1px solid {accent["border"]};
    color: {theme["text"]};
    font-size: 13px;
    font-weight: 700;
    min-height: 34px;
    padding: 0 10px;
}}

#fullscreenExitButton:hover {{
    background: {accent["soft"]};
    border-color: {accent["main"]};
    color: {accent["dark"]};
}}

#gameScroll {{
    border: none;
    background: {theme["content_bg"]};
}}

#gameScroll QWidget {{
    background: {theme["content_bg"]};
}}

#gameCard {{
    background: {theme["card_bg"]};
    border: {card_border_thickness}px solid {accent["border"] if card_border_thickness else "transparent"};
    border-radius: {card_corner_radius}px;
}}

#cover {{
    background: {theme["cover_bg"]};
    border: 2px solid {cover_border_color};
    border-radius: {cover_corner_radius}px;
    color: {theme["text_muted"]};
}}

#cover[placeholder="true"] {{
    background: {placeholder_cover_bg};
    border-color: {cover_border_color};
    color: {accent["text"]};
}}

#cover[placeholder="true"][selected="true"] {{
    border-color: #ffffff;
}}

#cover[placeholder="false"][selected="true"] {{
    border-color: #ffffff;
}}

#gameTitle {{
    color: {theme["text_strong"]};
    font-size: 15px;
    font-weight: 700;
}}

#gameRating {{
    color: #f5b301;
    font-size: 12px;
    font-weight: 700;
}}

#gameList {{
    background: {theme["panel_bg"]};
    alternate-background-color: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
    gridline-color: {theme["gridline"]};
    color: {theme["text"]};
    selection-background-color: {accent["soft"]};
    selection-color: {theme["selection_text"]};
}}

#gameList QWidget {{
    background: {theme["panel_bg"]};
    color: {theme["text"]};
}}

#gameList::item {{
    min-height: 30px;
    padding: 0px;
}}

#gameList::item:selected {{
    background: {accent["soft"]};
    color: {theme["selection_text"]};
}}

#completionStatusTotal {{
    color: {theme["text_muted"]};
    font-size: 11px;
    font-weight: 500;
}}

#completionStatusTable {{
    background: {theme["panel_bg"]};
    alternate-background-color: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 8px;
    color: {theme["text"]};
    selection-background-color: {accent["soft"]};
    selection-color: {theme["selection_text"]};
}}

#completionStatusTable QWidget {{
    background: {theme["panel_bg"]};
    color: {theme["text"]};
}}

#completionStatusTable::viewport {{
    background: {theme["panel_bg"]};
    border-radius: 7px;
}}

#completionStatusTable QHeaderView::section {{
    background: {theme["control_bg"]};
    color: {theme["text_muted"]};
    border: none;
    border-bottom: 1px solid {theme["border"]};
    font-size: 10px;
    font-weight: 700;
    padding: 5px 4px;
}}

#completionStatusTable::item {{
    background: {theme["panel_bg"]};
    border-bottom: 1px solid {theme["border"]};
    padding: 3px 4px;
}}

#completionStatusTable::item:selected {{
    background: {accent["soft"]};
    color: {theme["selection_text"]};
}}

QHeaderView::section {{
    background: {theme["control_bg"]};
    color: {theme["text"]};
    border: 1px solid {theme["border"]};
    padding: 6px;
}}

QTableCornerButton::section {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["border"]};
}}

QSlider::groove:horizontal {{
    background: {theme["control_border"]};
    border-radius: 3px;
    height: 6px;
}}

QSlider::sub-page:horizontal {{
    background: {accent["main"]};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: {accent["main"]};
    border: 2px solid {theme["panel_bg"]};
    border-radius: 8px;
    width: 16px;
    height: 16px;
    margin: -6px 0;
}}

QSlider::handle:horizontal:hover {{
    background: {accent["dark"]};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 4px 3px 4px 3px;
}}

QScrollBar::handle:vertical {{
    background: {accent["main"]};
    border: none;
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {accent["dark"]};
}}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
    border: none;
    height: 0;
}}

QScrollBar:horizontal {{
    height: 0;
    background: transparent;
}}

#detailsPanel {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

#detailsTitle {{
    color: {theme["text"]};
    font-size: 15px;
    font-weight: 800;
}}

#detailsMeta {{
    color: {theme["text_meta"]};
    font-size: 12px;
}}

#detailsRating {{
    font-size: 12px;
    font-weight: 800;
}}

#detailsPath {{
    color: {theme["text_muted"]};
    font-size: 12px;
}}

#detailsCollapseButton {{
    background: {theme["control_bg"]};
    border: 1px solid {accent["border"]};
    border-radius: 7px;
    color: {accent["main"]};
    font-size: 11px;
    font-weight: 800;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    padding: 0;
}}

#detailsCollapseButton:hover {{
    background: {accent["soft"]};
    border-color: {accent["main"]};
    color: {accent["dark"]};
}}

#detailsActionButton {{
    background: {theme["control_bg"]};
    border: 1px solid {accent["border"]};
    border-radius: 8px;
    color: {theme["text"]};
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0;
}}

#detailsActionButton:hover {{
    background: {accent["soft"]};
    border-color: {accent["main"]};
}}

#detailsActionButton:disabled {{
    background: {theme["disabled_bg"]};
    border-color: {theme["border"]};
    color: {theme["disabled_text"]};
}}

#playtimeActionButton {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 7px;
    color: {theme["text"]};
    min-height: 30px;
    padding: 3px 11px;
    spacing: 7px;
}}

#playtimeActionButton:hover {{
    background: {accent["soft"]};
    border-color: {accent["main"]};
    color: {theme["text"]};
}}

#playtimeActionButton:pressed {{
    background: {accent["hover_active"]};
    border-color: {accent["main"]};
}}

#segmentedControl {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 7px;
}}

#segmentButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    color: {theme["text_meta"]};
    font-size: 12px;
    font-weight: 700;
    min-height: 24px;
    padding: 2px 10px;
}}

#segmentButton:hover {{
    background: {accent["soft"]};
    color: {theme["text"]};
}}

#segmentButton:checked {{
    background: {accent["main"]};
    border-color: {accent["main"]};
    color: #ffffff;
}}

#playtimeCard {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

#backupPageCard {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 9px;
}}

#backupCardTitle {{
    color: {theme["text"]};
    font-size: 17px;
    font-weight: 700;
}}

#backupSectionTitle {{
    color: {theme["text"]};
    font-size: 14px;
    font-weight: 650;
}}

#backupEyebrow,
#backupDataLabel {{
    color: {theme["text_muted"]};
    font-size: 12px;
}}

#backupActionTitle {{
    color: {theme["text"]};
    font-size: 15px;
    font-weight: 650;
}}

#backupActionDescription {{
    color: {theme["text_meta"]};
    font-size: 12px;
}}

#backupDataValue {{
    color: {theme["text"]};
    font-size: 12px;
}}

#backupIntegrityValue[state="ok"] {{
    color: #4ade80;
    font-size: 12px;
    font-weight: 650;
}}

#backupIntegrityValue[state="error"] {{
    color: #f87171;
    font-size: 12px;
    font-weight: 650;
}}

#backupDivider {{
    background: {theme["border"]};
    border: none;
}}

#backupViewAllButton {{
    background: transparent;
    border: none;
    color: {theme["text_muted"]};
    padding: 3px 6px;
}}

#backupViewAllButton:hover {{
    color: {accent["main"]};
}}

#backupActivityTable {{
    background: transparent;
    alternate-background-color: transparent;
    border: none;
    color: {theme["text"]};
    gridline-color: {theme["border"]};
    selection-background-color: {accent["soft"]};
    selection-color: {theme["selection_text"]};
}}

#backupActivityTable QWidget {{
    background: transparent;
    color: {theme["text"]};
}}

#backupActivityTable QHeaderView::section {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {theme["border"]};
    color: {theme["text_muted"]};
    font-size: 10px;
    font-weight: 700;
    padding: 5px 6px;
}}

#backupActivityTable::item {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {theme["border"]};
    padding: 4px 6px;
}}

#playtimeValue {{
    color: {theme["text"]};
    font-size: 18px;
    font-weight: 800;
}}

#playtimeIcon {{
    min-width: 22px;
}}

#trackingStatus {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

#trackingDot {{
    color: {theme["disabled_text"]};
    font-size: 13px;
    font-weight: 800;
}}

#trackingDot[active="true"] {{
    color: #22c55e;
}}

#trackingText {{
    color: {theme["text_meta"]};
    font-size: 12px;
    font-weight: 700;
}}

#trackingStateCard {{
    background: #14212f;
    border: 1px solid #344155;
    border-radius: 8px;
}}

#trackingStateStatusLabel {{
    color: #e7edf5;
    font-size: 13px;
    font-weight: 500;
}}

#trackingStateBadge {{
    border-radius: 10px;
    padding: 3px 6px;
    font-size: 9px;
    font-weight: 700;
}}

#trackingStateBadge[state="not_running"] {{
    background: #263548;
    color: #a3b1c2;
}}

#trackingStateBadge[state="active"] {{
    background: #123b31;
    color: #4ade80;
}}

#trackingStateBadge[state="idle"] {{
    background: #40311f;
    color: #fbbf24;
}}

#trackingStatePrimary {{
    color: #f4f7fb;
    font-size: 25px;
    font-weight: 800;
}}

#trackingStatePrimary[state="not_running"] {{
    color: #a3b1c2;
}}

#trackingStateDescription {{
    font-size: 11px;
}}

#trackingStateDescription[state="not_running"] {{
    color: #94a3b8;
}}

#trackingStateDescription[state="active"] {{
    color: #4ade80;
}}

#trackingStateDescription[state="idle"] {{
    color: #fbbf24;
}}

#trackingStateDivider {{
    background: #344155;
    max-height: 1px;
}}

#trackingStateFooter {{
    color: #94a3b8;
    font-size: 9px;
}}

#mainHeaderTitle {{
    color: {theme["text"]};
    font-size: 22px;
    font-weight: 800;
}}

#mainHeaderSubtitle {{
    color: {theme["text_muted"]};
    font-size: 13px;
}}

#recentActivityLog {{
    color: {theme["text_muted"]};
    font-size: 11px;
}}

#emptyState {{
    background: transparent;
}}

#emptyTitle {{
    color: {theme["text"]};
    font-size: 22px;
    font-weight: 800;
}}

#emptyDescription {{
    color: {theme["text_muted"]};
    font-size: 15px;
}}

#settingsNote {{
    color: {theme["text_muted"]};
    font-size: 13px;
}}

#settingsAboutTitle {{
    color: {theme["text"]};
    font-size: 18px;
    font-weight: 800;
}}

#detailHeroTitle {{
    color: {theme["text"]};
    font-size: 24px;
    font-weight: 800;
}}

#detailStars {{
    color: {theme["disabled_text"]};
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 1px;
}}

#detailStars[rated="true"] {{
    color: #f5b301;
}}

#detailHeaderDescription {{
    color: {theme["text_meta"]};
    font-size: 14px;
    line-height: 1.35;
}}

#detailCover {{
    background: {theme["cover_bg"]};
    border: none;
    border-radius: 6px;
    color: {theme["text_muted"]};
    font-size: 16px;
    font-weight: 800;
}}

#playtimeCover {{
    background: transparent;
    border: none;
    border-radius: 6px;
}}

#playtimeCover[missingCover="true"] {{
    background: rgba(125, 137, 153, 0.30);
    border: 1px solid rgba(175, 187, 201, 0.24);
    color: rgba(235, 240, 246, 0.90);
}}

#detailBodyText {{
    color: {theme["text_meta"]};
    font-size: 14px;
}}

#detailTabPage {{
    background: {theme["panel_bg"]};
}}

#detailValue {{
    color: {theme["text"]};
    font-size: 14px;
    font-weight: 600;
}}

#detailFieldLabel {{
    color: {theme["text_muted"]};
    font-size: 13px;
    font-weight: 500;
}}

#detailColumnDivider {{
    color: {theme["border"]};
}}

#detailSectionTitle {{
    color: {theme["text"]};
    font-size: 15px;
    font-weight: 800;
}}

#detailNotes {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
    color: {theme["text"]};
    padding: 10px;
}}
"""


STYLE = build_stylesheet()
