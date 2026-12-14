// Image operations used by the OCR engine, written to behave like the OpenCV calls in
// rapidocr and tools/ocr_bench_csv.py. An image is {w, h, c, data}: data is a Uint8Array with
// the channels interleaved; colour images are BGR, as in OpenCV.

export function makeImg(w, h, c, data) {
  return { w, h, c, data: data || new Uint8Array(w * h * c) };
}

// RGBA (canvas ImageData) -> BGR
export function fromRGBA(rgba, w, h) {
  const out = new Uint8Array(w * h * 3);
  for (let i = 0, j = 0; j < out.length; i += 4, j += 3) {
    out[j] = rgba[i + 2]; out[j + 1] = rgba[i + 1]; out[j + 2] = rgba[i];
  }
  return makeImg(w, h, 3, out);
}

// BGR -> RGBA (for a canvas, or for Tesseract.js)
export function toRGBA(img) {
  const n = img.w * img.h, out = new Uint8ClampedArray(n * 4), d = img.data;
  if (img.c === 1) {
    for (let i = 0; i < n; i++) { const v = d[i]; out[4 * i] = v; out[4 * i + 1] = v; out[4 * i + 2] = v; out[4 * i + 3] = 255; }
  } else {
    for (let i = 0; i < n; i++) { out[4 * i] = d[3 * i + 2]; out[4 * i + 1] = d[3 * i + 1]; out[4 * i + 2] = d[3 * i]; out[4 * i + 3] = 255; }
  }
  return out;
}

// cv2.COLOR_BGR2GRAY: OpenCV's fixed-point weights (0.114 B + 0.587 G + 0.299 R)
export function toGray(img) {
  if (img.c === 1) return img;
  const n = img.w * img.h, d = img.data, g = new Uint8Array(n);
  for (let i = 0, j = 0; i < n; i++, j += 3) g[i] = (d[j] * 1868 + d[j + 1] * 9617 + d[j + 2] * 4899 + 8192) >> 14;
  return makeImg(img.w, img.h, 1, g);
}

export function grayToBGR(g) {
  const n = g.w * g.h, out = new Uint8Array(n * 3);
  for (let i = 0, j = 0; i < n; i++, j += 3) { const v = g.data[i]; out[j] = v; out[j + 1] = v; out[j + 2] = v; }
  return makeImg(g.w, g.h, 3, out);
}

// cv2.rotate, clockwise degrees (90, 180, 270)
export function rotate(img, deg) {
  deg = ((deg % 360) + 360) % 360;
  if (!deg) return img;
  const { w, h, c, data } = img;
  const W = deg === 180 ? w : h, H = deg === 180 ? h : w;
  const out = new Uint8Array(w * h * c);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let X, Y;
      if (deg === 90) { X = h - 1 - y; Y = x; } else if (deg === 180) { X = w - 1 - x; Y = h - 1 - y; } else { X = y; Y = w - 1 - x; }
      const s = (y * w + x) * c, t = (Y * W + X) * c;
      for (let k = 0; k < c; k++) out[t + k] = data[s + k];
    }
  }
  return makeImg(W, H, c, out);
}

// np.rot90 (counter-clockwise 90 degrees)
export function rot90ccw(img) { return rotate(img, 270); }

// cv2.resize with INTER_LINEAR (half-pixel centres, 11-bit fixed-point weights, no antialiasing)
export function resizeLinear(img, dw, dh) {
  const { w, h, c, data } = img;
  if (dw === w && dh === h) return makeImg(w, h, c, data.slice());
  const sx = w / dw, sy = h / dh;
  const xo = new Int32Array(dw * 2), xa = new Int32Array(dw * 2);
  for (let x = 0; x < dw; x++) {
    let fx = (x + 0.5) * sx - 0.5, ix = Math.floor(fx); fx -= ix;
    if (ix < 0) { fx = 0; ix = 0; }
    if (ix >= w - 1) { fx = 0; ix = w - 1; }
    const a0 = Math.round((1 - fx) * 2048);
    xo[2 * x] = ix * c; xo[2 * x + 1] = Math.min(ix + 1, w - 1) * c; xa[2 * x] = a0; xa[2 * x + 1] = 2048 - a0;
  }
  const rowBuf = [new Int32Array(dw * c), new Int32Array(dw * c)], rowIdx = [-1, -1];
  const hrow = (iy, buf) => {
    const base = iy * w * c;
    for (let x = 0; x < dw; x++) {
      const p0 = base + xo[2 * x], p1 = base + xo[2 * x + 1], a0 = xa[2 * x], a1 = xa[2 * x + 1];
      for (let k = 0; k < c; k++) buf[x * c + k] = data[p0 + k] * a0 + data[p1 + k] * a1;
    }
  };
  const out = new Uint8Array(dw * dh * c);
  for (let y = 0; y < dh; y++) {
    let fy = (y + 0.5) * sy - 0.5, iy = Math.floor(fy); fy -= iy;
    if (iy < 0) { fy = 0; iy = 0; }
    if (iy >= h - 1) { fy = 0; iy = h - 1; }
    const iy1 = Math.min(iy + 1, h - 1), b0 = Math.round((1 - fy) * 2048), b1 = 2048 - b0;
    // keep two horizontally resized rows
    let r0, r1;
    if (rowIdx[0] === iy) r0 = rowBuf[0]; else if (rowIdx[1] === iy) r0 = rowBuf[1];
    if (rowIdx[0] === iy1) r1 = rowBuf[0]; else if (rowIdx[1] === iy1) r1 = rowBuf[1];
    if (!r0) { const slot = r1 === rowBuf[0] ? 1 : 0; hrow(iy, rowBuf[slot]); rowIdx[slot] = iy; r0 = rowBuf[slot]; }
    if (!r1) { const slot = r0 === rowBuf[0] ? 1 : 0; hrow(iy1, rowBuf[slot]); rowIdx[slot] = iy1; r1 = rowBuf[slot]; }
    const o = y * dw * c;
    for (let i = 0; i < dw * c; i++) {
      const v = (r0[i] * b0 + r1[i] * b1 + (1 << 21)) / (1 << 22);
      out[o + i] = v > 255 ? 255 : v | 0;
    }
  }
  return makeImg(dw, dh, c, out);
}

