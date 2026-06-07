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

    return f"""
QMainWindow {{
    background: {theme["app_bg"]};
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
QComboBox,
QPushButton {{
    background: {theme["control_bg"]};
    border: 1px solid {theme["control_border"]};
    border-radius: 6px;
    color: {theme["text"]};
    font-size: 15px;
    min-height: 40px;
    padding: 0 14px;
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

#toolbarActive {{
    background: {accent["soft"]};
    color: {accent["dark"]};
    border-color: {accent["border"]};
}}

#toolbarActive:hover {{
    background: {accent["hover_active"]};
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
    border: 2px solid transparent;
    border-radius: 8px;
}}

#gameCard[selected="true"] {{
    background: {accent["selected"]};
    border-color: {accent["main"]};
}}

#cover {{
    background: {theme["cover_bg"]};
    border: 2px solid {accent["border"]};
    border-radius: 6px;
    color: {theme["text_muted"]};
}}

#cover[placeholder="true"] {{
    background: {accent["soft"]};
    border-color: {accent["border"]};
    color: {accent["text"]};
}}

#cover[placeholder="true"][selected="true"] {{
    background: {accent["hover_active"]};
    border-color: {accent["main"]};
    color: {accent["dark"]};
}}

#cover[placeholder="false"][selected="true"] {{
    border-color: {accent["main"]};
}}

#gameTitle {{
    color: {theme["text_strong"]};
    font-size: 15px;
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
    min-height: 34px;
    padding: 6px;
}}

#gameList::item:selected {{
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

#detailsPanel {{
    background: {theme["panel_bg"]};
    border: 1px solid {theme["border"]};
    border-radius: 6px;
}}

#detailsTitle {{
    color: {theme["text"]};
    font-size: 16px;
    font-weight: 800;
}}

#detailsMeta {{
    color: {theme["text_meta"]};
    font-size: 13px;
}}

#detailsPath {{
    color: {theme["text_muted"]};
    font-size: 12px;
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
"""


STYLE = build_stylesheet()
