# -*- mode: python ; coding: utf-8 -*-
# Minimal-dependency single-file GUI installer (zero Inno Setup / NSIS / WiX required).

a = Analysis(
    ['setup_wizard.py'],
    pathex=[],
    binaries=[],
    datas=[('build/payload.zip', '.'), ('assets/app.ico', 'assets')],
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'aiohttp', 'requests', 'urllib3', 'PIL', 'pystray',
        'pytest', 'numpy', 'pandas', 'scipy', 'matplotlib',
        'unittest', 'pydoc', 'doctest', 'xmlrpc', 'email',
    ],
    noarchive=False,
    optimize=2,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='LumiNoxe-Setup',
    icon='assets/app.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
