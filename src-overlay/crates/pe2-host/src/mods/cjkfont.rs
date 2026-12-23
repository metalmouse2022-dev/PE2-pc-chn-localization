//! Host-side virtual indexed CJK glyph atlas for Parasite Eve II menus/items/UI.
//!
//! Architecture:
//! - Menu strings encode Unicode chars (>= 0x100) into 2-byte sequences within
//!   PE2's native Shift-JIS passthrough window (`textutil.c:201` `_textParseLine`):
//!     lead  in 0x81..=0x9F (31) or 0xE0..=0xEF (16)  -> 47 lead values
//!     trail in 0x40..=0xFC excluding 0x5C ('\\')     -> 188 trail values
//!     Total capacity: 47 * 188 = 8,836 unique characters (zero manual pool file!).
//! - `textdraw.c` (#ifdef PC_PORT) emits 4-word custom GP0 packets (opcodes 0x18..=0x1B)
//!   with the exact same 20-byte size as `SPRT`, carrying `(clut, face, cjk_id, w, h)`.
//! - `runtime/gpu/hw.rs` fetches the virtual 256x256 logical `Indexed` sheet for
//!   `(face, page_idx)` from here and uploads it into `Atlas::indices` (`R8Uint`).
//!   The existing WGSL shader (`hw.rs:177-207`) samples it through PE2's native
//!   fill/outline CLUTs (0x7FFD / 0x7FFE / 0x7FFF) with zero PSX VRAM touched!

use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

use ab_glyph::{Font, FontRef, PxScale, ScaleFont, point};

use super::indexed::Indexed;

/// Built-in Simplified Chinese UI font (already bundled in `res/fonts/`).
const CJK_FONT_BYTES: &[u8] = include_bytes!("../../res/fonts/HarmonyOS_Sans_SC_Medium.ttf");

/// Logical page dimensions (matches one 4bpp PSX texture page: 256x256 texels).
pub const PAGE_W: u32 = 256;
pub const PAGE_H: u32 = 256;

/// Logical cell pitch per glyph on a virtual page: 16x16 texels -> 16x16 = 256 glyphs/page.
pub const CELL_PITCH: u32 = 16;
pub const CELLS_PER_ROW: u32 = PAGE_W / CELL_PITCH; // 16
pub const CELLS_PER_PAGE: u32 = CELLS_PER_ROW * (PAGE_H / CELL_PITCH); // 256

/// Max glyphs supported by the 47 x 188 double-byte encoding.
pub const MAX_GLYPHS: usize = 47 * 188;

/// 4-bit palette index constants matching PE2's menu font CLUTs (0x7FFD / 0x7FFE / 0x7FFF):
/// - 0..=5  : transparent in both fill & outline passes (fontsheets.rs uses 5)
/// - 6..=10 : outline halo (transparent in fill CLUT, subtractive dark ring in outline CLUT)
/// - 11..=15: glyph fill (opaque modulated by colorRgb in fill CLUT, covered in outline CLUT)
const IDX_CLEAR: u8 = 5;

/// True once any CJK character has been interned (i.e. a Chinese translation
/// was loaded): the atlas it needs is only allocated then.
pub fn active() -> bool {
    !state().lock().unwrap().id_to_char.is_empty()
}

/// Returns true if `b` is a valid CJK double-byte lead byte.
#[inline]
pub const fn is_lead(b: u8) -> bool {
    (b >= 0x81 && b <= 0x9F) || (b >= 0xE0 && b <= 0xEF)
}

/// Returns true if `b` is a valid CJK double-byte trail byte (0x40..=0xFC excluding '\\').
#[inline]
pub const fn is_trail(b: u8) -> bool {
    b >= 0x40 && b <= 0xFC && b != b'\\'
}

