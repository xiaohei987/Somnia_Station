# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['D:/点单系统/somnia_-station-main/somnia_-station-main/backend/packaging/installer.py'],
    pathex=[],
    binaries=[],
    datas=[('D:/点单系统/somnia_-station-main/somnia_-station-main/backend/build/dist/SomniaStation', 'payload/SomniaStation'), ('D:/点单系统/somnia_-station-main/somnia_-station-main/backend/packaging/app.ico', 'payload/SomniaStation/packaging')],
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
    a.binaries,
    a.datas,
    [],
    name='SomniaStation-Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='D:/点单系统/somnia_-station-main/somnia_-station-main/backend/packaging/version_info_setup.txt',
    icon=['D:/点单系统/somnia_-station-main/somnia_-station-main/backend/packaging/app.ico'],
)
