import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from models import DEFAULT_GAME_STATUS, DEFAULT_GAMES, GAME_STATUS_OPTIONS, Game


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
LIBRARY_FILE = DATA_DIR / "games.json"
ARCHIVE_FILE = DATA_DIR / "archived_games.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
BACKUP_HISTORY_FILE = DATA_DIR / "backup_history.json"
TRACKING_CHECKPOINT_FILE = DATA_DIR / "tracking_checkpoint.json"
COVERS_DIR = DATA_DIR / "covers"
ICONS_DIR = DATA_DIR / "icons"
BACKUPS_DIR = DATA_DIR / "backups"
BACKUP_FILES = {
    "archived_games.json": ARCHIVE_FILE,
    "settings.json": SETTINGS_FILE,
}
BACKUP_MANIFEST_FILE = "backup_manifest.json"

DEFAULT_SETTINGS = {
    "theme": "System",
    "accent_color": "Blue",
    "cover_size": "Medium",
    "card_column_spacing": 26,
    "card_row_spacing": 34,
    "show_card_titles": True,
    "show_card_ratings": False,
    "rounded_card_corners": True,
    "show_playtime_rating": True,
    "show_cover_border": True,
    "card_border_thickness": 0,
    "show_animations": True,
    "animate_activity_log": True,
    "show_card_hover_scale": True,
    "show_card_hover_outline": True,
    "smooth_scrolling": False,
    "window_mode": "Windowed",
    "category_sort_mode": "Alphabetical A-Z",
    "hidden_categories": [],
    "last_backup_at": "",
    "last_backup_path": "",
    "last_backup_size": 0,
}


def load_games() -> list[Game]:
    if not LIBRARY_FILE.exists():
        save_games(DEFAULT_GAMES)
        return DEFAULT_GAMES.copy()

    with LIBRARY_FILE.open("r", encoding="utf-8") as file:
        raw_games = json.load(file)

    changed = ensure_game_ids(raw_games)
    games = [game_from_dict(item) for item in raw_games]
    for game in games:
        changed = ensure_game_icon(game) or changed
    if changed:
        save_games(games)
    return games


def game_from_dict(item: dict) -> Game:
    game_id = item.get("game_id") or uuid4().hex
    return Game(
        title=item.get("title", "Untitled Game"),
        category=item.get("category", "Uncategorized"),
        executable=item.get("executable", ""),
        game_id=game_id,
        cover=item.get("cover", ""),
        icon_path=item.get("icon_path", ""),
        icon_source=item.get("icon_source", ""),
        save_folder=item.get("save_folder", ""),
        last_played=item.get("last_played", ""),
        favorite=item.get("favorite", False),
        launch_args=item.get("launch_args", ""),
        run_as_admin=item.get("run_as_admin", False),
        track_restarts=item.get("track_restarts", False),
        restart_grace_seconds=item.get("restart_grace_seconds", 10),
        total_play_seconds=item.get("total_play_seconds", 0),
        active_play_seconds=item.get("active_play_seconds", 0),
        idle_play_seconds=item.get("idle_play_seconds", 0),
        launch_count=item.get("launch_count", 0),
        play_sessions=item.get("play_sessions", []),
        developer=item.get("developer", ""),
        publisher=item.get("publisher", ""),
        release_date=item.get("release_date", ""),
        source=item.get("source", "Local"),
        description=item.get("description", ""),
        rating=float(item.get("rating", 0) or 0),
        notes=item.get("notes", ""),
        status=item.get("status", DEFAULT_GAME_STATUS)
        if item.get("status", DEFAULT_GAME_STATUS) in GAME_STATUS_OPTIONS
        else DEFAULT_GAME_STATUS,
    )


