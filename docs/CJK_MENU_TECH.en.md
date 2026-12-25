# PE2 Localization: Double-Byte CJK Menu & Items — Technical Investigation Brief

[简体中文](CJK_MENU_TECH.md) | **English**

> Project: Bring *Parasite Eve II* to PC in Simplified Chinese on [`Snaity-CORE/pe2-pc-port`](https://github.com/Snaity-CORE/pe2-pc-port) (PE2PC, Rust + decompiled C).  
> Status at write time: **Story dialogue fully in Chinese** (glyph-page OCR recovery, 6,158 lines / 124 CAPs) and **launcher localized**.  
> Blocker investigated here: **In-game menus (item names/descriptions, OPTION, Esc pause menu) cannot display Hanzi.**

---

## 0. One-Sentence Summary

PE2's menu renderer uses a **single-byte font** (224 code points `0x20..0xFF`), where every glyph record points into a single fixed `256×256` 4bpp texture page:

1. **143 of 224 code points are used**; only **71** records in `0x80..0xFF` are empty.
2. **Texture page space is exhausted**: there are **zero** truly blank `8×12` regions on the page.
3. Even packing glyphs into "unreferenced by record tables but visibly non-empty" space (fits 59 glyphs) overwrites glyphs referenced by **another hidden table** (observed corruption inside shop menus).
4. Full menus/items need **400+ unique Hanzi** (208 item names + descriptions alone total 21,851 characters).

**Conclusion: Both single-byte indexing and single-page VRAM capacity are insufficient—a double-byte / multi-page or host-side virtual atlas approach is required.**

---

## 1. Verified Technical Facts

### 1.1 Glyph Record Layout (`decomp/src/main/textdraw.c`)

```c
typedef struct {
    u8 u;                 // Texture origin X, in page-local texels.
    u8 v;                 // Texture origin Y before the font's V bias, in texels.
    u8 widthMinusOne;     // Sprite width minus one, in texels.
    u8 heightMinusOne;    // Sprite height minus one, in texels.
    s8 xOffset;           // Sprite origin offset from the pen X, in pixels.
    s8 yOffset;           // Last sprite row's offset from the pen baseline.
    s8 advanceExtraX;     // Extra pixels in pen advance after xOffset + widthMinusOne.
    s8 advanceY;          // Pen baseline advance after this glyph.
    u8 leftKerningClass;  // 0 neutral, 1 positive, 255 negative
    u8 rightKerningClass;
    u8 field_A[2];        // Unread; purpose unproven.
} _FontGlyph;
STATIC_ASSERT_SIZEOF(_FontGlyph, 0xC);   // 12 bytes
```

- Three tables: `_gFontGlyphsMedium @0x8005EFB0` (224 entries, V bias 38), `_gFontGlyphsLarge @0x8005FA30` (224 entries, V bias -128 ≡ 128), `_gFontGlyphsSmall @0x800604B0` (91 entries, `0x20..0x7A`, V bias 0).
- **`u` and `v` are 8-bit**, restricting records to one `256×256` page.
- Fixed page: 4bpp at VRAM **(960, 256)**; `DR_TPAGE _gTextImmediateTexturePage` is submitted once before a string.
- `advanceExtraX`, `advanceY`, and kerning classes give full control over glyph spacing.

### 1.2 Empty Record Statistics (US `SLUS_010.42` EXE)

| Table | Entries | Used | Empty | Notes |
|---|---|---|---|---|
| medium `0x8005EFB0` | 224 | 143 | 81 | Includes `0x20 0x3D 0x5C 0x5E 0x60 0x7F`; rest in `0x80..0xFF` |
| large `0x8005FA30` | 224 | 140 | 84 | Similar |
| small `0x800604B0` | 91 | 84 | 7 | `0x20 0x2F 0x3D 0x5C 0x5D 0x5E 0x60` |

71 empty slots in `0x80..0xFF` (excluding `0xE3/0xF5/0xC3/0xD5` borrowed by `menuglyphs.rs`):

```
80 81 82 83 84 85 86 87 88 89 8A 8B 8D 8E 8F 90 91 92 93 94 95 96 98 99 9A 9B 9D 9E 9F
A0 A2 A3 A4 A5 A6 A7 A8 A9 AA AC AD AE AF B1 B2 B3 B4 B5 B6 B7 B8 B9 BA BC BD BE C5 C6
D0 D7 D8 DD DE E5 E6 F0 F7 F8 FD FE FF
```

### 1.3 In-Page Space Measurements (`256×256` texels)

| Metric | Value |
|---|---|
| Total page texels | 65,536 |
| Occupied by three record tables (incl. 1 texel padding) | 46,502 |
| Unreferenced by record tables | **19,034** |
| Truly all-zero blank blocks (`8×12`, `10×12`, `12×12`) | **0** |
| Non-zero `8×12` slots if overwriting unreferenced data | 59 |
| Non-zero `12×12` slots if overwriting unreferenced data | 43 |

Those 19,034 unreferenced texels contain live glyphs used by **another hidden table** (likely shop/item glyphs or leftover JP kanji). Overwriting them visibly corrupts shop menus.

### 1.4 Single-Byte Text Pipeline (`crates/pe2-host/src/mods/strings.rs`)

- Each line enters a 64-byte buffer (`LINE_BYTES = 63`).
- `pc_text_translate` (C hook called from `textdraw.c`/`textutil.c`) looks up replacements by original string hash; bytes index records via `byte - 0x20`.
- `encode()` maps Unicode to Latin-1 (`c < 0x100 -> byte`, else `?`).
- `plain()` replaces bytes `> 'z'` with `'?'` on small-font surfaces.

### 1.5 Existing Glyph Injection Precedent (`menuglyphs.rs`)

Upstream injects 4 Portuguese accented characters (`ã õ Ã Õ`) by allocating blank cells on the page, patching the 12-byte `_FontGlyph` record in RAM, and letting `glyphmaps.rs` + `fontsheets.rs` redraw them in HD (or writing 4bpp pixels directly to VRAM when HD fonts are off). The same pattern (`cjkglyphs.rs`) works technically but hits the 59-slot ceiling.

---

## 2. Approaches Tested

| Approach | Summary | Outcome |
|---|---|---|
| **A' Static pool** | Map 71 empty codes 1:1 to `8×12` Hanzi | Only 59 fit; overwrites hidden glyphs and corrupts shops |
| A' + blank-pixel check | Require all-zero cells | **0 available** |
| Condensed translation | Squeeze 61 pause-menu strings into 68 Hanzi | Works for pause menu only; items need 400+ |
| **A" Dynamic pool** | Allocate only visible glyphs per screen | Still hits the page-space wall |
| **D Double-byte** | Lead byte `0x80..0xFF` + trail byte; expand records | Blocked by single `256×256` page limit (see §3) |
| E Pre-rendered images | Replace fixed menu backgrounds | Impossible for dynamic item lists |

---

## 3. Why Double-Byte Alone Isn't Enough

Double-byte expands code space, but `_FontGlyph.u/v` are 8-bit and `DR_TPAGE` is fixed—all glyphs still compete for one `256×256` page. Supporting 400+ `12×12` Hanzi requires **at least two pages** (441 cells per page):

1. Per-glyph `DR_TPAGE` switching adds OT overhead and complicates ordering.
2. Expanding `_FontGlyph` from 12 to 16 bytes breaks `STATIC_ASSERT_SIZEOF(_FontGlyph, 0xC)` and fixed table layouts.
3. Finding a free contiguous `256×256` 4bpp region (`64×256` 16-bit pixels) inside PSX `1024×512` VRAM and ~10.5 KB in PSX 2 MB RAM is risky.
4. Injecting extra pages breaks `mods/indexed`'s hash-based sheet catalog.

---

## 4. Open Questions & Resolution

The original brief listed 5 questions (free VRAM page search, per-glyph `tpage` cost, `_FontGlyph` expansion sites, host-side menu takeover / CAP reuse, and `build_game.py` recompilation).  
**Implemented resolution (see [README.en.md](../README.en.md))**: Instead of touching PSX VRAM or `_FontGlyph` size, `textdraw.c` (`#ifdef PC_PORT`) emits custom 20-byte GP0 packets (`0x18..0x1B`) via the Shift-JIS passthrough window (8,836 slots), and the Rust GPU host (`hw.rs` + `cjkfont.rs`) binds virtual 4bpp `R8Uint` pages reusing the game's original menu CLUTs and shaders.

---

## 5. Relevant Source Index

```
decomp/src/main/textdraw.c               # _FontGlyph, textDrawString, glyph emission
decomp/src/main/textutil.c               # Text width measurement, line buffers
decomp/doc/ASSET_FORMATS.md              # Font table addresses, counts, V bias, palettes
crates/pe2-host/src/mods/menuglyphs.rs   # Upstream 4-glyph injection precedent
crates/pe2-host/src/mods/cjkglyphs.rs    # Static Hanzi pool prototype
crates/pe2-host/src/mods/fontsheets.rs   # HD font sheet redraw
crates/pe2-host/src/mods/glyphmaps.rs    # Cell <-> char mapping
crates/pe2-host/src/mods/strings.rs      # Translation hook pipeline
```

---

## 6. Bottom Line

> The bottleneck was never "how to decode double-byte characters"—it was **"where to put extra glyph pages and record tables."** Bypassing PSX VRAM entirely via host-side virtual textures avoids both the VRAM wall and the 2 MB RAM limit.
