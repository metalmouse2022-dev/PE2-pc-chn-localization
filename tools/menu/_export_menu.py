"""导出 dumps/strings 全部条目为可读清单，并给出「玩家可见」初筛。

产出:
  ./work/menu/menu_src.json   完整条目（file, at, original）
  ./work/menu/menu_src.txt    人工阅读用（编号 + 原文）
  stdout: 分类统计
"""
from __future__ import annotations

import glob
import json
import os
import re
import tomllib
from pathlib import Path

WORK = Path(r"./work")
OUT = WORK / "menu"
OUT.mkdir(exist_ok=True)

# 明显不是玩家可见的调试/内部串
DEBUG_RE = re.compile(
    r"^(Cdl|VSync|DMA |CdInit|unexpected|assert|pe2:|%[0-9]|none$|"
    r"(Acknowledge|Complete|DiskError|Standby|Seek|Read|Pause|Reset|Mute|Demute|Forward|Backward)$)",
    re.I,
)

rows = []
for p in sorted(glob.glob(str(WORK / "pe2_home_jp/dumps/strings/**/*.toml"), recursive=True)):
    d = tomllib.load(open(p, "rb"))
    where = os.path.basename(os.path.dirname(p))
    for s in d.get("string", []):
        rows.append({
            "file": where,
            "at": s.get("at"),
            "original": s.get("original", ""),
        })

json.dump(rows, open(OUT / "menu_src.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

dbg, vis = [], []
for i, r in enumerate(rows):
    t = r["original"].strip()
    (dbg if (not t or DEBUG_RE.match(t) or re.fullmatch(r"[A-Za-z0-9_./%:\- ]{1,12}", t) and t.count(" ") < 1 and not t.isalpha()) else vis).append(i)

with open(OUT / "menu_src.txt", "w", encoding="utf-8") as f:
    for i, r in enumerate(rows):
        tag = "DBG" if i in dbg else "VIS"
        at = f"{r['at']:#x}" if r["at"] is not None else "-"
        f.write(f"[{i:03d}] {tag} {r['file']} @{at} | {r['original']!r}\n")

print(f"总 {len(rows)}  疑似调试 {len(dbg)}  疑似可见 {len(vis)}")
print(f"清单: {OUT/'menu_src.txt'}")
