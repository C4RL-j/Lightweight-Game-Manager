from dataclasses import dataclass


GAME_STATUS_OPTIONS = ["Backlog", "Playing", "Completed", "On Hold", "Dropped"]
DEFAULT_GAME_STATUS = "Backlog"


@dataclass
class Game:
    title: str
    category: str
    executable: str
    cover: str = ""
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
    notes: str = ""
    status: str = DEFAULT_GAME_STATUS


DEFAULT_GAMES = [
    Game("GTA San Andreas", "Action", ""),
    Game("Need for Speed Most Wanted", "Racing", ""),
    Game("Plants vs. Zombies", "Strategy", ""),
    Game("Red Alert 2", "Strategy", ""),
    Game("Counter-Strike 1.6", "Shooter", ""),
    Game("Pro Evolution Soccer 6", "Sports", ""),
    Game("Hitman Blood Money", "Action", ""),
]
