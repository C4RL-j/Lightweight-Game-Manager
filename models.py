from dataclasses import dataclass
from uuid import uuid4


GAME_STATUS_OPTIONS = ["Backlog", "Playing", "Completed", "On Hold", "Dropped"]
DEFAULT_GAME_STATUS = "Backlog"


@dataclass
class Game:
    title: str
    category: str
    executable: str
    game_id: str = ""
    cover: str = ""
    save_folder: str = ""
    last_played: str = ""
    favorite: bool = False
    launch_args: str = ""
    run_as_admin: bool = False
    total_play_seconds: int = 0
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


DEFAULT_GAMES = [
    Game("GTA San Andreas", "Action", "", game_id=uuid4().hex),
    Game("Need for Speed Most Wanted", "Racing", "", game_id=uuid4().hex),
    Game("Plants vs. Zombies", "Strategy", "", game_id=uuid4().hex),
    Game("Red Alert 2", "Strategy", "", game_id=uuid4().hex),
    Game("Counter-Strike 1.6", "Shooter", "", game_id=uuid4().hex),
    Game("Pro Evolution Soccer 6", "Sports", "", game_id=uuid4().hex),
    Game("Hitman Blood Money", "Action", "", game_id=uuid4().hex),
]
