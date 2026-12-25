# Parasite Eve II (PE2 PC) US Base + JP-Based Chinese Dialogue Migration Guide (Phase 2)

[简体中文](PHASE2_MIGRATION_GUIDE.md) | **English**

Based on `Snaity-CORE/pe2-pc-port` (v0.9.3, `zh-hans` branch), this guide documents the complete pipeline from **mounting US discs** to **migrating Simplified Chinese dialogue via `.pe2cap2`/`.pe2img` glyph hashing and assembling a portable build**.

---

## 1. Architecture: Why US Base + Glyph-Hash Mod Is Mandatory

1. **Why a JP-based Chinese disc cannot boot directly**: `port/src/images.c` fingerprints PS1 overlay code via FNV-1a and hardcodes US (`SLUS-01042` / `SLUS-01055`) function tables and memory offsets.
2. **Why JP-based Chinese dialogue cannot be dumped as plain text**: US/EU dialogue uses ASCII/Latin-1, whereas JP (`SLPS-02480/81`) and JP-derived Chinese patches encode each room's `.pe2cap2` script using glyph cell coordinates `(u, v, w, h)` inside a room-specific 4-bit `.pe2img` atlas—no GBK/Shift-JIS table exists.
3. **Upstream-proven solution (`crates/pe2-lang-import/src/japanese.rs`)**:
   - Uses `crates/pe2-lang-import/res/ja/pages.toml`, mapping all 210 dialogue containers to their atlas pages (e.g., `"stage1/101/file0/4-0" = "stage1/101/file0/2#0"`).
   - Reads the 50-slot `.pe2cap2` header table at offset `0x7F0` (`kind == 3`, magic `b"CAP"`).
   - Decompresses `.pe2img` LZSS strips (32 rows × 128 bytes = 256 4-bit pixels per strip, skipping `0x00` padding).
   - Hashes each referenced cell `[w, h, nibble_0, nibble_1, ...]` using the first 12 hex digits of **SHA-1** (`glyph_hash`).
   - Once `glyph_hash -> Simplified Chinese char` (`zh_glyphs.toml`) is built, scripts decode to UTF-8 and are written into `mods/zh-Hans/text/**/*.toml` matched by each US CAP's 64-bit FNV-1a `cap_hash` and `record` offset, then rendered in HD using `mods/zh-Hans/fonts/captions.ttf`.

---

## 2. Stage A: US Disc Validation and Dual-Side Extraction

### 2.1 Identify US Disc 1 and Disc 2
Run `tools/pe2_us_setup.py`:

```powershell
. <PE2_ROOT>\env.ps1
python .\tools\pe2_us_setup.py --us-dir .\PE2_US --out-dir .\work\us_cue
```

The script scans `SYSTEM.CNF` / ISO9660 signatures (`SLUS_010.42` = Disc 1, `SLUS_010.55` = Disc 2) and writes lightweight `.cue` sheets for bare `.bin`/`.img` files without copying disc images. `.chd` files work directly.

### 2.2 Headless Extraction (Must Include `files`)
```powershell
# 1. Full US extraction (files + texts + textures)
$env:PE2_HOME = "<PE2_ROOT>\work\pe2_home_us"
.\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --extract files,texts,textures <US_DISC1_PATH> <US_DISC2_PATH>

# 2. Extract files from JP-based Chinese disc
$env:PE2_HOME = "<PE2_ROOT>\work\pe2_home_jp"
.\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --extract files .\work\jp_cue\jp_disc1.cue .\work\jp_cue\jp_disc2.cue
```

**Verification**:
- `work\pe2_home_us\dumps\version.toml` contains `SLUS_010.42`.
- `work\pe2_home_us\dumps\files\stage1\101\file0\4.pe2cap2` exists.
- `work\pe2_home_jp\dumps\files\stage1\101\file0\4.pe2cap2` and `2.pe2img` exist.

---

## 3. Stage B: Extract Unique Glyphs & Build `zh_glyphs.toml`

```powershell
python .\tools\zh_glyph_extractor.py `
  --jp-dumps .\work\pe2_home_jp\dumps `
  --pages .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\pages.toml `
  --ja-glyphs .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\glyphs.toml `
  --out-dir .\work\zh_glyphs
```

