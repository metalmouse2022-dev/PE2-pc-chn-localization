# PE2 汉化：菜单/道具 CJK 双字节改造 · 技术求助包

**简体中文** | [English](CJK_MENU_TECH.en.md)

> 项目：把《寄生前夜 2》(Parasite Eve II) 做成 PC 简体中文版，平台为开源移植
> [`Snaity-CORE/pe2-pc-port`](https://github.com/Snaity-CORE/pe2-pc-port)（PE2PC，Rust + 反编译 C）。
> 现状：**剧情对白已全中文**（字形页 OCR 还原，6158 行/124 CAP），**启动器已中文化**。
> 卡点：**游戏内菜单（道具名/说明、OPTION、Esc 暂停菜单）无法显示汉字**。

---

## 0. 一句话问题

PE2 的菜单文本走的是游戏自带的**单字节字库**（224 个码位 `0x20..0xFF`，每码位一个字模 record，指向一张
固定的 `256×256` 4bpp 纹理页）。我们想加汉字，但：

1. **224 个码位已用 143**，`0x80..0xFF` 里 record 为空的只剩 **71 个**；
2. 这 71 个码位**对应的页内空间已满**：页内"真正全 0 的 8×12 连续区 = 0 个"；
3. 即使把汉字塞进"未被 record 引用但页上确有内容"的位置（能塞 59 个），会盖掉
   **游戏自己另一套表引用的字形**（实测：商店菜单冒出「结」这类乱码）；
4. 菜单文案需要 **400+ 个不同汉字**（仅道具名+说明 208 条就有 21851 字符）。

**结论：单字节 + 单页容量双重不足，需要"双字节索引 + 多页"或其它方案。**

---

## 1. 关键技术事实（已逐条实测/读源码确认）

### 1.1 字形 record 结构（`decomp/src/main/textdraw.c`）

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
STATIC_ASSERT_SIZEOF(_FontGlyph, 0xC);   // 12 字节
```

- 三张表：`_gFontGlyphsMedium @0x8005EFB0`（224 项，V bias 38）、
  `_gFontGlyphsLarge @0x8005FA30`（224 项，V bias -128≡128）、
  `_gFontGlyphsSmall @0x800604B0`（91 项，`0x20..0x7A`，V bias 0）。
- **`u`/`v` 都只有 8 位** → record 只能指向**同一张页内的 256×256 texels**。
- 页固定：4bpp @ VRAM **(960,256)**，`DR_TPAGE _gTextImmediateTexturePage` 在整串文本绘制前提交一次。
- **有 `advanceExtraX` / `advanceY` / kerning class** → 字宽与前进量可控（不必担心汉字挤压）。

### 1.2 字体表空闲统计（美版 SLUS_010.42，直接读 EXE）

| 表 | 项数 | 已用 | 空 | 空码位分布 |
|---|---|---|---|---|
| medium `0x8005EFB0` | 224 | 143 | 81 | 含 `0x20 0x3D 0x5C 0x5E 0x60 0x7F`，其余在 `0x80..0xFF` |
| large `0x8005FA30` | 224 | 140 | 84 | 类似 |
| small `0x800604B0` | 91 | 84 | 7 | `0x20 0x2F 0x3D 0x5C 0x5D 0x5E 0x60` |

`0x80..0xFF` 中 record 为空的可用码位（**共 71 个**，已扣除 `menuglyphs.rs` 借用的 `0xE3/0xF5/0xC3/0xD5`）：

```
80 81 82 83 84 85 86 87 88 89 8A 8B 8D 8E 8F 90 91 92 93 94 95 96 98 99 9A 9B 9D 9E 9F
A0 A2 A3 A4 A5 A6 A7 A8 A9 AA AC AD AE AF B1 B2 B3 B4 B5 B6 B7 B8 B9 BA BC BD BE C5 C6
D0 D7 D8 DD DE E5 E6 F0 F7 F8 FD FE FF
```

### 1.3 页内空间实测（page-local 256×256 texels）

| 指标 | 数值 |
|---|---|
| 页总 texels | 65,536 |
| 三张 record 表占用的 cell（含 1 texel 边距） | 占 46,502 |
| 「未被任何 record 引用」的 texels | **19,034** |
| 其中**真正全 0（空白）的连续区** | **0**（8×12、10×12、12×12 均为 0） |
| 不要求全 0 时能塞 8×12 格 | 59 |
| 不要求全 0 时能塞 12×12 格 | 43 |

**原因**：页上有一批"没有 record 登记、但确实在画东西"的字形，被**另一套表**引用（推测：
商店/道具菜单的另一组字模，或日版残留汉字）。占用它们会破坏那些界面（实测商店菜单出现「结」）。
即：**这 19034 个 texels 名为空闲、实则被隐秘占用**。

### 1.4 单字节文本管线（`crates/pe2-host/src/mods/strings.rs`）

- 游戏每行文本进 64 字节缓冲（`LINE_BYTES = 63`）。
- `pc_text_translate`（C 钩子，由 `textdraw.c`/`textutil.c` 调）按**原文内容哈希**查翻译表，
  返回替换后的字节串；字节直接作为码位（`byte - 0x20` 索引 record）。
- `encode()` 把 Unicode 映射到 Latin-1：`c < 0x100 → byte`，否则 `?`。
  → **可用 `\u0080..\u00FF` 直接产出 `0x80..0xFF` 码位**（我们已用它驱动 68 字静态池）。
- 小字面另有 `plain()`：**把 `> 'z'` 的字节一律变 `'?'`**（这也是汉字码位在小字面显示 `??` 的原因）。

### 1.5 已存在的"加字形"范例（`crates/pe2-host/src/mods/menuglyphs.rs`）

上游为葡语补 4 个变音字母（ã õ Ã Õ，Latin-1 里 record 是空的），做法：

1. 在页内找**空白处**分配 cell；
2. 改 RAM 里 record 的 `u/v` 指向新 cell（`ptr::copy_nonoverlapping` 写 12 字节）；
3. 若 **HD 字体重绘启用**（默认），自己不画像素，只让 `glyphmaps.rs` 把新 cell 加进字形映射，
   由 `fontsheets.rs` 用矢量字体高清重绘；
4. 若未启用 HD，则直接往 VRAM 写 4bpp 像素，并在每次 sheet 重载后重放（`ensure()`）。

我们据此实现了 `cjkglyphs.rs`（汉字静态池），机制走通：**字体页导出图里能看到「停」「出」「回」**。
但受 1.3 的空间限制，只能塞 59 个。

---

## 2. 已尝试方案与结果

| 方案 | 做法 | 结果 |
|---|---|---|
| **A′ 静态码位池**（已实现） | 71 个空码位 1:1 映射汉字，8×12 格 | 只塞进 59 个字；且占位会盖掉"隐秘表"字形 → 商店菜单乱码 |
| A′ + 像素全 0 检查 | 只占页上全 0 区 | **0 个可用**（页无纯空白） |
| 缩译 | 把 61 条暂停菜单译文压到 68 个汉字 | 达成，但道具名/说明需要 400+ 字，缩不下来 |
| **A″ 动态码位池**（未实现） | 每屏只分配"当前屏用到的字"，切屏复用 | 理论可行（道具列表一屏 ≤40 字），但**仍要占页内空间**，同样撞 1.3 的墙 |
| **D 双字节**（未实现） | `0x80..0xFF` 作前导字节 + 第二字节作索引；扩 record 表 | **需要解决"单页 256×256"的硬限**（见 §3） |
| E 菜单图化 | 把道具/OPTION 界面预渲染成中文图（backgrounds 替换） | 只适用**固定版面**；道具列表是动态文本，不可行 |

---

## 3. 双字节的真正难点（请重点看这里）

双字节能扩容"码位数量"，但 `_FontGlyph.u/v` 只有 8 位、页由 `DR_TPAGE` 固定，
所以**所有字形仍在同一张 256×256 页内**——而这张页已经满了。

要让汉字有地方放，必须**引入第二页（或更多页）**，可选做法：

1. **每字切换 tpage**：在 `_textDrawGlyph*` 里按字索引改 `DR_TPAGE` 的 tpage 字段
   （多提交一条 tpage 命令 / 或每个字形前重设）。
   - 疑点：性能（每个字一条 `DR_TPAGE`）、OT/排序影响、与现有 `_gTextImmediateTexturePage` 的复用冲突。
2. **把 record 的 `u/v` 扩到 16 位**（含页号），同时改绘制处 SPRT 的 u/v 与 tpage。
   - 疑点：SPRT 的 u/v 是 8 位（PSX 硬件），必须每字重设 tpage；
     `_FontGlyph` 12 字节结构的扩容会牵动三张表的地址/静态断言（`STATIC_ASSERT_SIZEOF(_FontGlyph,0xC)`）。
3. **新页放哪**：VRAM 1024×512（16bit 像素）。4bpp 页 256×256 texels = 64×256 像素。
   - 疑点：**PSX VRAM 还有没有一整页空闲？** 需要工具/已知的 VRAM 分配图（PE2 用 double buffer +
     角色 + 字体 + CLUT）。若没有连续整页，能否用"碎片区"（页必须是 256×256 对齐？SPRT 的
     u/v 8 位 + tpage 半页/整页粒度）。
4. **新 record 表放哪**：256×256 页可容纳 441 个 12×12 汉字；要 400+ 汉字至少要 2 页。
   - record 表需要相应扩容（如 2 页 → 最多 882 项 × 12 = 10.5KB）。
   - 疑点：PSX 2MB RAM 已用满（PE2 是大作），**新表放哪个空隙**？能否复用现有未用区
     （`field_A[2]` 之类的 padding、或 EXE 的 padding 区）？
5. **字形从哪来**：HD 重绘路径（`fontsheets.rs`）把整页放大 K 倍用矢量字体画；
   - 疑点：新增第二页的高清图如何注入（`mods/indexed` 机制要求 sheet 有 `origin`/`hash`，
     新页不在任何 catalog 里）。

---

## 4. 需要外部 AI 判断/回答的问题

1. PSX（PE2）的 VRAM 1024×512 里，**是否还能找到一整块 256×256 texels（4bpp, 64×256 16bit pixels）
   的空闲页**？给出探测方法（如从 PE2PC 的 VRAM 快照/`pcrt_StoreImage` 全屏读取分析）。
2. 若没有整页，"每字切换 tpage" 的实现代价多大？（OT 命令数、每帧字符数上限、是否值得）
3. `_FontGlyph` 结构能否安全扩展到 16 字节（`u16 u, v`）？所有引用点清单（`textdraw.c` / `textutil.c`
   / `caption_draw.c` / 我们的 `fontsheets.rs`、`glyphmaps.rs`、`menuglyphs.rs`、`cjkglyphs.rs`）。
4. 有没有**更省事的思路**？例如：
   - 把菜单文本"翻译"成**用现有 224 个码位能表示的近似**（假名/拼音/符号）—— 体验太差，已否；
   - 让 PE2PC 的 **host 层接管菜单绘制**（不经过游戏字库，直接用 Rust 画 egui/纹理叠加）——
     需要知道菜单文本的绘制入口与坐标，是否比改字库简单？
   - 用 **CAP 字形页机制**（`capfont.rs`，对话用的那套支持任意 TTF、每个 CAP 自带字形页）来画菜单——
     是否可行？（对话不走 224 格，而是每文件自带字形页 + 高清重绘）
5. 若必须改 C：**PE2PC 的构建流程**是 `gen_units` → `build_game.py` → `cargo build`
   （见 `docs/BUILDING.md`）；改 `decomp/` 的 C 是否会被 `build_game.py` 正常重编？有无坑？

---

## 5. 代码与文档索引（本包内已附）

```
decomp/src/main/textdraw.c        # _FontGlyph 结构、textDrawString、字形绘制
decomp/src/main/textutil.c        # 文本宽度测量、行缓冲
decomp/doc/ASSET_FORMATS.md       # 字体表地址/项数/V bias/调色板（第 530-580 行一带）
crates/pe2-host/src/mods/menuglyphs.rs   # 上游"加字"范例（4 个变音字母）
crates/pe2-host/src/mods/cjkglyphs.rs    # 我们的汉字静态池实现（受页容量限制）
crates/pe2-host/src/mods/fontsheets.rs   # 字体页 HD 重绘（矢量字体 → K 倍索引图）
crates/pe2-host/src/mods/glyphmaps.rs    # 字形映射（cell ↔ 字符），含 mod 扩展点
crates/pe2-host/src/mods/strings.rs       # 菜单文本翻译管线（pc_text_translate、encode、plain）
docs/SIGN_AND_MENU.md             # 我们的路线与量化（中文）
docs/CJK_MENU_TECH.md             # 本文件
```

---

## 6. 一句话结论（给外援的方向建议）

> 现在不是"怎么写双字节解码"的问题，而是**"第二张字形页放哪、record 表放哪"**的问题。
> 若 VRAM 无整页、RAM 无空隙，则双字节方案不成立，应转向
> **host 层接管菜单绘制** 或 **复用对话字形页机制（CAP 那套）** 这两条替代路。
