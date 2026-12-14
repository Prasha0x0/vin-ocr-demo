//! Boxes from the detector's probability map (DB post-processing) without OpenCV: run-length
//! connected components with union-find, convex hull, minimum-area rectangle, unclip.
use crate::cfg::Cfg;
use crate::img::P2;
use std::collections::BTreeMap;

pub type Quad = [P2; 4];

#[derive(Clone, Debug)]
pub struct DetBox {
    pub q: Quad,
    pub score: f64,
}

/// A total order on f64 that never panics: the usual order for numbers (0.0 and -0.0 equal, so the
/// answers do not change), NaN after every number and equal to NaN.
pub fn fcmp(a: f64, b: f64) -> std::cmp::Ordering {
    a.partial_cmp(&b).unwrap_or_else(|| a.is_nan().cmp(&b.is_nan()))
}

/// fcmp on pairs, the first value first.
pub fn fcmp2(a: [f64; 2], b: [f64; 2]) -> std::cmp::Ordering { fcmp(a[0], b[0]).then(fcmp(a[1], b[1])) }

fn cross(o: &P2, a: &P2, b: &P2) -> f64 { (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]) }

fn hull(mut p: Vec<P2>) -> Vec<P2> {
    p.retain(|q| q[0].is_finite() && q[1].is_finite());
    p.sort_by(|a, b| fcmp2(*a, *b));
    p.dedup();
    if p.len() < 3 { return p; }
    let mut lower: Vec<P2> = Vec::new();
    for q in &p {
        while lower.len() >= 2 && cross(&lower[lower.len() - 2], &lower[lower.len() - 1], q) <= 0.0 { lower.pop(); }
        lower.push(*q);
    }
    let mut upper: Vec<P2> = Vec::new();
    for q in p.iter().rev() {
        while upper.len() >= 2 && cross(&upper[upper.len() - 2], &upper[upper.len() - 1], q) <= 0.0 { upper.pop(); }
        upper.push(*q);
    }
    lower.pop();
    upper.pop();
    lower.extend(upper);
    lower
}