def save_games(games: list[Game]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    for game in games:
        ensure_game_icon(game)
    games_data = [asdict(game) for game in games]
    ensure_game_ids(games_data)
    with LIBRARY_FILE.open("w", encoding="utf-8") as file:
        json.dump(games_data, file, indent=2)


def ensure_game_icon(game: Game) -> bool:
    """Cache the executable icon so it survives uninstall or archive."""
    executable = Path(game.executable) if game.executable else None
    if executable is None or not executable.is_file():
        return False

    icon_path = ICONS_DIR / f"{game.game_id}.png"
    if (
        game.icon_path == str(icon_path)
        and game.icon_source == str(executable)
        and icon_path.is_file()
    ):
        return False

    try:
        from PySide6.QtCore import QFileInfo
        from PySide6.QtWidgets import QFileIconProvider

        icon = QFileIconProvider().icon(QFileInfo(str(executable)))
        pixmap = icon.pixmap(64, 64)
        if pixmap.isNull():
            return False
        ICONS_DIR.mkdir(parents=True, exist_ok=True)
        if not pixmap.save(str(icon_path), "PNG"):
            return False
        game.icon_path = str(icon_path)
        game.icon_source = str(executable)
        return True
    except (ImportError, OSError, RuntimeError):
        return False


def ensure_game_ids(games: list[dict]) -> bool:
    changed = False
    for game in games:
        if not game.get("game_id"):
            game["game_id"] = uuid4().hex
            changed = True
    return changed


def normalized_executable_key(executable: str) -> str:
    return str(Path(executable)).replace("\\", "/").casefold() if executable else ""


def normalized_title_key(title: str) -> str:
    return " ".join(title.split()).casefold()


def archived_game_matches(game: Game, archived_game: dict) -> bool:
    if game.game_id and archived_game.get("game_id") == game.game_id:
        return True

    game_executable = normalized_executable_key(game.executable)
    archived_executable = normalized_executable_key(archived_game.get("executable", ""))
    if game_executable and archived_executable and game_executable == archived_executable:
        return True

    return normalized_title_key(game.title) == normalized_title_key(archived_game.get("title", ""))


def game_dict_matches(left: dict, right: dict) -> bool:
    left_id = left.get("game_id", "")
    right_id = right.get("game_id", "")
    if left_id and right_id and left_id == right_id:
        return True

    left_executable = normalized_executable_key(left.get("executable", ""))
    right_executable = normalized_executable_key(right.get("executable", ""))
    if left_executable and right_executable and left_executable == right_executable:
        return True

    return normalized_title_key(left.get("title", "")) == normalized_title_key(right.get("title", ""))


def merge_sessions(current_sessions: list[dict] | None, incoming_sessions: list[dict] | None) -> list[dict]:
    merged: list[dict] = []
    seen: dict[tuple, int] = {}
    for session in [*(current_sessions or []), *(incoming_sessions or [])]:
        key = (
            session.get("started_at", ""),
            session.get("ended_at", ""),
            int(session.get("duration_seconds", 0)),
        )
        if key in seen:
            index = seen[key]
            if session.get("activity_tracking") == "foreground" and merged[index].get("activity_tracking") != "foreground":
                merged[index] = session
            continue
        seen[key] = len(merged)
        merged.append(session)

    return sorted(
        merged,
        key=lambda session: session.get("ended_at") or session.get("started_at", ""),
    )


def merge_sessions_with_stats(
    current_sessions: list[dict] | None,
    incoming_sessions: list[dict] | None,
) -> tuple[list[dict], dict]:
    merged: list[dict] = []
    seen: dict[tuple, int] = {}
    incoming_added = 0
    incoming_duplicates = 0

    for session in current_sessions or []:
        key = (
            session.get("started_at", ""),
            session.get("ended_at", ""),
            int(session.get("duration_seconds", 0)),
        )
        if key in seen:
            index = seen[key]
            if session.get("activity_tracking") == "foreground" and merged[index].get("activity_tracking") != "foreground":
                merged[index] = session
            continue
        seen[key] = len(merged)
        merged.append(session)

    for session in incoming_sessions or []:
        key = (
            session.get("started_at", ""),
            session.get("ended_at", ""),
            int(session.get("duration_seconds", 0)),
        )
        if key in seen:
            index = seen[key]
            if session.get("activity_tracking") == "foreground" and merged[index].get("activity_tracking") != "foreground":
                merged[index] = session
            incoming_duplicates += 1
            continue
        seen[key] = len(merged)
        merged.append(session)
        incoming_added += 1

    return (
        sorted(
            merged,
            key=lambda session: session.get("ended_at") or session.get("started_at", ""),
        ),
        {
            "sessions_added": incoming_added,
            "sessions_skipped": incoming_duplicates,
        },
    )


def newest_timestamp(current_value: str, incoming_value: str) -> str:
    if not current_value:
        return incoming_value
    if not incoming_value:
        return current_value
    return max(current_value, incoming_value)


def merge_game_dict(current: dict, incoming: dict) -> dict:
    merged = current.copy()
    if not merged.get("game_id") and incoming.get("game_id"):
        merged["game_id"] = incoming["game_id"]
    sessions = merge_sessions(current.get("play_sessions", []), incoming.get("play_sessions", []))
    session_total = sum(int(session.get("duration_seconds", 0)) for session in sessions)

    merged["play_sessions"] = sessions
    merged["total_play_seconds"] = max(
        int(current.get("total_play_seconds", 0)),
        int(incoming.get("total_play_seconds", 0)),
        session_total,
    )
    for key in ("active_play_seconds", "idle_play_seconds"):
        session_key = "active_seconds" if key == "active_play_seconds" else "idle_seconds"
        session_total = sum(int(session.get(session_key, 0) or 0) for session in sessions)
        merged[key] = max(int(current.get(key, 0) or 0), int(incoming.get(key, 0) or 0), session_total)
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
    if not merged.get("icon_path") and incoming.get("icon_path"):
        merged["icon_path"] = incoming["icon_path"]
        merged["icon_source"] = incoming.get("icon_source", "")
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
    if not float(merged.get("rating", 0) or 0) and float(incoming.get("rating", 0) or 0):
        merged["rating"] = float(incoming.get("rating", 0) or 0)
    if not merged.get("notes") and incoming.get("notes"):
        merged["notes"] = incoming["notes"]
    incoming_status = incoming.get("status", DEFAULT_GAME_STATUS)
    if incoming_status == "Dropped":
        merged["status"] = incoming_status
    elif merged.get("status", DEFAULT_GAME_STATUS) == DEFAULT_GAME_STATUS:
        if incoming_status in GAME_STATUS_OPTIONS:
            merged["status"] = incoming_status

    return merged


def load_archived_games() -> list[dict]:
    if not ARCHIVE_FILE.exists():
        return []

    with ARCHIVE_FILE.open("r", encoding="utf-8") as file:
        archived_games = json.load(file)

    changed = ensure_game_ids(archived_games)
    for record in archived_games:
        game = game_from_dict(record)
        if ensure_game_icon(game):
            record["icon_path"] = game.icon_path
            record["icon_source"] = game.icon_source
            changed = True
    if changed:
        save_archived_games(archived_games)

    return archived_games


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
    ensure_game_ids(games)
    for record in games:
        game = game_from_dict(record)
        if ensure_game_icon(game):
            record["icon_path"] = game.icon_path
            record["icon_source"] = game.icon_source
    with ARCHIVE_FILE.open("w", encoding="utf-8") as file:
        json.dump(games, file, indent=2)


def archive_removed_game(game: Game) -> None:
    ensure_game_icon(game)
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

        game.game_id = archived_game.get("game_id", game.game_id)
        game.icon_path = archived_game.get("icon_path", game.icon_path)
        game.icon_source = archived_game.get("icon_source", game.icon_source)
        game.last_played = archived_game.get("last_played", game.last_played)
        game.total_play_seconds = archived_game.get("total_play_seconds", game.total_play_seconds)
        game.active_play_seconds = archived_game.get("active_play_seconds", game.active_play_seconds)
        game.idle_play_seconds = archived_game.get("idle_play_seconds", game.idle_play_seconds)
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


def load_backup_history() -> list[dict]:
    if not BACKUP_HISTORY_FILE.exists():
        return []

    try:
        with BACKUP_HISTORY_FILE.open("r", encoding="utf-8") as file:
            history = json.load(file)
    except (OSError, json.JSONDecodeError):
        return []

    return history if isinstance(history, list) else []


def add_backup_history(action: str, target: str = "", status: str = "Success", detail: str = "") -> None:
    DATA_DIR.mkdir(exist_ok=True)
    history = load_backup_history()
    history.insert(
        0,
        {
            "time": datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "target": target,
            "status": status,
            "detail": detail,
        },
    )
    with BACKUP_HISTORY_FILE.open("w", encoding="utf-8") as file:
        json.dump(history[:50], file, indent=2)


def load_tracking_checkpoints() -> list[dict]:
    if not TRACKING_CHECKPOINT_FILE.exists():
        return []

    try:
        with TRACKING_CHECKPOINT_FILE.open("r", encoding="utf-8") as file:
            checkpoints = json.load(file)
    except (OSError, json.JSONDecodeError):
        return []

    return checkpoints if isinstance(checkpoints, list) else []


def save_tracking_checkpoints(checkpoints: list[dict]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    if not checkpoints:
        clear_tracking_checkpoints()
        return

    with TRACKING_CHECKPOINT_FILE.open("w", encoding="utf-8") as file:
        json.dump(checkpoints, file, indent=2)


def upsert_tracking_checkpoint(checkpoint: dict) -> None:
    checkpoints = load_tracking_checkpoints()
    for index, existing_checkpoint in enumerate(checkpoints):
        if (
            existing_checkpoint.get("game_id") == checkpoint.get("game_id")
            and existing_checkpoint.get("started_at") == checkpoint.get("started_at")
        ):
            checkpoints[index] = checkpoint
            break
    else:
        checkpoints.append(checkpoint)

    save_tracking_checkpoints(checkpoints)


def remove_tracking_checkpoint(game_id: str, started_at: str) -> None:
    checkpoints = [
        checkpoint
        for checkpoint in load_tracking_checkpoints()
        if checkpoint.get("game_id") != game_id or checkpoint.get("started_at") != started_at
    ]
    save_tracking_checkpoints(checkpoints)


def clear_tracking_checkpoints() -> None:
    try:
        TRACKING_CHECKPOINT_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def cover_backup_name(index: int, cover_path: Path) -> str:
    suffix = cover_path.suffix if cover_path.suffix else ".img"
    return f"covers/cover_{index:04d}{suffix}"


def icon_backup_name(index: int, game: dict) -> str:
    game_id = game.get("game_id") or f"game_{index:04d}"
    return f"icons/{index:04d}_{game_id}.png"


def save_backup_root(index: int, game: dict) -> str:
    game_id = game.get("game_id") or f"game_{index:04d}"
    return f"saves/{index:04d}_{game_id}"


def write_game_assets_to_backup(backup: ZipFile, game: dict, index: int) -> None:
    icon = game.get("icon_path", "")
    icon_path = Path(icon)
    if icon and icon_path.exists() and icon_path.is_file():
        archive_name = icon_backup_name(index, game)
        backup.write(icon_path, archive_name)
        game["icon_path"] = archive_name

    cover = game.get("cover", "")
    cover_path = Path(cover)
    if cover and cover_path.exists() and cover_path.is_file():
        archive_name = cover_backup_name(index, cover_path)
        backup.write(cover_path, archive_name)
        game["cover"] = archive_name

    save_folder = game.get("save_folder", "")
    save_folder_path = Path(save_folder)
    if save_folder and save_folder_path.exists() and save_folder_path.is_dir():
        save_root = save_backup_root(index, game)
        for save_file in save_folder_path.rglob("*"):
            if save_file.is_file():
                backup.write(save_file, f"{save_root}/{save_file.relative_to(save_folder_path).as_posix()}")
        game["save_folder"] = save_root


def write_backup_manifest(backup: ZipFile, backup_type: str) -> None:
    manifest = {
        "app": "Lightweight Game Manager",
        "backup_type": backup_type,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    backup.writestr(BACKUP_MANIFEST_FILE, json.dumps(manifest, indent=2))


def export_backup(destination: Path) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as backup:
        write_backup_manifest(backup, "full_library")
        if LIBRARY_FILE.exists():
            with LIBRARY_FILE.open("r", encoding="utf-8") as file:
                games_data = json.load(file)
            ensure_game_ids(games_data)

            for index, game in enumerate(games_data):
                write_game_assets_to_backup(backup, game, index)

            backup.writestr("games.json", json.dumps(games_data, indent=2))

        for archive_name, source_path in BACKUP_FILES.items():
            if source_path.exists():
                if archive_name == "archived_games.json":
                    with source_path.open("r", encoding="utf-8") as file:
                        archived_games = json.load(file)
                    ensure_game_ids(archived_games)
                    for index, game in enumerate(archived_games):
                        write_game_assets_to_backup(backup, game, index)
                    backup.writestr(archive_name, json.dumps(archived_games, indent=2))
                else:
                    backup.write(source_path, archive_name)


def export_game_backup(destination: Path, game: Game) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    game_data = asdict(game)
    ensure_game_ids([game_data])
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as backup:
        write_backup_manifest(backup, "selected_games")
        write_game_assets_to_backup(backup, game_data, 0)
        backup.writestr("games.json", json.dumps([game_data], indent=2))


DEFAULT_GAME_RESTORE_OPTIONS = {
    "metadata": True,
    "cover": True,
    "save_files": True,
    "playtime": True,
    "playtime_mode": "merge",
    "notes_status": True,
    "executable": False,
}


def restore_game_dict(current: dict, incoming: dict, options: dict | None = None) -> tuple[dict, dict]:
    options = DEFAULT_GAME_RESTORE_OPTIONS | (options or {})
    restored = current.copy()
    stats = {"sessions_added": 0, "sessions_skipped": 0}
    restored["game_id"] = incoming.get("game_id", restored.get("game_id", ""))
    restored["icon_path"] = incoming.get("icon_path", restored.get("icon_path", ""))
    restored["icon_source"] = incoming.get("icon_source", restored.get("icon_source", ""))
    if not current:
        restored["title"] = incoming.get("title", "Untitled Game")
        restored["category"] = incoming.get("category", "Uncategorized")
        restored["status"] = incoming.get("status", DEFAULT_GAME_STATUS)

    if options["metadata"]:
        for key in (
            "title",
            "category",
            "favorite",
            "launch_args",
            "run_as_admin",
            "developer",
            "publisher",
            "release_date",
            "source",
            "description",
            "rating",
        ):
            if key in incoming:
                restored[key] = incoming[key]

    if options["cover"] and "cover" in incoming:
        restored["cover"] = incoming["cover"]

    if options["save_files"] and "save_folder" in incoming:
        restored["save_folder"] = incoming["save_folder"]

    if options["playtime"]:
        if options.get("playtime_mode", "merge") == "overwrite":
            for key in (
                "last_played",
                "total_play_seconds",
                "active_play_seconds",
                "idle_play_seconds",
                "launch_count",
                "play_sessions",
            ):
                if key in incoming:
                    restored[key] = incoming[key]
        else:
            sessions, stats = merge_sessions_with_stats(
                current.get("play_sessions", []),
                incoming.get("play_sessions", []),
            )
            session_total = sum(int(session.get("duration_seconds", 0)) for session in sessions)
            restored["play_sessions"] = sessions
            restored["total_play_seconds"] = max(
                int(current.get("total_play_seconds", 0)),
                int(incoming.get("total_play_seconds", 0)),
                session_total,
            )
            for key, session_key in (
                ("active_play_seconds", "active_seconds"),
                ("idle_play_seconds", "idle_seconds"),
            ):
                restored[key] = max(
                    int(current.get(key, 0) or 0),
                    int(incoming.get(key, 0) or 0),
                    sum(int(session.get(session_key, 0) or 0) for session in sessions),
                )
            restored["launch_count"] = max(
                int(current.get("launch_count", 0)),
                int(incoming.get("launch_count", 0)),
                len(sessions),
            )
            restored["last_played"] = newest_timestamp(
                current.get("last_played", ""),
                incoming.get("last_played", ""),
            )

    if options["notes_status"]:
        for key in ("notes", "status"):
            if key in incoming:
                restored[key] = incoming[key]

    if options["executable"]:
        incoming_executable = incoming.get("executable", "")
        current_executable = current.get("executable", "")
        if incoming_executable and Path(incoming_executable).exists():
            restored["executable"] = incoming_executable
        elif current_executable:
            restored["executable"] = current_executable
        else:
            restored["executable"] = incoming_executable

    return restored, stats


def backup_game_preview(source: Path, current_games: list[Game]) -> dict:
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            if "games.json" not in names:
                raise ValueError("Selected backup does not contain games.json.")

            incoming_games = json.loads(backup.read("games.json").decode("utf-8"))
            ensure_game_ids(incoming_games)
            current_data = [asdict(game) for game in current_games]
            ensure_game_ids(current_data)

            rows = []
            added = 0
            updated = 0
            for incoming_game in incoming_games:
                current_match = next(
                    (current_game for current_game in current_data if game_dict_matches(current_game, incoming_game)),
                    None,
                )
                mode = "updated" if current_match is not None else "added"
                if mode == "updated":
                    updated += 1
                else:
                    added += 1
                save_folder = incoming_game.get("save_folder", "")
                save_prefix = f"{save_folder.rstrip('/')}/" if save_folder.startswith("saves/") else ""
                rows.append(
                    {
                        "game_id": incoming_game.get("game_id", ""),
                        "title": incoming_game.get("title", "Untitled Game"),
                        "mode": mode,
                        "current_title": current_match.get("title", "") if current_match else "",
                        "category": incoming_game.get("category", "Uncategorized"),
                        "status": incoming_game.get("status", DEFAULT_GAME_STATUS),
                        "total_play_seconds": int(incoming_game.get("total_play_seconds", 0)),
                        "launch_count": int(incoming_game.get("launch_count", 0)),
                        "sessions": len(incoming_game.get("play_sessions", []) or []),
                        "has_cover": incoming_game.get("cover", "") in names,
                        "save_files": len(
                            [
                                name
                                for name in names
                                if save_prefix and name.startswith(save_prefix) and not name.endswith("/")
                            ]
                        ),
                    }
                )

            return {
                "total": len(incoming_games),
                "added": added,
                "updated": updated,
                "covers": len([name for name in names if name.startswith("covers/")]),
                "save_files": len([name for name in names if name.startswith("saves/")]),
                "rows": rows,
            }
    except (BadZipFile, json.JSONDecodeError) as error:
        raise ValueError("Selected file is not a valid game backup.") from error


def restore_game_backup(source: Path, current_games: list[Game], options: dict | None = None) -> dict:
    options = DEFAULT_GAME_RESTORE_OPTIONS | (options or {})
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            if "games.json" not in names:
                raise ValueError("Selected backup does not contain games.json.")

            incoming_games = backup_games_with_restored_assets(
                backup,
                names,
                restore_covers=options["cover"],
                restore_saves=options["save_files"],
            )
            current_data = [asdict(game) for game in current_games]
            ensure_game_ids(current_data)
            ensure_game_ids(incoming_games)
            selected_game_ids = set(options.get("selected_game_ids", []))
            selected_game_titles = {
                normalized_title_key(title)
                for title in options.get("selected_game_titles", [])
                if title
            }
            if selected_game_ids or selected_game_titles:
                incoming_games = [
                    game
                    for game in incoming_games
                    if game.get("game_id", "") in selected_game_ids
                    or normalized_title_key(game.get("title", "")) in selected_game_titles
                ]

            added = 0
            updated = 0
            sessions_added = 0
            sessions_skipped = 0
            titles: list[str] = []
            for incoming_game in incoming_games:
                titles.append(incoming_game.get("title", "Untitled Game"))
                for index, current_game in enumerate(current_data):
                    if game_dict_matches(current_game, incoming_game):
                        restored_game, playtime_stats = restore_game_dict(current_game, incoming_game, options)
                        current_data[index] = restored_game
                        sessions_added += playtime_stats["sessions_added"]
                        sessions_skipped += playtime_stats["sessions_skipped"]
                        updated += 1
                        break
                else:
                    if not options["executable"]:
                        incoming_game["executable"] = ""
                    restored_game, playtime_stats = restore_game_dict({}, incoming_game, options)
                    current_data.append(restored_game)
                    sessions_added += playtime_stats["sessions_added"]
                    sessions_skipped += playtime_stats["sessions_skipped"]
                    added += 1

            restored_games = [game_from_dict(game) for game in current_data]
            return {
                "games": restored_games,
                "summary": {
                    "total": len(incoming_games),
                    "added": added,
                    "updated": updated,
                    "titles": titles,
                    "cover_restored": bool(options["cover"] and any(name.startswith("covers/") for name in names)),
                    "save_files_restored": len([name for name in names if name.startswith("saves/")])
                    if options["save_files"]
                    else 0,
                    "executable_restored": bool(options["executable"]),
                    "playtime_mode": options.get("playtime_mode", "merge") if options["playtime"] else "Not restored",
                    "sessions_added": sessions_added if options["playtime"] else 0,
                    "sessions_skipped": sessions_skipped if options["playtime"] else 0,
                    "options": options,
                },
            }
    except (BadZipFile, json.JSONDecodeError) as error:
        raise ValueError("Selected file is not a valid game backup.") from error


def backup_games_with_restored_covers(backup: ZipFile, names: set[str]) -> list[dict]:
    games_data = json.loads(backup.read("games.json").decode("utf-8"))
    ensure_game_ids(games_data)
    for game in games_data:
        cover = game.get("cover", "")
        if cover.startswith("covers/") and cover in names:
            cover_name = Path(cover).name
            restored_cover = COVERS_DIR / cover_name
            restored_cover.write_bytes(backup.read(cover))
            game["cover"] = str(restored_cover)
    return games_data


def backup_games_with_restored_assets(
    backup: ZipFile,
    names: set[str],
    restore_covers: bool = True,
    restore_saves: bool = True,
) -> list[dict]:
    if restore_covers:
        games_data = backup_games_with_restored_covers(backup, names)
    else:
        games_data = json.loads(backup.read("games.json").decode("utf-8"))
        ensure_game_ids(games_data)

    restore_icon_assets(backup, names, games_data)

    if not restore_saves:
        return games_data

    saves_dir = DATA_DIR / "restored_saves"
    for game in games_data:
        save_folder = game.get("save_folder", "")
        if not save_folder.startswith("saves/"):
            continue

        restored_folder = saves_dir / (game.get("game_id") or normalized_title_key(game.get("title", "game")))
        save_prefix = f"{save_folder.rstrip('/')}/"
        for name in names:
            if not name.startswith(save_prefix) or name.endswith("/"):
                continue
            relative_name = Path(name.removeprefix(save_prefix))
            if relative_name.is_absolute() or ".." in relative_name.parts:
                continue
            destination = restored_folder / relative_name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(backup.read(name))
        game["save_folder"] = str(restored_folder)
    return games_data


def restore_icon_assets(backup: ZipFile, names: set[str], games_data: list[dict]) -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    for game in games_data:
        icon = game.get("icon_path", "")
        if not isinstance(icon, str) or not icon.startswith("icons/") or icon not in names:
            continue
        destination = ICONS_DIR / Path(icon).name
        destination.write_bytes(backup.read(icon))
        game["icon_path"] = str(destination)


def missing_executable_count(games: list[dict]) -> int:
    return sum(
        1
        for game in games
        if not game.get("executable") or not Path(game.get("executable", "")).exists()
    )


def validate_backup(source: Path) -> dict:
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            summary = {
                "file": str(source),
                "size": source.stat().st_size if source.exists() else 0,
                "valid": "games.json" in names,
                "backup_type": "unknown",
                "active_total": 0,
                "archived_total": 0,
                "covers": len([name for name in names if name.startswith("covers/")]),
                "save_files": len([name for name in names if name.startswith("saves/")]),
                "has_settings": "settings.json" in names,
                "has_archived": "archived_games.json" in names,
                "missing_game_ids": 0,
            }

            if BACKUP_MANIFEST_FILE in names:
                manifest = json.loads(backup.read(BACKUP_MANIFEST_FILE).decode("utf-8"))
                summary["backup_type"] = manifest.get("backup_type", "unknown")

            if "games.json" in names:
                games_data = json.loads(backup.read("games.json").decode("utf-8"))
                summary["active_total"] = len(games_data)
                summary["missing_game_ids"] += sum(1 for game in games_data if not game.get("game_id"))

            if "archived_games.json" in names:
                archived_games = json.loads(backup.read("archived_games.json").decode("utf-8"))
                summary["archived_total"] = len(archived_games)
                summary["missing_game_ids"] += sum(1 for game in archived_games if not game.get("game_id"))

            if summary["backup_type"] == "unknown":
                summary["backup_type"] = (
                    "full_library"
                    if summary["has_settings"] or summary["has_archived"]
                    else "selected_games"
                )

            return summary
    except (BadZipFile, json.JSONDecodeError) as error:
        raise ValueError("Selected file is not a valid Lightweight Game Manager backup.") from error


def merge_game_collections_with_summary(
    current_games: list[dict],
    incoming_games: list[dict],
) -> tuple[list[dict], dict]:
    merged_games = [game.copy() for game in current_games]
    ensure_game_ids(merged_games)
    ensure_game_ids(incoming_games)
    summary = {"added": 0, "updated": 0}

    for incoming_game in incoming_games:
        for index, current_game in enumerate(merged_games):
            if game_dict_matches(current_game, incoming_game):
                merged_games[index] = merge_game_dict(current_game, incoming_game)
                summary["updated"] += 1
                break
        else:
            merged_games.append(incoming_game)
            summary["added"] += 1

    return merged_games, summary


def merge_game_collections(current_games: list[dict], incoming_games: list[dict]) -> list[dict]:
    merged_games, _summary = merge_game_collections_with_summary(current_games, incoming_games)
    return merged_games


def import_backup(source: Path, merge: bool = False) -> dict:
    DATA_DIR.mkdir(exist_ok=True)
    COVERS_DIR.mkdir(exist_ok=True)
    backup_summary = validate_backup(source)
    if backup_summary.get("backup_type") == "selected_games":
        raise ValueError("Selected-games backup cannot be imported as a full library.")

    summary = {
        "mode": "merge" if merge else "overwrite",
        "active_added": 0,
        "active_updated": 0,
        "active_total": 0,
        "archived_added": 0,
        "archived_updated": 0,
        "archived_total": 0,
        "covers_restored": 0,
        "save_files_restored": 0,
        "missing_executables": 0,
        "settings_imported": False,
    }
    try:
        with ZipFile(source, "r") as backup:
            names = set(backup.namelist())
            if "games.json" in names:
                games_data = backup_games_with_restored_assets(backup, names)
                summary["covers_restored"] += sum(
                    1
                    for game in games_data
                    if game.get("cover") and str(game.get("cover", "")).startswith(str(COVERS_DIR))
                )
                summary["save_files_restored"] += len([name for name in names if name.startswith("saves/")])
                if merge and LIBRARY_FILE.exists():
                    with LIBRARY_FILE.open("r", encoding="utf-8") as file:
                        current_games = json.load(file)
                    games_data, active_summary = merge_game_collections_with_summary(current_games, games_data)
                    summary["active_added"] = active_summary["added"]
                    summary["active_updated"] = active_summary["updated"]
                else:
                    summary["active_added"] = len(games_data)

                with LIBRARY_FILE.open("w", encoding="utf-8") as file:
                    json.dump(games_data, file, indent=2)
                summary["active_total"] = len(games_data)
                summary["missing_executables"] = missing_executable_count(games_data)

            if "settings.json" in names and not merge:
                SETTINGS_FILE.write_bytes(backup.read("settings.json"))
                summary["settings_imported"] = True

            if "archived_games.json" in names:
                incoming_archived_games = json.loads(backup.read("archived_games.json").decode("utf-8"))
                restore_icon_assets(backup, names, incoming_archived_games)
                ensure_game_ids(incoming_archived_games)
                if merge and ARCHIVE_FILE.exists():
                    with ARCHIVE_FILE.open("r", encoding="utf-8") as file:
                        current_archived_games = json.load(file)
                    ensure_game_ids(current_archived_games)
                    incoming_archived_games, archived_summary = merge_game_collections_with_summary(
                        current_archived_games,
                        incoming_archived_games,
                    )
                    summary["archived_added"] = archived_summary["added"]
                    summary["archived_updated"] = archived_summary["updated"]
                else:
                    summary["archived_added"] = len(incoming_archived_games)
                with ARCHIVE_FILE.open("w", encoding="utf-8") as file:
                    json.dump(incoming_archived_games, file, indent=2)
                summary["archived_total"] = len(incoming_archived_games)
    except BadZipFile as error:
        raise ValueError("Selected file is not a valid backup zip.") from error

    return summary
