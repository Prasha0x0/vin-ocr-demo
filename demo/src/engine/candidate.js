// The candidate reader (extract/vin/reader.py, steps in extract/vin/PIPELINE.md) in JavaScript for
// onnxruntime-web: PP-OCRv6 tiny detector, the slim PP-OCRv6 small recogniser (71 classes), boxes
// from the probability map without OpenCV, strips cut from the full-resolution photo, both
// readings of upright boxes, the identifier rules (candidate-rules.js), a strip re-read for an
// unconfirmed VIN and a CLAHE pass when no VIN line was found. Settings have the reader's names.
import { makeImg } from './image.js';
import * as rules from './candidate-rules.js';

export const DEFAULTS = {
  det_side: 768, det_upscale: true, full_max: 2000, thresh: 0.3, box_thresh: 0.5, unclip: 1.6, min_size: 3, max_boxes: 80,
  rec_h: 48, rec_max_w: 1600, rec_batch: 8, vertical_both: true, strip_reread: true, clahe_pass: true, clahe_clip: 3.0, clahe_tiles: 8,
  hin_inside: false, vin_windows: false, joined_needs_check: false, ok_policy: 'all', serial_ok: true, ok_min_char: 0.0,
};
const pyRound = (x) => { const r = Math.round(x); return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r; };
const hyp = (p) => Math.hypot(p[0], p[1]);
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]], add = (a, b) => [a[0] + b[0], a[1] + b[1]], mul = (a, k) => [a[0] * k, a[1] * k];

// Pillow's resize with BILINEAR: a triangle filter whose support grows with the shrink factor
export function resizePIL(img, dw, dh) {
  const { w, h, c, data } = img;
  const coeffs = (src, dst) => {
    const scale = src / dst, ss = Math.max(scale, 1), sup = ss, out = [];
    for (let i = 0; i < dst; i++) {
      const center = (i + 0.5) * scale, lo = Math.max(0, Math.floor(center - sup + 0.5)), hi = Math.min(src, Math.floor(center + sup + 0.5));
      const ws = []; let tot = 0;
      for (let j = lo; j < hi; j++) { const t = Math.abs((j - center + 0.5) / ss); const wv = t < 1 ? 1 - t : 0; ws.push(wv); tot += wv; }
      out.push([lo, ws.map((v) => (tot ? v / tot : 0))]);
    }
    return out;
  };
  const cx = coeffs(w, dw), cy = coeffs(h, dh);
  const tmp = new Float32Array(dw * h * c);
  for (let y = 0; y < h; y++) for (let x = 0; x < dw; x++) {
    const [lo, ws] = cx[x], t = (y * dw + x) * c;
    for (let k = 0; k < c; k++) { let s = 0; for (let j = 0; j < ws.length; j++) s += data[(y * w + lo + j) * c + k] * ws[j]; tmp[t + k] = s; }
  }
  const out = new Uint8Array(dw * dh * c);
  for (let y = 0; y < dh; y++) {
    const [lo, ws] = cy[y];
    for (let x = 0; x < dw * c; x++) { let s = 0; for (let j = 0; j < ws.length; j++) s += tmp[(lo + j) * dw * c + x] * ws[j]; const v = Math.round(s); out[y * dw * c + x] = v < 0 ? 0 : v > 255 ? 255 : v; }
  }
  return makeImg(dw, dh, c, out);
}