/// Encode a `cjk_id` (0..8835) into `(lead, trail)`.
#[inline]
pub const fn encode_id(id: u16) -> Option<(u8, u8)> {
    let idx = id as usize;
    if idx >= MAX_GLYPHS {
        return None;
    }
    let hi = (idx / 188) as u8;
    let lo = (idx % 188) as u8;
    let lead = if hi < 31 { 0x81 + hi } else { 0xE0 + (hi - 31) };
    let trail = if lo < (b'\\' - 0x40) { 0x40 + lo } else { 0x40 + lo + 1 };
    Some((lead, trail))
}

/// Decode `(lead, trail)` back into `cjk_id` (0..8835).
#[inline]
pub const fn decode_pair(lead: u8, trail: u8) -> Option<u16> {
    if !is_lead(lead) || !is_trail(trail) {
        return None;
    }
    let hi = if lead <= 0x9F { (lead - 0x81) as u16 } else { 31 + (lead - 0xE0) as u16 };
    let lo = if trail < b'\\' { (trail - 0x40) as u16 } else { (trail - 0x40 - 1) as u16 };
    Some(hi * 188 + lo)
}

struct VirtualPage {
    scale: u32,
    version: u32,
    /// `PAGE_W * scale * PAGE_H * scale` 4-bit indices (0..=15).
    indices: Vec<u8>,
    /// Bitset of which local slots (0..255) have been rasterized into `indices`.
    rasterized: [u64; 4],
    /// Cached `Arc<Indexed>` snapshot for the latest `version`.
    snapshot: Option<Arc<Indexed>>,
}

impl VirtualPage {
    fn new(scale: u32) -> Self {
        let w = (PAGE_W * scale) as usize;
        let h = (PAGE_H * scale) as usize;
        Self {
            scale,
            version: 0,
            indices: vec![IDX_CLEAR; w * h],
            rasterized: [0; 4],
            snapshot: None,
        }
    }

    fn is_rasterized(&self, slot: usize) -> bool {
        (self.rasterized[slot / 64] & (1u64 << (slot % 64))) != 0
    }

    fn mark_rasterized(&mut self, slot: usize) {
        self.rasterized[slot / 64] |= 1u64 << (slot % 64);
        self.version = self.version.wrapping_add(1).max(1);
        self.snapshot = None;
    }

    fn snapshot(&mut self, key_sheet_hash: u64) -> (u32, Arc<Indexed>) {
        if let Some(ref arc) = self.snapshot {
            return (self.version, arc.clone());
        }
        let arc = Arc::new(Indexed {
            sheet: key_sheet_hash,
            depth: 0, // 4-bit indexed
            native: (PAGE_W, PAGE_H),
            size: (PAGE_W * self.scale, PAGE_H * self.scale),
            indices: self.indices.clone(),
        });
        self.snapshot = Some(arc.clone());
        (self.version, arc)
    }
}

struct State {
    char_to_id: HashMap<char, u16>,
    id_to_char: Vec<char>,
    /// Keyed by `(face, page_idx, scale)`.
    pages: HashMap<(u8, u16, u32), VirtualPage>,
}

impl State {
    fn new() -> Self {
        Self {
            char_to_id: HashMap::new(),
            id_to_char: Vec::new(),
            pages: HashMap::new(),
        }
    }
}

fn state() -> &'static Mutex<State> {
    static STATE: OnceLock<Mutex<State>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(State::new()))
}

fn font() -> &'static FontRef<'static> {
    static FONT: OnceLock<FontRef<'static>> = OnceLock::new();
    FONT.get_or_init(|| FontRef::try_from_slice(CJK_FONT_BYTES).expect("valid CJK TTF font"))
}

/// Register a Unicode character and return its 2-byte `(lead, trail)` sequence.
/// Returns `None` only if more than 8,836 distinct characters are interned.
pub fn intern(ch: char) -> Option<(u8, u8)> {
    let mut st = state().lock().unwrap();
    if let Some(&id) = st.char_to_id.get(&ch) {
        return encode_id(id);
    }
    if st.id_to_char.len() >= MAX_GLYPHS {
        return None;
    }
    let id = st.id_to_char.len() as u16;
    st.id_to_char.push(ch);
    st.char_to_id.insert(ch, id);
    encode_id(id)
}

