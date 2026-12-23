#!/usr/bin/env python3
"""PSX2PSP EBOOT.PBP 结构检测与无依赖解包工具（导出 .bin + .cue）。

支持：
- inspect: 只读解析 PBP 头、PARAM.SFO（标题/Disc ID）、单盘 PSISOIMG0000 / 多盘 PSTITLEIMG0000 结构。
- extract: 提取未加密 PSX2PSP PBP 中的单盘或多盘原始光盘镜像（支持未压缩与 raw deflate 压缩块），
           自动生成配套 .cue 文件。若检测到官方 PSN 加密（PGD），会明确提示需使用 psxtract 解密。

用法：
  python3 pbp_inspect_and_extract.py inspect EBOOT.PBP
  python3 pbp_inspect_and_extract.py extract EBOOT.PBP -o out_discs
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import zlib
from pathlib import Path
from typing import Any, BinaryIO

PBP_MAGIC = b"\x00PBP"
PBP_SECTIONS = [
    "PARAM.SFO",
    "ICON0.PNG",
    "ICON1.PMF",
    "PIC0.PNG",
    "PIC1.PNG",
    "SND0.AT3",
    "DATA.PSP",
    "DATA.PSAR",
]

SECTOR_SIZE = 2352
BLOCK_SECTORS = 16
BLOCK_RAW_SIZE = SECTOR_SIZE * BLOCK_SECTORS  # 37632 bytes


def parse_pbp_header(f: BinaryIO) -> dict[str, Any]:
    f.seek(0, os.SEEK_END)
    file_size = f.tell()
    f.seek(0)
    hdr = f.read(40)
    if len(hdr) < 40 or hdr[:4] != PBP_MAGIC:
        raise ValueError("不是有效的 PBP 文件（缺少 \\x00PBP 魔数）")
    version = struct.unpack("<I", hdr[4:8])[0]
    offsets = list(struct.unpack("<8I", hdr[8:40]))
    sections: dict[str, dict[str, int]] = {}
    for i, name in enumerate(PBP_SECTIONS):
        start = offsets[i]
        end = offsets[i + 1] if i + 1 < len(offsets) else file_size
        size = max(0, end - start)
        sections[name] = {"offset": start, "size": size}
    return {
        "file_size": file_size,
        "version": f"0x{version:08X}",
        "sections": sections,
    }


def parse_param_sfo(data: bytes) -> dict[str, Any]:
    if len(data) < 20 or data[:4] != b"\x00PSF":
        return {}
    key_table_off, data_table_off, count = struct.unpack("<III", data[8:20])
    result: dict[str, Any] = {}
    for i in range(count):
        entry_off = 20 + i * 16
        if entry_off + 16 > len(data):
            break
        k_off, fmt, used_len, _max_len, v_off = struct.unpack("<HHIII", data[entry_off : entry_off + 16])
        k_start = key_table_off + k_off
        k_end = data.find(b"\x00", k_start)
        if k_end == -1:
            continue
        key = data[k_start:k_end].decode("utf-8", errors="replace")
        v_start = data_table_off + v_off
        raw = data[v_start : v_start + used_len]
        if fmt in (0x0004, 0x0204):  # UTF-8 string
            result[key] = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
        elif fmt == 0x0404 and len(raw) >= 4:  # uint32
            result[key] = struct.unpack("<I", raw[:4])[0]
    return result


def parse_psisoimg_info(f: BinaryIO, base_off: int, max_end: int) -> dict[str, Any]:
    f.seek(base_off)
    magic = f.read(12)
    if magic != b"PSISOIMG0000":
        return {"error": f"非 PSISOIMG0000 头: {magic!r}", "offset": base_off}

    f.seek(base_off + 0x0C)
    p1_offset = struct.unpack("<I", f.read(4))[0]

    # 检测是否有 PGD 加密特征（官方 PSN EBOOT 在 0x400 或索引区常含 \x00PGD）
    f.seek(base_off + 0x400)
    probe_400 = f.read(16)
    encrypted = probe_400.startswith(b"\x00PGD")

    # 读取 Disc ID（位于 +0x400 附近，PSX2PSP 通常存放在 +0x400 处如 _SLPS_01230）
    f.seek(base_off + 0x400)
    disc_id_raw = f.read(32)
    disc_id = disc_id_raw.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()

    # 解析块索引表：位于 base_off + 0x4000，每条 32 字节（offset: u32, size: u32, dummy/sha1...）
    index_off = base_off + 0x4000
    data_base = base_off + 0x100000
    f.seek(index_off)
    blocks: list[tuple[int, int]] = []
    # 最多扫描至 0x100000 - 0x4000 = 0xFC000 字节（32256 个块，约 1.2GB）
    max_entries = (0x100000 - 0x4000) // 32
    compressed_count = 0
    raw_count = 0

    for _ in range(max_entries):
        rec = f.read(32)
        if len(rec) < 32:
            break
        blk_off, blk_size = struct.unpack("<II", rec[:8])
        if blk_size == 0:
            break
        blocks.append((blk_off, blk_size))
        if blk_size < BLOCK_RAW_SIZE:
            compressed_count += 1
        else:
            raw_count += 1

    # 读取首块判断是否为加密 PGD 或有效压缩/原始扇区
    first_block_note = "unknown"
    if blocks and data_base + blocks[0][0] + min(16, blocks[0][1]) <= max_end:
        f.seek(data_base + blocks[0][0])
        b0 = f.read(min(64, blocks[0][1]))
        if b0.startswith(b"\x00PGD"):
            encrypted = True
            first_block_note = "PGD encrypted"
        elif blocks[0][1] == BLOCK_RAW_SIZE and b0[:12] == b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00":
            first_block_note = "raw Mode2/2352 sync"
        else:
            try:
                f.seek(data_base + blocks[0][0])
                dec = zlib.decompress(f.read(blocks[0][1]), -15)
                if dec[:12] == b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00":
                    first_block_note = "deflate Mode2/2352 sync"
                else:
                    first_block_note = f"deflate ({len(dec)} bytes)"
            except Exception:
                first_block_note = "deflate failed (可能加密或非标准压缩)"

    return {
        "offset": base_off,
        "p1_offset": p1_offset,
        "disc_id_hint": disc_id if not encrypted else "(encrypted)",
        "encrypted_pgd": encrypted,
        "block_count": len(blocks),
        "compressed_blocks": compressed_count,
        "raw_blocks": raw_count,
        "estimated_iso_bytes": len(blocks) * BLOCK_RAW_SIZE,
        "first_block_probe": first_block_note,
    }


def inspect_pbp(pbp_path: Path) -> dict[str, Any]:
    with pbp_path.open("rb") as f:
        info = parse_pbp_header(f)
        sfo_sec = info["sections"]["PARAM.SFO"]
        if sfo_sec["size"] > 0:
            f.seek(sfo_sec["offset"])
            info["param_sfo"] = parse_param_sfo(f.read(sfo_sec["size"]))
        else:
            info["param_sfo"] = {}

        psar = info["sections"]["DATA.PSAR"]
        psar_off = psar["offset"]
        psar_end = psar_off + psar["size"]
        f.seek(psar_off)
        psar_magic = f.read(16)
        info["psar_magic"] = psar_magic.rstrip(b"\x00").decode("ascii", errors="replace")

        discs: list[dict[str, Any]] = []
        if psar_magic.startswith(b"PSISOIMG0000"):
            info["disc_mode"] = "single"
            d = parse_psisoimg_info(f, psar_off, psar_end)
            d["disc_index"] = 1
            discs.append(d)
        elif psar_magic.startswith(b"PSTITLEIMG000000") or psar_magic.startswith(b"PSTITLEIMG"):
            info["disc_mode"] = "multi"
            # PSTITLEIMG 在 +0x200 处有最多 5 个 uint32 相对偏移（相对于 DATA.PSAR 起点）
            f.seek(psar_off + 0x200)
            rel_offsets = struct.unpack("<5I", f.read(20))
            for idx, rel in enumerate(rel_offsets, start=1):
                if rel == 0:
                    continue
                abs_off = psar_off + rel
                if abs_off >= psar_end:
                    continue
                d = parse_psisoimg_info(f, abs_off, psar_end)
                d["disc_index"] = idx
                discs.append(d)
        else:
            info["disc_mode"] = "unknown"

        info["discs"] = discs
        return info


def write_cue(cue_path: Path, bin_filename: str) -> None:
    cue_text = (
        f'FILE "{bin_filename}" BINARY\n'
        f"  TRACK 01 MODE2/2352\n"
        f"    INDEX 01 00:00:00\n"
    )
    cue_path.write_text(cue_text, encoding="utf-8")


def extract_single_psisoimg(f: BinaryIO, base_off: int, out_bin: Path) -> int:
    index_off = base_off + 0x4000
    data_base = base_off + 0x100000
    f.seek(index_off)

    blocks: list[tuple[int, int]] = []
    max_entries = (0x100000 - 0x4000) // 32
    for _ in range(max_entries):
        rec = f.read(32)
        if len(rec) < 32:
            break
        blk_off, blk_size = struct.unpack("<II", rec[:8])
        if blk_size == 0:
            break
        blocks.append((blk_off, blk_size))

    if not blocks:
        raise RuntimeError(f"在偏移 0x{base_off:X} 未找到有效数据块索引")

    total_written = 0
    total_blocks = len(blocks)
    with out_bin.open("wb") as out_f:
        for i, (blk_off, blk_size) in enumerate(blocks):
            f.seek(data_base + blk_off)
            raw = f.read(blk_size)
            if blk_size == BLOCK_RAW_SIZE:
                chunk = raw
            else:
                try:
                    chunk = zlib.decompress(raw, -15)
                except zlib.error as exc:
                    raise RuntimeError(
                        f"第 {i}/{total_blocks} 块解压失败（offset=0x{data_base + blk_off:X}, size={blk_size}）。"
                        f"若为官方 PSN 加密 PBP，请改用 psxtract 解密。"
                    ) from exc
            out_f.write(chunk)
            total_written += len(chunk)
            if (i + 1) % 2000 == 0 or (i + 1) == total_blocks:
                pct = (i + 1) * 100.0 / total_blocks
                print(f"  [{out_bin.name}] {i + 1}/{total_blocks} 块 ({pct:.1f}%)", flush=True)
    return total_written


def extract_pbp(pbp_path: Path, out_dir: Path) -> None:
    info = inspect_pbp(pbp_path)
    discs = info.get("discs", [])
    if not discs:
        raise RuntimeError(f"未识别到可提取的光盘镜像（psar_magic={info.get('psar_magic')!r}）")

    for d in discs:
        if d.get("encrypted_pgd"):
            raise RuntimeError(
                f"检测到 Disc {d['disc_index']} 为 PGD 加密（官方 PSN EBOOT）。"
                f"本纯 Python 脚本仅解包未加密 PSX2PSP PBP；加密包请使用 psxtract 解密后再执行体检。"
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    with pbp_path.open("rb") as f:
        for d in discs:
            idx = d["disc_index"]
            bin_name = f"disc{idx}.bin"
            cue_name = f"disc{idx}.cue"
            bin_path = out_dir / bin_name
            cue_path = out_dir / cue_name
            print(f"开始提取 Disc {idx} -> {bin_path} ...")
            written = extract_single_psisoimg(f, d["offset"], bin_path)
            write_cue(cue_path, bin_name)
            print(f"完成 Disc {idx}: {written:,} 字节，已生成 {cue_path.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="PSX2PSP .PBP 结构检测与无依赖解包工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_insp = sub.add_parser("inspect", help="只读检测 PBP 结构与光盘信息")
    p_insp.add_argument("pbp", type=Path, help="输入 .pbp 文件路径")
    p_insp.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_ext = sub.add_parser("extract", help="解包未加密 PSX2PSP PBP 为 BIN + CUE")
    p_ext.add_argument("pbp", type=Path, help="输入 .pbp 文件路径")
    p_ext.add_argument("-o", "--out", type=Path, required=True, help="输出目录")

    args = parser.parse_args()
    try:
        if args.cmd == "inspect":
            info = inspect_pbp(args.pbp)
            if args.json:
                print(json.dumps(info, ensure_ascii=False, indent=2))
            else:
                sfo = info.get("param_sfo", {})
                print(f"文件: {args.pbp} ({info['file_size']:,} 字节)")
                print(f"TITLE: {sfo.get('TITLE', '(无)')} | DISC_ID: {sfo.get('DISC_ID', '(无)')}")
                print(f"PSAR 类型: {info['psar_magic']} (模式: {info['disc_mode']})")
                for d in info.get("discs", []):
                    print(
                        f"  - Disc {d['disc_index']}: offset=0x{d['offset']:X}, "
                        f"blocks={d.get('block_count', 0)} (压缩 {d.get('compressed_blocks', 0)} / 原始 {d.get('raw_blocks', 0)}), "
                        f"约 {d.get('estimated_iso_bytes', 0) / (1024*1024):.1f} MB, "
                        f"encrypted={d.get('encrypted_pgd')}, probe={d.get('first_block_probe')}"
                    )
            return 0
        if args.cmd == "extract":
            extract_pbp(args.pbp, args.out)
            return 0
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
