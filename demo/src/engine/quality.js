// Photo quality check, ported from tools/ocr_bench_csv.py quality(): sharpness (Laplacian
// variance), share of sharp 4x4 tiles, directional (motion) ratio, brightness, contrast, glare
// and size, giving flags and a verdict. The thresholds are the repo's first guesses.
import { toGray } from './image.js';

export const DEFAULT_THRESHOLDS = {
  blur_lap: 100.0, blur_tile_sharp: 0.25, motion_ratio: 4.0, dark_mean: 60.0, bright_mean: 210.0,
  low_contrast: 30.0, glare_frac: 0.03, glare_blob: 0.01, min_side: 640,
};
const LEVEL = { ok: 0, review: 1, retake: 2 };
const r = (v, n) => Math.round(v * 10 ** n) / 10 ** n;
const pctTxt = (v) => `${(v * 100).toFixed(1)}%`;

export function quality(img, T = DEFAULT_THRESHOLDS) {
  const t0 = performance.now();
  const g = toGray(img), { w, h, data } = g, n = w * h;
  const refl = (i, m) => (i < 0 ? -i : i >= m ? 2 * m - 2 - i : i); // BORDER_REFLECT_101
  // Laplacian (ksize 1) and Sobel 3x3, accumulated without storing the full arrays
  let s = 0, s2 = 0, ex = 0, ey = 0;
  const tiles = new Float64Array(16 * 3); // per tile: n, sum, sum of squares
  for (let y = 0; y < h; y++) {
    const ym = refl(y - 1, h) * w, y0 = y * w, yp = refl(y + 1, h) * w;
    const ti = Math.min(3, Math.floor(y * 4 / h)); // row band of the tile; matches i*h//4 bounds
    for (let x = 0; x < w; x++) {
      const xm = refl(x - 1, w), xp = refl(x + 1, w);
      const c = data[y0 + x];
      const lap = data[ym + x] + data[yp + x] + data[y0 + xm] + data[y0 + xp] - 4 * c;
      s += lap; s2 += lap * lap;
      const tj = Math.min(3, Math.floor(x * 4 / w)), k = (tileIndex(y, h, ti) * 4 + tileIndex(x, w, tj)) * 3;
      tiles[k]++; tiles[k + 1] += lap; tiles[k + 2] += lap * lap;
      const gx = (data[ym + xp] + 2 * data[y0 + xp] + data[yp + xp]) - (data[ym + xm] + 2 * data[y0 + xm] + data[yp + xm]);
      const gy = (data[yp + xm] + 2 * data[yp + x] + data[yp + xp]) - (data[ym + xm] + 2 * data[ym + x] + data[ym + xp]);
      ex += gx * gx; ey += gy * gy;
    }
  }
  const sharpness = s2 / n - (s / n) ** 2;
  let sharpTiles = 0, nt = 0;
  for (let k = 0; k < 16; k++) {
    const m = tiles[3 * k]; if (!m) continue;
    nt++;
    if (tiles[3 * k + 2] / m - (tiles[3 * k + 1] / m) ** 2 >= T.blur_lap) sharpTiles++;
  }
  const sharp_tile_frac = sharpTiles / Math.max(1, nt);
  ex /= n; ey /= n;
  const motion_ratio = Math.max(ex, ey) / Math.max(Math.min(ex, ey), 1e-9);
  // brightness, percentiles (numpy linear interpolation), glare
  const hist = new Float64Array(256);
  let sum = 0;
  for (let i = 0; i < n; i++) { hist[data[i]]++; sum += data[i]; }
  const mean_luma = sum / n;
  const kth = (k) => { let acc = 0; for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc > k) return v; } return 255; };
  const perc = (p) => { const pos = p / 100 * (n - 1), lo = Math.floor(pos), f = pos - lo, a = kth(lo); return f ? a + f * (kth(lo + 1) - a) : a; };
  const contrast = perc(95) - perc(5);
  let glare = 0;
  for (let v = 250; v < 256; v++) glare += hist[v];
  const glare_frac = glare / n;
  const glare_blob = glare ? largestBlob(data, w, h) / n : 0;
  const long_side = Math.max(w, h);

  const flags = [], add = (level, reason) => flags.push({ level, reason });
  if (sharpness < T.blur_lap) {
    if (sharp_tile_frac < T.blur_tile_sharp) add('retake', `Blurry (sharpness ${sharpness.toFixed(0)} < ${T.blur_lap.toFixed(0)})`);
    else add('review', `Soft overall (sharpness ${sharpness.toFixed(0)}), ${Math.round(sharp_tile_frac * 100)}% of tiles sharp`);
    if (motion_ratio > T.motion_ratio) add('review', `Possible motion blur (directional ratio ${motion_ratio.toFixed(1)})`);
  }
  if (mean_luma < T.dark_mean) add('retake', `Too dark (mean brightness ${mean_luma.toFixed(0)})`);
  else if (mean_luma > T.bright_mean) add('review', `Overexposed (mean brightness ${mean_luma.toFixed(0)})`);
  if (contrast < T.low_contrast) add('review', `Low contrast (${contrast.toFixed(0)})`);
  if (glare_blob > T.glare_blob) add('retake', `Glare spot covers ${pctTxt(glare_blob)} of the photo`);
  else if (glare_frac > T.glare_frac) add('review', `Glare on ${pctTxt(glare_frac)} of the photo`);
  if (long_side < T.min_side) add('retake', `Resolution too low (${long_side} px long side)`);
  const verdict = flags.reduce((v, f) => (LEVEL[f.level] > LEVEL[v] ? f.level : v), 'ok');
  return {
    verdict, flags, ms: Math.round(performance.now() - t0),
    metrics: { sharpness: r(sharpness, 1), sharp_tile_frac: r(sharp_tile_frac, 3), motion_ratio: r(motion_ratio, 2),
      mean_luma: r(mean_luma, 1), contrast: r(contrast, 1), glare_frac: r(glare_frac, 4), glare_blob: r(glare_blob, 4), long_side },
  };
}

// numpy slicing lap[i*h//4:(i+1)*h//4]: which of the 4 bands holds row y
function tileIndex(y, h, guess) {
  let i = guess;
  while (i > 0 && y < Math.floor(i * h / 4)) i--;
  while (i < 3 && y >= Math.floor((i + 1) * h / 4)) i++;
  return i;
}

// Largest 8-connected spot of near-white pixels (>= 250)
function largestBlob(g, w, h) {
  const seen = new Uint8Array(w * h), stack = [];
  let best = 0;
  for (let p0 = 0; p0 < w * h; p0++) {
    if (g[p0] < 250 || seen[p0]) continue;
    let area = 0; seen[p0] = 1; stack.push(p0);
    while (stack.length) {
      const p = stack.pop(), x = p % w, y = (p - x) / w; area++;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const xx = x + dx, yy = y + dy;
        if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
        const q = yy * w + xx;
        if (!seen[q] && g[q] >= 250) { seen[q] = 1; stack.push(q); }
      }
    }
    if (area > best) best = area;
  }
  return best;
}
