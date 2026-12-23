"""在美版开场「Published by」画面底部叠加汉化署名。

规则遵循：
  - 12px 及以下用像素字体，不拉伸 → Fusion-Pixel 12px
  - 输出 PNG 不得大于原图
产物：
  work/pe2_home_us/mods/zh-Hans/backgrounds/startup/<hash>.png
"""
from __future__ import annotations

import os

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SRC = Path(r"./work/pe2_home_us/dumps/backgrounds/startup/3f9a035837eaad72.png")
DST = Path(r"./work/pe2_home_us/mods/zh-Hans/backgrounds/startup/3f9a035837eaad72.png")
FONT = Path(r"<FONT_AND_TOOLS_DIR>/像素字体/Fusion-Pixel_12px_等宽_简体_v2026.11.10.ttf")

LINES = ["哔哩哔哩：metalmouse 汉化/移植", "免费分享/请勿商用"]
GREY = (198, 198, 198)


def main() -> int:
    DST.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(SRC).convert("RGB")
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(FONT), 12)

    # 行高 13（12px 字 + 1 行距），整体贴底居中，留 10px 下边距
    lh = 13
    top = im.height - 12 - lh * len(LINES)
    for i, s in enumerate(LINES):
        w = d.textlength(s, font=font)
        x = (im.width - w) / 2
        d.text((x, top + i * lh), s, font=font, fill=GREY)

    im.save(DST, optimize=True)
    src_kb = SRC.stat().st_size / 1024
    dst_kb = DST.stat().st_size / 1024
    print(f"{DST}\n  {im.width}x{im.height}  原图 {src_kb:.1f}KB -> 输出 {dst_kb:.1f}KB")
    if dst_kb > src_kb:
        print("  !!! 超过原图大小")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
