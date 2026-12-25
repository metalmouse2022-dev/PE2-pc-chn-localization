# 寄生前夜 2（PE2 PC）美版基座 + 日版汉化文本移植技术文档（Phase 2）

**简体中文** | [English](PHASE2_MIGRATION_GUIDE.en.md)

本文档基于 `Snaity-CORE/pe2-pc-port`（v0.9.3，`zh-hans` 分支）源码与 `<PE2_ROOT>\STATUS.md` 现状编写，给出从**美版盘接入**到**日版汉化简体中文对话全量移植并打包便携绿色版**的完整技术方案。

---

## 1. 架构原理：为什么必须走「美版基座 + `.pe2cap2`/`.pe2img` 字模哈希 Mod」

1. **为什么日版汉化镜像不能直接作为基座启动**：
   `pe2-pc-port` 的反编译运行库（`port/src/images.c`）对 PS1 原盘 Overlay 代码段执行 FNV-1a 指纹识别并硬编码了美版（`SLUS-01042` / `SLUS-01055`）的函数表与内存偏移，因此运行引擎必须挂载美版镜像。
2. **为什么日版汉化不能直接读 `dumps/text/*.toml`**：
   美版/欧版对话使用固定 ASCII/Latin-1 编码，所以 `pe2 --extract texts` 能直接导出明文；而日版（`SLPS-02480/81`）以及基于日版制作的中文汉化版，每个房间的对话容器 `.pe2cap2` 都是用**该房间专属的 4-bit 索引图集 `.pe2img`** 按字模格子坐标 `(u, v, w, h)` 拼出来的，没有任何 GBK/Shift-JIS 明文码表。
3. **上游已验证的破解方案（`crates/pe2-lang-import/src/japanese.rs`）**：
   - 上游已经整理好了全游戏 210 个对话容器对应的图集映射表：`crates/pe2-lang-import/res/ja/pages.toml`（格式为 `"stage1/101/file0/4-0" = "stage1/101/file0/2#0"`）。
   - 解析 `.pe2cap2` 的 50 槽头表（起始偏移 `0x7F0`，`kind == 3` 且以 `b"CAP"` 开头）拿到每个 CAP 容器。
   - 解析对应 `.pe2img` 的 LZSS 压缩条带（每条 32 行 × 128 字节 = 256 个 4-bit 像素，strip 之间跳过 `0x00` 填充字节）。
   - 对每个被脚本引用的字模格子 `[u, v, w, h]`，构造字节序列 `[w, h, nibble_0, nibble_1, ...]`，取 **SHA-1 前 12 位十六进制** 作为 `glyph_hash`。
   - 一旦建立 `glyph_hash -> 简体中文字符` 映射表（`zh_glyphs.toml`），就能把日版汉化版全部对话还原为 UTF-8 文本，再按**美版对应房间 CAP 的 64 位 FNV-1a `cap_hash` 与 `record` 偏移**写入 `mods/zh-Hans/text/**/*.toml`，由 PC 版通过 TrueType 字体（`mods/zh-Hans/fonts/captions.ttf`）高清渲染！

---

## 2. Stage A：美版镜像校验与双端提取

### 2.1 识别 `PE2_US\` 中的 Disc 1 与 Disc 2
`pe2-pc-port` 支持 `.chd`、`.cue`（配 `.bin`/`.img`）、裸 `.iso`/`.bin`。运行本工具包提供的 `tools/pe2_us_setup.py`：

```powershell
. <PE2_ROOT>\env.ps1
python .\tools\pe2_us_setup.py --us-dir .\PE2_US --out-dir .\work\us_cue
```

脚本会自动扫描 `PE2_US\` 中的镜像文件，读取前几 MB 内的 `SYSTEM.CNF` / ISO9660 特征字符串：
- 包含 `SLUS_010.42` → 美版 Disc 1
- 包含 `SLUS_010.55` → 美版 Disc 2
- 若镜像是 `.bin`/`.img` 但缺少 `.cue`，脚本会在 `work\us_cue\` 下生成轻量 `.cue` 文件（仅几百字节，不复制整盘，零 SSD 冗余写入）。
- 若镜像是 `.chd`，可直接传给 `pe2.exe`，无需转回 `.bin`。

### 2.2 执行双端无头提取（关键：必须包含 `files`）
此前 `work\pe2_home_jp` 只跑了 `--extract texts,textures`，没有导出 `dumps\files\`（里面存放 `.pe2cap2` 和 `.pe2img`）。本阶段需对**美版全量提取**、对**日版汉化补提 `files`**：

```powershell
# 1. 美版全量提取（files + texts + textures）
$env:PE2_HOME = "<PE2_ROOT>\work\pe2_home_us"
.\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --extract files,texts,textures <US_DISC1_PATH> <US_DISC2_PATH>

