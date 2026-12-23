#!/usr/bin/env python3
"""Validate mods/zh-Hans/, generate mod.toml + speakers.toml template, and assemble
a portable relative-path green PC release directory (strictly excluding disc images).
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore

FORBIDDEN_DISC_EXTS = {".bin", ".img", ".iso", ".chd", ".pbp", ".mdf", ".mds"}

DEFAULT_SPEAKERS_TOML = '''# Speaker name labels rendered by mods/labels.rs (using fonts/captions.ttf)
# 注意：labels.rs 用 toml::from_str::<HashMap<String,String>> 读取，必须是顶层键值，
# 不能写成 [speakers] 表格段，否则整份解析失败、人名翻译全部失效。
"Aya" = "阿雅"
"Kyle" = "凯尔"
"Pierce" = "皮尔斯"
"Douglas" = "道格拉斯"
"Gary" = "加里"
"Rupert" = "鲁伯特"
"Jodie" = "乔迪"
"Baldwin" = "鲍德温"
"Eric" = "埃里克"
"Eve" = "伊芙"
"No. 9" = "9号"
"Flint" = "弗林特"
"Mr. Douglas" = "道格拉斯先生"
"Soldier" = "士兵"
"SWAT" = "特警"
"Woman" = "女子"
"Man" = "男子"
"Voice" = "声音"
'''

DEFAULT_MOD_TOML = '''name = "简体中文 (Simplified Chinese)"
description = "基于日版汉化剧情文本移植的《寄生前夜 2》PC 简体中文语言 Mod"
enabled = true
'''

DEFAULT_PE2_TOML = '''# Parasite Eve II PC 便携版配置（相对路径，随 portable.txt 生效）
[general]
# 三项都是中文 mod 生效的必要条件，缺一即静默回退英文：
#   1) experimental = true  —— mod 加载总开关
#   2) [video] scale > 1    —— 高清字体仅在 above_console() 时介入
#   3) [mods] enabled = true
# 注意：[general] language 只影响 PE2PC 自带界面（启动器、暂停菜单），
# 官方只认 "en"/"pt"/"fr"/"es"/"de"/"it"，不支持中文；界面中文化由
# mod 的 text/ 目录覆盖，因此此处不设 language。
experimental = true

[discs]
disc1 = "discs/pe2_us_disc1.chd"
disc2 = "discs/pe2_us_disc2.chd"

[memcard]
slot1 = "memcards/slot1.mcd"

[video]
# mod 字体仅在 above_console() 时介入（gpu::scale() > 1），默认 scale=1 不会启用。
scale = 4

[mods]
enabled = true
'''

DISCS_README = """请将正版美版《寄生前夜 2》双盘镜像放入本目录（本绿色包不包含任何游戏光盘镜像）：

- Disc 1（SLUS-01042）：推荐命名为 pe2_us_disc1.chd（或 .cue + .bin）
- Disc 2（SLUS-01055）：推荐命名为 pe2_us_disc2.chd（或 .cue + .bin）

如果文件名不同，可在首次启动 pe2.exe 时在中文启动器界面中手动选择两张美版镜像，
或直接修改根目录的 pe2.toml 中 disc1 / disc2 相对路径。
"""

PORTABLE_README = """《寄生前夜 2》PC 简体中文便携绿色版使用说明

