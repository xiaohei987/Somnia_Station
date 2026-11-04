"""生成 PWA / 安装包图标与 favicon（一次生成，产物入库）。"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "static" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

BRAND = (255, 107, 53)


def draw_icon(size: int, padding_ratio: float = 0.0) -> Image.Image:
    scale = 4
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = int(canvas * padding_ratio)
    box = (pad, pad, canvas - pad, canvas - pad)
    radius = int(canvas * 0.22)
    # 渐变背景（上浅下深）
    for y in range(box[1], box[3]):
        t = (y - box[1]) / max(1, box[3] - box[1])
        color = (
            int(255 - 20 * t),
            int(120 - 40 * t),
            int(60 - 30 * t),
            255,
        )
        draw.line([(box[0], y), (box[2], y)], fill=color)
    # 圆角遮罩
    mask = Image.new("L", (canvas, canvas), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    image.putalpha(mask)

    # 碗：下半圆 + 碗沿
    cx = canvas // 2
    bowl_r = int(canvas * 0.26)
    bowl_top = int(canvas * 0.47)
    draw.pieslice(
        [cx - bowl_r, bowl_top - bowl_r, cx + bowl_r, bowl_top + bowl_r],
        start=0, end=180, fill=(255, 255, 255, 255),
    )
    rim = max(6, canvas // 45)
    draw.line(
        [(cx - bowl_r - rim // 2, bowl_top), (cx + bowl_r + rim // 2, bowl_top)],
        fill=(255, 255, 255, 255), width=rim,
    )

    # 热气：三条短线
    heat_w = max(3, canvas // 55)
    for offset in (-1, 0, 1):
        x = cx + offset * int(canvas * 0.13)
        top = bowl_top - int(canvas * 0.23)
        bottom = bowl_top - int(canvas * 0.10)
        draw.line([(x, top), (x, bottom)], fill=(255, 255, 255, 220), width=heat_w)

    # 桌面：碗下横线
    line_w = max(4, canvas // 48)
    draw.line(
        [(cx - int(canvas * 0.28), bowl_top + int(canvas * 0.38)), (cx + int(canvas * 0.28), bowl_top + int(canvas * 0.38))],
        fill=(255, 255, 255, 255), width=line_w,
    )
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    draw_icon(512).save(OUT / "icon-512.png")
    draw_icon(192).save(OUT / "icon-192.png")
    draw_icon(180, padding_ratio=0.0).save(OUT / "apple-touch-icon.png")
    draw_icon(32).save(OUT / "favicon-32.png")
    draw_icon(256).save(
        Path(__file__).resolve().parent / "app.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("图标已生成：", sorted(p.name for p in OUT.glob("*.png")), "+ app.ico")


if __name__ == "__main__":
    main()
