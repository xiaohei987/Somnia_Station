"""生成 Android 各密度启动图标（复用后端 icon 画法，保持视觉一致）。"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(r"D:\点单系统\somnia_-station-main\somnia_-station-main\backend")
sys.path.insert(0, str(BACKEND / "packaging"))
from make_icons import draw_icon  # noqa: E402

RES = Path(__file__).resolve().parent / "res"
DENSITIES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def main() -> None:
    for name, size in DENSITIES.items():
        folder = RES / ("mipmap-" + name)
        folder.mkdir(parents=True, exist_ok=True)
        image = draw_icon(size)
        image.save(folder / "ic_launcher.png")
        print("生成", folder / "ic_launcher.png", image.size)


if __name__ == "__main__":
    main()
