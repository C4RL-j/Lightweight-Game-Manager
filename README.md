# Lightweight Game Manager

Desktop game library manager prototype built with Python and PySide6.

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

- Responsive game grid
- Grid and list view modes
- Executable icons in List View
- Search and category filters
- Name and recently added sorting
- Recently Played filter and Last Played sorting
- Favorites filter and favorite toggle
- Context-aware empty states
- Selected game details strip
- Double-click to launch games
- Basic right-click context menu
- Open selected game folder from context menu
- Settings dialog with Library, Appearance, and About tabs
- Live accent color setting
- Light/Dark/System theme setting
- Live cover size setting for grid cards
- Add Game dialog for selecting a `.exe`
- Editable category dropdown in Add/Edit dialog
- Web search shortcut for cover images
- Optional cover image support
- Edit and remove selected games
- Selectable game cards
- Launch selected game executable
- Admin/UAC launch fallback for games that require elevation
- Local library saved to `data/games.json`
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
- `build.ps1` - PyInstaller build script
- `Lightweight Game Manager.spec` - PyInstaller build configuration