// Pillow's Image.transform(size, QUAD, (nw, sw, se, ne), BILINEAR); outside the photo is black
export function quadCut(img, W, H, nw, sw, se, ne) {
  const { w, h, c, data } = img, out = new Uint8Array(W * H * c);
  const As = 1 / W, At = 1 / H;
  const a = [nw[0], (ne[0] - nw[0]) * As, (sw[0] - nw[0]) * At, (se[0] - sw[0] - ne[0] + nw[0]) * As * At,
    nw[1], (ne[1] - nw[1]) * As, (sw[1] - nw[1]) * At, (se[1] - sw[1] - ne[1] + nw[1]) * As * At];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const X = x + 0.5, Y = y + 0.5;
    let xi = a[0] + a[1] * X + a[2] * Y + a[3] * X * Y, yi = a[4] + a[5] * X + a[6] * Y + a[7] * X * Y;
    if (xi < 0 || xi >= w || yi < 0 || yi >= h) continue;
    xi -= 0.5; yi -= 0.5;
    const x0 = Math.floor(xi), y0 = Math.floor(yi), dx = xi - x0, dy = yi - y0;
    const xa = Math.min(Math.max(x0, 0), w - 1), xb = Math.min(Math.max(x0 + 1, 0), w - 1);
    const ya = Math.min(Math.max(y0, 0), h - 1), yb = Math.min(Math.max(y0 + 1, 0), h - 1);
    for (let k = 0; k < c; k++) {
      const v1 = data[(ya * w + xa) * c + k] * (1 - dx) + data[(ya * w + xb) * c + k] * dx;
      const v2 = data[(yb * w + xa) * c + k] * (1 - dx) + data[(yb * w + xb) * c + k] * dx;
      out[(y * W + x) * c + k] = Math.round(v1 * (1 - dy) + v2 * dy);
    }
  }
  return makeImg(W, H, c, out);
}

// Pillow's convert('L') from BGR data
function greyPIL(img) {
  const n = img.w * img.h, g = new Uint8Array(n), d = img.data;
  for (let i = 0; i < n; i++) g[i] = (d[3 * i + 2] * 19595 + d[3 * i + 1] * 38470 + d[3 * i] * 7471 + 0x8000) >> 16;
  return g;
}
const greyToBGR = (g, w, h) => { const o = new Uint8Array(w * h * 3); for (let i = 0; i < w * h; i++) o[3 * i] = o[3 * i + 1] = o[3 * i + 2] = g[i]; return makeImg(w, h, 3, o); };

// ImageOps.autocontrast(img.convert('L'), cutoff=1).convert('RGB')
function autocontrast(img) {
  const g = greyPIL(img), n = g.length, hist = new Array(256).fill(0);
  for (let i = 0; i < n; i++) hist[g[i]]++;
  let cut = Math.floor(n * 1 / 100);
  for (let lo = 0; lo < 256 && cut > 0; lo++) { if (cut > hist[lo]) { cut -= hist[lo]; hist[lo] = 0; } else { hist[lo] -= cut; cut = 0; } }
  cut = Math.floor(n * 1 / 100);
  for (let hi = 255; hi >= 0 && cut > 0; hi--) { if (cut > hist[hi]) { cut -= hist[hi]; hist[hi] = 0; } else { hist[hi] -= cut; cut = 0; } }
  let lo = 0, hi = 255;
  while (lo < 256 && !hist[lo]) lo++;
  while (hi >= 0 && !hist[hi]) hi--;
  const lut = new Uint8Array(256);
  if (hi <= lo) for (let i = 0; i < 256; i++) lut[i] = i;
  else { const s = 255 / (hi - lo), off = -lo * s; for (let i = 0; i < 256; i++) { const v = Math.trunc(i * s + off); lut[i] = v < 0 ? 0 : v > 255 ? 255 : v; } }
  for (let i = 0; i < n; i++) g[i] = lut[g[i]];
  return greyToBGR(g, img.w, img.h);
}