1. 将美版 Disc 1（SLUS-01042）与 Disc 2（SLUS-01055）放入 discs\\ 目录。
2. 直接双击 pe2.exe 启动（根目录 portable.txt 确保所有存档、配置与 Mod 仅保存在当前目录）。
3. 如首次启动提示选择光盘，指向 discs\\ 内的美版双盘即可。
4. 简体中文剧情 Mod 位于 mods\\zh-Hans\\，默认已启用。
"""


def validate_mod_tomls(mod_dir: Path) -> tuple[int, list[str]]:
    errors: list[str] = []
    checked = 0
    for p in sorted(mod_dir.rglob("*.toml")):
        checked += 1
        text = p.read_text(encoding="utf-8")
        if tomllib is not None:
            try:
                tomllib.loads(text)
            except Exception as exc:
                errors.append(f"TOML syntax error in {p}: {exc}")
                continue
        # Basic check for unbalanced curly braces in control codes
        for line_no, ln in enumerate(text.splitlines(), 1):
            if ln.count("{") != ln.count("}"):
                # Ignore comment lines
                if not ln.lstrip().startswith("#"):
                    errors.append(f"Unbalanced braces in {p}:{line_no}: {ln[:80]}")
    return checked, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and assemble portable PE2 PC Chinese release.")
    parser.add_argument("--pe2-exe", type=Path, required=True, help="Compiled pe2.exe path")
    parser.add_argument("--mod-dir", type=Path, required=True, help="Prepared mods/zh-Hans directory")
    parser.add_argument("--ui-font", type=Path, default=None, help="CJK UI font (.ttf/.otf) for fonts/ui_cjk.ttf")
    parser.add_argument("--caption-font", type=Path, default=None, help="CJK dialogue font for mods/zh-Hans/fonts/captions.ttf")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output portable folder (e.g. dist/PE2-PC-ZH-Portable)")
    parser.add_argument("--overwrite-speakers", action="store_true", help="Overwrite existing text/speakers.toml")
    args = parser.parse_args()

    if not args.pe2_exe.exists():
        print(f"[ERROR] pe2.exe not found: {args.pe2_exe}", file=sys.stderr)
        return 1
    if not args.mod_dir.exists():
        print(f"[ERROR] Mod directory not found: {args.mod_dir}", file=sys.stderr)
        return 1

    # Ensure mod.toml & text/speakers.toml exist inside mod_dir
    mod_toml = args.mod_dir / "mod.toml"
    if not mod_toml.exists():
        mod_toml.write_text(DEFAULT_MOD_TOML, encoding="utf-8")
        print(f"[INFO] Created {mod_toml}")

    speakers_toml = args.mod_dir / "text" / "speakers.toml"
    if args.overwrite_speakers or not speakers_toml.exists():
        speakers_toml.parent.mkdir(parents=True, exist_ok=True)
        speakers_toml.write_text(DEFAULT_SPEAKERS_TOML, encoding="utf-8")
        print(f"[INFO] Wrote {speakers_toml}")

    if args.caption_font and args.caption_font.exists():
        cap_font_dst = args.mod_dir / "fonts" / f"captions{args.caption_font.suffix.lower()}"
        cap_font_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.caption_font, cap_font_dst)
        print(f"[INFO] Copied caption font -> {cap_font_dst}")

    checked, errors = validate_mod_tomls(args.mod_dir)
    if errors:
        print(f"[ERROR] Validation failed ({len(errors)} issues across {checked} TOML files):", file=sys.stderr)
        for e in errors[:20]:
            print(f"  - {e}", file=sys.stderr)
        return 2
    print(f"[OK  ] Validated {checked} TOML files in {args.mod_dir}")

    # Assemble portable directory
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.pe2_exe, out / "pe2.exe")
    (out / "portable.txt").write_text("Portable mode enabled.\n", encoding="utf-8")

    pe2_toml_path = out / "pe2.toml"
    if not pe2_toml_path.exists():
        pe2_toml_path.write_text(DEFAULT_PE2_TOML, encoding="utf-8")

    if args.ui_font and args.ui_font.exists():
        ui_dst = out / "fonts" / f"ui_cjk{args.ui_font.suffix.lower()}"
        ui_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.ui_font, ui_dst)
        print(f"[INFO] Copied UI font -> {ui_dst}")

    dst_mod = out / "mods" / "zh-Hans"
    if dst_mod.exists():
        shutil.rmtree(dst_mod)
    shutil.copytree(args.mod_dir, dst_mod)

    discs_dir = out / "discs"
    discs_dir.mkdir(parents=True, exist_ok=True)
    (discs_dir / "README.txt").write_text(DISCS_README, encoding="utf-8")
    (out / "memcards").mkdir(parents=True, exist_ok=True)
    (out / "README_CN.txt").write_text(PORTABLE_README, encoding="utf-8")

    # Safety check: verify zero disc images were accidentally placed in out_dir
    bad_files = [p for p in out.rglob("*") if p.is_file() and p.suffix.lower() in FORBIDDEN_DISC_EXTS]
    if bad_files:
        print("[ERROR] Forbidden disc image files detected inside portable output:", file=sys.stderr)
        for bf in bad_files:
            print(f"  - {bf}", file=sys.stderr)
        return 3

    print(f"=== Portable Release Assembled: {out.resolve()} ===")
    print("  Verified: portable.txt present, relative pe2.toml ready, zero disc images bundled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
