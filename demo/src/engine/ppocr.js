// RapidOCR 3.x (PP-OCR ONNX models) ported to JavaScript for onnxruntime-web.
// Follows rapidocr/main.py: resize within bounds, vertical padding, DB text detection,
// perspective crops, 0/180 line classifier, CTC recognizer in batches of 6, then the boxes are
// mapped back and lines under text_score are dropped. Settings are rapidocr's config.yaml defaults.
import { makeImg, resizeLinear, padVertical, crop, warpPerspectiveCubic, rot90ccw, rotate } from './image.js';
import { regions, convexHull, getMiniBoxes, boxScoreFast, unclip, orderPointsClockwise,
  perspectiveTransform, roundHalfEven } from './geometry.js';

export const DEFAULTS = {
  text_score: 0.5, min_side_len: 30, max_side_len: 2000, min_height: 30, width_height_ratio: 8,
  det: { limit_side_len: 736, limit_type: 'min', thresh: 0.3, box_thresh: 0.5, max_candidates: 1000, unclip_ratio: 1.6, use_dilation: true },
  cls: { shape: [3, 48, 192], batch: 6, thresh: 0.9, crop_long_lines: true },
  rec: { shape: [3, 48, 320], batch: 6 },
};

const round32 = (v) => roundHalfEven(v / 32) * 32;

// BGR uint8 image -> CHW float32 normalised to [-1, 1] (x / 255 - 0.5) / 0.5, padded to width W
function toTensorData(img, out, offset, W) {
  const { w, h, data } = img, plane = h * W;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const s = (y * w + x) * 3, t = offset + y * W + x;
      out[t] = data[s] / 127.5 - 1; out[t + plane] = data[s + 1] / 127.5 - 1; out[t + 2 * plane] = data[s + 2] / 127.5 - 1;
    }
  }
}

export class PPOCR {
  constructor(ort, sessions, chars, cfg, info) {
    Object.assign(this, { ort, ...sessions, chars, cfg, info });
  }

  // urls: {det, rec, cls, dict}; options: onnxruntime-web session options
  static async create(ort, urls, options = {}, cfg = DEFAULTS, fetchBytes = defaultFetch) {
    const t0 = performance.now();
    const [det, rec, cls, dict] = await Promise.all([fetchBytes(urls.det), fetchBytes(urls.rec),
      urls.cls ? fetchBytes(urls.cls) : null, fetchBytes(urls.dict)]);
    const t1 = performance.now();
    const opt = { graphOptimizationLevel: 'all', ...options };
    const sessions = {
      det: await ort.InferenceSession.create(det, opt),
      rec: await ort.InferenceSession.create(rec, opt),
      cls: cls ? await ort.InferenceSession.create(cls, opt) : null,
    };
    const list = new TextDecoder().decode(dict).split('\n');
    if (list.length && list[list.length - 1] === '') list.pop();
    const chars = ['blank', ...list, ' ']; // CTCLabelDecode: blank first, space last
    const bytes = det.byteLength + rec.byteLength + (cls ? cls.byteLength : 0) + dict.byteLength;
    return new PPOCR(ort, sessions, chars, cfg, { download_ms: t1 - t0, session_ms: performance.now() - t1, model_bytes: bytes });
  }

  async run(src) {
    const cfg = this.cfg, timing = {};
    let t = performance.now();
    // 1. resize_image_within_bounds
    let img = src, rh = 1, rw = 1;
    if (Math.max(img.h, img.w) > cfg.max_side_len) {
      const r = img.h > img.w ? cfg.max_side_len / img.h : cfg.max_side_len / img.w;
      img = resizeLinear(img, round32(Math.trunc(img.w * r)), round32(Math.trunc(img.h * r)));
    }
    if (Math.min(img.h, img.w) < cfg.min_side_len) {
      const r = img.h < img.w ? cfg.min_side_len / img.h : cfg.min_side_len / img.w;
      img = resizeLinear(img, round32(Math.trunc(img.w * r)), round32(Math.trunc(img.h * r)));
    }
    rh = src.h / img.h; rw = src.w / img.w;
    // 2. apply_vertical_padding
    let top = 0;
    if (img.h <= cfg.min_height || img.w / img.h > cfg.width_height_ratio) {
      const newH = Math.max(Math.trunc(img.w / cfg.width_height_ratio), cfg.min_height) * 2;
      top = Math.trunc(Math.abs(newH - img.h) / 2);
      img = padVertical(img, top, top);
    }
    // 3. detection
    const boxes = await this.detect(img);
    timing.det_ms = performance.now() - t;
    if (!boxes.length) return { items: [], timing };
    // 4. crops
    t = performance.now();
    let crops = boxes.map((b) => cropBox(img, b));
    // 5. line classifier
    if (this.cls) crops = await this.classify(crops);
    timing.cls_ms = performance.now() - t;
    // 6. recognition
    t = performance.now();
    const rec = await this.recognize(crops);
    timing.rec_ms = performance.now() - t;
    // 7. map back, drop empty texts and low scores
    const items = [];
    for (let i = 0; i < boxes.length; i++) {
      const [text, score] = rec[i];
      if (!text.trim() || score < cfg.text_score) continue;
      const box = boxes[i].map(([x, y]) => {
        let X = x * rw, Y = (y - top) * rh;
        X = Math.min(Math.max(X, 0), src.w); Y = Math.min(Math.max(Y, 0), src.h);
        return [X, Y];
      });
      items.push({ box, text, score });
    }
    return { items, timing };
  }

