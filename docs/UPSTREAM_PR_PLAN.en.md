# Upstream PR Progress and Plan for `Snaity-CORE/pe2-pc-port`

[简体中文](UPSTREAM_PR_PLAN.md) | **English**

> Last updated: 2026-12-25. Latest upstream release: **`v0.11.0`** (`e746685`).  
> Original patch baseline: `v0.9.3` (`17bc0f3`), `decomp` baseline: `0d01e7c`.

## Submitted PR Status

| PR | Scope | Status | Notes |
|---|---|---|---|
| **PR #50** | Simplified Chinese launcher (`launcher/zh.toml`) + on-demand CJK font fallback | **Merged** (`88803d9`) | Upstream loads the CJK font on demand (shows `"Chinese (Simplified)"` before loading), merged widescreen options, removed deprecated Experimental strings, and documented `zh` in `pe2.example.toml` / `config.rs` |
| **PR #51** | Speaker labels sharing dialogue font (`capfont::dialogue_font()` + `labels.rs`) | **Merged** (`01496c8`) | Fixes tofu boxes on non-Latin Mod speaker labels; falls back to embedded DejaVu when no Mod font is present |
| **PR #52** | Portable relative path display and write-back (`is_portable()` + `shown_path()` / `setting_path()`) | **Merged** (`c901e2e`) | Upstream also fixed `check_disc` to resolve relative paths against the data directory and adopted let-chain style per clippy |
| **PR #57** | Docs supplement & widescreen phrasing tweaks (`README.md`, `pe2.example.toml`, `launcher/zh.toml`) | **Open** | Documents `fonts/ui_cjk.ttf` fallback and refines widescreen descriptions (`场景中`/`加载画面`) |

## Remaining Upstream Discussion Item

- **Host-side virtual-indexed CJK menu glyph atlas + built-in menu Chinese strings**:
  - Touches `mods/cjkfont.rs`, `mods/strings.rs`, `mods/translate.rs`, `runtime/gpu/{hw,mod}.rs`, `res/lang/zh.toml`, and `decomp/src/main/textdraw.c`.
  - Before submitting a PR, remove `include_bytes!` for Huawei's `HarmonyOS_Sans_SC_Medium.ttf` at `cjkfont.rs:24` (switch to Mod/system/SIL OFL font) and coordinate the `PC_PORT` custom GP0 packets (`0x18..0x1B`) in the `decomp` submodule.

## Translation Sync Status with Upstream `v0.11.0`

Both Simplified Chinese string tables in `src-overlay/` are aligned with upstream **`v0.11.0`** `fr.toml`:
- `src-overlay/crates/pe2-host/res/lang/launcher/zh.toml`: **113 / 113 keys** (including 2 widescreen keys and PR #57 wording refinements).
- `src-overlay/crates/pe2-host/res/lang/zh.toml`: **62 / 62 entries** (including `Widescreen 16:9` and P.Energy labels `Lv.` / `FIRE` / `WIND` / `WATER` / `EARTH`).
