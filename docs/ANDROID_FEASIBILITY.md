# PE2 Android 移植可行性评估（2026-12-19）

**简体中文** | [English](ANDROID_FEASIBILITY.en.md)

## 结论

1. **GitHub 上没有可直接用的"PE2PC 安卓版"**：`Snaity-CORE/pe2-pc-port`（122★，v0.10.0）仅 Windows，7 个 fork（Fractal-Echo / Xarishark / benjaminbroughton / JasonHababou / Stayhye / ACR-GD(mac) / javiersotobopp）分支名里无任何 android/arm64；仓库文件树无 android 相关路径。
2. **唯一的安卓相关仓库是 `dguillot-gh/parasite-eve2-android`**（0★，单 commit，2026-11-06）：基于 mstan/psxrecomp 的**另一条技术路线**（对光盘里的 MIPS 代码静态重编译成 C 再编译 APK）。**不能复用我们的中文成果**，且：仅 Disc1 验证、实测"无声音"、只在 Pixel 8 / LG V30 跑过、引擎协议 PolyForm Noncommercial、必须 SHA 匹配美版 `SLUS-01042`、没有 mod/文本替换体系，也没有发布 APK（需自己用盘编译）。仅作参考，不推荐。
3. **把当前 PC 中文版"原生"移植到 Android：可行性低 / 成本很高**（见 §2）。
4. **最现实的路线：Winlator 封装现成 `pe2.exe`（Route A）**，复用全部中文成果；可行性"中，需要真机 PoC 才能定"。
5. 兜底：本地"日版底中文汉化镜像"本身可直接用 Android 的 PS1 模拟器（DuckStation 等）玩，但那是另一个版本（非 PE2PC 强化版）。

## 1. 现有仓库核查（已验证）

| 仓库 | 内容 | 结论 |
|---|---|---|
| Snaity-CORE/pe2-pc-port | 我们的底座；wgpu+winit+cpal+gilrs；`i686-pc-windows-msvc` | 无 Android |
| 7 个 fork | 分支：debug-menu、widescreen、voice-clips、launcher-data-to-data… | 无 Android |
| dguillot-gh/parasite-eve2-android | psxrecomp + Android 外壳（脚本需 Windows 本机编译，约 1 小时） | 路线不同，不可复用，见上 |
| GabeRealB/parasite-eve-2-decomp | 美版反编译（81★） | PC 版的源头，同样无 Android |

> 备注：联网搜索摘要曾声称上游"支持 Linux/ARM64"，与上游 `ARCHITECTURE.md`/`STEAM_DECK.md` 矛盾（Steam Deck 是 x86 经 Proton），以仓库文档为准。

## 2. Route B：把 PE2PC 原生移植到 Android arm64（不推荐）

核心阻碍（来自上游 `docs/ARCHITECTURE.md` 与 `build.rs`，已验证）：

| 阻碍 | 说明 | 工作量 |
|---|---|---|
| **32 位指针假设** | 游戏结构体叠在光盘数据上，假设 4 字节指针；PSX RAM 恒等映射在 `0x80000000`/`0x1F800000`，链接参数 `/LARGEADDRESSAWARE /FIXED /BASE:0x400000`。上游把 64 位列为"phase 4"，**尚未做**。Android 新旗舰已不再支持 32 位 ARM 进程，所以不能"编成 armv7 了事" | **极大**：要改 decomp 数据结构/反编译 C 的指针宽度与光盘数据解析（或想办法造 ILP32 数据模型，Android 不支持） |
| Win32 专有 API | `irq.rs` 用 `SuspendThread/GetThreadContext` 做中断时间线；`lowmem.rs` 用 `AddVectoredExceptionHandler` 处理对 null 指针的读；`windows-sys` 遍布 | 大：需改成 pthread+信号方案 |
| 外设/启动器 | eframe(glow) 启动器、gilrs、cpal 在 Android 需 android-activity/oboe/SDL 适配；还要触屏虚拟手柄、旋转、生命周期 | 中 |
| 二进制工具链 | `build_game.py` 针对 i686 + MSVC 头；需 NDK clang 目标重整 | 中 |
| 我们的补丁 | 菜单 CJK 虚拟字形页/GP0 码（宿主侧 Rust，理论可复用） | 小 |

可参考的邻居经验：`<PE3_REFERENCE_DIR>` 的 Android 原生版（1.5GB APK）走的是**自研重编译运行时（本身就 64 位清洁）+SDL3+纤程**，与 PE2PC 的"x86 32 位固定地址"架构**不同**，其纤程/JNI 避坑可借鉴（`PE3/docs/Android移植说明.md`），但不能搬代码。

## 3. Route A：Winlator Cmod 封装 `pe2.exe`（推荐，先做 PoC）

