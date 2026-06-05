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


def build_stylesheet(settings: dict | None = None) -> str:
    accent = accent_tokens(settings)

    return f"""
QMainWindow {{
    background: #f7f8fb;
}}

#sidebar {{
    background: #f9fafc;
    border-right: 1px solid #dde1e7;
}}

#sectionLabel {{
    color: #162033;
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
#navCount {{
    color: #182234;
    font-size: 15px;
}}

#navActive #navText,
#navActive #navCount {{
    color: white;
}}

#separator {{
    color: #e2e5ea;
    margin: 14px 0;
}}

QLineEdit,
QComboBox,
QPushButton {{
    background: white;
    border: 1px solid #cfd5de;
    border-radius: 6px;
    color: #172033;
    font-size: 15px;
    min-height: 40px;
    padding: 0 14px;
}}

QPushButton {{
    icon-size: 18px;
}}

QPushButton:hover {{
    background: {accent["hover"]};
    color: {accent["text"]};
}}

QPushButton:pressed {{
    background: {accent["hover_active"]};
    border-color: {accent["dark"]};
}}

QPushButton:disabled {{
    background: #eef1f5;
    border-color: #d6dbe4;
    color: #8b96a6;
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
    background: transparent;
}}

#gameCard {{
    background: transparent;
    border: 2px solid transparent;
    border-radius: 8px;
    padding: 4px;
}}

#gameCard[selected="true"] {{
    background: {accent["selected"]};
    border-color: {accent["main"]};
}}

#cover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #263a59, stop:1 #d6a333);
    border: 1px solid #d6dbe4;
    border-radius: 6px;
    color: white;
    font-size: 24px;
    font-weight: 800;
}}

#gameTitle {{
    color: #101722;
    font-size: 15px;
    font-weight: 700;
}}

#gameList {{
    background: white;
    border: 1px solid #dce1e8;
    border-radius: 6px;
    gridline-color: #eef1f5;
    selection-background-color: {accent["soft"]};
    selection-color: #172033;
}}

#gameList::item {{
    min-height: 34px;
    padding: 6px;
}}

#detailsPanel {{
    background: #ffffff;
    border: 1px solid #dce1e8;
    border-radius: 6px;
}}

#detailsTitle {{
    color: #172033;
    font-size: 16px;
    font-weight: 800;
}}

#detailsMeta {{
    color: #475467;
    font-size: 13px;
}}

#detailsPath {{
    color: #667085;
    font-size: 12px;
}}

#emptyState {{
    background: transparent;
}}

#emptyTitle {{
    color: #172033;
    font-size: 22px;
    font-weight: 800;
}}

#emptyDescription {{
    color: #667085;
    font-size: 15px;
}}

#settingsNote {{
    color: #667085;
    font-size: 13px;
}}

#settingsAboutTitle {{
    color: #172033;
    font-size: 18px;
    font-weight: 800;
}}
"""


STYLE = build_stylesheet()
