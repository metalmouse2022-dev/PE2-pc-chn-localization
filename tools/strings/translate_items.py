"""把美版道具名与说明（dumps/strings/**/txt-*.toml）翻成简体中文，输出 mod 的 strings/。

约定：
  - 保留所有 `\\X` 控制码、`%s/%d` 占位符、行数与空行结构；
  - 每条独立翻译，术语按 glossary/glossary.tsv 统一；
  - 走 Gemini（4-hydrogen → 3.5-flash-lite → 3.1），失败条目留空（游戏显示英文）。

用法: python translate_items.py [--limit N] [--dry]
产出: work/strings_out/zh-Hans/strings/<同样的相对路径>
      work/strings_out/report.txt
"""
from __future__ import annotations

import json
import re
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import os
PE2 = Path(os.environ.get("PE2_ROOT", ".")).resolve()
US = PE2 / "work/pe2_home_us/dumps/strings"
GLOSSARY = PE2 / "glossary/glossary.tsv"
OUT = PE2 / "work/strings_out/zh-Hans/strings"
API_KEYS_ENV = "GEMINI_API_KEYS"  # 或 GEMINI_API_KEY（逗号分隔，勿提交密钥）
MODELS = ["gemini-4-hydrogen", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
BATCH = 20


def load_keys():
    raw = os.environ.get(API_KEYS_ENV) or os.environ.get("GEMINI_API_KEY", "")
    return [k.strip() for k in raw.split(",") if k.strip()]


def glossary() -> str:
    rows = []
    for line in GLOSSARY.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("en\t"):
            continue
        parts = line.split("\t")
        if len(parts) >= 3 and parts[2]:
            rows.append(f"{parts[0]} = {parts[2]}")
    return "\n".join(rows)


PROMPT = """你是《寄生前夜2》(Parasite Eve II) 的汉化译者。把下面每条英文（游戏内道具名与说明）译成简体中文。

严格规则：
1. 保留所有 ⟦...⟧ 包裹的控制码（原样输出，一个字符都不能改），保留 %s %d 等占位符；
2. 行数、空行位置必须与原文完全一致（每行单独译，不要合并或拆分）；
3. 用语贴近游戏，简洁；道具名尽量 2-4 字；说明不超过原文长度太多；
4. 术语统一（参考术语表；表里没有的按游戏习惯）。
5. 只输出 JSON 数组，形如 [{"i":0,"t":"译文"},...]，不要任何解释、不要代码块。

术语表：
{glossary}

待译（每条 i 为编号，t 为原文，多行用 \\n 表示）：
{items}
"""


def main() -> int:
    limit = 10**9
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    dry = "--dry" in sys.argv

    files = sorted(US.glob("**/txt-*.toml"))
    jobs = []
    for f in files:
        rel = f.relative_to(US)
        data = tomllib.load(open(f, "rb"))
        for idx, s in enumerate(data.get("string", [])):
            orig = s.get("original", "")
            if orig.strip():
                jobs.append((rel, idx, orig))
    jobs = jobs[:limit]
    print(f"{len(files)} 文件 / {len(jobs)} 条待译")

    keys = load_keys()
    if not keys and not dry:
        print("没有 API key")
        return 1
    gloss = glossary()
    results: dict[tuple, str] = {}
    for start in range(0, len(jobs), BATCH):
        batch = jobs[start:start + BATCH]
        payload = "\n".join(
            f'{i}: {{"i":{i},"t":{json.dumps(o, ensure_ascii=False)}}}' for i, (_, _, o) in enumerate(batch)
        )
        body = {
            "contents": [{"parts": [{"text": PROMPT.replace("{glossary}", gloss).replace("{items}", payload)}]}],
            "generationConfig": {"temperature": 0.2},
        }
        got = None
        if dry:
            print(f"[dry] 批 {start}..{start+len(batch)-1}")
            continue
        for attempt in range(6):
            model = MODELS[attempt % len(MODELS)]
            key = keys[attempt % len(keys)]
            try:
                req = urllib.request.Request(
                    URL.format(model=model, key=key),
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=180) as resp:
                    d = json.load(resp)
                txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
                txt = re.sub(r"```.*?```", "", txt, flags=re.S)
                m = re.search(r"\[.*\]", txt, re.S)
                arr = json.loads(m.group(0)) if m else None
                if isinstance(arr, list) and len(arr) == len(batch):
                    got = arr
                    break
                print(f"  批 {start}: 格式不符，重试")
            except urllib.error.HTTPError as e:
                print(f"  批 {start}: HTTP {e.code}")
            except Exception as e:
                print(f"  批 {start}: {type(e).__name__} {str(e)[:60]}")
            time.sleep(2)
        if not got:
            print(f"  批 {start}: 放弃")
            continue
        for item in got:
            i = item.get("i")
            t = item.get("t")
            if isinstance(i, int) and 0 <= i < len(batch) and isinstance(t, str) and t.strip():
                rel, idx, _ = batch[i]
                results[(rel, idx)] = t
        print(f"  批 {start}: {len(got)} 条")

    # 写回 mod 结构
    written = 0
    for f in files:
        rel = f.relative_to(US)
        data = tomllib.load(open(f, "rb"))
        strings = data.get("string", [])
        if not strings:
            continue
        lines = []
        for idx, s in enumerate(strings):
            t = results.get((rel, idx))
            lines.append("[[string]]")
            lines.append("original = '''" + s.get("original", "") + "'''")
            lines.append("text = '''" + (t or "") + "'''")
            lines.append("")
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text("\n".join(lines), encoding="utf-8")
        written += 1
    print(f"写回 {written} 文件 / {len(results)} 条 -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
