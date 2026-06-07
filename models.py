from dataclasses import dataclass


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


DEFAULT_GAMES = [
    Game("GTA San Andreas", "Action", ""),
    Game("Need for Speed Most Wanted", "Racing", ""),
    Game("Plants vs. Zombies", "Strategy", ""),
    Game("Red Alert 2", "Strategy", ""),
    Game("Counter-Strike 1.6", "Shooter", ""),
    Game("Pro Evolution Soccer 6", "Sports", ""),
    Game("Hitman Blood Money", "Action", ""),
]