// cv2.resize with INTER_AREA, for shrinking (box filter with fractional edge weights)
export function resizeArea(img, dw, dh) {
  const { w, h, c, data } = img;
  if (dw >= w || dh >= h) return resizeLinear(img, dw, dh);
  const tabs = (src, dst) => {
    const s = src / dst, t = [];
    for (let d = 0; d < dst; d++) {
      const f0 = d * s, f1 = f0 + s, parts = [];
      for (let i = Math.floor(f0); i < Math.min(Math.ceil(f1), src); i++) {
        const wgt = Math.min(f1, i + 1) - Math.max(f0, i);
        if (wgt > 1e-9) parts.push([i, wgt / s]);
      }
      t.push(parts);
    }
    return t;
  };
  const tx = tabs(w, dw), ty = tabs(h, dh);
  const tmp = new Float32Array(dw * h * c);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < dw; x++) {
      for (const [i, wt] of tx[x]) { const s = (y * w + i) * c, t = (y * dw + x) * c; for (let k = 0; k < c; k++) tmp[t + k] += data[s + k] * wt; }
    }
  }
  const out = new Uint8Array(dw * dh * c);
  for (let y = 0; y < dh; y++) {
    const acc = new Float32Array(dw * c);
    for (const [j, wt] of ty[y]) { const s = j * dw * c; for (let i = 0; i < dw * c; i++) acc[i] += tmp[s + i] * wt; }
    const o = y * dw * c;
    for (let i = 0; i < dw * c; i++) { const v = Math.round(acc[i]); out[o + i] = v > 255 ? 255 : v < 0 ? 0 : v; }
  }
  return makeImg(dw, dh, c, out);
}

// Shrink so the long side is at most `side` (tools/ocr_bench_csv.py limit_side, INTER_AREA)
export function limitSide(img, side) {
  if (!side || Math.max(img.w, img.h) <= side) return img;
  const s = side / Math.max(img.w, img.h);
  return resizeArea(img, Math.round(img.w * s), Math.round(img.h * s));
}

// cv2.createCLAHE(clipLimit, (tiles, tiles)).apply(gray)
export function clahe(g, clip = 2.0, tiles = 8) {
  let { w, h, data } = g;
  let src = data, W = w, H = h;
  if (w % tiles || h % tiles) { // OpenCV pads with BORDER_REFLECT_101 to a multiple of the tile grid
    W = w + (w % tiles ? tiles - (w % tiles) : 0); H = h + (h % tiles ? tiles - (h % tiles) : 0);
    src = new Uint8Array(W * H);
    const refl = (i, n) => (i < n ? i : 2 * n - 2 - i);
    for (let y = 0; y < H; y++) { const sy = refl(y, h); for (let x = 0; x < W; x++) src[y * W + x] = data[sy * w + refl(x, w)]; }
  }
  const tw = W / tiles, th = H / tiles, area = tw * th;
  const limit = Math.max(1, Math.trunc(clip * area / 256));
  const lut = new Uint8Array(tiles * tiles * 256), scale = 255 / area;
  const hist = new Int32Array(256);
  for (let ty = 0; ty < tiles; ty++) {
    for (let tx = 0; tx < tiles; tx++) {
      hist.fill(0);
      for (let y = ty * th; y < (ty + 1) * th; y++) for (let x = tx * tw; x < (tx + 1) * tw; x++) hist[src[y * W + x]]++;
      let clipped = 0;
      for (let i = 0; i < 256; i++) if (hist[i] > limit) { clipped += hist[i] - limit; hist[i] = limit; }
      const batch = Math.trunc(clipped / 256); let residual = clipped - batch * 256;
      for (let i = 0; i < 256; i++) hist[i] += batch;
      if (residual) { const step = Math.max(Math.trunc(256 / residual), 1); for (let i = 0; i < 256 && residual > 0; i += step, residual--) hist[i]++; }
      let sum = 0; const o = (ty * tiles + tx) * 256;
      for (let i = 0; i < 256; i++) { sum += hist[i]; const v = Math.round(sum * scale); lut[o + i] = v > 255 ? 255 : v; }
    }
  }
  const out = new Uint8Array(w * h), itw = 1 / tw, ith = 1 / th;
  for (let y = 0; y < h; y++) {
    const tyf = y * ith - 0.5; let ty1 = Math.floor(tyf), ty2 = ty1 + 1; const ya = tyf - ty1, ya1 = 1 - ya;
    ty1 = Math.max(ty1, 0); ty2 = Math.min(ty2, tiles - 1);
    for (let x = 0; x < w; x++) {
      const txf = x * itw - 0.5; let tx1 = Math.floor(txf), tx2 = tx1 + 1; const xa = txf - tx1, xa1 = 1 - xa;
      tx1 = Math.max(tx1, 0); tx2 = Math.min(tx2, tiles - 1);
      const v = data[y * w + x];
      const r = (lut[(ty1 * tiles + tx1) * 256 + v] * xa1 + lut[(ty1 * tiles + tx2) * 256 + v] * xa) * ya1 +
                (lut[(ty2 * tiles + tx1) * 256 + v] * xa1 + lut[(ty2 * tiles + tx2) * 256 + v] * xa) * ya;
      const q = Math.round(r); out[y * w + x] = q > 255 ? 255 : q < 0 ? 0 : q;
    }
  }
  return makeImg(w, h, 1, out);
}