// reader.clahe (numpy version: reflect padding, tiles of ceil(size / tiles), excess spread evenly)
function claheReader(grey, w, h, clip, tiles) {
  const th = Math.ceil(h / tiles), tw = Math.ceil(w / tiles), H = th * tiles, W = tw * tiles;
  const refl = (i, n) => { if (n === 1) return 0; const p = 2 * n - 2; i = ((i % p) + p) % p; return i < n ? i : p - i; };
  const pad = (x, y) => grey[refl(y, h) * w + refl(x, w)];
  const lut = new Float64Array(tiles * tiles * 256), limit = Math.max(1, clip * th * tw / 256);
  for (let ty = 0; ty < tiles; ty++) for (let tx = 0; tx < tiles; tx++) {
    const hist = new Float64Array(256);
    for (let y = ty * th; y < (ty + 1) * th; y++) for (let x = tx * tw; x < (tx + 1) * tw; x++) hist[y < H && x < W ? pad(x, y) : 0]++;
    let excess = 0;
    for (let i = 0; i < 256; i++) if (hist[i] > limit) { excess += hist[i] - limit; hist[i] = limit; }
    let s = 0; const o = (ty * tiles + tx) * 256;
    for (let i = 0; i < 256; i++) { s += hist[i] + excess / 256; lut[o + i] = Math.min(255, Math.max(0, pyRound(s * 255 / (th * tw)))); }
  }
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    const yc = (y + 0.5) / th - 0.5, y0 = Math.min(Math.max(Math.floor(yc), 0), tiles - 1), y1 = Math.min(y0 + 1, tiles - 1), fy = Math.min(Math.max(yc - y0, 0), 1);
    for (let x = 0; x < w; x++) {
      const xc = (x + 0.5) / tw - 0.5, x0 = Math.min(Math.max(Math.floor(xc), 0), tiles - 1), x1 = Math.min(x0 + 1, tiles - 1), fx = Math.min(Math.max(xc - x0, 0), 1);
      const v = grey[y * w + x], L = (a, b) => lut[(a * tiles + b) * 256 + v];
      out[y * w + x] = Math.trunc((L(y0, x0) * (1 - fx) + L(y0, x1) * fx) * (1 - fy) + (L(y1, x0) * (1 - fx) + L(y1, x1) * fx) * fy);
    }
  }
  return out;
}

function hull(points) { // monotone chain, unique points
  const p = [...new Map(points.map((q) => [q[0] + ',' + q[1], q])).values()].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const half = (pts) => { const o = []; for (const q of pts) { while (o.length >= 2 && ((o[o.length - 1][0] - o[o.length - 2][0]) * (q[1] - o[o.length - 2][1]) - (o[o.length - 1][1] - o[o.length - 2][1]) * (q[0] - o[o.length - 2][0])) <= 0) o.pop(); o.push(q); } return o; };
  const lower = half(p), upper = half(p.slice().reverse());
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}
function minAreaRect(points) {
  let h = hull(points);
  if (h.length < 3) {
    const xs = points.map((q) => q[0]), ys = points.map((q) => q[1]), lo = [Math.min(...xs), Math.min(...ys)], hi = [Math.max(...xs), Math.max(...ys)];
    h = [lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]];
  }
  let best = null;
  for (let i = 0; i < h.length; i++) {
    const e = sub(h[(i + 1) % h.length], h[i]), ln = hyp(e);
    if (ln <= 1e-9) continue;
    const u = [e[0] / ln, e[1] / ln], v = [-u[1], u[0]];
    let pu0 = Infinity, pu1 = -Infinity, pv0 = Infinity, pv1 = -Infinity;
    for (const q of h) { const pu = q[0] * u[0] + q[1] * u[1], pv = q[0] * v[0] + q[1] * v[1]; pu0 = Math.min(pu0, pu); pu1 = Math.max(pu1, pu); pv0 = Math.min(pv0, pv); pv1 = Math.max(pv1, pv); }
    const area = (pu1 - pu0) * (pv1 - pv0);
    if (!best || area < best.area) best = { area, u, v, du: pu1 - pu0, dv: pv1 - pv0, cu: (pu1 + pu0) / 2, cv: (pv1 + pv0) / 2 };
  }
  const { u, v, cu, cv } = best;
  const center = add(mul(u, cu), mul(v, cv));
  let a = best.du, b = best.dv, uu = u;
  if (b > a) { [a, b] = [b, a]; uu = v; }
  if (Math.abs(uu[0]) >= Math.abs(uu[1])) { if (uu[0] < 0) uu = mul(uu, -1); } else if (uu[1] < 0) uu = mul(uu, -1);
  return { center, a, b, u: uu };
}