/// Returned to `hw.rs::cjk_glyph` for rendering a single CJK glyph from `Atlas::indices`.
pub struct GlyphRef {
    pub page_idx: u16,
    pub version: u32,
    /// Logical UV origin `(u, v)` inside the 256x256 virtual page.
    pub u: i32,
    pub v: i32,
    /// Logical glyph box `(w, h)` inside the 16x16 cell (matches sprite `w, h`).
    pub cell_w: i32,
    pub cell_h: i32,
    pub indexed: Arc<Indexed>,
}

/// Logical glyph box size `(w, h)` for each menu face (`0=Medium, 1=Large, 2=Small`).
#[inline]
pub const fn face_box(face: u8) -> (u32, u32) {
    match face {
        2 => (10, 10), // Small face
        _ => (12, 12), // Medium & Large faces
    }
}

/// Fetch (and lazily rasterize) the virtual 4bpp indexed page containing `(face, cjk_id)`
/// at the renderer's current `scale` (clamped to `1..=8`, max 2048x2048 per Atlas layer).
pub fn resolve_glyph(face: u8, cjk_id: u16, hw_scale: i32) -> Option<GlyphRef> {
    // 256 * 8 = 2048 == atlas::SIZE, so scale in 1..=8 always fits cleanly in one layer.
    let scale = hw_scale.clamp(1, 8) as u32;
    let page_idx = cjk_id / CELLS_PER_PAGE as u16;
    let slot = (cjk_id % CELLS_PER_PAGE as u16) as usize;
    let col = (slot as u32) % CELLS_PER_ROW;
    let row = (slot as u32) / CELLS_PER_ROW;
    let (cell_w, cell_h) = face_box(face);

    let mut st = state().lock().unwrap();
    let ch = *st.id_to_char.get(cjk_id as usize)?;
    let page = st.pages.entry((face, page_idx, scale)).or_insert_with(|| VirtualPage::new(scale));

    if !page.is_rasterized(slot) {
        rasterize_into_page(page, ch, col * CELL_PITCH, row * CELL_PITCH, cell_w, cell_h);
        page.mark_rasterized(slot);
    }

    // Synthetic sheet hash unique per (face, page_idx, scale, version)
    let sheet_hash = 0xC1C0_0000_0000_0000u64
        | (u64::from(face) << 40)
        | (u64::from(page_idx) << 24)
        | (u64::from(scale) << 16)
        | u64::from(page.version & 0xFFFF);

    let (version, indexed) = page.snapshot(sheet_hash);
    Some(GlyphRef {
        page_idx,
        version,
        u: (col * CELL_PITCH) as i32,
        v: (row * CELL_PITCH) as i32,
        cell_w: cell_w as i32,
        cell_h: cell_h as i32,
        indexed,
    })
}

