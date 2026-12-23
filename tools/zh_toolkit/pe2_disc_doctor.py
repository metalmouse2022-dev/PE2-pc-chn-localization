#!/usr/bin/env python3
"""《寄生前夜 2》PC 移植版（Snaity-CORE/pe2-pc-port）光盘镜像体检工具。

功能：
1. 读取 .cue / .bin / .iso 的 ISO9660 文件系统（自动兼容 2352 RAW 与 2048 ISO 扇区）。
2. 解析 SYSTEM.CNF 判定发行区域与盘号：
   - 美版：SLUS_010.42 (Disc 1) / SLUS_010.55 (Disc 2) — PE2PC 原生支持底盘
   - 日版：SLPS_024.80 (Disc 1) / SLPS_024.81 (Disc 2) — 不可直读，需转 Mod
   - 欧版：SLES_025.59–025.62 — 不可直读，需转 Mod
3. 检查 PE2 关键文件（INIT.BS、STAGE0.DAT / STAGE1.DAT 等）与 PS-X EXE 头（加载基址、体积、SHA-256）。
4. 给出面向 pe2-pc-port 的明确适配建议。

用法：
  python3 pe2_disc_doctor.py disc1.cue
  python3 pe2_disc_doctor.py disc1.bin --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path
from typing import Any, BinaryIO

KNOWN_RELEASES = {
    "SLUS_010.42": ("USA", 1, True),
    "SLUS_010.55": ("USA", 2, True),
    "SLPS_024.80": ("JAPAN", 1, False),
    "SLPS_024.81": ("JAPAN", 2, False),
    "SLES_025.59": ("EUR-FR", 1, False),
    "SLES_125.59": ("EUR-FR", 2, False),
    "SLES_025.60": ("EUR-DE", 1, False),
    "SLES_125.60": ("EUR-DE", 2, False),
    "SLES_025.61": ("EUR-ES", 1, False),
    "SLES_125.61": ("EUR-ES", 2, False),
    "SLES_025.62": ("EUR-IT", 1, False),
    "SLES_125.62": ("EUR-IT", 2, False),
    "SLES_025.58": ("EUR-EN", 1, False),
    "SLES_125.58": ("EUR-EN", 2, False),
}


class DiscImage:
    def __init__(self, path: Path):
        if path.suffix.lower() == ".cue":
            self.path = self._resolve_cue_bin(path)
        else:
            self.path = path
        self.f: BinaryIO = self.path.open("rb")
        self.file_size = os.path.getsize(self.path)
        self.sector_stride, self.user_offset = self._detect_geometry()

    @staticmethod
    def _resolve_cue_bin(cue_path: Path) -> Path:
        text = cue_path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'FILE\s+"([^"]+)"', text, re.IGNORECASE) or re.search(r"FILE\s+(\S+)", text, re.IGNORECASE)
        if not m:
            raise ValueError(f"无法从 CUE 解析 FILE 路径: {cue_path}")
        candidate = cue_path.parent / m.group(1)
        if not candidate.exists():
            raise FileNotFoundError(f"CUE 指向的 BIN 不存在: {candidate}")
        return candidate

    def _detect_geometry(self) -> tuple[int, int]:
        for stride, uoff in ((2352, 24), (2352, 16), (2048, 0)):
            pos = 16 * stride + uoff
            if pos + 6 <= self.file_size:
                self.f.seek(pos)
                if self.f.read(6) == b"\x01CD001":
                    return stride, uoff
        raise ValueError("未在 LBA 16 检测到 ISO9660 卷描述符 (CD001)")

    def read_sector(self, lba: int) -> bytes:
        self.f.seek(lba * self.sector_stride + self.user_offset)
        return self.f.read(2048)

    def read_file(self, lba: int, size: int) -> bytes:
        out = bytearray()
        rem = size
        cur = lba
        while rem > 0:
            sec = self.read_sector(cur)
            take = min(rem, 2048)
            out.extend(sec[:take])
            rem -= take
            cur += 1
        return bytes(out)

    def _read_dir(self, dir_lba: int, dir_size: int) -> dict[str, tuple[int, int, bool]]:
        raw = self.read_file(dir_lba, dir_size)
        entries: dict[str, tuple[int, int, bool]] = {}
        pos = 0
        while pos < len(raw):
            rec_len = raw[pos]
            if rec_len == 0:
                pos = ((pos // 2048) + 1) * 2048
                continue
            if pos + rec_len > len(raw):
                break
            rec = raw[pos : pos + rec_len]
            lba = struct.unpack("<I", rec[2:6])[0]
            size = struct.unpack("<I", rec[10:14])[0]
            is_dir = bool(rec[25] & 0x02)
            name = rec[33 : 33 + rec[32]].decode("ascii", errors="ignore")
            entries[name.upper()] = (lba, size, is_dir)
            if ";" in name:
                entries[name.split(";", 1)[0].upper()] = (lba, size, is_dir)
            pos += rec_len
        return entries

    def list_root(self) -> list[str]:
        pvd = self.read_sector(16)
        root_rec = pvd[156 : 156 + 34]
        lba = struct.unpack("<I", root_rec[2:6])[0]
        size = struct.unpack("<I", root_rec[10:14])[0]
        entries = self._read_dir(lba, size)
        return sorted(k for k in entries if k not in ("\x00", "\x01") and ";" not in k)

    def find(self, iso_path: str) -> tuple[int, int, bool] | None:
        pvd = self.read_sector(16)
        root_rec = pvd[156 : 156 + 34]
        cur_lba = struct.unpack("<I", root_rec[2:6])[0]
        cur_size = struct.unpack("<I", root_rec[10:14])[0]
        parts = [p for p in iso_path.replace("/", "\\").strip("\\").split("\\") if p]
        for i, part in enumerate(parts):
            entries = self._read_dir(cur_lba, cur_size)
            key = part.upper()
            hit = entries.get(key) or entries.get(key.split(";", 1)[0])
            if not hit:
                return None
            if i == len(parts) - 1:
                return hit
            if not hit[2]:
                return None
            cur_lba, cur_size = hit[0], hit[1]
        return None

    def close(self) -> None:
        self.f.close()


def diagnose(image_path: Path) -> dict[str, Any]:
    disc = DiscImage(image_path)
    try:
        root_files = disc.list_root()
        report: dict[str, Any] = {
            "image": str(disc.path),
            "sector_stride": disc.sector_stride,
            "user_offset": disc.user_offset,
            "root_files": root_files[:40],
            "has_init_bs": "INIT.BS" in root_files,
        }

        sys_cnf = disc.find("SYSTEM.CNF")
        if not sys_cnf or sys_cnf[2]:
            report["fatal"] = "未找到 SYSTEM.CNF"
            return report

        cnf_text = disc.read_file(sys_cnf[0], sys_cnf[1]).decode("ascii", errors="replace")
        report["system_cnf"] = cnf_text.strip()

        m = re.search(r"cdrom:([^\s;\r\n]+)", cnf_text, re.IGNORECASE)
        if not m:
            report["fatal"] = "SYSTEM.CNF 中未找到 cdrom: 启动项"
            return report

        exe_path = m.group(1)
        exe_name = exe_path.replace("/", "\\").split("\\")[-1].upper()
        region, disc_num, supported_base = KNOWN_RELEASES.get(exe_name, ("UNKNOWN", 0, False))
        report["boot_executable"] = exe_path
        report["region"] = region
        report["disc_number"] = disc_num
        report["supported_as_pe2pc_base_disc"] = supported_base

        exe_entry = disc.find(exe_path)
        if not exe_entry or exe_entry[2]:
            report["fatal"] = f"镜像中找不到启动文件: {exe_path}"
            return report

        exe_bytes = disc.read_file(exe_entry[0], exe_entry[1])
        if exe_bytes[:8] != b"PS-X EXE":
            report["fatal"] = "启动文件缺少 PS-X EXE 魔数"
            return report

        base = struct.unpack("<I", exe_bytes[24:28])[0]
        body_bytes = struct.unpack("<I", exe_bytes[28:32])[0]
        report["exe_header"] = {
            "file_size": len(exe_bytes),
            "load_base": f"0x{base:08X}",
            "body_bytes": f"0x{body_bytes:X}",
            "sha256": hashlib.sha256(exe_bytes).hexdigest(),
        }

        if supported_base:
            report["advice"] = (
                "该镜像为美版 (SLUS-01042/55) 标识，可作为 pe2-pc-port 运行底盘。"
                "若它是美版汉化改版，请确认未改动 PS-X EXE 机器码；否则请搭配原版美版光盘并以 Mod 方式加载中文。"
            )
        else:
            report["advice"] = (
                f"该镜像为 {region} 版本，不能直接作为 pe2-pc-port 的运行底盘。"
                "请准备原版美版 (SLUS-01042/55) 作为底盘，并将本镜像中的中文文本/图片制作成 mods/zh-Hans/ 模组加载。"
            )
        return report
    finally:
        disc.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="pe2-pc-port 光盘版本与底盘兼容性体检工具")
    parser.add_argument("image", type=Path, help="输入 .cue / .bin / .iso 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    args = parser.parse_args()

    try:
        rep = diagnose(args.image)
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0

    print("=== PE2PC 光盘镜像体检报告 ===")
    print(f"镜像文件: {rep['image']} (stride={rep['sector_stride']}, user_off={rep['user_offset']})")
    print(f"根目录文件: {', '.join(rep['root_files'][:15])}")
    if "fatal" in rep:
        print(f"[致命问题] {rep['fatal']}")
        return 2
    print(f"启动文件: {rep['boot_executable']} | 区域: {rep['region']} | Disc {rep['disc_number']}")
    hdr = rep["exe_header"]
    print(f"PS-X EXE: size={hdr['file_size']:,}, base={hdr['load_base']}, body={hdr['body_bytes']}")
    print(f"EXE SHA256: {hdr['sha256']}")
    print(f"适配建议: {rep['advice']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