Outputs:
1. `zh_glyphs.toml`: Glyphs matching upstream `res/ja/glyphs.toml` (ASCII, punctuation, shared kanji) are pre-filled; Chinese-only glyphs are sorted by descending frequency with empty `""` values.
2. `glyph_index.json`: Metadata (index, atlas page, row/col, `glyph_hash`, frequency, dimensions, sample room).
3. `atlas\glyph_atlas_001.png` ...: 4× upscaled black-on-white 10×10 numbered contact sheets (falls back to pure-stdlib `zlib`+`struct` PNG writer if Pillow is unavailable).

### Efficient 80/20 Recognition Workflow
Full scripts typically contain **1,800–2,800** unique Hanzi, while the top **800–1,000** (first 8–10 sheets) cover **>95%** of dialogue:
1. OCR sheets `001`–`010` via a vision LLM (requesting a 10×10 grid per page) or PaddleOCR/RapidOCR.
2. Map recognized characters back to `zh_glyphs.toml` via `glyph_index.json`.
3. Run Stage C early to inspect coverage and the Top-50 remaining missing glyphs, then iterate.
4. Blank all-zero cells are flagged `is_blank: true` and map directly to `" "`.

---

## 4. Stage C: US/JP CAP Alignment & Mod Generation

```powershell
python .\tools\zh_dialogue_importer.py `
  --us-dumps .\work\pe2_home_us\dumps `
  --jp-dumps .\work\pe2_home_jp\dumps `
  --pages .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\pages.toml `
  --glyphs .\work\zh_glyphs\zh_glyphs.toml `
  --out-mod .\work\pe2_home_us\mods\zh-Hans
```

Strict alignment rules (matching `japanese.rs::import`):
1. Read CAP slot `n` from matching US and JP `.pe2cap2` files.
2. Require identical valid line counts (`len(my_lines) == len(their_lines)`); mismatches are logged in `report.txt` and left in English to prevent story desyncs.
3. Require identical choice control sequences (`x & 0xFF00 == 0x8100`).
4. Preserve all control codes: `0xFFFE` → `\n`, `0xFFFD` → `{_}`, color `c = (x >> 10) & 0x1F` → `{color c}`, other `x & 0x8000 != 0` → `{XXXX}`, and convert full-width ASCII to half-width.
5. Lines containing unrecognized `〓` stay in English by default (pass `--allow-partial` while debugging to spot missing glyphs in-game).
6. Output `mods/zh-Hans/text/<stage>/<room>/<chunk>-<n>.toml` with US 64-bit FNV-1a `cap = "<16hex>"` and `record = 0xXXXX`.

### Speaker Labels & Fonts
- Copy your font (e.g., `HarmonyOS_Sans_SC_Medium.ttf` or an OFL CJK font) to `mods\zh-Hans\fonts\captions.ttf` and root `fonts\ui_cjk.ttf`.
- `tools/zh_pack_builder.py` generates a default Simplified Chinese `text/speakers.toml` template (Aya → 阿雅, Kyle → 凯尔, Pierce → 皮尔斯, etc.).

---

## 5. Stage D: Menu/Item Text & Portable Packaging

### 5.1 Menus & Items (`dumps/strings`)
Unlike EU discs, JP menu/item strings live inside executable overlays. After US extraction, `work\pe2_home_us\dumps\strings\` produces ~704 clean TOML entries ready for translation into `mods\zh-Hans\strings\` once CJK menu rendering is enabled.

### 5.2 Assemble Portable Package (No Disc Images Included)
```powershell
python .\tools\zh_pack_builder.py `
  --pe2-exe .\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --mod-dir .\work\pe2_home_us\mods\zh-Hans `
  --ui-font "<FONT_AND_TOOLS_DIR>\普通字体\HarmonyOS_Sans_SC_Medium.ttf" `
  --caption-font "<FONT_AND_TOOLS_DIR>\普通字体\HarmonyOS_Sans_SC_Medium.ttf" `
  --out-dir .\dist\PE2-PC-ZH-Portable
```

Resulting structure:
```text
PE2-PC-ZH-Portable/
├── pe2.exe                  # Compiled PC executable
├── portable.txt             # Triggers portable mode
├── pe2.toml                 # Relative discs/ paths and language = "zh"
├── fonts/
│   └── ui_cjk.ttf           # Launcher & UI CJK font
├── mods/
│   └── zh-Hans/
│       ├── mod.toml
│       ├── fonts/
│       │   └── captions.ttf # Dialogue & speaker label font
│       └── text/
│           ├── speakers.toml
│           └── stage*/.../*.toml
├── discs/
│   └── README.txt           # Instructions for user-supplied US Disc 1/2
└── README_CN.txt            # Player README
```
