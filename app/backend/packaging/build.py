"""打包脚本：生成 Windows 安装包 + 免安装绿色版。

    python packaging/build.py

产物（backend/release/）：
    SomniaStation-Setup-0.1.0.exe    安装包（双击安装，含卸载/开机自启/防火墙）
    SomniaStation-portable-0.1.0.zip 绿色版（解压即用，适合 U 盘/临时演示）
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # backend/
PKG = ROOT / "packaging"
DIST = ROOT / "build" / "dist"
WORK = ROOT / "build" / "work"
RELEASE = ROOT / "release"
VERSION = "0.1.0"
ICON = PKG / "app.ico"

HIDDEN = [
    "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl", "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan", "uvicorn.lifespan.on", "uvicorn.lifespan.off",
    "anyio._backends._asyncio", "anyio._backends._trio",
]

VERSION_FILE = '''VSVersionInfo(
  ffi=FixedFileInfo(filevers=(0,1,0,0), prodvers=(0,1,0,0), mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0,0)),
  kids=[
    StringFileInfo([StringTable('080404b0', [
        StringStruct('CompanyName', 'Somnia Station'),
        StringStruct('FileDescription', '%s'),
        StringStruct('FileVersion', '%s'),
        StringStruct('InternalName', '%s'),
        StringStruct('OriginalFilename', '%s.exe'),
        StringStruct('ProductName', 'Somnia Station 堂食扫码点餐'),
        StringStruct('ProductVersion', '%s')])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
'''


def version_block(description: str, internal: str) -> str:
    return VERSION_FILE % (description, VERSION, internal, internal, VERSION)


def run(args, **kwargs):
    print("$", " ".join(str(a) for a in args))
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def pyinstaller(args):
    return run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                "--workpath", WORK, "--distpath", DIST] + args)


def build_server() -> Path:
    print("\n[1/3] 打包服务端（onedir，免 Python 运行）")
    version_file = PKG / "version_info_server.txt"
    version_file.write_text(version_block("Somnia Station 堂食扫码点餐服务端", "SomniaStation"), encoding="utf-8")
    args = [
        "--onedir", "--noconsole", "--name", "SomniaStation",
        "--icon", ICON, "--version-file", version_file,
        "--paths", ROOT,
    ]
    for module in HIDDEN:
        args += ["--hidden-import", module]
    pyinstaller(args + [PKG / "server_entry.py"])

    app_dir = DIST / "SomniaStation"
    target_static = app_dir / "static"
    if target_static.exists():
        shutil.rmtree(target_static)
    shutil.copytree(ROOT / "static", target_static)
    print("  → 已复制 static/（商家工作台 H5 + 图标；顾客端 Flutter 构建须先执行 scripts/sync_flutter_web.py 再打包）")
    return app_dir


def build_setup(app_dir: Path) -> Path:
    print("\n[2/3] 打包安装程序（单文件 exe）")
    version_file = PKG / "version_info_setup.txt"
    version_file.write_text(version_block("Somnia Station 安装程序", "SomniaStation-Setup"), encoding="utf-8")
    args = [
        "--onefile", "--noconsole", "--name", "SomniaStation-Setup",
        "--icon", ICON, "--version-file", version_file,
        "--add-data", "%s;payload/SomniaStation" % app_dir,
        "--add-data", "%s;payload/SomniaStation/packaging" % ICON,
    ]
    pyinstaller(args + [PKG / "installer.py"])
    produced = DIST / "SomniaStation-Setup.exe"
    final = RELEASE / ("SomniaStation-Setup-%s.exe" % VERSION)
    shutil.copy2(produced, final)
    return final


def build_portable(app_dir: Path) -> Path:
    print("\n[3/3] 打包绿色版 zip")
    staging = ROOT / "build" / "portable" / "SomniaStation"
    if staging.parent.exists():
        shutil.rmtree(staging.parent)
    staging.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(app_dir, staging)
    (staging / "启动点餐系统.bat").write_text(
        '@echo off\r\nchcp 65001 >nul\r\ntitle Somnia Station\r\n'
        'echo 正在启动 Somnia Station 点餐系统…\r\n'
        'start "" "%~dp0SomniaStation.exe"\r\n', encoding="utf-8")
    (staging / "使用说明.txt").write_text(
        "Somnia Station 绿色版\r\n"
        "====================\r\n"
        "1. 双击「启动点餐系统.bat」/「SomniaStation.exe」→ 浏览器自动打开商家工作台\r\n"
        "2. 手机连同一 Wi-Fi，在商家工作台桌台页查看或下载桌台码\r\n"
        "3. 商家工作台：http://电脑IP:8000/m/  账号 manager / manager123（统一商家账号）\r\n"
        "4. 数据保存在本目录 data\\ 下（somnia.db 为数据库，删除即重置演示数据）\r\n"
        "5. 停止服务：任务管理器结束 SomniaStation.exe，或运行 SomniaStation.exe --stop\r\n"
        "6. 手机打不开时：Windows 防火墙放行 8000 端口（管理员 PowerShell）\r\n"
        "   New-NetFirewallRule -DisplayName \"Somnia Station 8000\" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow\r\n"
        "7. 更多见仓库 docs/deploy-on-phone.md 与 docs/install-package.md\r\n",
        encoding="utf-8")

    final = RELEASE / ("SomniaStation-portable-%s.zip" % VERSION)
    with zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in staging.rglob("*"):
            archive.write(path, path.relative_to(staging.parent))
    return final


def main() -> int:
    if not ICON.exists():
        run([sys.executable, PKG / "make_icons.py"])
    RELEASE.mkdir(parents=True, exist_ok=True)
    app_dir = build_server()
    setup = build_setup(app_dir)
    portable = build_portable(app_dir)
    print("\n" + "=" * 62)
    for item in (setup, portable):
        print(" %-46s %6.1f MB" % (item.name, item.stat().st_size / 1024 / 1024))
    print(" 目录：%s" % RELEASE)
    print("=" * 62)
    return 0


if __name__ == "__main__":
    sys.exit(main())
