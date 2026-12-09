# Lightweight Game Manager

Desktop game library manager built with Python and PySide6.

Current version: `1.4.1`

Lightweight Game Manager is a local-first Windows game launcher and library tracker. It can organize `.exe` games, launch them, track playtime, keep archived history after games are removed, and export/import backup data without requiring a cloud account.

## Run

```powershell
.\.venv\Scripts\python main.py
```

## Build

Create a Windows distributable folder:

```powershell
.\build.ps1
```

Output:

```text
dist\LightweightGameManager\LightweightGameManager.exe
```

Distribute the whole `dist\LightweightGameManager` folder, not only the `.exe`, because PySide6/Qt dependencies live in `_internal`.

## Current Features

- Local game library saved as JSON
- Add, edit, remove, favorite, and archive games
- Responsive grid view and compact list view
- Search, category filters, library filters, and sort modes
- Cover image support with change/open/remove actions
- Game status, My Rating, notes, and details window
- Double-click launch and right-click context actions
- Per-game launch arguments and optional admin launch
- Windows UAC fallback for games that require elevation
- Playtime tracking with sessions, launch count, average session, and last played
- Optional per-game restart tracking with a configurable grace period, so quickly reopening a game does not split one play session
- Focused Playtime Tracking page for one game at a time
- Statistics dashboard with charts, donut graphs, heatmaps, and click-through detail windows
- Status emojis in the library's right-click status menu and archive records table
- Optional eased hover highlights for game cards and buttons, controlled in Appearance settings
- Optional 2.5% card enlargement on hover, with its own Appearance setting
- Archived game history with sortable columns and tools to view, edit, remove, and merge records back into the active library
- Backup & Restore tools for full library and selected games
- Merge/overwrite restore modes for playtime history
- Backup health checks, history, restore points, and protected game records
- Appearance settings for theme, accent color, cover size, spacing, card titles, and smooth scrolling
- System tray behavior while tracking games
- App settings saved to `data/settings.json`

## Project Structure

- `main.py` - app entrypoint
- `app_window.py` - main window/controller
- `models.py` - game data model
- `storage.py` - JSON library loading/saving
- `dialogs.py` - add/edit game dialog
- `widgets.py` - reusable UI widgets
- `utils.py` - shared helpers
- `styles.py` - Qt stylesheet
- `assets/app_icon.png` - app window icon
- `assets/gear.png` - settings gear icon
- `assets/playtime/` - Playtime Tracking stat icons
- `assets/statistics/` - Statistics stat icons
- `assets/backup&restore/` - Backup & Restore stat icons
- `build.ps1` - PyInstaller build script
- `Lightweight Game Manager.spec` - PyInstaller build configuration

## Release Checklist

Before publishing a GitHub release:

1. Run the compile check.
2. Run `.\build.ps1`.
3. Open `dist\LightweightGameManager\LightweightGameManager.exe`.
4. Confirm the app icon, Playtime icons, Statistics icons, and Backup & Restore icons load.
5. Confirm the app can launch from the `dist` folder.
6. Zip the whole `dist\LightweightGameManager` folder, not only the `.exe`.
