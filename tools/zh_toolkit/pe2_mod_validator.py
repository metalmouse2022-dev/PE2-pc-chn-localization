#!/usr/bin/env python3
"""PE2PC 中文 Mod 自检工具（需要 Python 3.11+，仅用标准库）。

校验内容：
1. mod.toml 语法与基本字段检查。
2. fonts/captions.ttf 或 .otf 存在性检查（中文对话必选项）。
3. text/**/*.toml 语法校验 + 对话控制码（{...}）一致性校验（防止丢失选项码 {81NN}/{82NN}/{83NN} 或颜色码导致异常）。
4. strings/**/*.toml 语法校验 + 多行文本行数一致性校验（PE2PC 要求译文行数必须与 original 一致，否则只读首行）。
5. 输出覆盖率与问题清单。

用法：
  python3 pe2_mod_validator.py path/to/mods/zh-Hans
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

CONTROL_RE = re.compile(r"\{[^{}]+\}")


def extract_controls(text: str) -> list[str]:
    # 忽略普通窄空格 {_} 的数量增减，重点保护功能控制码（颜色、选项、镜头、图标等）
    return [m.group(0) for m in CONTROL_RE.finditer(text) if m.group(0) != "{_}"]


def validate_mod(mod_dir: Path) -> int:
    errors: list[str] = []
    warnings: list[str] = []

    if not mod_dir.is_dir():
        print(f"[错误] 目录不存在: {mod_dir}", file=sys.stderr)
        return 1

    # 1. mod.toml
    mod_toml = mod_dir / "mod.toml"
    if mod_toml.is_file():
        try:
            meta = tomllib.loads(mod_toml.read_text(encoding="utf-8"))
            print(f"Mod 名称: {meta.get('name', '(未命名)')} | 版本: {meta.get('version', '-')}")
        except Exception as exc:
            errors.append(f"mod.toml 解析失败: {exc}")
    else:
        warnings.append("未找到 mod.toml（虽为可选，但建议填写 name/version/enabled）")

    # 2. fonts/captions.{ttf,otf}
    fonts_dir = mod_dir / "fonts"
    has_cap_font = any((fonts_dir / n).is_file() for n in ("captions.ttf", "captions.otf"))
    if not has_cap_font:
        warnings.append("未找到 fonts/captions.ttf 或 fonts/captions.otf：中文对话将无法通过高清字体渲染！")
    else:
        print("对话字体: 已检测到 fonts/captions.ttf 或 .otf")

    # 3. text/**/*.toml
    text_dir = mod_dir / "text"
    dlg_total = 0
    dlg_translated = 0
    if text_dir.is_dir():
        for p in sorted(text_dir.rglob("*.toml")):
            if p.name.lower() == "speakers.toml":
                try:
                    sp = tomllib.loads(p.read_text(encoding="utf-8"))
                    print(f"说话人名表: {len(sp)} 条 ({p.relative_to(mod_dir)})")
                except Exception as exc:
                    errors.append(f"{p.relative_to(mod_dir)} 解析失败: {exc}")
                continue
            try:
                data = tomllib.loads(p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{p.relative_to(mod_dir)} 解析失败: {exc}")
                continue
            if "cap" not in data:
                warnings.append(f"{p.relative_to(mod_dir)} 缺少顶层 cap 字段")
            for idx, entry in enumerate(data.get("line", []), start=1):
                dlg_total += 1
                orig = str(entry.get("original", ""))
                trans = str(entry.get("text", ""))
                if not trans.strip():
                    continue
                dlg_translated += 1
                c_orig = extract_controls(orig)
                c_trans = extract_controls(trans)
                if c_orig != c_trans:
                    rec = entry.get("record", idx)
                    errors.append(
                        f"{p.relative_to(mod_dir)} record={rec}: 控制码不一致 orig={c_orig} vs text={c_trans}"
                    )

    # 4. strings/**/*.toml
    strings_dir = mod_dir / "strings"
    str_total = 0
    str_translated = 0
    if strings_dir.is_dir():
        for p in sorted(strings_dir.rglob("*.toml")):
            try:
                data = tomllib.loads(p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{p.relative_to(mod_dir)} 解析失败: {exc}")
                continue
            for idx, entry in enumerate(data.get("string", []), start=1):
                str_total += 1
                orig = str(entry.get("original", ""))
                trans = str(entry.get("text", ""))
                if not trans.strip():
                    continue
                str_translated += 1
                # 非单文件物品详情（txt-xxx.toml 允许不同行数）时检查行数一致
                if not p.name.lower().startswith("txt-"):
                    orig_lines = orig.count("\n") + 1
                    trans_lines = trans.count("\n") + 1
                    if orig_lines != trans_lines:
                        errors.append(
                            f"{p.relative_to(mod_dir)} #{idx}: 行数不一致 (orig={orig_lines}, text={trans_lines})，"
                            f"PE2PC 将仅读取首行"
                        )

    print(f"对话统计: 已翻译 {dlg_translated}/{dlg_total} 条")
    print(f"菜单统计: 已翻译 {str_translated}/{str_total} 条")

    if warnings:
        print(f"\n[警告] 共 {len(warnings)} 条:")
        for w in warnings[:30]:
            print(f"  - {w}")
    if errors:
        print(f"\n[错误] 共 {len(errors)} 条:")
        for e in errors[:50]:
            print(f"  - {e}")
        if len(errors) > 50:
            print(f"  ... 其余 {len(errors) - 50} 条已省略")
        return 2

    print("\n校验通过：未发现语法、控制码或行数错误。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PE2PC 中文 Mod 语法、控制码与行数校验工具")
    parser.add_argument("mod_dir", type=Path, help="Mod 根目录（例如 mods/zh-Hans）")
    args = parser.parse_args()
    return validate_mod(args.mod_dir)


if __name__ == "__main__":
    raise SystemExit(main())