# 2. 日版汉化补提 files（只需 files，已有 texts,textures 无需重跑）
$env:PE2_HOME = "<PE2_ROOT>\work\pe2_home_jp"
.\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --extract files .\work\jp_cue\jp_disc1.cue .\work\jp_cue\jp_disc2.cue
```

**验收标准**：
- `work\pe2_home_us\dumps\version.toml` 中包含 `SLUS_010.42`。
- `work\pe2_home_us\dumps\files\stage1\101\file0\4.pe2cap2` 存在。
- `work\pe2_home_jp\dumps\files\stage1\101\file0\4.pe2cap2` 与 `2.pe2img` 存在。

---

## 3. Stage B：提取去重简体字模与批量构建 `zh_glyphs.toml`

### 3.1 运行 `tools/zh_glyph_extractor.py`
```powershell
python .\tools\zh_glyph_extractor.py `
  --jp-dumps .\work\pe2_home_jp\dumps `
  --pages .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\pages.toml `
  --ja-glyphs .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\glyphs.toml `
  --out-dir .\work\zh_glyphs
```

该脚本完全复刻了 `japanese.rs` 与 `dumps.rs::lzss_at` 的二进制解析逻辑，会输出：
1. `work\zh_glyphs\zh_glyphs.toml`：初始码表。所有与上游 `res/ja/glyphs.toml` 像素哈希完全一致的字模（例如 ASCII 字母、数字、标点、部分未被汉化组重绘的共用汉字）会自动预填并标记注释；其余中文独有字模会按**全游戏出现频次从高到低**列出，值先留空 `""`。
2. `work\zh_glyphs\glyph_index.json`：每个未匹配字模的元数据（编号、图集页码、行列坐标、`glyph_hash`、出现次数、宽高、所在房间示例）。
3. `work\zh_glyphs\atlas\glyph_atlas_001.png` ...：将待识别字模放大 4×、白底黑字、附带网格线与清晰编号拼成的图集（默认每页 10×10 = 100 字，自动按频次降序分页）。脚本优先使用 Pillow；若本地未装 Pillow，会自动降级到纯 Python 标准库 `zlib` + `struct` 生成无损 PNG。

### 3.2 高效批量识别策略（80/20 原则）
PS1 汉化版全游戏去重后的简体汉字通常在 **1,800–2,800 个**左右，但前 **800–1,000 个高频字（前 8–10 页图集）**往往就覆盖了 **95% 以上的对话正文**：
- **推荐流程**：
  1. 先用多模态视觉模型（按页输入 `glyph_atlas_001.png` ~ `010.png`，要求按 10×10 矩阵逐行输出 10 个字符）或本地 PaddleOCR/RapidOCR 批量识别。
  2. 将识别结果按 `glyph_index.json` 中的 `(atlas_page, row, col) -> hash` 写回 `zh_glyphs.toml`。
  3. **立刻跑一次 Stage C**！看 `report.txt` 中的覆盖率与 Top-50 剩余未识别高频字，定向补齐后再处理长尾低频字。
- **字模细节提醒**：
  - 4-bit 像素值 `0` 为背景透明，`1..15` 为前景/阴影/抗锯齿灰度。导出图集时脚本自动按 `(15 - nibble)` 映射为高对比度灰度（背景纯白、笔画深黑），识别率极高。
  - 若汉化组把全角空格也做成了字模（全 0 像素），脚本会在 `glyph_index.json` 中标记 `is_blank: true`，直接映射为 `" "` 即可。

---

## 4. Stage C：美/日 CAP 对齐与生成 `mods/zh-Hans/`

### 4.1 运行 `tools/zh_dialogue_importer.py`
```powershell
python .\tools\zh_dialogue_importer.py `
  --us-dumps .\work\pe2_home_us\dumps `
  --jp-dumps .\work\pe2_home_jp\dumps `
  --pages .\work\pe2-pc-port\crates\pe2-lang-import\res\ja\pages.toml `
  --glyphs .\work\zh_glyphs\zh_glyphs.toml `
  --out-mod .\work\pe2_home_us\mods\zh-Hans
```

