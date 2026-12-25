# 《寄生前夜 2》（PE2PC）PC 中文绿色版技术参考指南

**简体中文** | [English](TECHNICAL_GUIDE.en.md)

本文档基于对 [`Snaity-CORE/pe2-pc-port`](https://github.com/Snaity-CORE/pe2-pc-port) 源码的实测整理，涵盖构建环境、美版底盘约束、游戏内对话与菜单的 CJK 技术分层、Rust/egui 启动器汉化及绿色便携打包规范。

## 1. 项目架构与免原盘编译

`pe2-pc-port` 是 **Rust + C 混合架构**的原生 Windows（32 位 `i686-pc-windows-msvc`）PC 移植版：

- **游戏核心**：`decomp/`（GabeRealB 的美版反编译 C 代码）+ `port/`（Psy-Q 兼容层与软件 GTE），通过 `python tools/build_game.py`（依赖 LLVM 18 `clang`/`llvm-lib`）编译为静态库 `build/game/pe2game.lib`。
- **PC 宿主层**：`crates/pe2-host/`（Rust，基于 `wgpu` + `winit` + `egui/eframe` + `cpal` + `chd-rs` + `ab_glyph`），负责启动器、高清渲染、HD 字体、Mod 系统、CD-ROM/记忆卡与暂停菜单。
- **语言导入工具**：`crates/pe2-lang-import/`（Rust），专门用于从欧版/日版光盘提取翻译并生成 PE2PC Mod。

### 快速编译（无需 PSX 工具链与原盘）

仓库在 `snapshot/` 中保存了反编译符号与空壳头文件，只要本机装有 Rust（`i686-pc-windows-msvc`）、VS Build Tools x86、LLVM 18 与 Python 3.10+，即可直接执行：

```sh
set PE2_SNAPSHOT=1
python tools/gen_units.py
python tools/build_game.py
cargo build --release --target i686-pc-windows-msvc
```

---

## 2. 光盘底盘约束与中文镜像适配路线

### 核心红线：仅支持美版（`SLUS-01042` / `SLUS-01055`）作为运行底盘

`pe2-pc-port` 的 C 代码完全来自美版反编译，**不会运行光盘里的 PS1 机器码**，并且对代码段/数据段偏移有严格假设：

- **支持直读**：原版美版（`SLUS-01042` / `SLUS-01055`，`.chd` 或 `.cue/.bin`），以及“完全保留美版代码字节、仅修改文本与图片”的改版（例如巴西葡语汉化版）。
- **不支持直读**：日版（`SLPS-02480` / `SLPS-02481`）、欧版（`SLES-02559`–`02562`）、以及任何修改过 PS-X EXE 代码逻辑的汉化版。
- **不支持 `.pbp`**：若本地镜像是 PSX2PSP `.pbp`，必须先用 `tools/pbp_inspect_and_extract.py` 解出 `.bin`/`.cue`，再用 `tools/pe2_disc_doctor.py` 检测底盘版本。

### 适配决策矩阵

| 本地中文镜像情况 | 推荐技术路线 | 说明 |
| --- | --- | --- |
| 基于**美版 (`SLUS-01042/55`)** 且未改 EXE 机器码 | **路线 1：直读测试 + 必要补丁** | 类似巴西葡语版，先实测挂载运行；若中文版改了字库绘制汇编，则转路线 2 |
| 基于**日版 (`SLPS-02480/81`)** 或修改了 EXE 机器码 | **路线 2：美版底盘 + `mods/zh-Hans/` Mod** | 必须以美版光盘运行游戏，将中文文本/图片/字体封装为 Mod 加载（官方标准架构） |
| 仅有文本脚本 / 自行翻译 | **路线 3：`pe2 --extract texts` 制作 Mod** | 用美版底盘导出 8,400 条对话与菜单 TOML，填入中文后用 `pe2_mod_validator.py` 校验 |

---

## 3. 游戏内中文化分层分析（对话 vs 菜单）

这是 PE2PC 汉化中最关键的技术区分，务必在开工前明确范围：

### 3.1 剧情对话层（`mods/zh-Hans/text/` + `fonts/captions.ttf`）— **原生已就绪！**

- PE2PC 的 `crates/pe2-host/src/mods/capfont.rs` 使用 `ab_glyph` 直接光栅化 Mod 提供的 `fonts/captions.ttf`（或 `.otf`），把每个 CAP 对话文件用到的字符动态写入字库页并按 **8 倍高清** 渲染。
- **这意味着中文剧情对话不需要魔改底层字库引擎**：只要放入开源中文字体（如思源黑体 Bold）并配合 `fonts/captions.toml` 微调 `cap_height` / `tracking`，即可渲染任意简体/繁体汉字！
- **小补丁点（说话人名）**：`crates/pe2-host/src/mods/labels.rs` 绘制对话框上方的角色名（`text/speakers.toml`）时默认使用内嵌的 `DejaVuSans-Bold.ttf`（无中文）。要显示中文角色名，只需让 `labels.rs` 优先尝试读取 Mod 的 `fonts/captions.ttf` 即可。
- **从日版底盘中文镜像提取文本参考**：可参考 `crates/pe2-lang-import/src/japanese.rs` 与 `res/ja/pages.toml`，它展示了日版 PE2 如何按房间字库页哈希识别 1,775 个字形并按文件顺序回填到美版 CAP 记录中。

### 3.2 菜单 / 道具 / 技能 / 暂停菜单层（`mods/zh-Hans/strings/`）— **需要扩展 CJK 支持**

- `crates/pe2-host/src/mods/strings.rs` 与 `menuglyphs.rs` 当前基于原版美版菜单的单字节 Latin-1 编码（每行复制进 64 字节固定缓冲 `LINE_BYTES = 63`），**尚不支持多字节 CJK 汉字**（连上游官方的 `pe2-lang-import` 导入日版时，菜单、道具和读盘标题也仍保留英文）。
- **改造思路（如需全菜单汉化）**：
  1. 在 `strings.rs` 中允许 UTF-8 中文译文编码为紧凑的内部索引令牌（或在 `pc_text_translate` 返回映射后的自定义编码，注意 63 字节缓冲上限——UTF-8 最多约 21 个汉字，或改用 2 字节编码最多 31 个汉字）。
  2. 在 `menuglyphs.rs` / `fontsheets.rs` 中复用 `ab_glyph` + Mod 中文字体，对菜单文本的 CJK 字形做动态图集缓存与高清绘制（类似于 `capfont.rs` 的 8× 高清机制）。
- **务实分期建议**：先完成 **阶段一（全中文启动器 + 全中文剧情对话/字幕 + 替换中文图片/过场视频 + 绿色便携包）** 跑通可玩版本，再按需推进 **阶段二（游戏内菜单/道具/Esc 暂停菜单的 CJK 字库改造）**。

---

## 4. PC 启动器（egui）与内置暂停菜单汉化

### 4.1 egui 启动器（`crates/pe2-host/src/launcher.rs`）

上游已内置完善的多语言字典框架（`LANGS` 常量 + `res/lang/launcher/*.toml`），本套件已在 `patches_and_assets/crates/pe2-host/res/lang/launcher/zh.toml` 中提供**全部 109 条词条的完整简体中文翻译**。

只需两处极小改动（完整参考代码见 `patches_and_assets/rust_snippets/launcher_zh_patch_guide.rs`）：
1. 在 `enum Lang` 中增加 `Zh`，在 `LANGS` 数组中注册 `(Lang::Zh, "zh", "简体中文", include_str!("../res/lang/launcher/zh.toml"))`。
2. 在 `add_fonts(ctx: &egui::Context)`（约第 2162 行）中，给 `egui::FontFamily::Proportional` 追加中文字体回退：优先加载可执行文件同目录 `fonts/ui_cjk.ttf`，不存在时兜底加载 Windows 系统 `C:\Windows\Fonts\msyh.ttc` / `simhei.ttf`。

### 4.2 游戏内 PC 暂停菜单（Esc 键）

`crates/pe2-host/res/lang/*.toml` 存放了 Esc 暂停菜单和 Options 的全部文案。本套件已在 `patches_and_assets/crates/pe2-host/res/lang/zh.toml` 中提供完整中文译文。**注意**：暂停菜单由游戏内菜单字体绘制，需在菜单层接入 CJK 渲染后方可正常显示中文，未接入前请保持暂停菜单回退英文以防显示 `?`。

---

## 5. 相对路径绿色压缩包规范

### 原生便携能力（已验证）

经核查 `crates/pe2-host/src/paths.rs` 与 `crates/pe2-host/src/config.rs:232-234`：
1. 只要 `pe2.exe` 同目录存在空文件 `portable.txt`，所有数据（`pe2.toml`、`memcards/`、`mods/`、`screenshots/`、`pe2.log`）自动收拢在 `pe2.exe` 所在目录，不污染 `%APPDATA%\PE2PC`。
2. `config.rs` 读取 `pe2.toml` 时，**已自动将 `[discs]`（`disc1`/`disc2`）和 `[memcard]`（`slot1`）中的相对路径解析为相对于 `pe2.toml` 所在目录**！
3. **唯一细节提醒**：玩家若在启动器里点击 `Browse...` 手动重新选盘，启动器会写入绝对路径；因此在打绿色包前，务必手工核对 `pe2.toml` 中的 `disc1`、`disc2`、`slot1` 均为相对路径（如 `discs/disc1.chd`）。

### 推荐最终绿色包目录结构

```text
ParasiteEve2_PC_ZH/
├── pe2.exe                      # 编译好的主程序（含中文启动器 & CJK 字体支持）
├── portable.txt                 # 空文件，锁定同目录便携模式
├── pe2.toml                     # 预配置 language="zh"、experimental=true、相对路径 discs/ 与 memcards/
├── README.txt                   # 玩家简明操作说明
├── fonts/
│   └── ui_cjk.ttf               # 轻量开源中文字体（供 egui 启动器加载，免依赖系统字体）
├── discs/
│   ├── disc1.chd                # 美版 Disc 1（SLUS-01042）或兼容直读版
│   └── disc2.chd                # 美版 Disc 2（SLUS-01055）
├── memcards/                    # 记忆卡目录（首次保存自动生成 pe2_card1.mcd）
└── mods/
    └── zh-Hans/                 # 中文汉化 Mod
        ├── mod.toml
        ├── fonts/
        │   ├── captions.ttf     # 对话高清中文字体
        │   └── captions.toml
        ├── text/                # 剧情对话与 speakers.toml
        ├── strings/             # 菜单/道具文本（菜单 CJK 启用后生效）
        └── backgrounds/         # 可选：汉化图片/读盘图
```

### 交付前验收清单

- [ ] 将解压后的整个文件夹移动到包含**中文与空格**的新路径（如 `D:\测试目录\寄生前夜 2\`），直接双击 `pe2.exe`。
- [ ] 启动器默认显示简体中文，无方框豆腐块，状态显示两张光盘已找到且中文 Mod 已启用。
- [ ] 点击“开始游戏”，顺利进入标题画面与开场剧情，对话高清中文字体清晰、无缺字/错位。
- [ ] 在游戏中存一次档，确认 `memcards/pe2_card1.mcd` 已生成且重启后可正常读档。