// reader.db_boxes: [(quad [tl, tr, br, bl] in the reading frame, score)]
function dbBoxes(prob, W, H, c) {
  const m = new Uint8Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const p = y * W + x;
    m[p] = prob[p] > c.thresh || (y > 0 && prob[p - W] > c.thresh) || (x > 0 && prob[p - 1] > c.thresh) || (x > 0 && y > 0 && prob[p - W - 1] > c.thresh) ? 1 : 0;
  }
  const label = new Int32Array(W * H), comps = [], stack = [];
  for (let p0 = 0; p0 < W * H; p0++) {
    if (!m[p0] || label[p0]) continue;
    const comp = { n: 0, sum: 0, pts: [] };
    label[p0] = comps.length + 1; stack.push(p0);
    while (stack.length) {
      const p = stack.pop(), x = p % W, y = (p - x) / W;
      comp.n++; comp.sum += prob[p];
      let border = false;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        if (!dx && !dy) continue;
        const xx = x + dx, yy = y + dy;
        if (xx < 0 || yy < 0 || xx >= W || yy >= H) { border = true; continue; }
        const q = yy * W + xx;
        if (!m[q]) { border = true; continue; }
        if (!label[q]) { label[q] = comps.length + 1; stack.push(q); }
      }
      if (border) comp.pts.push([x, y], [x + 1, y], [x, y + 1], [x + 1, y + 1]); // pixel corners, as the run corners
    }
    comps.push(comp);
  }
  const order = comps.map((cc, i) => i).sort((i, j) => comps[j].n - comps[i].n || i - j).slice(0, 1000);
  const out = [];
  for (const k of order) {
    const cc = comps[k];
    if (cc.n < 4) continue;
    const score = cc.sum / cc.n;
    if (score < c.box_thresh) continue;
    let { center, a, b, u } = minAreaRect(cc.pts);
    if (b < c.min_size) continue;
    const dist = a * b * c.unclip / (2 * (a + b));
    a += 2 * dist; b += 2 * dist;
    if (b < c.min_size + 2) continue;
    if (Math.abs(u[1]) > Math.abs(u[0]) && a < 1.5 * b) { u = [u[1], -u[0]]; [a, b] = [b, a]; if (u[0] < 0) u = mul(u, -1); }
    let v = [-u[1], u[0]];
    if (Math.abs(u[0]) >= Math.abs(u[1]) ? v[1] < 0 : v[0] > 0) v = mul(v, -1);
    const tl = sub(sub(center, mul(u, a / 2)), mul(v, b / 2));
    out.push([[tl, add(tl, mul(u, a)), add(add(tl, mul(u, a)), mul(v, b)), add(tl, mul(v, b))], score]);
  }
  return out;
}

function toTensor(img, out, offset, W) { // BGR planes, v / 127.5 - 1, padded with 0 to width W
  const { w, h, data } = img, plane = h * W;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const s = (y * w + x) * 3, t = offset + y * W + x;
    out[t] = data[s] / 127.5 - 1; out[t + plane] = data[s + 1] / 127.5 - 1; out[t + 2 * plane] = data[s + 2] / 127.5 - 1;
  }
}

export class CandidateReader {
  constructor(ort, det, rec, classes, cfg, info) { Object.assign(this, { ort, det, rec, classes, cfg, info }); }

  // urls: {det, rec, classes}; options: onnxruntime-web session options
  static async create(ort, urls, options = {}, cfg = {}, fetchBytes) {
    const t0 = performance.now();
    const [det, rec, classes] = await Promise.all([fetchBytes(urls.det), fetchBytes(urls.rec), fetchBytes(urls.classes)]);
    const t1 = performance.now();
    const opt = { graphOptimizationLevel: 'all', ...options };
    const c = { ...DEFAULTS, ...cfg };
    for (const k of Object.keys(rules.OPTS)) rules.OPTS[k] = c[k];
    const r = new CandidateReader(ort, await ort.InferenceSession.create(det, opt), await ort.InferenceSession.create(rec, opt),
      JSON.parse(new TextDecoder().decode(classes)), c, {});
    r.info = { download_ms: t1 - t0, session_ms: performance.now() - t1, model_bytes: det.byteLength + rec.byteLength + classes.byteLength };
    return r;
  }

