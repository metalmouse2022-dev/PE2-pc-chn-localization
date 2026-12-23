"""生成 res/lang/zh.toml（自然中文版）。

新的双字节方案（cjkfont.rs）下汉字上限 8,836 个，不必再缩译；
菜单文案按正常中文书写，一行仍受 63 字节（≈31 汉字）限制。
"""
from __future__ import annotations

import os

import tomllib
from pathlib import Path

PE2 = Path(os.environ.get("PE2_ROOT", ".")).resolve()
RES = PE2 / "work/pe2-pc-port/crates/pe2-host/res"

# 原文 -> 中文。原文必须与 fr.toml 完全一致（含字面 \n），按顺序配对校验。
ENTRIES = [
    ("PAUSE", "暂停"),
    ("Resume", "继续游戏"),
    ("Save", "存档"),
    ("Options", "设置"),
    ("Moved to the item box.", "已放入道具箱。"),
    ("Quantity", "数量"),
    ("Set the number with the directional\nbuttons. } button to confirm.", "用方向键选择数量，\n按 } 键确认。"),
    ("Quit to title", "返回标题画面"),
    ("Quit game", "退出游戏"),
    ("QUIT TO TITLE", "返回标题画面"),
    ("QUIT GAME", "退出游戏"),
    ("No", "否"),
    ("Yes", "是"),
    ("OPTIONS", "设置"),
    ("(restart)", "（重启）"),
    ("Video", "画面"),
    ("Audio", "声音"),
    ("Controls", "操作"),
    ("Gameplay", "玩法"),
    ("Cheats", "作弊"),
    ("VIDEO", "画面"),
    ("AUDIO", "声音"),
    ("CONTROLS", "操作"),
    ("GAMEPLAY", "玩法"),
    ("CHEATS", "作弊"),
    ("Resolution", "分辨率"),
    ("60 fps motion", "60 帧动态"),
    ("Off", "关"),
    ("On", "开"),
    ("3D textures", "3D 材质"),
    ("Sharp", "锐利"),
    ("Smooth", "平滑"),
    ("Backgrounds", "背景"),
    ("CRT look", "CRT 效果"),
    ("Integer scaling", "整数倍缩放"),
    ("Full screen", "全屏"),
    ("HD fonts", "高清字体"),
    ("Volume", "音量"),
    ("Movement", "移动方式"),
    ("Tank", "坦克式"),
    ("Modern", "现代式"),
    ("Quick turn", "快速转身"),
    ("Vibration", "震动"),
    ("Fast camera changes", "快速切换视角"),
    ("Skip intro", "跳过开场"),
    ("Instant text", "瞬间文字"),
    ("Fast doors", "快速开门"),
    ("Unified item boxes", "统一道具箱"),
    ("Bigger inventory", "扩大背包"),
    ("Full inventory to box", "背包满时入箱"),
    ("Stack items", "道具叠加"),
    ("Save anywhere", "随时存档"),
    ("Always critical", "必定暴击"),
    ("Infinite HP", "无限 HP"),
    ("One-hit kills", "一击必杀"),
    ("Infinite MP", "无限 MP"),
]


def main() -> int:
    fr = tomllib.loads((RES / "lang/fr.toml").read_text(encoding="utf-8"))["string"]
    # 刻意不译 5 条：Lv.（装备栏窄格）+ FIRE/WIND/WATER/EARTH（由 fontsheets
    # 把名字画进图里，中文会串位），它们保持英文。
    assert len(fr) == len(ENTRIES) + 5, (len(fr), len(ENTRIES))

    # 逐条核对原文：只跳过 "Lv."（在装备栏的窄格里，中文会挤）。
    lines = [
        "# PE2PC 自带界面（暂停菜单 / 设置 / 作弊）的简体中文。",
        "# 汉字由 mods/cjkfont.rs 编成双字节、host 侧现画（textdraw.c 的 PC_PORT 分支），",
        "# 不再受游戏字体页容量限制；一行最多 63 字节（约 31 个汉字）。",
        "# 未列出的条目显示英文原文。",
        "",
    ]
    skipped = 0
    for (orig, zh) in ENTRIES:
        src = next((s for s in fr if s["original"] == orig), None)
        if src is None:
            print(f"!! 原文对不上：{orig!r}")
            return 1
        lines.append("[[string]]")
        if "\n" in orig:
            lines.append("original = '''" + orig + "'''")
        else:
            lines.append("original = '" + orig + "'")
        if "\n" in zh:
            lines.append('text = """' + zh + '"""')
        else:
            lines.append('text = "' + zh + '"')
        lines.append("")

    out = RES / "lang/zh.toml"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    chars = {c for _, zh in ENTRIES for c in zh if "\u4e00" <= c <= "\u9fff"}
    print(f"写出 {len(ENTRIES)} 条，唯一汉字 {len(chars)} 个（跳过 {skipped} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