  // TextDetector: DetPreProcess + DB post-processing + sorted_boxes
  async detect(img) {
    const c = this.cfg.det, { w, h } = img;
    let ratio = 1;
    if (c.limit_type === 'max') { if (Math.max(h, w) > c.limit_side_len) ratio = c.limit_side_len / Math.max(h, w); }
    else if (Math.min(h, w) < c.limit_side_len) ratio = c.limit_side_len / Math.min(h, w);
    const rw = round32(Math.trunc(w * ratio)), rh = round32(Math.trunc(h * ratio));
    if (rw <= 0 || rh <= 0) return [];
    const x = resizeLinear(img, rw, rh);
    const input = new Float32Array(3 * rw * rh);
    toTensorData(x, input, 0, rw);
    const feeds = { [this.det.inputNames[0]]: new this.ort.Tensor('float32', input, [1, 3, rh, rw]) };
    const out = await this.det.run(feeds);
    const t = out[this.det.outputNames[0]], [, , H, W] = t.dims, pred = t.data;
    // segmentation and 2x2 dilation (cv2.dilate, anchor at the centre: looks up and left)
    const seg = new Uint8Array(W * H);
    for (let i = 0; i < W * H; i++) seg[i] = pred[i] > c.thresh ? 1 : 0;
    let mask = seg;
    if (c.use_dilation) {
      mask = new Uint8Array(W * H);
      for (let y = 0; y < H; y++) for (let xx = 0; xx < W; xx++) {
        const p = y * W + xx;
        mask[p] = seg[p] || (xx > 0 && seg[p - 1]) || (y > 0 && seg[p - W]) || (xx > 0 && y > 0 && seg[p - W - 1]) ? 1 : 0;
      }
    }
    const boxes = [];
    for (const border of regions(mask, W, H, c.max_candidates)) {
      const { box: pts, sside } = getMiniBoxes(convexHull(border));
      if (sside < 3) continue;
      const score = boxScoreFast(pred, W, H, pts);
      if (c.box_thresh > score) continue;
      const grown = getMiniBoxes(convexHull(unclip(pts, c.unclip_ratio)));
      if (grown.sside < 5) continue;
      let b = grown.box.map(([px, py]) => [
        Math.trunc(Math.min(Math.max(roundHalfEven(px / W * w), 0), w)),
        Math.trunc(Math.min(Math.max(roundHalfEven(py / H * h), 0), h))]);
      // filter_det_res
      b = orderPointsClockwise(b).map(([px, py]) => [Math.trunc(Math.min(Math.max(px, 0), w - 1)), Math.trunc(Math.min(Math.max(py, 0), h - 1))]);
      const bw = Math.trunc(Math.hypot(b[0][0] - b[1][0], b[0][1] - b[1][1]));
      const bh = Math.trunc(Math.hypot(b[0][0] - b[3][0], b[0][1] - b[3][1]));
      if (bw <= 3 || bh <= 3) continue;
      boxes.push(b);
    }
    return sortedBoxes(boxes);
  }