// tools/ocr_bench_csv.py preprocess(): colour, grey, grey + CLAHE, inverted grey (always 3 channels out)
export function preprocess(img, mode) {
  if (mode === 'color' || !mode) return img;
  let g = toGray(img);
  if (mode === 'clahe') g = clahe(g, 2.0, 8);
  else if (mode === 'invert') { const d = new Uint8Array(g.data.length); for (let i = 0; i < d.length; i++) d[i] = 255 - g.data[i]; g = makeImg(g.w, g.h, 1, d); }
  return grayToBGR(g);
}

// cv2.copyMakeBorder(img, top, bottom, 0, 0, BORDER_CONSTANT, 0)
export function padVertical(img, top, bottom) {
  const { w, h, c, data } = img, out = new Uint8Array(w * (h + top + bottom) * c);
  out.set(data, top * w * c);
  return makeImg(w, h + top + bottom, c, out);
}

// Crop rows/columns [x0, x0+cw) x [y0, y0+ch)
export function crop(img, x0, y0, cw, ch) {
  const { w, c, data } = img, out = new Uint8Array(cw * ch * c);
  for (let y = 0; y < ch; y++) out.set(data.subarray(((y0 + y) * w + x0) * c, ((y0 + y) * w + x0 + cw) * c), y * cw * c);
  return makeImg(cw, ch, c, out);
}

// cv2.warpPerspective(img, M, (dw, dh), flags=INTER_CUBIC, borderMode=BORDER_REPLICATE), given the
// inverse map Minv (destination pixel -> source pixel), as OpenCV computes it internally.
export function warpPerspectiveCubic(img, Minv, dw, dh) {
  const { w, h, c, data } = img, out = new Uint8Array(dw * dh * c);
  const A = -0.75;
  const cub = (t) => { // OpenCV interpolateCubic
    const w0 = ((A * (t + 1) - 5 * A) * (t + 1) + 8 * A) * (t + 1) - 4 * A;
    const w1 = ((A + 2) * t - (A + 3)) * t * t + 1;
    const w2 = ((A + 2) * (1 - t) - (A + 3)) * (1 - t) * (1 - t) + 1;
    return [w0, w1, w2, 1 - w0 - w1 - w2];
  };
  const [m0, m1, m2, m3, m4, m5, m6, m7, m8] = Minv;
  const acc = new Float64Array(c);
  for (let v = 0; v < dh; v++) {
    for (let u = 0; u < dw; u++) {
      const z = m6 * u + m7 * v + m8, iz = z ? 1 / z : 0;
      // OpenCV quantises the source position to 1/32 pixel (INTER_TAB_SIZE)
      const X = Math.round((m0 * u + m1 * v + m2) * iz * 32), Y = Math.round((m3 * u + m4 * v + m5) * iz * 32);
      const ix = X >> 5, iy = Y >> 5, wx = cub((X & 31) / 32), wy = cub((Y & 31) / 32);
      acc.fill(0);
      for (let j = 0; j < 4; j++) {
        const yy = Math.min(Math.max(iy - 1 + j, 0), h - 1);
        for (let i = 0; i < 4; i++) {
          const xx = Math.min(Math.max(ix - 1 + i, 0), w - 1), wt = wy[j] * wx[i], p = (yy * w + xx) * c;
          for (let k = 0; k < c; k++) acc[k] += data[p + k] * wt;
        }
      }
      const o = (v * dw + u) * c;
      for (let k = 0; k < c; k++) { const q = Math.round(acc[k]); out[o + k] = q > 255 ? 255 : q < 0 ? 0 : q; }
    }
  }
  return makeImg(dw, dh, c, out);
}
