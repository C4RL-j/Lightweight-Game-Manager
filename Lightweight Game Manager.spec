# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("assets/app_icon.png", "assets"),
        ("assets/LGM Eco Gaming Emblem.png", "assets"),
        ("assets/gear.png", "assets"),
        ("assets/logo/*.png", "assets/logo"),
        ("assets/sidebar ico/*.png", "assets/sidebar ico"),
        ("assets/playtime/*.png", "assets/playtime"),
        ("assets/statistics/*.png", "assets/statistics"),
        ("assets/backup&restore/*.png", "assets/backup&restore"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Lightweight Game Manager",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon="assets/logo/LGM.ico",
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Lightweight Game Manager",
)
