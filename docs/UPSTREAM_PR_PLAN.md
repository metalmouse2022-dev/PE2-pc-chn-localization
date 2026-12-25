# 向上游 `Snaity-CORE/pe2-pc-port` 提交 PR 的进展与计划

**简体中文** | [English](UPSTREAM_PR_PLAN.en.md)

> 最后更新：2026-12-25。上游最新 Release：**`v0.11.0`**（`e746685`）。  
> 原工程补丁基线：`v0.9.3`（`17bc0f3`），`decomp` 基线：`0d01e7c`。

## 已提交 PR 状态

| PR | 范围 | 状态 | 备注 |
|---|---|---|---|
| **PR #50** | 启动器简体中文（`launcher/zh.toml`）+ 按需加载 CJK 字体回退 | **已合并**（`88803d9`） | 作者按需加载了 CJK 字体（仅选中/已保存 `zh` 时加载，未加载前列表显示 `"Chinese (Simplified)"`），合并了 `main` 的宽屏选项并移除废弃的 Experimental 词条，且在 `pe2.example.toml` / `config.rs` 中注明 `zh` |
| **PR #51** | 说话人名标签共享对白字体（`capfont::dialogue_font()` + `labels.rs`） | **已合并**（`01496c8`） | 修复非拉丁语种 Mod 的说话人名显示方块，无 Mod 字体时回退内置 DejaVu |
| **PR #52** | 便携模式相对路径显示与回写（`is_portable()` + `shown_path()` / `setting_path()`） | **已合并**（`c901e2e`） | 作者补充修复了 `check_disc` 未按数据目录解析相对路径的问题，并按 clippy 建议调整为 let-chain |
| **PR #57** | 补充文档与宽屏词条微调（`README.md`、`pe2.example.toml`、`launcher/zh.toml`） | **已提交（待合并）** | 补齐 `fonts/ui_cjk.ttf` 回退说明，并将宽屏说明中的 `游戏中`/`读取画面` 微调为 `场景中`/`加载画面` |

## 后续唯一可讨论的上游候选项

- **宿主侧虚拟索引 CJK 菜单字形图集 + 内置菜单中文词条**：
  - 涉及 `mods/cjkfont.rs` + `mods/strings.rs` + `mods/translate.rs` + `runtime/gpu/{hw,mod}.rs` + `res/lang/zh.toml` + `decomp/src/main/textdraw.c`。
  - 提 PR 前必须去掉 `cjkfont.rs:24` 对华为 `HarmonyOS_Sans_SC_Medium.ttf` 的 `include_bytes!`，改为读取 Mod 字体、系统字体或仓库附带的 SIL OFL 字体，并需与上游协调 `decomp` 子模块的 `PC_PORT` 自定义 GP0 包（`0x18..0x1B`）。

## 与上游 `v0.11.0` 的词条同步状态

本仓库 `src-overlay/` 下的两份简体中文词表均已同步对齐上游 **`v0.11.0`** `fr.toml`：
- `src-overlay/crates/pe2-host/res/lang/launcher/zh.toml`：**113 / 113 键**（含宽屏 2 键与 PR #57 的用词微调）。
- `src-overlay/crates/pe2-host/res/lang/zh.toml`：**62 / 62 条**（已补齐 `Widescreen 16:9` 及寄生能量面板的 `Lv.` / `FIRE` / `WIND` / `WATER` / `EARTH`）。
