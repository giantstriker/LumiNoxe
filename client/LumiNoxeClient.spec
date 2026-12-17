# -*- mode: python ; coding: utf-8 -*-
# --onedir mode: zero %TEMP%\_MEI decompression on startup (<0.5s instant launch).
# Portable Sunshine & moonlight-web are pre-extracted into .runtime/ by build_installer.py.

a = Analysis(
    ['run.py'],
    pathex=[],
    binaries=[],
    datas=[('assets', 'assets')],
    hiddenimports=[
        'requests',
        'urllib3',
        'aiohttp',
        'pystray',
        'pystray._win32',
        'PIL',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageTk',
        'tkinter',
        'tkinter.font',
        'tkinter.ttk',
        'tkinter.scrolledtext',
        'src.service_runner',
        'src.gyro_bridge',
        'src.net_traversal',
        'src.ota_updater',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'numpy', 'pandas', 'scipy', 'matplotlib'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LumiNoxeClient',
    icon='assets/app.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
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
    upx=False,
    upx_exclude=[],
    name='LumiNoxeClient',
)
