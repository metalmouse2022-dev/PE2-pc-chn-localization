# Parasite Eve II (PE2PC) Portable Chinese Edition — Technical Reference Guide

[简体中文](TECHNICAL_GUIDE.md) | **English**

Compiled from source analysis and testing against [`Snaity-CORE/pe2-pc-port`](https://github.com/Snaity-CORE/pe2-pc-port), covering build environment, US disc base constraints, CJK architecture split (dialogue vs. menus), Rust/egui launcher localization, and portable packaging rules.

## 1. Architecture and Disc-Less Compilation

`pe2-pc-port` is a native Windows 32-bit (`i686-pc-windows-msvc`) **Rust + C hybrid** port:

- **Game core**: `decomp/` (GabeRealB's US decompilation) + `port/` (Psy-Q compatibility layer and software GTE), built into static library `build/game/pe2game.lib` via `python tools/build_game.py` (LLVM 18 `clang`/`llvm-lib`).
- **PC host layer**: `crates/pe2-host/` (Rust using `wgpu`, `winit`, `egui/eframe`, `cpal`, `chd-rs`, `ab_glyph`) handling the launcher, HD rendering, HD fonts, Mod loader, CD-ROM/memory cards, and pause menu.
- **Language importer**: `crates/pe2-lang-import/` (Rust), extracting translations from EU/JP discs into PE2PC Mods.

### Quick Build (No PSX Toolchain or Discs Required)

`snapshot/` ships decompiled symbols and stub headers. With Rust (`i686-pc-windows-msvc`), VS Build Tools x86, LLVM 18, and Python 3.10+:

```sh
set PE2_SNAPSHOT=1
python tools/gen_units.py
python tools/build_game.py
cargo build --release --target i686-pc-windows-msvc
```

---

## 2. Disc Base Constraints and Chinese Image Routes

### Hard Rule: Only US (`SLUS-01042` / `SLUS-01055`) Works as the Base Disc

The C codebase comes strictly from the US decompilation. It **does not execute PS1 machine code from the disc** and assumes exact US code/data offsets:

- **Directly supported**: Clean US images (`SLUS-01042` / `SLUS-01055`, `.chd` or `.cue/.bin`), and mods that preserve all US code bytes while editing only text/images (e.g., the Brazilian Portuguese patch).
- **Not directly supported**: JP (`SLPS-02480` / `SLPS-02481`), EU (`SLES-02559`–`02562`), or any translation patch that alters PS-X EXE code.
- **`.pbp` unsupported**: Extract `.bin`/`.cue` first via `tools/pbp_inspect_and_extract.py`, then inspect with `tools/pe2_disc_doctor.py`.

### Decision Matrix

| Local Chinese Disc | Recommended Route | Notes |
|---|---|---|
| Based on **US (`SLUS-01042/55`)**, unmodified EXE code | **Route 1: Direct boot test + targeted patches** | Like the PT-BR patch; test first, fall back to Route 2 if font drawing assembly changed |
| Based on **JP (`SLPS-02480/81`)** or modified EXE code | **Route 2: US base + `mods/zh-Hans/` Mod** | Must boot from the US disc and mount Chinese text/images/fonts as a standard Mod |
| Text script only / fresh translation | **Route 3: `pe2 --extract texts` Mod** | Dump ~8,400 dialogue & menu TOML entries from US disc, translate, validate via `pe2_mod_validator.py` |

---

## 3. In-Game CJK Architecture Split (Dialogue vs. Menus)

Distinguishing these two layers up front prevents wasted effort:

### 3.1 Story Dialogue (`mods/zh-Hans/text/` + `fonts/captions.ttf`) — Ready Out of the Box!

- `crates/pe2-host/src/mods/capfont.rs` rasterizes `fonts/captions.ttf` (or `.otf`) via `ab_glyph`, dynamically packing characters per CAP file at **8× HD resolution**.
- No low-level font engine hack is required for story dialogue: supply an open-source CJK font (e.g., Noto Sans SC Bold) and tune `cap_height` / `tracking` in `fonts/captions.toml`.
- **Small patch (speaker names)**: `crates/pe2-host/src/mods/labels.rs` defaults to embedded `DejaVuSans-Bold.ttf` (no CJK). Reuse the Mod's `fonts/captions.ttf` to display Chinese speaker labels.
- **Extracting JP-base Chinese dialogue**: Follow `crates/pe2-lang-import/src/japanese.rs` and `res/ja/pages.toml`, which hash 1,775 glyphs per room page and map them back to US CAP records.

### 3.2 Menus / Items / Skills / Pause Menu (`mods/zh-Hans/strings/`) — Requires CJK Extension

- `crates/pe2-host/src/mods/strings.rs` and `menuglyphs.rs` rely on single-byte Latin-1 encoding inside 64-byte line buffers (`LINE_BYTES = 63`) and do **not** natively support multi-byte CJK (even official JP imports leave menus/items in English).
- **Solution**: Encode Chinese strings into compact internal tokens (double-byte Shift-JIS passthrough window fits up to ~31 Hanzi per line) and render them via a host-side virtual atlas (implemented in `cjkfont.rs` — see [CJK_MENU_TECH.en.md](CJK_MENU_TECH.en.md)).
- **Pragmatic phasing**: Ship **Phase 1 (Chinese launcher + dialogue/subtitles + images + portable pack)** first, then add **Phase 2 (full CJK menus/items/pause menu)**.

---

## 4. PC Launcher (egui) and Built-in Pause Menu

### 4.1 egui Launcher (`crates/pe2-host/src/launcher.rs`)

Upstream includes a clean localization table (`LANGS` + `res/lang/launcher/*.toml`). `src-overlay/` supplies the complete Simplified Chinese `zh.toml` (113 keys synced to `v0.11.0`). Two minimal changes enable it:
1. Add `Zh` to `enum Lang` and register `(Lang::Zh, "zh", "简体中文", include_str!("../res/lang/launcher/zh.toml"))` in `LANGS`.
2. In `add_fonts(ctx: &egui::Context)`, append a CJK fallback to `egui::FontFamily::Proportional`: prefer `fonts/ui_cjk.ttf` next to `pe2.exe`, falling back to `C:\Windows\Fonts\msyh.ttc` / `simhei.ttf`.

### 4.2 In-Game PC Pause Menu (Esc)

`crates/pe2-host/res/lang/*.toml` stores Esc pause menu and Options strings. Without CJK menu rendering enabled, keep pause menu text falling back to English so it does not display `?`.

---

## 5. Portable Relative-Path Package Layout

### Native Portable Support (Verified)

Confirmed in `crates/pe2-host/src/paths.rs` and `config.rs:232-234`:
1. Placing an empty `portable.txt` next to `pe2.exe` redirects all data (`pe2.toml`, `memcards/`, `mods/`, `screenshots/`, `pe2.log`) into the executable's folder instead of `%APPDATA%\PE2PC`.
2. `config.rs` automatically resolves relative paths under `[discs]` (`disc1`/`disc2`) and `[memcard]` (`slot1`) relative to `pe2.toml`.
3. **Note**: Manually re-selecting a disc via `Browse...` writes an absolute path unless patched (already fixed upstream in PR #52). Always double-check `pe2.toml` before packaging.

### Recommended Layout

```text
ParasiteEve2_PC_ZH/
├── pe2.exe                      # Main executable (Chinese launcher & CJK font support)
├── portable.txt                 # Empty file enabling portable mode
├── pe2.toml                     # Pre-configured language="zh", relative discs/ and memcards/
├── README.txt                   # Concise player instructions
├── fonts/
│   └── ui_cjk.ttf               # Lightweight CJK font for the egui launcher
├── discs/
│   ├── disc1.chd                # US Disc 1 (SLUS-01042)
│   └── disc2.chd                # US Disc 2 (SLUS-01055)
├── memcards/                    # Memory card folder (pe2_card1.mcd created on save)
└── mods/
    └── zh-Hans/                 # Chinese localization Mod
        ├── mod.toml
        ├── fonts/
        │   ├── captions.ttf     # HD dialogue font
        │   └── captions.toml
        ├── text/                # Dialogue scripts & speakers.toml
        ├── strings/             # Menu/item strings (active once CJK menu is enabled)
        └── backgrounds/         # Optional localized images/loading screens
```

### Pre-Delivery Checklist

- [ ] Move the entire folder to a path containing **Chinese characters and spaces** (e.g., `D:\测试目录\寄生前夜 2\`) and double-click `pe2.exe`.
- [ ] Verify the launcher opens in Simplified Chinese with no tofu boxes, both discs detected, and the Chinese Mod enabled.
- [ ] Start the game, reach the title screen and opening dialogue, and confirm crisp HD Chinese text with no missing glyphs.
- [ ] Save once in-game, confirm `memcards/pe2_card1.mcd` is created, and reload successfully after restarting.
