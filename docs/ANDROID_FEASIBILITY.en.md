# PE2 Android Port Feasibility Assessment (2026-12-19)

[简体中文](ANDROID_FEASIBILITY.md) | **English**

## Summary

1. **No ready-to-use Android build of PE2PC exists on GitHub**: `Snaity-CORE/pe2-pc-port` (122★, v0.10.0) is Windows-only; none of its 7 forks contain Android/`arm64` branches or directories.
2. **Only Android-adjacent repo is `dguillot-gh/parasite-eve2-android`** (0★, single commit, 2026-11-06): uses a completely different static-recompilation pipeline (`mstan/psxrecomp`), **cannot reuse our Chinese localization**, works on Disc 1 only with **no audio**, is PolyForm Noncommercial, requires US `SLUS-01042`, and ships no APK.
3. **Native Android `arm64` port of PE2PC has low feasibility / very high cost** (see §2).
4. **Most practical option: wrap `pe2.exe` via Winlator (Route A)**, reusing 100% of our Chinese work; requires a real-device PoC to confirm stability.
5. Fallback: play the JP-based Chinese PS1 disc directly in DuckStation on Android (non-enhanced).

## 1. Repository Audit (Verified)

| Repository | Notes | Verdict |
|---|---|---|
| `Snaity-CORE/pe2-pc-port` | Base port: `wgpu` + `winit` + `cpal` + `gilrs`, `i686-pc-windows-msvc` | No Android |
| 7 forks | Branches: `debug-menu`, `widescreen`, `voice-clips`, `launcher-data-to-data`, etc. | No Android |
| `dguillot-gh/parasite-eve2-android` | `psxrecomp` + Android shell (~1 h Windows build) | Different architecture, not reusable |
| `GabeRealB/parasite-eve-2-decomp` | US decompilation (81★) | No Android |

## 2. Route B: Native Android `arm64` Port (Not Recommended)

| Blocker | Details | Effort |
|---|---|---|
| **32-bit pointer assumptions** | Game structs overlay disc data assuming 4-byte pointers; PSX RAM identity-mapped at `0x80000000`/`0x1F800000` with `/LARGEADDRESSAWARE /FIXED /BASE:0x400000`. Upstream lists 64-bit as unstarted Phase 4. Modern Android flagships drop 32-bit ARM support. | **Extreme** |
| Win32-specific APIs | `irq.rs` uses `SuspendThread`/`GetThreadContext`; `lowmem.rs` uses `AddVectoredExceptionHandler`; `windows-sys` used widely. | Large |
| Peripherals / launcher | `eframe` (glow), `gilrs`, `cpal` need `android-activity`/Oboe/SDL adaptation plus touch controls and lifecycle. | Medium |
| Build toolchain | `build_game.py` targets `i686` + MSVC headers; needs NDK clang rework. | Medium |
| Our CJK patches | Host-side Rust virtual glyph atlas / GP0 opcodes are theoretically reusable. | Small |

## 3. Route A: Winlator Cmod Wrapping `pe2.exe` (Recommended — PoC First)

Baseline reference: Winlator Cmod 13.1.1 (Proton 9.0 x86_64 + Box64 0.3.6 + Turnip/DXVK).

**Why it looks promising**
- Upstream confirms the same `pe2.exe` runs on Linux / Steam Deck under Proton 10.
- Winlator/Box64 WoW64 can run 32-bit large-address-aware Windows binaries.
- `wgpu` Vulkan backend maps cleanly onto Turnip / system Vulkan passthrough.
- Two discs converted to CHD + trimmed runtime (~350–390 MB) can stay **≤ 2 GiB** using `noCompress` + hardlinks.

**Risks (Must Verify on Real Hardware)**

| Risk | Why | Mitigation |
|---|---|---|
| `SuspendThread`/`GetThreadContext` | Emulated thread context fidelity under Box64 is uncertain | Test in PoC; fallback is cooperative IRQ mode |
| `AddVectoredExceptionHandler` null reads | Exception delivery overhead/compatibility under Wine/Box64 | Check `pe2.log`; pre-map zero page if needed |
| `wgpu` backend | Adreno/Mali Vulkan driver quirks; 4× internal scale GPU load | Default `2x`; GL/WineD3D fallback |
| CPU performance | Dynamic recompilation overhead for 60 fps interpolation | Disable interpolation, lower scale, target SD 8 Gen 2+ |
| `egui` launcher | `glow` WGL risk under Wine | Pre-write `pe2.toml` and launch `pe2 --play` directly |
| Controls | Map `GamepadKeyBridge` / virtual buttons to `pe2.toml` defaults | Align keys (`Z/X/A/S`, arrows, `Enter`/`Backspace`) |

**Minimal PoC Steps (Requires Real ARM64 Device)**
1. Prepare portable test bundle (`pe2.exe`, `portable.txt`, `pe2.toml` with `--play`, `mods/zh-Hans`, `fonts/`, discs).
2. Import manually into **official Winlator Cmod 13.1.1** first (before building a custom APK shell).
3. Test title screen, Chinese opening dialogue, save/load, and stability; collect `pe2.log` and FPS.

## 4. Recommendation Table

| Option | Summary | Cost | Rating |
|---|---|---|---|
| **A1 (Recommended)** | Manual import PoC in official Winlator Cmod | Low | ★★★★★ |
| A2 | Wrap into single standalone APK after A1 passes | Medium | ★★★★ |
| B | Native `arm64` port (requires 64-bit cleanup first) | Extreme | ★ |
| C | DuckStation with JP-base Chinese disc | Zero | Fallback |
| D | `dguillot-gh` static recompilation route | Medium | No |

## 5. Copyright Notice

- Single APKs bundling US disc images are strictly for personal use; public releases must ship only the shell + Mod.
- Keep non-commercial attribution (`bilibili: metalmouse`) visible in launcher/menu drawers.
- This assessment reflects source/doc analysis only—no device or emulator testing has been performed yet.