脚本执行以下严格对齐逻辑（与 `japanese.rs::import` 一致）：
1. 读取美版与日版汉化版同路径的 `.pe2cap2` 中第 `n` 个 CAP 容器。
2. 校验两者的有效对话行数 `len(my_lines) == len(their_lines)`（若某房间美/日行数不同，记录到 `report.txt` 并跳过，保持英文，绝不强行错位导致剧情错乱或崩溃）。
3. 逐行校验选项控制码 `choices`（所有 `x & 0xFF00 == 0x8100` 的控制码序列必须完全一致），防止分支选项错乱。
4. 保留全部游戏控制码：
   - `0xFFFE` → `\n`
   - `0xFFFD` → `{_}`（停顿/翻页）
   - 颜色切换 `c = (x >> 10) & 0x1F` → `{color c}`
   - 其他高位控制码 `x & 0x8000 != 0` → `{XXXX}`
   - 全角拉丁字母/数字自动转半角（与上游 `japanese.rs` 一致）。
5. 默认策略（`--keep-partial` 未开启时）：若某行包含未识别字模 `〓`，该行保持英文并记入 `report.txt`；调试阶段可加 `--allow-partial` 临时输出带 `〓` 的中文行以便在游戏中直观定位漏字。
6. 写入 `mods/zh-Hans/text/<stage>/<room>/<chunk>-<n>.toml`，头部写入美版 CAP 的 64 位 FNV-1a `cap = "<16hex>"`，每条记录使用 `record = 0xXXXX` + TOML 多行字面量 `'''\n...'''`。

### 4.2 说话人标签与中文字体
根据 `STATUS.md`，你的 `zh-hans` 分支已经修改了 `mods/capfont.rs` 与 `mods/labels.rs`，使对话与说话人标签统一走 Mod 的 `fonts/captions.ttf`：
- 将 `<FONT_AND_TOOLS_DIR>\普通字体\HarmonyOS_Sans_SC_Medium.ttf` 复制为 `mods\zh-Hans\fonts\captions.ttf`。
- 将同一字体复制为绿色版根目录的 `fonts\ui_cjk.ttf`（供启动器与内置菜单 CJK 回退渲染）。
- `tools/zh_pack_builder.py` 会提供一套完整的常用角色 `text/speakers.toml` 简体中文模板（Aya → 阿雅、Kyle → 凯尔、Pierce → 皮尔斯、Douglas → 道格拉斯、Gary → 加里、Rupert → 鲁伯特、Jodie → 乔迪、Eve → 伊芙 等），你可按汉化组原译名微调。

---

## 5. Stage D：菜单/物品文本（后续 Stage 2）与便携绿色包组装

### 5.1 为什么先完成剧情对话，再处理菜单/物品（`dumps/strings`）
在 `pe2-pc-port` 上游中，`japanese.rs` 只处理剧情对话（`text/`），原因在于日版菜单/物品系统文本位于二进制可执行文件/叠加层中，不像欧版那样可以直接从 `dumps/strings/` 按 Latin-1 字节提取。
- **好消息**：美版提取后 `work\pe2_home_us\dumps\strings\` 会导出约 704 条清晰的结构化 TOML（物品名、武器/防具描述、系统菜单、存档提示等）。
- **推荐做法**：完成 Stage A–C 并确认主线对话完美运行后，直接将 `work\pe2_home_us\dumps\strings\` 中的英文条目翻译（或对照日版汉化术语表翻译）放入 `mods\zh-Hans\strings\` 即可实现全文本汉化。

### 5.2 组装便携绿色版（严格不含镜像）
运行 `tools/zh_pack_builder.py`：

```powershell
python .\tools\zh_pack_builder.py `
  --pe2-exe .\work\pe2-pc-port\target\i686-pc-windows-msvc\release\pe2.exe `
  --mod-dir .\work\pe2_home_us\mods\zh-Hans `
  --ui-font "<FONT_AND_TOOLS_DIR>\普通字体\HarmonyOS_Sans_SC_Medium.ttf" `
  --caption-font "<FONT_AND_TOOLS_DIR>\普通字体\HarmonyOS_Sans_SC_Medium.ttf" `
  --out-dir .\dist\PE2-PC-ZH-Portable
```

产物目录结构（完全便携、相对路径、零绝对路径依赖）：
```text
PE2-PC-ZH-Portable/
├── pe2.exe                  # zh-hans 分支编译的原生 PC 主程序
├── portable.txt             # 触发便携模式，所有配置/存档/Mod均读写当前目录
├── pe2.toml                 # 预配置相对路径 discs/ 与 language = "zh"
├── fonts/
│   └── ui_cjk.ttf           # 启动器与 UI 中文字体
├── mods/
│   └── zh-Hans/
│       ├── mod.toml
│       ├── fonts/
│       │   └── captions.ttf # 对话与说话人中文字体
│       └── text/
│           ├── speakers.toml
│           └── stage*/.../*.toml
├── discs/
│   └── README.txt           # 提示玩家放入美版 Disc 1 / Disc 2（严禁内置镜像）
└── README_CN.txt            # 玩家使用说明
```
