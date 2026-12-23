# 向上游 `Snaity-CORE/pe2-pc-port` 提交 PR 的评估与计划

> 核查日期：2026-12-23。上游最新 Release：**`v0.10.0`**（2026-12-15），当前未发现任何中文 / CJK 相关 PR 或 Issue。  
> 本地基线：`v0.9.3`（`17bc0f3`），`decomp` 基线：`0d01e7c`。

## 推荐拆分为 3 个独立 PR（按合入难度排序）

| PR | 范围 | 关键文件 | 合入前提 / 必改项 |
|---|---|---|---|
| **PR 1（强烈推荐，最小最稳）** | 启动器简体中文 + CJK 字体回退 | `crates/pe2-host/res/lang/launcher/zh.toml` + `crates/pe2-host/src/launcher.rs`（`Lang::Zh`、`load_cjk_font_bytes()`） | 1. **剔除个人署名块**（`launcher.rs` 左/右下角「哔哩哔哩：metalmouse…」）；<br>2. 补齐相对 `v0.10.0` 新增的 **4 个词条**（见下）；<br>3. 便携路径显示（`is_portable`/`shown_path`/`setting_path`）建议拆出另提一个小 PR，保持单一职责。 |
| **PR 2（推荐，通用修复）** | 说话人名标签共享对白字体 | `crates/pe2-host/src/mods/capfont.rs`（`dialogue_font()`）+ `crates/pe2-host/src/mods/labels.rs` | 直接修复 Mod 使用 CJK/非拉丁 `fonts/captions.ttf` 时说话人名仍硬编码 `DejaVuSans-Bold.ttf` 导致乱码的问题；建议顺带确认单元测试 `labels_are_boxes_with_white_letters` 通过。 |
| **PR 3（高价值，建议先开 Issue / Discussion 讨论设计）** | 宿主侧虚拟索引 CJK 菜单字形图集 + 内置菜单中文词条 | `mods/cjkfont.rs` + `mods/strings.rs` + `mods/translate.rs` + `runtime/gpu/{hw,mod}.rs` + `res/lang/zh.toml` + `decomp/src/main/textdraw.c` | 1. **严禁内嵌华为 `HarmonyOS_Sans_SC_Medium.ttf`**（当前 `cjkfont.rs:24` 用了 `include_bytes!`），应改为读取 Mod 字体、系统字体或仓库已附带的 SIL OFL 字体；<br>2. `decomp` 子模块改动需同步与上游协调（`PC_PORT` 宏保护的自定义 GP0 包 `0x18..0x1B`）；<br>3. 补齐 `res/lang/zh.toml` 相对 `v0.10.0` 新增的 **5 个词条**（见下）。 |

## 额外独立小 PR（可选）

- **便携模式相对路径回写**：`paths.rs::is_portable()` + `launcher.rs` 的 `shown_path()` / `setting_path()`。避免便携版用户在启动器点击「浏览…」选盘后把相对路径覆写为绝对路径。

## 与上游 `v0.10.0` 的词条差异（实测对比 `fr.toml`）

### `crates/pe2-host/res/lang/launcher/zh.toml`（现有 109 键，上游 113 键，缺 4 键）
- `"Original"`
- `"Stick walks from"`
- `"Stick runs from"`
- `"L2/R2 press at"`

### `crates/pe2-host/res/lang/zh.toml`（现有 56 条，上游 61 条，缺 5 条）
- `'Lv.'`
- `'FIRE'`
- `'WIND'`
- `'WATER'`
- `'EARTH'`