  async detect(im, enhance) {
    const c = this.cfg;
    let s = c.det_side / Math.max(im.w, im.h);
    if (s > 1 && !c.det_upscale) s = 1;
    const w = Math.max(32, pyRound(im.w * s / 32) * 32), h = Math.max(32, pyRound(im.h * s / 32) * 32);
    let small = resizePIL(im, w, h);
    if (enhance) small = greyToBGR(claheReader(greyPIL(small), w, h, c.clahe_clip, c.clahe_tiles), w, h);
    const x = new Float32Array(3 * w * h);
    toTensor(small, x, 0, w);
    const res = await this.det.run({ [this.det.inputNames[0]]: new this.ort.Tensor('float32', x, [1, 3, h, w]) });
    const prob = res[this.det.outputNames[0]].data, fx = im.w / w, fy = im.h / h;
    return dbBoxes(prob, w, h, c).map(([q, sc]) => [q.map(([px, py]) => [Math.min(Math.max(px * fx, 0), im.w), Math.min(Math.max(py * fy, 0), im.h)]), sc]).slice(0, c.max_boxes);
  }

  cut(im, quad, margin = 0) {
    let [tl, tr, br, bl] = quad;
    if (margin) {
      const along = sub(tr, tl), down = sub(bl, tl), hh = hyp(down);
      const d = mul(down, hh * margin / Math.max(hh, 1e-6)), a = mul(along, hh * margin / Math.max(hyp(along), 1e-6));
      [tl, tr, br, bl] = [sub(sub(tl, d), a), add(sub(tr, d), a), add(add(br, d), a), sub(add(bl, d), a)];
    }
    const bw = (hyp(sub(tr, tl)) + hyp(sub(br, bl))) / 2, bh = (hyp(sub(bl, tl)) + hyp(sub(br, tr))) / 2;
    const H = this.cfg.rec_h, W = Math.trunc(Math.min(this.cfg.rec_max_w, Math.max(8, pyRound(H * bw / Math.max(bh, 1)))));
    if (bh > 1.5 * H) return resizePIL(quadCut(im, Math.max(1, pyRound(bw)), Math.max(1, pyRound(bh)), tl, bl, br, tr), W, H);
    return quadCut(im, W, H, tl, bl, br, tr);
  }

  async recognise(strips) {
    const out = new Array(strips.length), B = this.cfg.rec_batch, Hh = this.cfg.rec_h;
    const order = strips.map((s, i) => i).sort((i, j) => strips[i].w - strips[j].w || i - j);
    for (let g = 0; g < order.length; g += B) {
      const idx = order.slice(g, g + B);
      const W = Math.ceil(Math.max(...idx.map((i) => strips[i].w)) / 8) * 8;
      const x = new Float32Array(idx.length * 3 * Hh * W);
      idx.forEach((i, k) => toTensor(strips[i], x, k * 3 * Hh * W, W));
      const res = await this.rec.run({ [this.rec.inputNames[0]]: new this.ort.Tensor('float32', x, [idx.length, 3, Hh, W]) });
      const t = res[this.rec.outputNames[0]], [, T, C] = t.dims, p = t.data;
      idx.forEach((i, k) => {
        const chars = [], frac = W / strips[i].w;
        let prev = 0;
        for (let s = 0; s < T; s++) {
          const o = (k * T + s) * C;
          let am = 0, mv = p[o];
          for (let j = 1; j < C; j++) if (p[o + j] > mv) { mv = p[o + j]; am = j; }
          if (am !== 0 && am !== prev) chars.push([this.classes[am], mv, (s + 0.5) / T * frac]);
          else if (am !== 0 && am === prev) chars[chars.length - 1][1] = Math.max(chars[chars.length - 1][1], mv);
          prev = am;
        }
        out[i] = [chars.map((ch) => ch[0]).join(''), chars.length ? chars.reduce((a, ch) => a + ch[1], 0) / chars.length : 0, chars];
      });
    }
    return out;
  }

  async readLines(im, boxes, contrast) {
    const jobs = [];
    boxes.forEach(([q], n) => {
      if (Math.abs(q[1][1] - q[0][1]) > Math.abs(q[1][0] - q[0][0])) {
        jobs.push([n, q, 270]);
        if (this.cfg.vertical_both) jobs.push([n, [q[2], q[3], q[0], q[1]], 90]);
      } else jobs.push([n, q, 0]);
    });
    const strips = jobs.map(([, q]) => { const s = this.cut(im, q); return contrast ? autocontrast(s) : s; });
    const res = strips.length ? await this.recognise(strips) : [];
    const lines = new Map();
    jobs.forEach(([n, q, t], k) => {
      const [text, score, chars] = res[k], cur = lines.get(n);
      if (!cur || score * text.length > cur.score * cur.text.length) lines.set(n, { text, score, chars, box: q, turn: t });
    });
    const out = [...lines.values()].filter((l) => l.text.trim());
    out.sort((a, b) => rules.bounds(a.box)[1] - rules.bounds(b.box)[1] || rules.bounds(a.box)[0] - rules.bounds(b.box)[0]);
    return out;
  }

