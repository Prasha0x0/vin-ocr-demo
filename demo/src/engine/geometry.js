// Geometry for the DB text-detector post-processing (rapidocr ch_ppocr_det/utils.py):
// connected regions, minAreaRect + boxPoints, get_mini_boxes, box_score_fast, unclip
// (pyclipper round offset), order_points_clockwise and getPerspectiveTransform.

// numpy's round(): halves go to the even neighbour
export function roundHalfEven(x) {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

// 8-connected regions of a binary mask (what cv2.findContours(RETR_LIST) outlines). Returns, for
// each region, the pixel coordinates on its border (enough for the convex hull), in raster order
// of the region's first pixel.
export function regions(mask, w, h, maxRegions = 1000) {
  const label = new Int32Array(w * h), out = [], stack = [];
  let n = 0;
  for (let p0 = 0; p0 < w * h; p0++) {
    if (!mask[p0] || label[p0]) continue;
    n++;
    const pts = [];
    label[p0] = n; stack.push(p0);
    while (stack.length) {
      const p = stack.pop(), x = p % w, y = (p - x) / w;
      let border = x === 0 || y === 0 || x === w - 1 || y === h - 1;
      for (let dy = -1; dy <= 1; dy++) {
        const yy = y + dy;
        if (yy < 0 || yy >= h) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx;
          if ((!dx && !dy) || xx < 0 || xx >= w) continue;
          const q = yy * w + xx;
          if (!mask[q]) { border = true; continue; }
          if (!label[q]) { label[q] = n; stack.push(q); }
        }
      }
      if (border) pts.push(x, y);
    }
    out.push(pts);
  }
  // OpenCV lists contours roughly last-found first; only the order among equal sort keys depends on it
  out.reverse();
  return out.slice(0, maxRegions);
}

// Convex hull (monotone chain) of a flat [x0, y0, x1, y1, ...] list -> [[x, y], ...]
export function convexHull(flat) {
  const pts = [];
  for (let i = 0; i < flat.length; i += 2) pts.push([flat[i], flat[i + 1]]);
  pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (pts.length < 3) return pts;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [], upper = [];
  for (const p of pts) { while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop(); lower.push(p); }
  for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop(); upper.push(p); }
  upper.pop(); lower.pop();
  return lower.concat(upper);
}

// cv2.minAreaRect + cv2.boxPoints on a set of points: returns {pts: 4 corners, w, h}
export function minAreaRect(hull) {
  if (hull.length === 1) { const [x, y] = hull[0]; return { pts: [[x, y], [x, y], [x, y], [x, y]], w: 0, h: 0 }; }
  let best = null;
  for (let i = 0; i < hull.length; i++) {
    const a = hull[i], b = hull[(i + 1) % hull.length];
    let ex = b[0] - a[0], ey = b[1] - a[1];
    const len = Math.hypot(ex, ey);
    if (!len) continue;
    ex /= len; ey /= len;
    let minU = Infinity, maxU = -Infinity, minV = Infinity, maxV = -Infinity;
    for (const [x, y] of hull) {
      const u = x * ex + y * ey, v = -x * ey + y * ex;
      if (u < minU) minU = u; if (u > maxU) maxU = u; if (v < minV) minV = v; if (v > maxV) maxV = v;
    }
    const area = (maxU - minU) * (maxV - minV);
    if (!best || area < best.area - 1e-9) best = { area, ex, ey, minU, maxU, minV, maxV };
  }
  const { ex, ey, minU, maxU, minV, maxV } = best;
  const P = (u, v) => [u * ex - v * ey, u * ey + v * ex];
  return { pts: [P(minU, maxV), P(minU, minV), P(maxU, minV), P(maxU, maxV)], w: maxU - minU, h: maxV - minV };
}

// rapidocr DBPostProcess.get_mini_boxes: corners ordered top-left, top-right, bottom-right,
// bottom-left, and the short side
export function getMiniBoxes(hull) {
  const r = minAreaRect(hull);
  const p = r.pts.slice().sort((a, b) => a[0] - b[0]);
  let i1, i2, i3, i4;
  if (p[1][1] > p[0][1]) { i1 = 0; i4 = 1; } else { i1 = 1; i4 = 0; }
  if (p[3][1] > p[2][1]) { i2 = 2; i3 = 3; } else { i2 = 3; i3 = 2; }
  return { box: [p[i1], p[i2], p[i3], p[i4]], sside: Math.min(r.w, r.h) };
}

