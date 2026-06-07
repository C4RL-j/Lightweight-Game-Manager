import json
from dataclasses import asdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from models import DEFAULT_GAMES, Game


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
LIBRARY_FILE = DATA_DIR / "games.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
BACKUP_FILES = {
    "games.json": LIBRARY_FILE,
    "settings.json": SETTINGS_FILE,
}

DEFAULT_SETTINGS = {
    "theme": "System",
    "accent_color": "Blue",
    "cover_size": "Medium",
    "show_animations": True,
    "hidden_categories": [],
}


def load_games() -> list[Game]:
    if not LIBRARY_FILE.exists():
        save_games(DEFAULT_GAMES)
        return DEFAULT_GAMES.copy()

    with LIBRARY_FILE.open("r", encoding="utf-8") as file:
        raw_games = json.load(file)

    return [
        Game(
            title=item.get("title", "Untitled Game"),
            category=item.get("category", "Uncategorized"),
            executable=item.get("executable", ""),
            cover=item.get("cover", ""),
            last_played=item.get("last_played", ""),
            favorite=item.get("favorite", False),
            launch_args=item.get("launch_args", ""),
            run_as_admin=item.get("run_as_admin", False),
        )
        for item in raw_games
    ]


def save_games(games: list[Game]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with LIBRARY_FILE.open("w", encoding="utf-8") as file:
        json.dump([asdict(game) for game in games], file, indent=2)


def load_settings() -> dict:
    if not SETTINGS_FILE.exists():
        save_settings(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS.copy()

    with SETTINGS_FILE.open("r", encoding="utf-8") as file:
        saved_settings = json.load(file)

    return DEFAULT_SETTINGS | saved_settings


def save_settings(settings: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with SETTINGS_FILE.open("w", encoding="utf-8") as file:
        json.dump(DEFAULT_SETTINGS | settings, file, indent=2)


def export_backup(destination: Path) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as backup:
        for archive_name, source_path in BACKUP_FILES.items():
            if source_path.exists():
                backup.write(source_path, archive_name)


def import_backup(source: Path) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            for archive_name, destination_path in BACKUP_FILES.items():
                if archive_name in names:
                    destination_path.write_bytes(backup.read(archive_name))
    except BadZipFile as error:
        raise ValueError("Selected file is not a valid backup zip.") from error
