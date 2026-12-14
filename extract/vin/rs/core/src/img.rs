//! 8-bit images and the image steps: decode with EXIF orientation, resize (Pillow's BILINEAR
//! with a support that grows when shrinking), QUAD sampling, grey, autocontrast, CLAHE.
//! The arithmetic follows extract/vin/cpp/vinread.cpp step by step.

pub type P2 = [f64; 2];

#[derive(Clone, Default)]
pub struct Img {
    pub w: usize,
    pub h: usize,
    pub c: usize,
    pub px: Vec<u8>,
}

impl Img {
    #[inline]
    pub fn at(&self, x: usize, y: usize) -> &[u8] {
        let i = (y * self.w + x) * self.c;
        &self.px[i..i + self.c]
    }
}

/// The rectangle [x0, x1) x [y0, y1) of an image (clipped to it).
pub fn crop(s: &Img, x0: usize, y0: usize, x1: usize, y1: usize) -> Img {
    let (x1, y1) = (x1.min(s.w), y1.min(s.h));
    let (x0, y0) = (x0.min(x1), y0.min(y1));
    let (w, h) = (x1 - x0, y1 - y0);
    let mut px = Vec::with_capacity(w * h * s.c);
    for y in y0..y1 { px.extend_from_slice(&s.px[(y * s.w + x0) * s.c..(y * s.w + x1) * s.c]); }
    Img { w, h, c: s.c, px }
}

/// Python's round(): ties to even.
#[inline]
pub fn pyround(v: f64) -> f64 { v.round_ties_even() }

/// EXIF orientation (1-8) of a JPEG; 1 when absent.
pub fn exif_orientation(b: &[u8]) -> u32 {
    if b.len() < 4 || b[0] != 0xFF || b[1] != 0xD8 { return 1; }
    let mut i = 2usize;
    while i + 4 <= b.len() {
        if b[i] != 0xFF { return 1; }
        let m = b[i + 1];
        let len = ((b[i + 2] as usize) << 8) | b[i + 3] as usize;
        if m == 0xDA || m == 0xD9 { return 1; }
        if m == 0xE1 && i + 10 <= b.len() && &b[i + 4..i + 10] == b"Exif\0\0" {
            let t = i + 10;
            let end = b.len().min(i + 2 + len);
            if t + 8 > end { return 1; }
            let le = b[t] == b'I';
            let u16_ = |p: usize| -> u32 {
                if p + 2 > end { 0 } else if le { b[p] as u32 | (b[p + 1] as u32) << 8 } else { (b[p] as u32) << 8 | b[p + 1] as u32 }
            };
            let u32_ = |p: usize| -> u32 {
                if p + 4 > end { 0 } else if le {
                    b[p] as u32 | (b[p + 1] as u32) << 8 | (b[p + 2] as u32) << 16 | (b[p + 3] as u32) << 24
                } else { (b[p] as u32) << 24 | (b[p + 1] as u32) << 16 | (b[p + 2] as u32) << 8 | b[p + 3] as u32 }
            };
            let ifd = t + u32_(t + 4) as usize;
            let n = u16_(ifd);
            for k in 0..n as usize {
                let e = ifd + 2 + 12 * k;
                if e + 12 > end { break; }
                if u16_(e) == 0x0112 {
                    let v = u16_(e + 8);
                    return if (1..=8).contains(&v) { v } else { 1 };
                }
            }
            return 1;
        }
        i += 2 + len;
    }
    1
}

/// Turn the pixels as Pillow's exif_transpose does.
pub fn transpose_exif(s: Img, o: u32) -> Img {
    if o <= 1 { return s; }
    let swap = o >= 5;
    let (w, h) = if swap { (s.h, s.w) } else { (s.w, s.h) };
    let mut d = Img { w, h, c: s.c, px: vec![0; w * h * s.c] };
    for y in 0..h {
        for x in 0..w {
            let (sx, sy) = match o {
                2 => (s.w - 1 - x, y),
                3 => (s.w - 1 - x, s.h - 1 - y),
                4 => (x, s.h - 1 - y),
                5 => (y, x),
                6 => (y, s.h - 1 - x),
                7 => (s.w - 1 - y, s.h - 1 - x),
                _ => (s.w - 1 - y, x),
            };
            let i = (y * w + x) * s.c;
            d.px[i..i + s.c].copy_from_slice(s.at(sx, sy));
        }
    }
    d
}

/// The image turned clockwise by 90, 180 or 270 degrees (any other value: unchanged).
pub fn rotate_cw(s: &Img, deg: i32) -> Img {
    match deg.rem_euclid(360) {
        90 => transpose_exif(s.clone(), 6),
        180 => transpose_exif(s.clone(), 3),
        270 => transpose_exif(s.clone(), 8),
        _ => s.clone(),
    }
}