// DBPostProcess.box_score_fast: mean probability inside the box (cv2.fillPoly on int corners)
export function boxScoreFast(pred, W, H, box) {
  const xs = box.map((p) => p[0]), ys = box.map((p) => p[1]);
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
  const xmin = clamp(Math.floor(Math.min(...xs)), 0, W - 1), xmax = clamp(Math.ceil(Math.max(...xs)), 0, W - 1);
  const ymin = clamp(Math.floor(Math.min(...ys)), 0, H - 1), ymax = clamp(Math.ceil(Math.max(...ys)), 0, H - 1);
  const poly = box.map(([x, y]) => [Math.trunc(x - xmin), Math.trunc(y - ymin)]);
  let sum = 0, n = 0;
  for (let y = 0; y <= ymax - ymin; y++) {
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < poly.length; i++) {
      const [x0, y0] = poly[i], [x1, y1] = poly[(i + 1) % poly.length];
      if (y0 === y1) { if (y === y0) { lo = Math.min(lo, x0, x1); hi = Math.max(hi, x0, x1); } continue; }
      if (y < Math.min(y0, y1) || y > Math.max(y0, y1)) continue;
      const x = x0 + (x1 - x0) * (y - y0) / (y1 - y0);
      lo = Math.min(lo, x); hi = Math.max(hi, x);
    }
    if (lo > hi) continue;
    const a = Math.max(0, Math.round(lo)), b = Math.min(xmax - xmin, Math.round(hi));
    const row = (ymin + y) * W + xmin;
    for (let x = a; x <= b; x++) { sum += pred[row + x]; n++; }
  }
  return n ? sum / n : 0;
}

// DBPostProcess.unclip: grow the box by area * ratio / perimeter with pyclipper (round joins,
// integer coordinates, ArcTolerance 0.25). Returns the grown outline's points.
export function unclip(box, ratio) {
  let area = 0, len = 0;
  for (let i = 0; i < 4; i++) {
    const [x0, y0] = box[i], [x1, y1] = box[(i + 1) % 4];
    area += x0 * y1 - x1 * y0; len += Math.hypot(x1 - x0, y1 - y0);
  }
  area = Math.abs(area) / 2;
  const delta = len ? area * ratio / len : 0;
  let pts = box.map(([x, y]) => [Math.trunc(x), Math.trunc(y)]); // pyclipper takes integers
  let sa = 0;
  for (let i = 0; i < pts.length; i++) { const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % pts.length]; sa += x0 * y1 - x1 * y0; }
  if (sa < 0) pts = pts.reverse(); // counter-clockwise in y-down coordinates -> outward normals below
  const n = pts.length, normals = [];
  for (let i = 0; i < n; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % n], d = Math.hypot(x1 - x0, y1 - y0) || 1;
    normals.push([(y1 - y0) / d, -(x1 - x0) / d]);
  }
  let steps = Math.PI / Math.acos(1 - 0.25 / Math.abs(delta || 1));
  if (steps > Math.abs(delta) * Math.PI) steps = Math.abs(delta) * Math.PI;
  const sin = Math.sin(2 * Math.PI / steps), cos = Math.cos(2 * Math.PI / steps), perRad = steps / (2 * Math.PI);
  const out = [];
  for (let j = 0; j < n; j++) {
    const k = (j + n - 1) % n, [px, py] = pts[j], nk = normals[k], nj = normals[j];
    const sinA = nk[0] * nj[1] - nj[0] * nk[1], cosA = nk[0] * nj[0] + nk[1] * nj[1];
    const a = Math.atan2(sinA, cosA), m = Math.max(Math.round(perRad * Math.abs(a)), 1);
    let X = nk[0], Y = nk[1];
    for (let i = 0; i < m; i++) {
      out.push(Math.round(px + X * delta), Math.round(py + Y * delta));
      const X2 = X; X = X * cos - sin * Y; Y = X2 * sin + Y * cos;
    }
    out.push(Math.round(px + nj[0] * delta), Math.round(py + nj[1] * delta));
  }
  return out;
}

// DBPostProcess.order_points_clockwise -> [tl, tr, br, bl]
export function orderPointsClockwise(pts) {
  const xs = pts.map((p, i) => [p, i]).sort((a, b) => a[0][0] - b[0][0] || a[1] - b[1]).map((a) => a[0]);
  const left = xs.slice(0, 2).sort((a, b) => a[1] - b[1]), right = xs.slice(2).sort((a, b) => a[1] - b[1]);
  return [left[0], right[0], right[1], left[1]];
}

// cv2.getPerspectiveTransform(src, dst) as a row-major 3x3 array (9 numbers)
export function perspectiveTransform(src, dst) {
  const A = [], b = [];
  for (let i = 0; i < 4; i++) {
    const [x, y] = src[i], [u, v] = dst[i];
    A.push([x, y, 1, 0, 0, 0, -x * u, -y * u]); b.push(u);
    A.push([0, 0, 0, x, y, 1, -x * v, -y * v]); b.push(v);
  }
  // Gaussian elimination with partial pivoting
  for (let c = 0; c < 8; c++) {
    let p = c;
    for (let r = c + 1; r < 8; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    [A[c], A[p]] = [A[p], A[c]]; [b[c], b[p]] = [b[p], b[c]];
    const d = A[c][c] || 1e-12;
    for (let r = 0; r < 8; r++) {
      if (r === c) continue;
      const f = A[r][c] / d;
      if (!f) continue;
      for (let k = c; k < 8; k++) A[r][k] -= f * A[c][k];
      b[r] -= f * b[c];
    }
  }
  const m = b.map((v, i) => v / A[i][i]);
  return [m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], 1];
}
