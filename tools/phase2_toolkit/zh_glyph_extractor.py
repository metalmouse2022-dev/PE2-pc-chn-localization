#!/usr/bin/env python3
"""Exact Python port of pe2-lang-import's japanese.rs + dumps.rs::lzss_at for
extracting deduplicated Chinese glyph bitmaps from a Japanese-base fan-translated
Parasite Eve II dump (dumps/files/*.pe2cap2 & *.pe2img).

Outputs:
  - <out_dir>/zh_glyphs.toml         Starter glyph map (pre-filled with upstream JA matches)
  - <out_dir>/glyph_index.json       Metadata for all unmatched glyphs sorted by frequency
  - <out_dir>/atlas/glyph_atlas_*.png  4x-upscaled numbered contact sheets for batch OCR/VLM
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore

try:
    from PIL import Image, ImageDraw  # type: ignore
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ---------------------------------------------------------------------------
# Minimal TOML key-value reader fallback for simple flat tables (Python <3.11)
# ---------------------------------------------------------------------------

def load_flat_toml(path: Path) -> Dict[str, str]:
    text = path.read_text(encoding="utf-8")
    if tomllib is not None:
        data = tomllib.loads(text)
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
    out: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r'^"([^"]+)"\s*=\s*"((?:\\.|[^"\\])*)"', line)
        if m:
            key = m.group(1)
            val = bytes(m.group(2), "utf-8").decode("unicode_escape")
            out[key] = val
    return out


# ---------------------------------------------------------------------------
# Exact binary parsers ported from crates/pe2-lang-import/src/{dumps,japanese}.rs
# ---------------------------------------------------------------------------

def u16_at(data: bytes, at: int) -> Optional[int]:
    if at < 0 or at + 2 > len(data):
        return None
    return struct.unpack_from("<H", data, at)[0]


def u32_at(data: bytes, at: int) -> Optional[int]:
    if at < 0 or at + 4 > len(data):
        return None
    return struct.unpack_from("<I", data, at)[0]


def lzss_at(stream: bytes, start: int) -> Tuple[bytes, int]:
    """Exact port of dumps.rs::lzss_at."""
    ring = bytearray(256)
    nxt = 0
    out = bytearray()
    pos = start
    byte = 0
    mask = 0
    slen = len(stream)

    def read_bits(n: int) -> Optional[int]:
        nonlocal pos, byte, mask
        v = 0
        for _ in range(n):
            if mask == 0:
                if pos >= slen:
                    return None
                byte = stream[pos]
                pos += 1
                mask = 0x80
            v = (v << 1) | (1 if (byte & mask) else 0)
            mask >>= 1
        return v

    while True:
        literal = read_bits(1)
        if literal is None:
            break
        if literal == 1:
            b = read_bits(8)
            if b is None:
                break
            ring[nxt] = b
            nxt = (nxt + 1) & 0xFF
            out.append(b)
            continue
        offset = read_bits(8)
        if offset is None or offset == 0:
            break
        length = read_bits(4)
        if length is None:
            break
        at = (offset - 1) & 0xFF
        for _ in range(length + 2):
            b = ring[at]
            ring[nxt] = b
            nxt = (nxt + 1) & 0xFF
            out.append(b)
            at = (at + 1) & 0xFF
    return bytes(out), pos


def parse_caps(chunk: bytes) -> List[bytes]:
    """Exact port of japanese.rs::caps."""
    DATA = 0x7F0
    slots: List[Tuple[int, int, int]] = []
    for k in range(50):
        off = k * 16
        if off + 16 > len(chunk):
            break
        kind = chunk[off]
        if kind == 0:
            continue
        size = u32_at(chunk, off + 4)
        dest = u32_at(chunk, off + 8)
        if size is None or dest is None:
            continue
        slots.append((kind, size, dest))
    if not slots:
        return []
    base = min(s[2] for s in slots)
    out: List[bytes] = []
    clen = len(chunk)
    for kind, size, dest in slots:
        if kind != 3:
            continue
        at = min(DATA + dest - base, clen)
        cap = chunk[at : min(at + size, clen)]
        if cap.startswith(b"CAP"):
            out.append(cap)
    return out


def parse_lines(cap: bytes) -> List[Tuple[int, List[int]]]:
    """Exact port of japanese.rs::lines. Returns list of (record_offset, codes)."""
    script = u32_at(cap, 12)
    if script is None:
        return []
    count_u16 = u16_at(cap, script)
    if count_u16 is None:
        return []
    # Rust: count as i16 .max(0)
    count = struct.unpack("<h", struct.pack("<H", count_u16))[0]
    if count < 0:
        count = 0
    at = script + 0x10
    out: List[Tuple[int, List[int]]] = []
    for _ in range(count):
        text_off = u32_at(cap, at + 8)
        if text_off is None:
            break
        if text_off == 0xFFFFFFFF:
            at += 24
            continue
        codes: List[int] = []
        q = text_off
        while True:
            v = u16_at(cap, q)
            if v is None or v == 0xFFFF:
                break
            codes.append(v)
            q += 2
        out.append((at, codes))
        at += 12
    return out


def parse_cell(cap: bytes, idx: int) -> Optional[Tuple[int, int, int, int]]:
    base = u32_at(cap, 8)
    if base is None:
        return None
    at = base + 4 * idx
    if at + 4 > len(cap):
        return None
    return cap[at], cap[at + 1], cap[at + 2], cap[at + 3]


def parse_picture(data: bytes) -> List[List[bytes]]:
    """Exact port of japanese.rs::picture.
    Returns columns -> rows (each row is 128 bytes = 256 4-bit texels).
    """
    entries: List[int] = []
    at = 0
    end_y = 0
    while True:
        x = u16_at(data, at)
        y = u16_at(data, at + 2)
        offset = u32_at(data, at + 4)
        if x is None or y is None or offset is None:
            break
        at += 8
        if x == 0xFFFF:
            end_y = y
            break
        entries.append(offset)
    if not entries:
        return []
    first = entries[0]
    if len(entries) == 1 and end_y == 0xFFFF:
        height = 0x40
    elif len(entries) == 1 and (end_y & 0x8000) != 0:
        height = end_y & 0x7FFF
    else:
        height = 0x100

    stream = data[first:] if first < len(data) else b""
    strips: List[bytes] = []
    p = 0
    slen = len(stream)
    while True:
        while p < slen and stream[p] == 0:
            p += 1
        if p >= slen:
            break
        strip, end = lzss_at(stream, p)
        if not strip:
            break
        if len(strip) < 0x1000:
            strip = strip + bytes(0x1000 - len(strip))
        else:
            strip = strip[:0x1000]
        strips.append(strip)
        p = end

    strip_idx = 0
    strips_per_col = (height + 31) // 32
    columns: List[List[bytes]] = []
    zero_strip = bytes(0x1000)
    for _ in entries:
        rows: List[bytes] = []
        for _ in range(strips_per_col):
            st = strips[strip_idx] if strip_idx < len(strips) else zero_strip
            strip_idx += 1
            for r in range(0, 0x1000, 128):
                rows.append(st[r : r + 128])
        columns.append(rows[:height])
    return columns


def extract_glyph_texels(column: List[bytes], cell: Tuple[int, int, int, int]) -> Tuple[str, bytes]:
    """Exact port of japanese.rs::glyph_hash. Returns (12-char sha1 hex, texels_bytes)."""
    u, v, w, h = cell
    buf = bytearray([w, h])
    texels = bytearray()
    col_len = len(column)
    for y in range(v, v + h):
        row = column[y] if y < col_len else None
        rlen = len(row) if row is not None else 0
        for x in range(u, u + w):
            bx = x >> 1
            b = row[bx] if (row is not None and bx < rlen) else 0
            nibble = (b & 0x0F) if (x & 1) == 0 else (b >> 4)
            buf.append(nibble)
            texels.append(nibble)
    digest = hashlib.sha1(buf).hexdigest()[:12]
    return digest, bytes(texels)


# ---------------------------------------------------------------------------
# Pure-Python PNG writer (fallback when Pillow is not installed)
# ---------------------------------------------------------------------------

def write_grayscale_png(path: Path, width: int, height: int, pixels: bytearray) -> None:
    """Write an 8-bit grayscale PNG using only Python stdlib."""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    raw = bytearray()
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        raw.extend(pixels[y * width : (y + 1) * width])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png_bytes)


def render_atlas_page(
    path: Path,
    items: List[dict],
    cols: int = 10,
    rows: int = 10,
    scale: int = 4,
) -> None:
    """Render up to cols*rows glyphs onto a high-contrast white-bg contact sheet."""
    max_w = max((it["w"] for it in items), default=16)
    max_h = max((it["h"] for it in items), default=16)
    cell_w = max(max_w * scale + 16, 80)
    cell_h = max(max_h * scale + 28, 92)
    img_w = cols * cell_w + 1
    img_h = rows * cell_h + 1

    if HAS_PIL:
        im = Image.new("L", (img_w, img_h), 255)
        draw = ImageDraw.Draw(im)
        for r in range(rows + 1):
            y = r * cell_h
            draw.line([(0, y), (img_w - 1, y)], fill=180)
        for c in range(cols + 1):
            x = c * cell_w
            draw.line([(x, 0), (x, img_h - 1)], fill=180)

        for idx, it in enumerate(items):
            r, c = divmod(idx, cols)
            x0 = c * cell_w
            y0 = r * cell_h
            label = f"{it['id']:04d} ({r},{c})"
            draw.text((x0 + 4, y0 + 2), label, fill=90)
            gw, gh = it["w"], it["h"]
            texels: bytes = it["texels"]
            ox = x0 + (cell_w - gw * scale) // 2
            oy = y0 + 18 + (cell_h - 20 - gh * scale) // 2
            for gy in range(gh):
                for gx in range(gw):
                    nib = texels[gy * gw + gx]
                    # High-contrast grayscale: 0 -> 255 (white), 15 -> 0 (black)
                    gray = 255 if nib == 0 else max(0, 220 - nib * 15)
                    if gray < 255:
                        draw.rectangle(
                            [ox + gx * scale, oy + gy * scale, ox + (gx + 1) * scale - 1, oy + (gy + 1) * scale - 1],
                            fill=gray,
                        )
        im.save(path)
        return

    # Pure-stdlib grayscale PNG fallback (with clean grid lines, no text dependency)
    buf = bytearray([255] * (img_w * img_h))
    for r in range(rows + 1):
        y = r * cell_h
        for x in range(img_w):
            buf[y * img_w + x] = 180
    for c in range(cols + 1):
        x = c * cell_w
        for y in range(img_h):
            buf[y * img_w + x] = 180

    for idx, it in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = c * cell_w
        y0 = r * cell_h
        gw, gh = it["w"], it["h"]
        texels = it["texels"]
        ox = x0 + (cell_w - gw * scale) // 2
        oy = y0 + (cell_h - gh * scale) // 2
        for gy in range(gh):
            for gx in range(gw):
                nib = texels[gy * gw + gx]
                gray = 255 if nib == 0 else max(0, 220 - nib * 15)
                if gray < 255:
                    for dy in range(scale):
                        row_off = (oy + gy * scale + dy) * img_w + ox + gx * scale
                        for dx in range(scale):
                            buf[row_off + dx] = gray
    write_grayscale_png(path, img_w, img_h, buf)


def toml_escape(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract deduplicated Chinese dialogue glyphs and generate numbered 4x atlas PNGs."
    )
    parser.add_argument("--jp-dumps", type=Path, required=True, help="Path to JP-Chinese dumps/ directory")
    parser.add_argument("--pages", type=Path, required=True, help="Path to upstream res/ja/pages.toml")
    parser.add_argument("--ja-glyphs", type=Path, default=None, help="Optional upstream res/ja/glyphs.toml for pre-matching")
    parser.add_argument("--existing-zh", type=Path, default=None, help="Optional existing zh_glyphs.toml to preserve filled entries")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory (e.g. work/zh_glyphs)")
    parser.add_argument("--cols", type=int, default=10, help="Atlas columns per page (default 10)")
    parser.add_argument("--rows", type=int, default=10, help="Atlas rows per page (default 10)")
    parser.add_argument("--scale", type=int, default=4, help="Pixel upscale factor (default 4)")
    args = parser.parse_args()

    files_dir = args.jp_dumps / "files"
    if not files_dir.exists():
        print(f"[ERROR] Missing {files_dir}. Run pe2.exe --extract files on JP-Chinese discs first!", file=sys.stderr)
        return 1

    pages = load_flat_toml(args.pages)
    ja_glyphs = load_flat_toml(args.ja_glyphs) if (args.ja_glyphs and args.ja_glyphs.exists()) else {}
    existing_zh = load_flat_toml(args.existing_zh) if (args.existing_zh and args.existing_zh.exists()) else {}

    pictures: Dict[str, List[List[bytes]]] = {}
    glyph_counts: Counter[str] = Counter()
    glyph_meta: Dict[str, dict] = {}
    glyph_samples: Dict[str, List[str]] = defaultdict(list)

    missing_files = 0
    for file_key, page_val in sorted(pages.items()):
        key, rest = file_key.rsplit("/", 1)
        chunk_name, cap_idx_s = rest.split("-", 1)
        cap_idx = int(cap_idx_s)
        pic_name, col_idx_s = page_val.split("#", 1)
        col_idx = int(col_idx_s)

        cap_path = files_dir / key / f"{chunk_name}.pe2cap2"
        if not cap_path.exists():
            missing_files += 1
            continue
        cap_list = parse_caps(cap_path.read_bytes())
        if cap_idx >= len(cap_list):
            missing_files += 1
            continue
        cap = cap_list[cap_idx]

        if pic_name not in pictures:
            pic_path = files_dir / f"{pic_name}.pe2img"
            if not pic_path.exists():
                missing_files += 1
                continue
            pictures[pic_name] = parse_picture(pic_path.read_bytes())

        cols_data = pictures[pic_name]
        column = cols_data[col_idx] if col_idx < len(cols_data) else []

        # Count actual usage frequency across all dialogue lines
        cell_usage: Counter[int] = Counter()
        for _, codes in parse_lines(cap):
            for x in codes:
                if (x & 0x8000) == 0:
                    cell_usage[x & 0x3FF] += 1

        for cell_idx, cnt in cell_usage.items():
            c = parse_cell(cap, cell_idx)
            if c is None:
                continue
            ghash, texels = extract_glyph_texels(column, c)
            glyph_counts[ghash] += cnt
            if ghash not in glyph_meta:
                glyph_meta[ghash] = {
                    "hash": ghash,
                    "w": c[2],
                    "h": c[3],
                    "is_blank": all(b == 0 for b in texels),
                    "texels": texels,
                }
            if len(glyph_samples[ghash]) < 3 and file_key not in glyph_samples[ghash]:
                glyph_samples[ghash].append(file_key)

    total_unique = len(glyph_meta)
    total_occurrences = sum(glyph_counts.values())

    known: Dict[str, Tuple[str, str]] = {}  # hash -> (char, source)
    unmatched: List[dict] = []

    for ghash, freq in glyph_counts.most_common():
        meta = glyph_meta[ghash]
        if ghash in existing_zh and existing_zh[ghash]:
            known[ghash] = (existing_zh[ghash], "existing")
        elif ghash in ja_glyphs and ja_glyphs[ghash]:
            known[ghash] = (ja_glyphs[ghash], "ja_prematch")
        elif meta["is_blank"]:
            known[ghash] = (" ", "blank")
        else:
            unmatched.append(
                {
                    "hash": ghash,
                    "freq": freq,
                    "w": meta["w"],
                    "h": meta["h"],
                    "samples": glyph_samples[ghash],
                    "texels": meta["texels"],
                }
            )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    atlas_dir = args.out_dir / "atlas"
    atlas_dir.mkdir(parents=True, exist_ok=True)

    per_page = args.cols * args.rows
    num_pages = math.ceil(len(unmatched) / per_page) if unmatched else 0
    index_records: List[dict] = []

    for page_i in range(num_pages):
        chunk_items = unmatched[page_i * per_page : (page_i + 1) * per_page]
        atlas_name = f"glyph_atlas_{page_i + 1:03d}.png"
        for local_i, it in enumerate(chunk_items):
            global_id = page_i * per_page + local_i + 1
            r, c = divmod(local_i, args.cols)
            it["id"] = global_id
            index_records.append(
                {
                    "id": global_id,
                    "atlas": atlas_name,
                    "row": r,
                    "col": c,
                    "hash": it["hash"],
                    "freq": it["freq"],
                    "w": it["w"],
                    "h": it["h"],
                    "samples": it["samples"],
                }
            )
        render_atlas_page(atlas_dir / atlas_name, chunk_items, cols=args.cols, rows=args.rows, scale=args.scale)

    # Write glyph_index.json
    (args.out_dir / "glyph_index.json").write_text(
        json.dumps(
            {
                "total_unique": total_unique,
                "total_occurrences": total_occurrences,
                "known_count": len(known),
                "unmatched_count": len(unmatched),
                "atlas_pages": num_pages,
                "grid": {"rows": args.rows, "cols": args.cols},
                "unmatched": index_records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # Write starter zh_glyphs.toml
    toml_lines = [
        "# Simplified Chinese dialogue glyph map for Parasite Eve II (PE2 PC)",
        "# Key = 12-char SHA-1 of [w, h, 4-bit texels]; Value = single Unicode character",
        f"# Total unique: {total_unique} | Pre-matched/known: {len(known)} | Unmatched: {len(unmatched)}",
        "",
        "# --- Unmatched glyphs (sorted by frequency DESC; fill values from atlas/glyph_atlas_*.png) ---",
    ]
    for rec in index_records:
        toml_lines.append(
            f'"{rec["hash"]}" = ""  # #{rec["id"]:04d} {rec["atlas"]} ({rec["row"]},{rec["col"]}) freq={rec["freq"]}'
        )
    toml_lines.append("")
    toml_lines.append("# --- Pre-matched / known glyphs (JA shared + blank + existing) ---")
    for ghash in sorted(known.keys()):
        ch, src = known[ghash]
        toml_lines.append(f'"{ghash}" = "{toml_escape(ch)}"  # {src} freq={glyph_counts[ghash]}')

    (args.out_dir / "zh_glyphs.toml").write_text("\n".join(toml_lines) + "\n", encoding="utf-8")

    known_occ = sum(glyph_counts[h] for h in known)
    print(f"=== Extraction Complete ({'Pillow' if HAS_PIL else 'stdlib PNG'}) ===")
    print(f"  Missing page files skipped : {missing_files}")
    print(f"  Total unique glyphs        : {total_unique}")
    print(f"  Pre-matched / known glyphs : {len(known)} ({known_occ}/{total_occurrences} occurrences)")
    print(f"  Unmatched Chinese glyphs   : {len(unmatched)}")
    print(f"  Atlas PNGs generated       : {num_pages} ({atlas_dir})")
    if unmatched:
        top800_occ = sum(it["freq"] for it in unmatched[:800])
        cov800 = (known_occ + top800_occ) / max(1, total_occurrences) * 100.0
        print(f"  Tip: Filling first 800 unmatched glyphs (8 pages) reaches ~{cov800:.1f}% total character coverage!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