/// Smallest rectangle: (center, long side, short side, unit vector along the long side).
fn min_area_rect(pts: &[P2]) -> (P2, f64, f64, P2) {
    let mut h = hull(pts.to_vec());
    if h.len() < 3 {
        let (mut x0, mut y0, mut x1, mut y1) = (1e18f64, 1e18f64, -1e18f64, -1e18f64);
        for p in pts { x0 = x0.min(p[0]); y0 = y0.min(p[1]); x1 = x1.max(p[0]); y1 = y1.max(p[1]); }
        h = vec![[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
    }
    let mut best = 1e300f64;
    let (mut bu, mut bv) = ([1.0, 0.0], [0.0, 1.0]);
    let (mut bdu, mut bdv, mut bcu, mut bcv) = (0.0, 0.0, 0.0, 0.0);
    for i in 0..h.len() {
        let n = &h[(i + 1) % h.len()];
        let e = [n[0] - h[i][0], n[1] - h[i][1]];
        let ln = e[0].hypot(e[1]);
        if ln <= 1e-9 { continue; }
        let uu = [e[0] / ln, e[1] / ln];
        let vv = [-uu[1], uu[0]];
        let (mut pu0, mut pu1, mut pv0, mut pv1) = (1e300f64, -1e300f64, 1e300f64, -1e300f64);
        for p in &h {
            let pu = p[0] * uu[0] + p[1] * uu[1];
            let pv = p[0] * vv[0] + p[1] * vv[1];
            pu0 = pu0.min(pu); pu1 = pu1.max(pu); pv0 = pv0.min(pv); pv1 = pv1.max(pv);
        }
        let area = (pu1 - pu0) * (pv1 - pv0);
        if area < best {
            best = area; bu = uu; bv = vv;
            bdu = pu1 - pu0; bdv = pv1 - pv0; bcu = (pu1 + pu0) / 2.0; bcv = (pv1 + pv0) / 2.0;
        }
    }
    let center = [bcu * bu[0] + bcv * bv[0], bcu * bu[1] + bcv * bv[1]];
    let (mut a, mut b, mut u) = (bdu, bdv, bu);
    if b > a { std::mem::swap(&mut a, &mut b); u = bv; }
    if u[0].abs() >= u[1].abs() {
        if u[0] < 0.0 { u = [-u[0], -u[1]]; }
    } else if u[1] < 0.0 { u = [-u[0], -u[1]]; }
    (center, a, b, u)
}

pub fn db_boxes(prob: &[f32], w: usize, h: usize, c: &Cfg) -> Vec<DetBox> {
    let mask: Vec<bool> = prob.iter().map(|&p| p as f64 > c.thresh).collect();
    let mut m = vec![false; w * h];
    for y in 0..h {
        for x in 0..w {
            let mut v = mask[y * w + x];
            if y > 0 { v |= mask[(y - 1) * w + x]; }
            if x > 0 { v |= mask[y * w + x - 1]; }
            if x > 0 && y > 0 { v |= mask[(y - 1) * w + x - 1]; }
            m[y * w + x] = v;
        }
    }
    let (mut ys, mut xs, mut xe) = (Vec::new(), Vec::new(), Vec::new());
    let mut rowstart = vec![0usize; h + 1];
    for y in 0..h {
        rowstart[y] = ys.len();
        let mut x = 0;
        while x < w {
            if !m[y * w + x] { x += 1; continue; }
            let s = x;
            while x < w && m[y * w + x] { x += 1; }
            ys.push(y); xs.push(s); xe.push(x);
        }
    }
    rowstart[h] = ys.len();
    let n = ys.len();
    if n == 0 { return vec![]; }
    let mut parent: Vec<usize> = (0..n).collect();
    fn find(p: &mut [usize], mut i: usize) -> usize {
        while p[i] != i { p[i] = p[p[i]]; i = p[i]; }
        i
    }
    for y in 0..h.saturating_sub(1) {
        let (mut i, a1) = (rowstart[y], rowstart[y + 1]);
        let (mut j, b1) = (a1, rowstart[y + 2]);
        while i < a1 && j < b1 {
            if xs[i] <= xe[j] && xs[j] <= xe[i] {
                let ri = find(&mut parent, i);
                let rj = find(&mut parent, j);
                if ri != rj { parent[ri.max(rj)] = ri.min(rj); }
            }
            if xe[i] < xe[j] { i += 1; } else { j += 1; }
        }
    }
    let lab: Vec<usize> = (0..n).map(|i| find(&mut parent, i)).collect();
    let mut idx: BTreeMap<usize, usize> = BTreeMap::new();
    for &l in &lab { idx.entry(l).or_insert(0); }
    for (k, v) in idx.values_mut().enumerate() { *v = k; }
    let kk = idx.len();
    let mut tot = vec![0f64; kk];
    let mut cnt = vec![0f64; kk];
    let mut runs: Vec<Vec<usize>> = vec![Vec::new(); kk];
    let mut rowcum = vec![0f64; h * (w + 1)];
    for y in 0..h {
        for x in 0..w { rowcum[y * (w + 1) + x + 1] = rowcum[y * (w + 1) + x] + prob[y * w + x] as f64; }
    }
    for i in 0..n {
        let q = idx[&lab[i]];
        runs[q].push(i);
        tot[q] += rowcum[ys[i] * (w + 1) + xe[i]] - rowcum[ys[i] * (w + 1) + xs[i]];
        cnt[q] += (xe[i] - xs[i]) as f64;
    }
    let mut order: Vec<usize> = (0..kk).collect();
    order.sort_by(|&a, &b| fcmp(cnt[b], cnt[a]));   // stable: ties keep root order
    let mut out = Vec::new();
    for &q in order.iter().take(1000) {
        if cnt[q] < 4.0 { continue; }
        let score = tot[q] / cnt[q];
        if score < c.box_thresh { continue; }
        let mut pts = Vec::with_capacity(runs[q].len() * 4);
        for &r in &runs[q] {
            let (y, a, b) = (ys[r] as f64, xs[r] as f64, xe[r] as f64);
            pts.push([a, y]); pts.push([b, y]); pts.push([a, y + 1.0]); pts.push([b, y + 1.0]);
        }
        let (ctr, mut a, mut b, mut u) = min_area_rect(&pts);
        if b < c.min_size { continue; }
        let dist = a * b * c.unclip / (2.0 * (a + b));
        a += 2.0 * dist;
        b += 2.0 * dist;
        if b < c.min_size + 2.0 { continue; }
        if u[1].abs() > u[0].abs() && a < 1.5 * b {
            u = [u[1], -u[0]];
            std::mem::swap(&mut a, &mut b);
            if u[0] < 0.0 { u = [-u[0], -u[1]]; }
        }
        let mut v = [-u[1], u[0]];
        let level = u[0].abs() >= u[1].abs();
        if if level { v[1] < 0.0 } else { v[0] > 0.0 } { v = [-v[0], -v[1]]; }
        let tl = [ctr[0] - u[0] * a / 2.0 - v[0] * b / 2.0, ctr[1] - u[1] * a / 2.0 - v[1] * b / 2.0];
        let q4 = [tl, [tl[0] + u[0] * a, tl[1] + u[1] * a], [tl[0] + u[0] * a + v[0] * b, tl[1] + u[1] * a + v[1] * b],
                  [tl[0] + v[0] * b, tl[1] + v[1] * b]];
        out.push(DetBox { q: q4, score });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fcmp_sorts_nan_without_panic() {
        let mut v = vec![3.0, f64::NAN, -1.0, 0.0, f64::NAN, -0.0, 2.5];
        v.sort_by(|a, b| fcmp(*a, *b));
        assert_eq!(&v[..5], &[-1.0, 0.0, -0.0, 2.5, 3.0]);   // 0.0 and -0.0 are equal: the stable order stays
        assert!(v[5].is_nan() && v[6].is_nan());
        let mut p = vec![[1.0, f64::NAN], [0.0, 1.0], [f64::NAN, 0.0], [0.0, 0.0]];
        p.sort_by(|a, b| fcmp2(*a, *b));
        assert_eq!(p[0], [0.0, 0.0]);
    }

    #[test]
    fn hull_and_boxes_survive_nan() {
        let h = hull(vec![[0.0, 0.0], [4.0, 0.0], [f64::NAN, 1.0], [4.0, 2.0], [0.0, 2.0], [2.0, f64::INFINITY]]);
        assert_eq!(h.len(), 4);
        // a probability map with NaN values next to a text block
        let (w, hh) = (40usize, 20usize);
        let mut prob = vec![0f32; w * hh];
        for y in 5..12 { for x in 5..30 { prob[y * w + x] = 0.9; } }
        for y in 4..13 { prob[y * w + 4] = f32::NAN; prob[y * w + 30] = f32::NAN; }
        prob[0] = f32::NAN;
        let boxes = db_boxes(&prob, w, hh, &Cfg::default());
        assert!(boxes.len() <= 1);
        let all_nan = vec![f32::NAN; w * hh];
        let _ = db_boxes(&all_nan, w, hh, &Cfg::default());
    }
}