复用技能 `yizhi-gongcheng/references/android-winlator-wrap.md` 与基线 `<ANDROID_TOOLCHAIN>\winlator\`（cmod 13.1.1，Proton 9.0 x86_64 + Box64 0.3.6 + Turnip/DXVK）。已有 3 个同类成品可抄作业：`双星物语2` Winlator 封装 APK（2.05GB）、`PE3`/`castle`/`Veronica` 原生 APK（作对照）。

**为什么有希望**
- 上游声明 Proton 10 下 Linux/Steam Deck 可运行同一 `pe2.exe`，说明对 Wine 兼容性本身没问题；
- 32 位 large-address-aware + 固定基址：Winlator/Box64 的 WoW64 能跑 32 位 Windows 程序；
- 渲染是 wgpu：Vulkan 后端 ← Winlator 的 Vulkan 直通（Turnip/系统 Vulkan）；
- 体积：双盘 BIN ≈1.2GB，转 CHD 后更小；运行时裁剪约 350–390MB，**≤2GiB 可达**（需 `noCompress` 硬链接策略）。

**风险（必须真机 PoC 验证，不是现在就能下结论）**

| 风险 | 为什么 | 缓解 |
|---|---|---|
| **线程挂起 / 取上下文** | `irq.rs` 靠 `SuspendThread+GetThreadContext` 做 IRQ 时序；在 Box64 动态重编译下，取到的是被模拟线程的上下文，是否一致不确定 | 先跑 PoC；不行则退路是给 irq.rs 加"协作式"模式（需改代码+回归） |
| **VEH 处理 null 读** | `AddVectoredExceptionHandler` + 固定低地址映射，在 Wine/Box64 下异常传递可能变慢或失败 | PoC 观察 `pe2.log`；不行则预映射零页 |
| **wgpu 后端** | 需 Vulkan（或 GL 3.3）。Winlator 的 DXVK 路径走 Vulkan，wgpu 直接调 `vulkan-1.dll` 理论上通，但 Adreno 8xx/Mali 的分流需测；`PE2_*` 4x 内部分辨率在手机 GPU 上的负载未知 | 默认 2x；保底 OpenGL/WineD3D 兜底 |
| **性能** | 游戏核心为本机 x86 代码，经 Box64 动态重编译，开 60fps 插帧/高分辨率会很吃 | 关插帧、降分辨率，目标 Snapdragon 8 Gen 2+ |
| 启动器 egui | glow(OpenGL) 在 Wine 内需 WGL；可能黑屏 | 绿色包预写 `pe2.toml` 并直接 `pe2 --play`，**跳过启动器** |
| 手柄/触屏 | 技能里的 `GamepadKeyBridge`（X11 键盘直连）+ 触屏虚拟手柄均为 KEY_* 映射，`pe2.toml` 键位需对齐（默认 Z/X/A/S、方向键、Enter/Backspace） | 复用模板，键位写进 pe2.toml |

**PoC 最小验证步骤（需要主人的 ARM64 真机，并批准实机测试）**
1. 打包：`pe2.exe` + `portable.txt` + `pe2.toml`（`--play` 直启、相对路径、`hd_fonts`、2x）+ `mods/zh-Hans` + `fonts/` + 双盘（先用 `.cue/.bin`，成功后转 CHD 瘦身）。
2. 复制 Winlator 基线到 `PE2/work/android_shell/`（不改原基线），改包名/图标/封面直启，按技能第 4 节做近似原生外壳。
3. 先用**官方 Winlator Cmod 13.1.1 APK 手工导入**（不封装）验证：能否进标题、开场对白中文、存档、是否稳定；再决定是否封装。这一步成本最低，能最快判生死。
4. 记录：FPS、`pe2.log` 异常、闪退点；对照 §3 风险表逐项定位。

## 4. 建议

| 选项 | 说明 | 成本 | 推荐度 |
|---|---|---|---|
| **A1（推荐）** | 先做"官方 Winlator Cmod 手工导入"最小 PoC（我准备好测试包+配置，主人在真机上跑，反馈 `pe2.log`/截图） | 小 | ★★★★★ |
| A2 | A1 通过后封装成单 APK（技能第 4 节外壳 + 手柄桥 + 署名挂载） | 中 | ★★★★ |
| B | PE2PC 原生 arm64 移植（先做 64 位清洁） | 极大 | ★ |
| C | 用 DuckStation 玩本地日版底汉化镜像 | 0 | 兜底（非强化版） |
| D | 参考 dguillot-gh 路线 | 中 | 否（无声/仅 Disc1/无中文体系/协议限制） |

## 5. 版权与合规提示

- 单 APK 内嵌美版盘仅限自用；公开分发只发 APK 壳 + mod，盘由玩家自备（与 PC 绿色包一致）。
- 署名"哔哩哔哩：metalmouse汉化/移植 / 免费分享/请勿商用"在 Winlator 外壳封面与抽屉菜单底部也要挂。
- 本评估**未做任何实机/模拟器测试**；所有"可行/风险"均为依据源码与文档的推断，已标明。
