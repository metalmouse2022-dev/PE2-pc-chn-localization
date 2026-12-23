#!/usr/bin/env python3
"""Exact Python port of pe2-lang-import's japanese.rs::import().
Aligns Japanese-base Simplified Chinese dialogue (.pe2cap2 + .pe2img + zh_glyphs.toml)
into USA CAP hashes and writes mods/zh-Hans/text/**/*.toml + report.txt.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

from zh_glyph_extractor import (
    extract_glyph_texels,
    load_flat_toml,
    parse_caps,
    parse_cell,
    parse_lines,
    parse_picture,
    u32_at,
)

UNKNOWN_CHAR = "〓"


def cap_hash(cap: bytes) -> int:
    """Exact port of japanese.rs::cap_hash (64-bit FNV-1a)."""
    c = u32_at(cap, 16)
    if c is None:
        end = len(cap)
    else:
        cnt = u32_at(cap, c) or 0
        end = min(c + 4 + cnt * 4, len(cap))
    h = 0xCBF29CE484222325
    for b in cap[:end]:
        h = ((h ^ b) * 0x0100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def has_glyphs(codes: List[int]) -> bool:
    return any((x & 0x8000) == 0 for x in codes)


def line_choices(codes: List[int]) -> List[int]:
    return [x for x in codes if (x & 0xFF00) == 0x8100]


def to_halfwidth_latin_digits(s: str) -> str:
    out: List[str] = []
    for ch in s:
        cp = ord(ch)
        if (0xFF21 <= cp <= 0xFF5A) or (0xFF10 <= cp <= 0xFF19):
            out.append(chr(cp - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def decode_line_text(codes: List[int], chars: Dict[int, str]) -> str:
    """Exact port of japanese.rs::text."""
    parts: List[str] = []
    color = 0
    for x in codes:
        if x == 0xFFFE:
            parts.append("\n")
        elif x == 0xFFFD:
            parts.append("{_}")
        elif (x & 0x8000) != 0:
            parts.append(f"{{{x:04X}}}")
        else:
            c = (x >> 10) & 0x1F
            if c != color:
                parts.append(f"{{color {c}}}")
                color = c
            parts.append(chars.get(x & 0x3FF, UNKNOWN_CHAR))
    return to_halfwidth_latin_digits("".join(parts)).rstrip("\n")


def toml_literal(text: str) -> str:
    """Exact port of dumps.rs::literal (fallback to basic multi-line if ''' appears)."""
    if "'''" not in text:
        return f"'''\n{text}'''"
    escaped = text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    return f'"""\n{escaped}"""'


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import Simplified Chinese dialogue into PE2 PC mod format (mods/zh-Hans/text/)."
    )
    parser.add_argument("--us-dumps", type=Path, required=True, help="USA dumps/ directory")
    parser.add_argument("--jp-dumps", type=Path, required=True, help="JP-Chinese dumps/ directory")
    parser.add_argument("--pages", type=Path, required=True, help="Path to upstream res/ja/pages.toml")
    parser.add_argument("--glyphs", type=Path, required=True, help="Path to filled zh_glyphs.toml")
    parser.add_argument("--out-mod", type=Path, required=True, help="Target mod directory (e.g. mods/zh-Hans)")
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Still write lines containing unrecognized glyphs (〓) for debugging/testing",
    )
    args = parser.parse_args()

    us_files = args.us_dumps / "files"
    jp_files = args.jp_dumps / "files"
    if not us_files.exists() or not jp_files.exists():
        print("[ERROR] Both --us-dumps/files and --jp-dumps/files must exist.", file=sys.stderr)
        return 1

    pages = load_flat_toml(args.pages)
    raw_glyphs = load_flat_toml(args.glyphs)
    glyphs = {k: v for k, v in raw_glyphs.items() if v}

    pictures: Dict[str, List[List[bytes]]] = {}
    report: List[str] = []
    unknown_hash_freq: Counter[str] = Counter()

    total_written = 0
    total_eligible = 0
    files_written = 0
    mismatched_files = 0
    skipped_unknown_lines = 0
    skipped_choice_lines = 0

    # 按 **CAP 哈希** 归并：一个文件里可能有多个 CAP（cap_idx 0..n），各有自己的哈希；
    # 而不同路径也可能放同一段对白（同哈希）。同哈希合并取每行最佳版本。
    decoded: Dict[int, tuple] = {}
    for file_key, page_val in sorted(pages.items()):
        key, rest = file_key.rsplit("/", 1)
        chunk_name, cap_idx_s = rest.split("-", 1)
        cap_idx = int(cap_idx_s)
        pic_name, col_idx_s = page_val.split("#", 1)
        col_idx = int(col_idx_s)
        us_path = us_files / key / f"{chunk_name}.pe2cap2"
        jp_path = jp_files / key / f"{chunk_name}.pe2cap2"
        if not us_path.exists() or not jp_path.exists():
            report.append(f"{file_key}: not in both releases, stays English")
            continue
        us_caps = parse_caps(us_path.read_bytes())
        jp_caps = parse_caps(jp_path.read_bytes())
        if cap_idx >= len(us_caps) or cap_idx >= len(jp_caps):
            report.append(f"{file_key}: CAP index {cap_idx} missing in one release, stays English")
            continue
        mine = us_caps[cap_idx]
        theirs = jp_caps[cap_idx]
        my_lines = parse_lines(mine)
        their_lines = parse_lines(theirs)
        if len(my_lines) != len(their_lines):
            mismatched_files += 1
            report.append(
                f"{file_key}: {len(their_lines)} lines in JP-ZH vs {len(my_lines)} in USA, stays English"
            )
            continue
        if pic_name not in pictures:
            pic_path = jp_files / f"{pic_name}.pe2img"
            if not pic_path.exists():
                report.append(f"{file_key}: missing glyph picture {pic_path.name}, stays English")
                continue
            pictures[pic_name] = parse_picture(pic_path.read_bytes())
        cols_data = pictures[pic_name]
        column = cols_data[col_idx] if col_idx < len(cols_data) else []
        cell_indices = {x & 0x3FF for _, codes in their_lines for x in codes if (x & 0x8000) == 0}
        chars: Dict[int, str] = {}
        cell_hashes: Dict[int, str] = {}
        for ci in cell_indices:
            c = parse_cell(theirs, ci)
            if c is None:
                continue
            ghash, _ = extract_glyph_texels(column, c)
            cell_hashes[ci] = ghash
            if ghash in glyphs:
                chars[ci] = glyphs[ghash][0]
        h = cap_hash(mine)
        rel = f"{key}/{chunk_name}-{cap_idx}"
        slot = decoded.setdefault(h, (rel, {}))
        best = slot[1]
        for (my_rec, my_codes), (_, their_codes) in zip(my_lines, their_lines):
            if not has_glyphs(my_codes) or not has_glyphs(their_codes):
                continue
            total_eligible += 1
            for x in their_codes:
                if (x & 0x8000) == 0:
                    ci = x & 0x3FF
                    if ci not in chars and ci in cell_hashes:
                        unknown_hash_freq[cell_hashes[ci]] += 1
            if line_choices(my_codes) != line_choices(their_codes):
                skipped_choice_lines += 1
                report.append(f"{file_key} record 0x{my_rec:04X}: choice codes differ, stays English")
                continue
            text_out = decode_line_text(their_codes, chars)
            if UNKNOWN_CHAR in text_out and not args.allow_partial:
                skipped_unknown_lines += 1
                report.append(f"{file_key} record 0x{my_rec:04X}: contains unknown glyph, stays English")
                continue
            prev = best.get(my_rec)
            better = (
                prev is None
                or (UNKNOWN_CHAR in prev and UNKNOWN_CHAR not in text_out)
                or (UNKNOWN_CHAR not in text_out and UNKNOWN_CHAR not in prev and len(text_out) > len(prev))
            )
            if better:
                best[my_rec] = text_out

    for h, (rel, best) in decoded.items():
        if not best:
            continue
        out_path = args.out_mod / "text" / (rel + ".toml")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        body = [f'cap = "{h:016x}"\n']
        for rec, text in sorted(best.items()):
            body.append(f"\n[[line]]\nrecord = 0x{rec:04X}\ntext = {toml_literal(text)}\n")
        out_path.write_text("".join(body), encoding="utf-8")
        total_written += len(best)
        files_written += 1

    # Append Top-50 missing glyph hashes to report.txt for fast iteration
    report.append("")
    report.append("=== Top-50 Unrecognized Glyph Hashes (fill these in zh_glyphs.toml first) ===")
    for ghash, freq in unknown_hash_freq.most_common(50):
        report.append(f'"{ghash}" = ""  # blocked {freq} occurrences')

    args.out_mod.mkdir(parents=True, exist_ok=True)
    (args.out_mod / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")

    cov = (total_written / total_eligible * 100.0) if total_eligible else 0.0
    print("=== Dialogue Import Complete ===")
    print(f"  TOML files written       : {files_written}")
    print(f"  Lines imported / eligible: {total_written} / {total_eligible} ({cov:.1f}%)")
    print(f"  Skipped (unknown glyph)  : {skipped_unknown_lines}")
    print(f"  Skipped (choice mismatch): {skipped_choice_lines}")
    print(f"  Mismatched-line files    : {mismatched_files}")
    print(f"  Unique missing hashes    : {len(unknown_hash_freq)}")
    print(f"  Report saved to          : {args.out_mod / 'report.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
