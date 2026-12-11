from dataclasses import dataclass
from uuid import uuid4


GAME_STATUS_OPTIONS = [
    "Playing",
    "Backlog",
    "Completed",
    "Dropped",
]
DEFAULT_GAME_STATUS = "Backlog"
GAME_STATUS_EMOJI = {
    "Playing": "🎮",
    "Backlog": "📚",
    "Completed": "✅",
    "Dropped": "🗑️",
}
GAME_STATUS_COLORS = {
    "Playing": "#00D2FF",
    "Backlog": "#F59E0B",
    "Completed": "#10B981",
    "Dropped": "#EF4444",
}
GAME_STATUS_BORDER_COLORS = {
    "Playing": "#2563EB",
    "Backlog": "#F59E0B",
    "Completed": "#10B981",
    "Dropped": "#EF4444",
}


@dataclass
class Game:
    title: str
    category: str
    executable: str
    game_id: str = ""
    cover: str = ""
    icon_path: str = ""
    icon_source: str = ""
    save_folder: str = ""
    last_played: str = ""
    favorite: bool = False
    launch_args: str = ""
    run_as_admin: bool = False
    track_restarts: bool = False
    restart_grace_seconds: int = 10
    total_play_seconds: int = 0
    active_play_seconds: int = 0
    idle_play_seconds: int = 0
    launch_count: int = 0
    play_sessions: list[dict] | None = None
    developer: str = ""
    publisher: str = ""
    release_date: str = ""
    source: str = "Local"
    description: str = ""
    rating: float = 0.0
    notes: str = ""
    status: str = DEFAULT_GAME_STATUS

    def __post_init__(self) -> None:
        if not self.game_id:
            self.game_id = uuid4().hex
        if self.status not in GAME_STATUS_OPTIONS:
            self.status = DEFAULT_GAME_STATUS
        try:
            rating = float(self.rating or 0)
        except (TypeError, ValueError):
            rating = 0.0
        self.rating = round(max(0.0, min(5.0, rating)) * 2) / 2


DEFAULT_GAMES = [
    Game("GTA San Andreas", "Action", "", game_id=uuid4().hex),
    Game("Need for Speed Most Wanted", "Racing", "", game_id=uuid4().hex),
    Game("Plants vs. Zombies", "Strategy", "", game_id=uuid4().hex),
    Game("Red Alert 2", "Strategy", "", game_id=uuid4().hex),
    Game("Counter-Strike 1.6", "Shooter", "", game_id=uuid4().hex),
    Game("Pro Evolution Soccer 6", "Sports", "", game_id=uuid4().hex),
    Game("Hitman Blood Money", "Action", "", game_id=uuid4().hex),
]