  // TextClassifier: 0 or 180 degrees per line crop (v2.0 classifier: crop the middle of long lines)
  async classify(crops) {
    const c = this.cfg.cls, [, ch, cw] = c.shape;
    const order = argsortStable(crops.map((im) => im.w / im.h));
    const out = crops.slice();
    for (let b = 0; b < order.length; b += c.batch) {
      const idx = order.slice(b, b + c.batch);
      const data = new Float32Array(idx.length * 3 * ch * cw);
      idx.forEach((k, n) => {
        let im = crops[k];
        if (c.crop_long_lines) {
          const keep = Math.ceil(im.h * cw / ch);
          if (im.w > keep) im = crop(im, Math.trunc((im.w - keep) / 2), 0, keep, im.h);
        }
        const rw = Math.ceil(ch * im.w / im.h) > cw ? cw : Math.ceil(ch * im.w / im.h);
        toTensorData(resizeLinear(im, rw, ch), data, n * 3 * ch * cw, cw);
      });
      const res = await this.cls.run({ [this.cls.inputNames[0]]: new this.ort.Tensor('float32', data, [idx.length, 3, ch, cw]) });
      const p = res[this.cls.outputNames[0]].data;
      idx.forEach((k, n) => {
        const p0 = p[2 * n], p1 = p[2 * n + 1];
        if (p1 > p0 && p1 > c.thresh) out[k] = rotate(crops[k], 180);
      });
    }
    return out;
  }

  // TextRecognizer: batches of 6 sorted by width/height; width padded to the batch's widest line
  async recognize(crops) {
    const c = this.cfg.rec, [, ih, iw] = c.shape, chars = this.chars;
    const order = argsortStable(crops.map((im) => im.w / im.h));
    const res = new Array(crops.length);
    for (let b = 0; b < order.length; b += c.batch) {
      const idx = order.slice(b, b + c.batch);
      let maxRatio = iw / ih;
      for (const k of idx) maxRatio = Math.max(maxRatio, crops[k].w / crops[k].h);
      const W = Math.trunc(ih * maxRatio);
      const data = new Float32Array(idx.length * 3 * ih * W);
      idx.forEach((k, n) => {
        const im = crops[k], rw = Math.ceil(ih * im.w / im.h) > W ? W : Math.ceil(ih * im.w / im.h);
        toTensorData(resizeLinear(im, rw, ih), data, n * 3 * ih * W, W);
      });
      const out = await this.rec.run({ [this.rec.inputNames[0]]: new this.ort.Tensor('float32', data, [idx.length, 3, ih, W]) });
      const t = out[this.rec.outputNames[0]], [, T, C] = t.dims, p = t.data;
      idx.forEach((k, n) => {
        let text = '', prev = -1;
        const confs = [];
        for (let s = 0; s < T; s++) {
          const o = (n * T + s) * C;
          let am = 0, mv = p[o];
          for (let j = 1; j < C; j++) if (p[o + j] > mv) { mv = p[o + j]; am = j; }
          if (am !== 0 && am !== prev) { text += chars[am] ?? ''; confs.push(Math.round(mv * 1e5) / 1e5); }
          prev = am;
        }
        const mean = confs.length ? confs.reduce((a, v) => a + v, 0) / confs.length : 0;
        res[k] = [text, Math.round(mean * 1e5) / 1e5];
      });
    }
    return res;
  }

  // Classifier + recognizer only (no detection), for a line already cut out
  async readLine(img) {
    let crops = [img];
    if (this.cls) crops = await this.classify(crops);
    return (await this.recognize(crops))[0];
  }
}

// get_rotate_crop_image
export function cropBox(img, pts) {
  const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const cw = Math.trunc(Math.max(d(pts[0], pts[1]), d(pts[2], pts[3])));
  const ch = Math.trunc(Math.max(d(pts[0], pts[3]), d(pts[1], pts[2])));
  const dst = [[0, 0], [cw, 0], [cw, ch], [0, ch]];
  const Minv = perspectiveTransform(dst, pts); // destination -> source
  let out = warpPerspectiveCubic(img, Minv, Math.max(cw, 1), Math.max(ch, 1));
  if (out.h / out.w >= 1.5) out = rot90ccw(out);
  return out;
}

// TextDetector.sorted_boxes: top to bottom, lines split where y jumps by 10 px or more, then left to right
function sortedBoxes(boxes) {
  if (!boxes.length) return boxes;
  const byY = boxes.map((b, i) => [b, i]).sort((a, b) => a[0][0][1] - b[0][0][1] || a[1] - b[1]).map((a) => a[0]);
  let line = 0;
  const keyed = byY.map((b, i) => {
    if (i && b[0][1] - byY[i - 1][0][1] >= 10) line++;
    return [line, b[0][0], i, b];
  });
  keyed.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
  return keyed.map((k) => k[3]);
}

function argsortStable(v) {
  return v.map((x, i) => [x, i]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map((a) => a[1]);
}

async function defaultFetch(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

export { makeImg };
