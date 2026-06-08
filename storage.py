import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from models import DEFAULT_GAME_STATUS, DEFAULT_GAMES, GAME_STATUS_OPTIONS, Game


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
LIBRARY_FILE = DATA_DIR / "games.json"
ARCHIVE_FILE = DATA_DIR / "archived_games.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
COVERS_DIR = DATA_DIR / "covers"
BACKUP_FILES = {
    "archived_games.json": ARCHIVE_FILE,
    "settings.json": SETTINGS_FILE,
}

DEFAULT_SETTINGS = {
    "theme": "System",
    "accent_color": "Blue",
    "cover_size": "Medium",
    "card_column_spacing": 26,
    "card_row_spacing": 34,
    "show_card_titles": True,
    "card_border_thickness": 0,
    "show_animations": True,
    "smooth_scrolling": False,
    "category_sort_mode": "Alphabetical A-Z",
    "hidden_categories": [],
}


def load_games() -> list[Game]:
    if not LIBRARY_FILE.exists():
        save_games(DEFAULT_GAMES)
        return DEFAULT_GAMES.copy()

    with LIBRARY_FILE.open("r", encoding="utf-8") as file:
        raw_games = json.load(file)

    return [game_from_dict(item) for item in raw_games]


def game_from_dict(item: dict) -> Game:
    return Game(
        title=item.get("title", "Untitled Game"),
        category=item.get("category", "Uncategorized"),
        executable=item.get("executable", ""),
        cover=item.get("cover", ""),
        last_played=item.get("last_played", ""),
        favorite=item.get("favorite", False),
        launch_args=item.get("launch_args", ""),
        run_as_admin=item.get("run_as_admin", False),
        total_play_seconds=item.get("total_play_seconds", 0),
        launch_count=item.get("launch_count", 0),
        play_sessions=item.get("play_sessions", []),
        developer=item.get("developer", ""),
        publisher=item.get("publisher", ""),
        release_date=item.get("release_date", ""),
        source=item.get("source", "Local"),
        description=item.get("description", ""),
        notes=item.get("notes", ""),
        status=item.get("status", DEFAULT_GAME_STATUS)
        if item.get("status", DEFAULT_GAME_STATUS) in GAME_STATUS_OPTIONS
        else DEFAULT_GAME_STATUS,
    )


