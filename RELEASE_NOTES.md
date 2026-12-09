# Lightweight Game Manager 1.4.1

## Highlights

- Improved the library list view with clearer status and rating displays, centered values, and easier fixes for missing executables.
- Added sortable archive records and archive actions from the game context menu.
- Added configurable card hover easing and enlargement effects.
- Added multi-source asynchronous game metadata lookup through Steam, PCGamingWiki, and Wikidata.
- Refined the edit-game window and startup splash, and aligned the Windows executable icon with the LGM logo.
- Improved playtime restart tracking and its configurable grace period.

## Build

Run:

```powershell
.\build.ps1
```

Release the whole `dist\LightweightGameManager` folder as a zip.

---

# Lightweight Game Manager 1.4.0

## Highlights

- Improved Playtime Tracking with focused per-game stats, recent sessions, monthly/daily charts, and activity heatmaps.
- Added a Statistics dashboard with category/status breakdowns, playtime charts, heatmaps, and clickable detail windows.
- Expanded Backup & Restore with full-library backup, selected-game restore, merge/overwrite playtime options, backup history, restore points, and health checks.
- Added archived game records so removed games can still keep playtime and statistics history.
- Added game notes, status, My Rating, richer game details, and info lookup support.
- Improved appearance controls, including theme, accent color, cover size, card spacing, smooth scrolling, and system tray behavior while tracking.
- Added logo refresh, tracking tray icon state, and custom sidebar icons.
- Added cover border visibility setting and My Rating visibility controls.

## Polish

- Refined list view spacing, compact My Rating display, short last-played dates, and better tooltips.
- Updated Playtime, Statistics, Backup & Restore, logo, and sidebar icons.
- Improved no-cover placeholders across game cards, Playtime Tracking, and Game Details.
- Improved Statistics empty states with clearer helper text.
- Polished Game Details sizing/scrolling so controls remain visible on smaller screens.
- Polished selected game bar layout to reduce clutter.
- Included all new icon folders in the PyInstaller build configuration.
- Updated README release instructions and feature summary.

## Build

Run:

```powershell
.\build.ps1
```

Release the whole `dist\LightweightGameManager` folder as a zip.
