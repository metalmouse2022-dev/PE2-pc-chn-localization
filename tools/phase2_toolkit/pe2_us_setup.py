#!/usr/bin/env python3
"""Scan PE2_US/ for Parasite Eve II USA Disc 1 (SLUS-01042) and Disc 2 (SLUS-01055),
generate lightweight .cue files if needed (no full-disc copying), and print exact
PowerShell headless extraction commands for pe2.exe.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

DISC_IDS = {
    b"SLUS_010.42": (1, "SLUS-01042"),
    b"SLUS_010.55": (2, "SLUS-01055"),
    b"SLPS_024.80": (1, "SLPS-02480 (JP Disc 1 - NOT USA)"),
    b"SLPS_024.81": (2, "SLPS-02481 (JP Disc 2 - NOT USA)"),
    b"SLES_025.58": (1, "SLES-02558 (PAL - NOT USA)"),
    b"SLES_125.58": (2, "SLES-12558 (PAL - NOT USA)"),
}

SCAN_BYTES = 16 * 1024 * 1024  # First 16 MB easily covers ISO9660 PVD + root + SYSTEM.CNF


def detect_sector_mode(img_path: Path) -> str:
    """Detect whether a raw binary disc image is MODE2/2352 or MODE1/2048."""
    size = img_path.stat().st_size
    with img_path.open("rb") as f:
        head = f.read(16)
    # Standard raw CD-ROM sync pattern: 00 FF FF FF FF FF FF FF FF FF FF 00
    if head[:12] == b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00":
        return "MODE2/2352"
    if size % 2352 == 0 and size % 2048 != 0:
        return "MODE2/2352"
    if size % 2048 == 0:
        return "MODE1/2048"
    return "MODE2/2352"


def probe_binary_for_serial(path: Path) -> Optional[tuple[int, str]]:
    """Scan the first SCAN_BYTES of a disc image for PS1 serial strings."""
    try:
        with path.open("rb") as f:
            buf = f.read(SCAN_BYTES)
    except OSError:
        return None
    for needle, info in DISC_IDS.items():
        if needle in buf:
            return info
    return None


def probe_chd_for_serial(path: Path) -> Optional[tuple[int, str]]:
    """Infer Disc 1 / Disc 2 for a .chd via filename or optional chdman."""
    name = path.name.lower()
    if "slus-01042" in name or "slus_010.42" in name or re.search(r"disc\s*1|cd\s*1|\(1\)|_1\b|a\.chd$", name):
        return (1, "SLUS-01042 (inferred from CHD filename)")
    if "slus-01055" in name or "slus_010.55" in name or re.search(r"disc\s*2|cd\s*2|\(2\)|_2\b|b\.chd$", name):
        return (2, "SLUS-01055 (inferred from CHD filename)")
    # Try chdman info if available in PATH
    try:
        proc = subprocess.run(
            ["chdman", "info", "-i", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = proc.stdout + proc.stderr
        if "SLUS" in out:
            if "01042" in out:
                return (1, "SLUS-01042 (chdman)")
            if "01055" in out:
                return (2, "SLUS-01055 (chdman)")
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def resolve_cue_target(cue_path: Path) -> Optional[Path]:
    """Return the first FILE target referenced inside a .cue sheet."""
    try:
        text = cue_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r'FILE\s+"([^"]+)"', text, re.IGNORECASE)
    if not m:
        m = re.search(r"FILE\s+(\S+)", text, re.IGNORECASE)
    if not m:
        return None
    target = Path(m.group(1))
    if not target.is_absolute():
        target = (cue_path.parent / target).resolve()
    return target if target.exists() else None


def write_cue(cue_path: Path, bin_path: Path, mode: str) -> None:
    cue_path.parent.mkdir(parents=True, exist_ok=True)
    # Use relative path if on same drive, otherwise absolute path
    try:
        rel = os.path.relpath(bin_path.resolve(), cue_path.parent.resolve())
    except ValueError:
        rel = str(bin_path.resolve())
    content = f'FILE "{rel}" BINARY\n  TRACK 01 {mode}\n    INDEX 01 00:00:00\n'
    cue_path.write_text(content, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Identify PE2 USA disc images and emit headless extraction commands."
    )
    parser.add_argument("--us-dir", type=Path, required=True, help="Directory containing USA disc images (e.g. PE2_US)")
    parser.add_argument("--out-dir", type=Path, default=Path("work/us_cue"), help="Where to place generated .cue files")
    parser.add_argument(
        "--pe2-exe",
        type=Path,
        default=Path(r".\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe"),
        help="Path to compiled pe2.exe (for printed commands)",
    )
    parser.add_argument(
        "--us-home",
        type=Path,
        default=Path(r".\work\pe2_home_us"),
        help="Target PE2_HOME for USA dumps",
    )
    parser.add_argument(
        "--jp-home",
        type=Path,
        default=Path(r".\work\pe2_home_jp"),
        help="Existing PE2_HOME for JP-Chinese dumps",
    )
    parser.add_argument(
        "--jp-disc1",
        type=Path,
        default=Path(r".\work\jp_cue\jp_disc1.cue"),
        help="JP-Chinese Disc 1 CUE path",
    )
    parser.add_argument(
        "--jp-disc2",
        type=Path,
        default=Path(r".\work\jp_cue\jp_disc2.cue"),
        help="JP-Chinese Disc 2 CUE path",
    )
    args = parser.parse_args()

    if not args.us_dir.exists():
        print(f"[ERROR] Directory not found: {args.us_dir}", file=sys.stderr)
        return 1

    candidates: list[Path] = []
    for ext in ("*.chd", "*.cue", "*.bin", "*.img", "*.iso"):
        candidates.extend(sorted(args.us_dir.rglob(ext)))

    if not candidates:
        print(f"[ERROR] No disc images (.chd/.cue/.bin/.img/.iso) found under {args.us_dir}", file=sys.stderr)
        return 1

    # Track binary files already referenced by an existing .cue
    cue_targets: set[Path] = set()
    for p in candidates:
        if p.suffix.lower() == ".cue":
            t = resolve_cue_target(p)
            if t:
                cue_targets.add(t.resolve())

    disc_map: dict[int, tuple[Path, str, bool]] = {}  # disc_num -> (usable_path, serial_label, is_usa)

    print(f"=== Scanning {args.us_dir.resolve()} ===")
    for p in candidates:
        suf = p.suffix.lower()
        if suf in (".bin", ".img") and p.resolve() in cue_targets:
            continue  # Handled via its .cue

        info: Optional[tuple[int, str]] = None
        usable_path = p

        if suf == ".chd":
            info = probe_chd_for_serial(p)
        elif suf == ".cue":
            target = resolve_cue_target(p)
            if target:
                info = probe_binary_for_serial(target)
            else:
                print(f"  [WARN] Broken CUE (target missing): {p}")
        else:
            info = probe_binary_for_serial(p)
            if info and suf in (".bin", ".img"):
                mode = detect_sector_mode(p)
                gen_cue = args.out_dir / f"us_disc{info[0]}.cue"
                write_cue(gen_cue, p, mode)
                usable_path = gen_cue
                print(f"  [INFO] Generated lightweight CUE: {gen_cue} ({mode}) -> {p.name}")

        if info:
            disc_num, label = info
            is_usa = "SLUS-01042" in label or "SLUS-01055" in label
            print(f"  [FOUND] Disc {disc_num}: {label}  |  {usable_path}")
            if is_usa and disc_num not in disc_map:
                disc_map[disc_num] = (usable_path, label, True)
            elif not is_usa:
                print(f"          ^ WARNING: Not a USA disc! pe2-pc-port requires SLUS-01042 & SLUS-01055.")
        else:
            print(f"  [SKIP ] Could not identify PS1 serial in: {p.name}")

    print()
    if 1 not in disc_map or 2 not in disc_map:
        print("[ERROR] Could not locate both USA Disc 1 (SLUS-01042) and Disc 2 (SLUS-01055).")
        print("        Check that both discs are extracted (not still inside .7z/.zip/.rar).")
        return 2

    d1 = disc_map[1][0]
    d2 = disc_map[2][0]

    print("=== Ready! Copy-paste these PowerShell commands (headless, no GUI) ===")
    print()
    print("# 1. Extract USA files + texts + textures")
    print(f'$env:PE2_HOME = "{args.us_home.resolve()}"')
    print(f'& "{args.pe2_exe}" --extract files,texts,textures "{d1}" "{d2}"')
    print()
    print("# 2. Supplement JP-Chinese extract with files (.pe2cap2 + .pe2img)")
    print(f'$env:PE2_HOME = "{args.jp_home.resolve()}"')
    print(f'& "{args.pe2_exe}" --extract files "{args.jp_disc1}" "{args.jp_disc2}"')
    print()
    print("# 3. Verify dumps\\version.toml contains SLUS_010.42 before Stage B.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