def save_games(games: list[Game]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with LIBRARY_FILE.open("w", encoding="utf-8") as file:
        json.dump([asdict(game) for game in games], file, indent=2)


def normalized_executable_key(executable: str) -> str:
    return str(Path(executable)).replace("\\", "/").casefold() if executable else ""


def normalized_title_key(title: str) -> str:
    return " ".join(title.split()).casefold()


def archived_game_matches(game: Game, archived_game: dict) -> bool:
    game_executable = normalized_executable_key(game.executable)
    archived_executable = normalized_executable_key(archived_game.get("executable", ""))
    if game_executable and archived_executable and game_executable == archived_executable:
        return True

    return normalized_title_key(game.title) == normalized_title_key(archived_game.get("title", ""))


def game_dict_matches(left: dict, right: dict) -> bool:
    left_executable = normalized_executable_key(left.get("executable", ""))
    right_executable = normalized_executable_key(right.get("executable", ""))
    if left_executable and right_executable and left_executable == right_executable:
        return True

    return normalized_title_key(left.get("title", "")) == normalized_title_key(right.get("title", ""))


def merge_sessions(current_sessions: list[dict] | None, incoming_sessions: list[dict] | None) -> list[dict]:
    merged: list[dict] = []
    seen: set[tuple] = set()
    for session in [*(current_sessions or []), *(incoming_sessions or [])]:
        key = (
            session.get("started_at", ""),
            session.get("ended_at", ""),
            int(session.get("duration_seconds", 0)),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(session)

    return sorted(
        merged,
        key=lambda session: session.get("ended_at") or session.get("started_at", ""),
    )


def newest_timestamp(current_value: str, incoming_value: str) -> str:
    if not current_value:
        return incoming_value
    if not incoming_value:
        return current_value
    return max(current_value, incoming_value)


def merge_game_dict(current: dict, incoming: dict) -> dict:
    merged = current.copy()
    sessions = merge_sessions(current.get("play_sessions", []), incoming.get("play_sessions", []))
    session_total = sum(int(session.get("duration_seconds", 0)) for session in sessions)

    merged["play_sessions"] = sessions
    merged["total_play_seconds"] = max(
        int(current.get("total_play_seconds", 0)),
        int(incoming.get("total_play_seconds", 0)),
        session_total,
    )
    merged["launch_count"] = max(
        int(current.get("launch_count", 0)),
        int(incoming.get("launch_count", 0)),
        len(sessions),
    )
    merged["last_played"] = newest_timestamp(
        current.get("last_played", ""),
        incoming.get("last_played", ""),
    )

    if not merged.get("cover") and incoming.get("cover"):
        merged["cover"] = incoming["cover"]
    if not merged.get("developer") and incoming.get("developer"):
        merged["developer"] = incoming["developer"]
    if not merged.get("publisher") and incoming.get("publisher"):
        merged["publisher"] = incoming["publisher"]
    if not merged.get("release_date") and incoming.get("release_date"):
        merged["release_date"] = incoming["release_date"]
    if not merged.get("source") and incoming.get("source"):
        merged["source"] = incoming["source"]
    if not merged.get("description") and incoming.get("description"):
        merged["description"] = incoming["description"]
    if not merged.get("notes") and incoming.get("notes"):
        merged["notes"] = incoming["notes"]
    incoming_status = incoming.get("status", DEFAULT_GAME_STATUS)
    if incoming_status in {"On Hold", "Dropped"}:
        merged["status"] = incoming_status
    elif merged.get("status", DEFAULT_GAME_STATUS) == DEFAULT_GAME_STATUS:
        if incoming_status in GAME_STATUS_OPTIONS:
            merged["status"] = incoming_status

    return merged


def load_archived_games() -> list[dict]:
    if not ARCHIVE_FILE.exists():
        return []

    with ARCHIVE_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_archived_game_records(active_games: list[Game] | None = None) -> list[Game]:
    active_games = active_games or []
    archived_records: list[Game] = []
    for archived_game in load_archived_games():
        if any(archived_game_matches(active_game, archived_game) for active_game in active_games):
            continue
        archived_records.append(game_from_dict(archived_game))
    return archived_records


def save_archived_games(games: list[dict]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with ARCHIVE_FILE.open("w", encoding="utf-8") as file:
        json.dump(games, file, indent=2)


def archive_removed_game(game: Game) -> None:
    archived_games = load_archived_games()
    archived_entry = asdict(game)
    archived_entry["removed_at"] = datetime.now().isoformat(timespec="seconds")

    for index, existing_game in enumerate(archived_games):
        if archived_game_matches(game, existing_game):
            archived_games[index] = archived_entry
            save_archived_games(archived_games)
            return

    archived_games.append(archived_entry)
    save_archived_games(archived_games)


def restore_archived_game_data(game: Game) -> bool:
    for archived_game in load_archived_games():
        if not archived_game_matches(game, archived_game):
            continue

        game.last_played = archived_game.get("last_played", game.last_played)
        game.total_play_seconds = archived_game.get("total_play_seconds", game.total_play_seconds)
        game.launch_count = archived_game.get("launch_count", game.launch_count)
        game.play_sessions = archived_game.get("play_sessions", game.play_sessions or [])
        game.notes = archived_game.get("notes", game.notes)
        archived_status = archived_game.get("status", game.status)
        if archived_status in GAME_STATUS_OPTIONS:
            game.status = archived_status
        return True

    return False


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


def cover_backup_name(index: int, cover_path: Path) -> str:
    suffix = cover_path.suffix if cover_path.suffix else ".img"
    return f"covers/cover_{index:04d}{suffix}"


def export_backup(destination: Path) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as backup:
        if LIBRARY_FILE.exists():
            with LIBRARY_FILE.open("r", encoding="utf-8") as file:
                games_data = json.load(file)

            for index, game in enumerate(games_data):
                cover = game.get("cover", "")
                cover_path = Path(cover)
                if cover and cover_path.exists() and cover_path.is_file():
                    archive_name = cover_backup_name(index, cover_path)
                    backup.write(cover_path, archive_name)
                    game["cover"] = archive_name

            backup.writestr("games.json", json.dumps(games_data, indent=2))

        for archive_name, source_path in BACKUP_FILES.items():
            if source_path.exists():
                backup.write(source_path, archive_name)


def backup_games_with_restored_covers(backup: ZipFile, names: set[str]) -> list[dict]:
    games_data = json.loads(backup.read("games.json").decode("utf-8"))
    for game in games_data:
        cover = game.get("cover", "")
        if cover.startswith("covers/") and cover in names:
            cover_name = Path(cover).name
            restored_cover = COVERS_DIR / cover_name
            restored_cover.write_bytes(backup.read(cover))
            game["cover"] = str(restored_cover)
    return games_data


def merge_game_collections(current_games: list[dict], incoming_games: list[dict]) -> list[dict]:
    merged_games = [game.copy() for game in current_games]
    for incoming_game in incoming_games:
        for index, current_game in enumerate(merged_games):
            if game_dict_matches(current_game, incoming_game):
                merged_games[index] = merge_game_dict(current_game, incoming_game)
                break
        else:
            merged_games.append(incoming_game)
    return merged_games


def import_backup(source: Path, merge: bool = False) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    COVERS_DIR.mkdir(exist_ok=True)
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            if "games.json" in names:
                games_data = backup_games_with_restored_covers(backup, names)
                if merge and LIBRARY_FILE.exists():
                    with LIBRARY_FILE.open("r", encoding="utf-8") as file:
                        current_games = json.load(file)
                    games_data = merge_game_collections(current_games, games_data)

                with LIBRARY_FILE.open("w", encoding="utf-8") as file:
                    json.dump(games_data, file, indent=2)

            if "settings.json" in names and not merge:
                SETTINGS_FILE.write_bytes(backup.read("settings.json"))

            if "archived_games.json" in names:
                incoming_archived_games = json.loads(backup.read("archived_games.json").decode("utf-8"))
                if merge and ARCHIVE_FILE.exists():
                    with ARCHIVE_FILE.open("r", encoding="utf-8") as file:
                        current_archived_games = json.load(file)
                    incoming_archived_games = merge_game_collections(
                        current_archived_games,
                        incoming_archived_games,
                    )
                with ARCHIVE_FILE.open("w", encoding="utf-8") as file:
                    json.dump(incoming_archived_games, file, indent=2)
    except BadZipFile as error:
        raise ValueError("Selected file is not a valid backup zip.") from error
