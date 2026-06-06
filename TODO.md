# TODO

## Project Decisions / Notes

- Build approach:
  - Prioritize functional features first.
  - Do heavy appearance polish later unless the change fixes usability or consistency.
  - Keep the UI direction close to the original `project referrence/ChatGPT Image Jun 5, 2026, 09_27_32 PM.png` mockup.

- Tech stack:
  - Python + PySide6 desktop app.
  - Windows-focused for now because the app launches `.exe` files, uses Windows Explorer, and supports UAC/admin launch fallback.
  - Use JSON storage for now, not SQLite.

- Storage:
  - Game library is saved in `data/games.json`.
  - App settings are saved in `data/settings.json`.

- UX behavior:
  - Single click selects a game.
  - Double click launches a game.
  - Right-click context menu selects the game first before running actions.
  - After adding a game, clear search, sort by `Recently Added`, and switch to `Installed` so the user can see the newly added game.

- Known fixes/history:
  - Admin-required games use Windows UAC fallback when normal launch returns `WinError 740`.
  - The window was too tall for an HP E202 screen; default/minimum size was reduced and the game area now scrolls.
  - Button geometry scaling was buggy; hover feedback was changed to an animated border instead.

- Useful commands:
  - Run app:
    ```powershell
    .\.venv\Scripts\python main.py
    ```
  - Compile check:
    ```powershell
    .\.venv\Scripts\python -m py_compile main.py app_window.py models.py storage.py utils.py widgets.py dialogs.py styles.py
    ```

## Favorites Feature

Implemented the core Favorites flow.

- Added `favorite: bool` to each game entry in `data/games.json`.
- Added a bottom-bar favorite toggle for selected games.
- Made the sidebar `Favorites` row clickable and filter the library.
- Favorites count updates automatically.
- Works in both Grid View and List View.

Later visual polish:

- Show a small star badge on favorite game cards.
- Add a favorite/star indicator in List View.
- Consider a direct clickable star on cards after the core flow is stable.

## Next Improvement Roadmap

When asked for a step number, explain and implement based on this order.

### Step 1: Double-click to launch

Status: Implemented.

- Single click keeps selecting a game.
- Double-click launches the selected game.
- Should work in both Grid View and List View.
- Reuse the existing `launch_selected_game()` logic so admin/UAC fallback and last-played tracking still work.

### Step 2: Right-click context menu

Status: Basic context menu implemented.

- Add a context menu for game cards and list rows.
- Actions:
  - Launch
  - Edit
  - Add Favorite / Remove Favorite
  - Remove
- Context menu should select the game first before running an action.

### Step 3: Open game folder

Status: Implemented in the right-click context menu.

- Add an action/button to open the selected game's folder in Windows Explorer.
- Should validate that the executable path exists.
- If missing, show a warning dialog.

### Step 4: Split `main.py` into modules

Status: Implemented.

- Refactor without changing behavior.
- Suggested files:
  - `models.py`
  - `storage.py`
  - `dialogs.py`
  - `widgets.py`
  - `styles.py`
  - `main.py`
- Goal: make the app easier to maintain as features grow.

### Step 5: Package into `.exe`

Status: Portable PyInstaller build implemented.

- Use PyInstaller when the app is stable.
- Create a normal Windows executable.
- Prefer a windowed build with app name/icon.
- Check that data files and Qt dependencies are handled correctly.

Current build output:

- `dist/LightweightGameManager/LightweightGameManager.exe`
- Distribute the whole `dist/LightweightGameManager` folder because dependencies are in `_internal`.

Future installer pass:

- Create a true installer using Inno Setup or NSIS.
- Installer should create Start Menu/Desktop shortcuts.
- Installer should install the full PyInstaller output folder.

## Future Feature: Appearance Settings

Reference image: `project referrence/appearances settings.png`

Build a Settings > Appearance screen based on the reference.

Status: Basic Settings dialog implemented. Full live appearance customization is still pending.

Planned controls:

- Theme dropdown:
  - Light
  - Dark
  - System
- Accent color swatches:
  - Blue
  - Purple
  - Green
  - Orange
  - Red
- Cover Size (Grid):
  - Small
  - Medium
  - Large
- UI Scale:
  - 90%
  - 100% (Default)
  - 110%
  - 125%
- Font:
  - Segoe UI
  - Arial
  - Calibri
  - Verdana
- Show animations toggle
- Use custom cover for missing images toggle
- Fallback cover image picker with preview and Choose Image button

Implementation notes:

- Add persistent app settings storage, likely `data/settings.json`.
- Move theme/accent values into generated stylesheet helpers.
- Make cover-size settings affect grid card dimensions.
- Make animation setting control hover/button animations.
- Use fallback cover image when a game has no cover path.

## Future Feature: Integrated Cover Search

Status: Version 1 implemented as a `Search Web` shortcut in Add/Edit dialog.

- Current behavior:
  - Uses the game title.
  - Opens default browser to Google Images search for cover art.
  - User can download an image manually and use Browse to select it.
- Future integrated version:
  - Use a proper game cover API such as SteamGridDB, RAWG, IGDB, or GiantBomb.
  - Show results inside the app.
  - Save selected image locally to `data/covers/`.
  - Set the saved local path as the game cover.

### Appearance Functionality Order

Follow this order when making Appearance settings functional:

1. Accent color applies live
   - Status: Implemented.
   - Blue/Purple/Green/Orange/Red affects selected sidebar, selected cards, active buttons, and hover border.
2. Show animations
   - Already basic-functional.
   - Improve if needed so it applies instantly and consistently across all animated UI.
3. Theme support
   - Status: Implemented v1.
   - Light/Dark/System.
   - Bigger pass because the stylesheet needs theme-aware color tokens.
   - System currently maps to Light.
4. Cover size
   - Status: Implemented.
   - Small/Medium/Large affects grid card and cover dimensions.
   - Current presets:
     - Small: 120 x 165
     - Medium: 150 x 205
     - Large: 180 x 245