  async stripCheck(im, cand) {
    let found = [];
    for (const contrast of [false, true]) {
      let s = this.cut(im, cand.line.box, 0.15);
      if (contrast) s = autocontrast(s);
      const [[text, score]] = await this.recognise([s]);
      found = rules.shapedIds(text).filter((f) => f[0] === 'vin').map((f) => [f[1], score]);
      if (found.length) break;
    }
    if (!found.length) return;
    const valid = found.filter((f) => rules.checkDigitOk(f[0]) && rules.CHECK_DIGIT_REGIONS.includes(f[0][0]));
    const same = found.filter((f) => f[0] === cand.text);
    if (valid.length) {
      [cand.text, cand.score] = valid.reduce((a, f) => (f[1] > a[1] ? f : a));
      cand.raw = cand.text; cand.method += ', strip re-read'; [cand.status, cand.reason] = rules.judge(cand);
    } else if (same.length) {
      cand.score = Math.max(cand.score, same[0][1]); cand.method += ', strip agrees'; [cand.status, cand.reason] = rules.judge(cand);
    } else {
      cand.other_reading = found[0][0]; cand.status = 'review'; cand.reason = `two readings of the same line disagree: ${cand.text} and ${found[0][0]}`;
    }
  }

  // im: BGR photo (already decoded and shrunk). Returns the lines read and the answer.
  async read(src) {
    const c = this.cfg, t0 = performance.now();
    let im = src, k = 1;
    if (Math.max(im.w, im.h) > c.full_max) { k = c.full_max / Math.max(im.w, im.h); im = resizePIL(im, Math.max(1, Math.round(im.w * k)), Math.max(1, Math.round(im.h * k))); }
    let best = null, bestCands = [], all = [], anyText = false, located = false;
    for (const enhance of c.clahe_pass ? [false, true] : [false]) {
      if (enhance && (located || (best && best.status === 'ok'))) break;
      const lines = await this.readLines(im, await this.detect(im, enhance), enhance);
      all = all.concat(lines); anyText = anyText || lines.length > 0;
      const [cand, cands] = rules.choose(lines);
      if (cand && cand.kind === 'vin' && cand.text.length === 17) { located = true; if (cand.checksum_ok === false && c.strip_reread) await this.stripCheck(im, cand); }
      if (cand && (!best || rules.cmpRank(rules.rank(cand).slice(0, -1), rules.rank(best).slice(0, -1)) > 0)) { if (enhance) cand.method += ', contrast boosted'; best = cand; bestCands = cands; }
      if (best && best.status === 'ok') break;
    }
    const back = (box) => box.map(([x, y]) => [x / k, y / k]);
    const items = all.map((l) => ({ box: back(l.box), text: l.text, score: Math.round(l.score * 1e4) / 1e4 }));
    const timing = { read_ms: performance.now() - t0 };
    if (!best) return { items, timing, answer: { text: '', kind: '', confidence: 0, candidates: [], checksum_ok: null, orientation: 0, status: 'retake', reason: anyText ? 'no identifier found in the text' : 'no text found', method: '', box: null } };
    rules.repair(best); rules.finalStatus(best);
    const others = best.other_reading ? [best.other_reading] : [];
    for (const cc of bestCands.slice().sort((a, b) => rules.cmpRank(rules.rank(b), rules.rank(a)))) if (cc.text !== best.text && !others.includes(cc.text)) others.push(cc.text);
    return { items, timing, answer: { text: best.text, kind: rules.OUT_KIND[best.kind] || 'other', kind_detail: best.kind || 'longest word', confidence: Math.round(best.score * 1e4) / 1e4,
      candidates: others, checksum_ok: best.checksum_ok, orientation: best.line.turn || 0, status: best.status, reason: best.reason, method: best.method, box: back(best.box) } };
  }
}