/// Decode JPEG, PNG or BMP to RGB with the EXIF orientation applied.
pub fn decode(raw: &[u8]) -> Result<Img, String> {
    // into_rgb8 keeps the decoder's buffer when it is already RGB (no copy)
    let rgb = image::load_from_memory(raw).map_err(|e| format!("photo could not be opened ({e})"))?.into_rgb8();
    let (w, h) = (rgb.width() as usize, rgb.height() as usize);
    let img = Img { w, h, c: 3, px: rgb.into_raw() };
    Ok(transpose_exif(img, exif_orientation(raw)))
}

struct Coeffs { lo: Vec<usize>, cnt: Vec<usize>, w: Vec<f32>, k: usize }

fn coeffs(inn: usize, out: usize) -> Coeffs {
    let scale = inn as f64 / out as f64;
    let fs = scale.max(1.0);
    let sup = fs;
    let k = sup.ceil() as usize * 2 + 1;
    let mut c = Coeffs { lo: vec![0; out], cnt: vec![0; out], w: vec![0.0; out * k], k };
    for i in 0..out {
        let center = (i as f64 + 0.5) * scale;
        let xmin = ((center - sup + 0.5) as i64).max(0) as usize;
        let xmax = ((center + sup + 0.5) as i64).min(inn as i64).max(0) as usize;
        let n = xmax.saturating_sub(xmin);
        let mut tot = 0.0f64;
        for j in 0..n {
            let x = ((j + xmin) as f64 - center + 0.5) / fs;
            let v = (1.0 - x.abs()).max(0.0);
            c.w[i * k + j] = v as f32;
            tot += v;
        }
        if tot > 0.0 {
            for j in 0..n { c.w[i * k + j] = (c.w[i * k + j] as f64 / tot) as f32; }
        }
        c.lo[i] = xmin;
        c.cnt[i] = n;
    }
    c
}