/// Rasterize `ch` with `ab_glyph` into a `cell_w*scale x cell_h*scale` region of `page`,
/// generating both fill (11..=15) and 1-texel outline halo (6..=10) indices.
fn rasterize_into_page(
    page: &mut VirtualPage,
    ch: char,
    cell_u: u32,
    cell_v: u32,
    cell_w: u32,
    cell_h: u32,
) {
    let s = page.scale as usize;
    let bw = cell_w as usize * s;
    let bh = cell_h as usize * s;
    let pad = s; // 1 logical texel padding on each side for the black outline halo
    let inner_w = bw.saturating_sub(pad * 2).max(1);
    let inner_h = bh.saturating_sub(pad * 2).max(1);

    let f = font();
    let px = (inner_h as f32) * 1.05;
    let scaled = f.as_scaled(PxScale::from(px));
    let glyph = scaled.scaled_glyph(ch);

    let mut fill = vec![0.0f32; bw * bh];
    if let Some(outlined) = f.outline_glyph(glyph) {
        let bounds = outlined.px_bounds();
        let gw = bounds.width().max(1.0);
        let gh = bounds.height().max(1.0);
        // Center glyph nicely inside the inner box
        let ox = pad as f32 + ((inner_w as f32 - gw) * 0.5);
        let oy = pad as f32 + ((inner_h as f32 - gh) * 0.5);
        outlined.draw(|gx, gy, cov| {
            let dx = (ox + gx as f32).round() as isize;
            let dy = (oy + gy as f32).round() as isize;
            if dx >= 0 && dx < bw as isize && dy >= 0 && dy < bh as isize {
                let idx = dy as usize * bw + dx as usize;
                if cov > fill[idx] {
                    fill[idx] = cov.clamp(0.0, 1.0);
                }
            }
        });
    } else {
        // Space or missing glyph: keep clear
        let _ = point(0.0, 0.0);
    }

    // Separable max dilation (radius = s pixels = 1 logical texel) for outline ring
    let rad = s as isize;
    let mut horiz = vec![0.0f32; bw * bh];
    for y in 0..bh {
        let row = y * bw;
        for x in 0..bw {
            let x0 = (x as isize - rad).max(0) as usize;
            let x1 = (x as isize + rad).min(bw as isize - 1) as usize;
            let mut m = 0.0f32;
            for xx in x0..=x1 {
                let v = fill[row + xx];
                if v > m {
                    m = v;
                }
            }
            horiz[row + x] = m;
        }
    }

    let page_stride = (PAGE_W * page.scale) as usize;
    let dst_x0 = cell_u as usize * s;
    let dst_y0 = cell_v as usize * s;

    for y in 0..bh {
        let y0 = (y as isize - rad).max(0) as usize;
        let y1 = (y as isize + rad).min(bh as isize - 1) as usize;
        for x in 0..bw {
            let fc = fill[y * bw + x];
            let index = if fc > 0.05 {
                // Fill ramp: 11..=15
                11 + (fc * 4.0).round().clamp(0.0, 4.0) as u8
            } else {
                let mut rc = 0.0f32;
                for yy in y0..=y1 {
                    let v = horiz[yy * bw + x];
                    if v > rc {
                        rc = v;
                    }
                }
                if rc > 0.05 {
                    // Outline halo ramp: 6..=10
                    6 + (rc * 4.0).round().clamp(0.0, 4.0) as u8
                } else {
                    IDX_CLEAR
                }
            };
            page.indices[(dst_y0 + y) * page_stride + (dst_x0 + x)] = index;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn double_byte_roundtrip_and_no_backslash() {
        for id in 0..(MAX_GLYPHS as u16) {
            let (lead, trail) = encode_id(id).expect("valid id");
            assert!(is_lead(lead), "bad lead {lead:#x} for id {id}");
            assert!(is_trail(trail), "bad trail {trail:#x} for id {id}");
            assert_ne!(trail, b'\\', "trail must never be backslash");
            assert_eq!(decode_pair(lead, trail), Some(id));
        }
        assert_eq!(encode_id(MAX_GLYPHS as u16), None);
    }

    #[test]
    fn intern_and_rasterize_chinese() {
        let (l, t) = intern('停').expect("intern");
        let id = decode_pair(l, t).expect("decode");
        let g = resolve_glyph(1, id, 2).expect("resolve");
        assert_eq!(g.indexed.native, (256, 256));
        assert_eq!(g.indexed.size, (512, 512));
        // Should contain both fill (>=11) and outline (6..=10) indices
        assert!(g.indexed.indices.iter().any(|&v| v >= 11));
        assert!(g.indexed.indices.iter().any(|&v| (6..=10).contains(&v)));
    }
}