/// Separable resampling with a triangle filter (Pillow's BILINEAR resize), float accumulation.
pub fn resize(s: &Img, ww: usize, hh: usize) -> Img {
    if ww == s.w && hh == s.h { return s.clone(); }
    let cx = coeffs(s.w, ww);
    let cy = coeffs(s.h, hh);
    let ch = s.c;
    let mut tmp = vec![0f32; ww * s.h * ch];
    for y in 0..s.h {
        let row = &s.px[y * s.w * ch..(y + 1) * s.w * ch];
        for x in 0..ww {
            let (lo, n, wt) = (cx.lo[x], cx.cnt[x], &cx.w[x * cx.k..x * cx.k + cx.k]);
            for c in 0..ch {
                let mut acc = 0f32;
                for j in 0..n { acc += wt[j] * row[(lo + j) * ch + c] as f32; }
                tmp[(y * ww + x) * ch + c] = acc;
            }
        }
    }
    let mut d = Img { w: ww, h: hh, c: ch, px: vec![0; ww * hh * ch] };
    for y in 0..hh {
        let (lo, n, wt) = (cy.lo[y], cy.cnt[y], &cy.w[y * cy.k..y * cy.k + cy.k]);
        for x in 0..ww {
            for c in 0..ch {
                let mut acc = 0f32;
                for j in 0..n { acc += wt[j] * tmp[((lo + j) * ww + x) * ch + c]; }
                d.px[(y * ww + x) * ch + c] = acc.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    d
}

/// Pillow's QUAD transform: output (x, y) from the bilinear map of the quad (UL, LL, LR, UR),
/// bilinear sampling, edges replicated, black outside.
pub fn quad_sample(s: &Img, ww: usize, hh: usize, ul: P2, ll: P2, lr: P2, ur: P2) -> Img {
    let mut d = Img { w: ww, h: hh, c: s.c, px: vec![0; ww * hh * s.c] };
    let (wf, hf) = (ww as f64, hh as f64);
    let a0 = ul[0]; let a1 = (ur[0] - ul[0]) / wf; let a2 = (ll[0] - ul[0]) / hf; let a3 = (ul[0] - ll[0] + lr[0] - ur[0]) / (wf * hf);
    let b0 = ul[1]; let b1 = (ur[1] - ul[1]) / wf; let b2 = (ll[1] - ul[1]) / hf; let b3 = (ul[1] - ll[1] + lr[1] - ur[1]) / (wf * hf);
    let (sw, sh) = (s.w as i64, s.h as i64);
    for y in 0..hh {
        for x in 0..ww {
            let xo = x as f64 + 0.5;
            let yo = y as f64 + 0.5;
            let sx = a0 + a1 * xo + a2 * yo + a3 * xo * yo - 0.5;
            let sy = b0 + b1 * xo + b2 * yo + b3 * xo * yo - 0.5;
            if sx < -1.0 || sy < -1.0 || sx > s.w as f64 || sy > s.h as f64 { continue; }
            let x0 = sx.floor() as i64;
            let y0 = sy.floor() as i64;
            let fx = sx - x0 as f64;
            let fy = sy - y0 as f64;
            let xa = x0.clamp(0, sw - 1) as usize; let xb = (x0 + 1).clamp(0, sw - 1) as usize;
            let ya = y0.clamp(0, sh - 1) as usize; let yb = (y0 + 1).clamp(0, sh - 1) as usize;
            for c in 0..s.c {
                let v = (s.at(xa, ya)[c] as f64 * (1.0 - fx) + s.at(xb, ya)[c] as f64 * fx) * (1.0 - fy)
                    + (s.at(xa, yb)[c] as f64 * (1.0 - fx) + s.at(xb, yb)[c] as f64 * fx) * fy;
                d.px[(y * ww + x) * s.c + c] = v.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    d
}

/// As quad_sample, with bicubic interpolation (a = -0.5, as Pillow's BICUBIC), for enlarging small
/// text: sharper strokes than bilinear.
pub fn quad_sample_cubic(s: &Img, ww: usize, hh: usize, ul: P2, ll: P2, lr: P2, ur: P2) -> Img {
    let mut d = Img { w: ww, h: hh, c: s.c, px: vec![0; ww * hh * s.c] };
    let (wf, hf) = (ww as f64, hh as f64);
    let a0 = ul[0]; let a1 = (ur[0] - ul[0]) / wf; let a2 = (ll[0] - ul[0]) / hf; let a3 = (ul[0] - ll[0] + lr[0] - ur[0]) / (wf * hf);
    let b0 = ul[1]; let b1 = (ur[1] - ul[1]) / wf; let b2 = (ll[1] - ul[1]) / hf; let b3 = (ul[1] - ll[1] + lr[1] - ur[1]) / (wf * hf);
    let k = |t: f64| -> f64 {
        let (a, t) = (-0.5, t.abs());
        if t < 1.0 { (a + 2.0) * t * t * t - (a + 3.0) * t * t + 1.0 } else if t < 2.0 { a * t * t * t - 5.0 * a * t * t + 8.0 * a * t - 4.0 * a } else { 0.0 }
    };
    let (sw, sh) = (s.w as i64, s.h as i64);
    for y in 0..hh {
        for x in 0..ww {
            let xo = x as f64 + 0.5;
            let yo = y as f64 + 0.5;
            let sx = a0 + a1 * xo + a2 * yo + a3 * xo * yo - 0.5;
            let sy = b0 + b1 * xo + b2 * yo + b3 * xo * yo - 0.5;
            if sx < -1.0 || sy < -1.0 || sx > s.w as f64 || sy > s.h as f64 { continue; }
            let (x0, y0) = (sx.floor() as i64, sy.floor() as i64);
            let (fx, fy) = (sx - x0 as f64, sy - y0 as f64);
            let wx = [k(1.0 + fx), k(fx), k(1.0 - fx), k(2.0 - fx)];
            let wy = [k(1.0 + fy), k(fy), k(1.0 - fy), k(2.0 - fy)];
            for c in 0..s.c {
                let mut v = 0.0;
                for (j, wyj) in wy.iter().enumerate() {
                    let yy = (y0 - 1 + j as i64).clamp(0, sh - 1) as usize;
                    for (i, wxi) in wx.iter().enumerate() {
                        let xx = (x0 - 1 + i as i64).clamp(0, sw - 1) as usize;
                        v += wxi * wyj * s.at(xx, yy)[c] as f64;
                    }
                }
                d.px[(y * ww + x) * s.c + c] = v.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    d
}

pub fn to_grey(s: &Img) -> Img {
    if s.c == 1 { return s.clone(); }
    let mut d = Img { w: s.w, h: s.h, c: 1, px: vec![0; s.w * s.h] };
    for i in 0..d.px.len() {
        let p = &s.px[i * 3..i * 3 + 3];
        d.px[i] = ((p[0] as u32 * 19595 + p[1] as u32 * 38470 + p[2] as u32 * 7471 + 0x8000) >> 16) as u8;
    }
    d
}

pub fn grey_to_rgb(g: &Img) -> Img {
    let mut d = Img { w: g.w, h: g.h, c: 3, px: vec![0; g.w * g.h * 3] };
    for (i, &v) in g.px.iter().enumerate() { d.px[i * 3] = v; d.px[i * 3 + 1] = v; d.px[i * 3 + 2] = v; }
    d
}

/// Pillow's ImageOps.autocontrast(cutoff=1) of a grey image.
pub fn autocontrast(g: &Img) -> Img {
    let mut h = [0i64; 256];
    for &v in &g.px { h[v as usize] += 1; }
    let n: i64 = h.iter().sum();
    let mut cut = n / 100;
    for lo in 0..256 {
        if cut > h[lo] { cut -= h[lo]; h[lo] = 0; } else { h[lo] -= cut; cut = 0; }
        if cut <= 0 { break; }
    }
    cut = n / 100;
    for hi in (0..256).rev() {
        if cut > h[hi] { cut -= h[hi]; h[hi] = 0; } else { h[hi] -= cut; cut = 0; }
        if cut <= 0 { break; }
    }
    let mut lo = 0i64;
    while lo < 256 && h[lo as usize] == 0 { lo += 1; }
    let mut hi = 255i64;
    while hi >= 0 && h[hi as usize] == 0 { hi -= 1; }
    let mut lut = [0u8; 256];
    if hi <= lo {
        for (i, l) in lut.iter_mut().enumerate() { *l = i as u8; }
    } else {
        let scale = 255.0 / (hi - lo) as f64;
        let off = -(lo as f64) * scale;
        for (i, l) in lut.iter_mut().enumerate() { *l = ((i as f64 * scale + off) as i64).clamp(0, 255) as u8; }
    }
    let mut d = g.clone();
    for v in d.px.iter_mut() { *v = lut[*v as usize]; }
    d
}

/// CLAHE with the arithmetic of reader.clahe (numpy) and the C++ port.
pub fn clahe(g: &Img, clip: f64, tiles: usize) -> Img {
    let (h, w) = (g.h, g.w);
    let th = h.div_ceil(tiles);
    let tw = w.div_ceil(tiles);
    let refl = |i: i64, n: i64| -> usize {
        if n == 1 { return 0; }
        let p = 2 * (n - 1);
        let mut i = i % p;
        if i < 0 { i += p; }
        (if i < n { i } else { p - i }) as usize
    };
    let mut lut = vec![0f64; tiles * tiles * 256];
    let limit = (clip * th as f64 * tw as f64 / 256.0).max(1.0);
    for ty in 0..tiles {
        for tx in 0..tiles {
            let mut hist = [0f64; 256];
            for y in ty * th..(ty + 1) * th {
                for x in tx * tw..(tx + 1) * tw {
                    hist[g.px[refl(y as i64, h as i64) * w + refl(x as i64, w as i64)] as usize] += 1.0;
                }
            }
            let excess: f64 = hist.iter().map(|&v| (v - limit).max(0.0)).sum();
            let mut cum = 0.0;
            for i in 0..256 {
                cum += hist[i].min(limit) + excess / 256.0;
                lut[(ty * tiles + tx) * 256 + i] = pyround(cum * 255.0 / (th as f64 * tw as f64)).clamp(0.0, 255.0);
            }
        }
    }
    let mut d = g.clone();
    let t1 = tiles as i64 - 1;
    for y in 0..h {
        let yc = (y as f64 + 0.5) / th as f64 - 0.5;
        let y0 = (yc.floor() as i64).clamp(0, t1) as usize;
        let y1 = (y0 + 1).min(tiles - 1);
        let fy = (yc - y0 as f64).clamp(0.0, 1.0);
        for x in 0..w {
            let xc = (x as f64 + 0.5) / tw as f64 - 0.5;
            let x0 = (xc.floor() as i64).clamp(0, t1) as usize;
            let x1 = (x0 + 1).min(tiles - 1);
            let fx = (xc - x0 as f64).clamp(0.0, 1.0);
            let v = g.px[y * w + x] as usize;
            let l = |a: usize, b: usize| lut[(a * tiles + b) * 256 + v];
            let o = (l(y0, x0) * (1.0 - fx) + l(y0, x1) * fx) * (1.0 - fy) + (l(y1, x0) * (1.0 - fx) + l(y1, x1) * fx) * fy;
            d.px[y * w + x] = o as u8;
        }
    }
    d
}

/// RGB uint8 -> 3 planes BGR, scaled to [-1, 1] (PP-OCR input).
pub fn to_input(im: &Img) -> Vec<f32> { to_input_rows(im, 0, im.h) }

/// The same for rows a..b only (a detector band).
pub fn to_input_rows(im: &Img, a: usize, b: usize) -> Vec<f32> {
    let n = im.w * (b - a);
    let off = a * im.w;
    let mut x = vec![0f32; 3 * n];
    let s = (1.0 / 127.5) as f32;
    for k in 0..3 {
        for p in 0..n { x[k * n + p] = im.px[(off + p) * 3 + (2 - k)] as f32 * s - 1.0; }
    }
    x
}
