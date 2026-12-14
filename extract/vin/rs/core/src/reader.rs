//! The reader: one photo in, the identifier and the contract fields out (PIPELINE.md).
use crate::backend::{self, Kind, Net, Shape};
use crate::cfg::Cfg;
use crate::det::{db_boxes, fcmp, fcmp2, DetBox, Quad};
use crate::img::{self, autocontrast, clahe, grey_to_rgb, pyround, quad_sample, resize, to_grey, to_input, Img, P2};
use crate::rules::{self, Cand, Ch, Line, Opts};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::path::Path;
#[cfg(not(target_arch = "wasm32"))]
use std::time::Instant;

/// wasm32-unknown-unknown has no clock in std: the browser's `performance.now()` (in a page or a
/// worker), else `Date.now()`.
#[cfg(target_arch = "wasm32")]
#[derive(Clone, Copy)]
struct Instant(f64);
#[cfg(target_arch = "wasm32")]
impl Instant {
    fn now() -> Self { Instant(now_ms()) }
    fn elapsed(&self) -> std::time::Duration { std::time::Duration::from_secs_f64((now_ms() - self.0).max(0.0) / 1000.0) }
}
#[cfg(target_arch = "wasm32")]
fn now_ms() -> f64 {
    use js_sys::{Function, JsString, Object, Reflect};
    thread_local! {
        static PERF: Option<(Object, Function)> = {
            let p = Reflect::get(&js_sys::global(), &JsString::from("performance")).ok().filter(|p| p.is_object());
            p.and_then(|p| {
                let f = Reflect::get(&p, &JsString::from("now")).ok().filter(|f| f.is_function())?;
                Some((Object::from(p), Function::from(f)))
            })
        };
    }
    PERF.with(|p| p.as_ref().and_then(|(o, f)| f.call0(o).ok()).and_then(|v| v.as_f64())).unwrap_or_else(js_sys::Date::now)
}

struct Rec { net: Box<dyn Net>, classes: Vec<char> }

/// Work done for one photo (for profiling; not part of the answer's decision).
#[derive(Clone, Debug, Default)]
pub struct Stats { pub det_ms: f64, pub rec_ms: f64, pub rec_fast_ms: f64, pub det_runs: usize, pub strips: usize, pub rec_cols: usize, pub decode_ms: f64,
                   pub det_px: usize, pub det2_px: usize, pub fast_cols: usize }

impl Stats {
    /// The work done so far in units of one pixel of the first detector's input; the weights of
    /// the second detector's pixels and of the recognisers' strip columns are Cfg.work_w
    /// ("det2,main,fast"; fitted to CPU times, docs/RESULTS.md). Counts only, so the same photo always
    /// gives the same work and the same answer.
    pub fn work(&self, w: [f64; 3]) -> f64 {
        self.det_px as f64 + w[0] * self.det2_px as f64 + w[1] * (self.rec_cols - self.fast_cols) as f64 + w[2] * self.fast_cols as f64
    }
}

pub struct Reader {
    pub c: Cfg,
    pub kind: Kind,
    o: Opts,
    det: Box<dyn Net>,
    det2: Option<Box<dyn Net>>,
    rec: Rec,
    fast: Option<Rec>,
    rec2: Option<Rec>,
    pass2_tiny: bool,   // this photo's second pass uses det (the work guard chose it)
    view2_on: bool,     // the second view runs: its first pass uses det2
    deadline_work: f64, // work guard from the invocation's deadline (set_deadline_ms); 0 = none
    pub st: Stats,
}

#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub text: String,
    pub kind: String,
    pub confidence: f64,
    pub candidates: Vec<String>,
    pub checksum_ok: Option<bool>,
    pub orientation: i32,
    pub status: String,
    pub reason: String,
    pub method: String,
    pub qbox: Option<Quad>,
    pub items: Vec<(String, f64, Quad)>,
    pub w: usize,
    pub h: usize,
    pub decode_s: f64,
    pub ocr_s: f64,
}

struct ReadRes { text: String, score: f64, chars: Vec<Ch> }

fn r1(v: f64) -> f64 { pyround(v * 10.0) / 10.0 }

/// Greedy CTC over probabilities [T x C] of one strip: best class per step, repeats merged, blanks
/// dropped; a character keeps its best step's probability, its 3 next classes there, and its
/// position (share of the strip width; `frac` = padded width / strip width).
fn ctc_decode(p: &[f32], tt: usize, cc: usize, classes: &[char], frac: f64) -> ReadRes {
    let alts = |row: &[f32], best: usize| -> ([char; 3], [f32; 3]) {
        let mut top: [Option<usize>; 3] = [None; 3];
        for j in 1..cc {
            if j == best { continue; }
            for s in 0..3 {
                if top[s].is_none() || row[j] > row[top[s].unwrap()] {
                    for u in (s + 1..3).rev() { top[u] = top[u - 1]; }
                    top[s] = Some(j);
                    break;
                }
            }
        }
        let mut ac = [' '; 3];
        let mut ap = [0f32; 3];
        for s in 0..3 { if let Some(j) = top[s] { ac[s] = classes[j]; ap[s] = row[j]; } }
        (ac, ap)
    };
    let mut chars: Vec<Ch> = Vec::new();
    let mut prev = 0usize;
    for t in 0..tt {
        let row = &p[t * cc..(t + 1) * cc];
        let mut best = 0;
        for j in 1..cc { if row[j] > row[best] { best = j; } }
        let bp = row[best] as f64;
        if best != 0 && best != prev {
            let (ac, ap) = alts(row, best);
            chars.push(Ch { c: classes[best], p: bp, x: (t as f64 + 0.5) / tt as f64 * frac, ac, ap });
        } else if best != 0 && best == prev && bp > chars.last().unwrap().p {
            let (ac, ap) = alts(row, best);
            let l = chars.last_mut().unwrap();
            l.p = bp; l.ac = ac; l.ap = ap;
        }
        prev = best;
    }
    let text: String = chars.iter().map(|c| c.c).collect();
    let score = if chars.is_empty() { 0.0 } else { chars.iter().map(|c| c.p).sum::<f64>() / chars.len() as f64 };
    ReadRes { text, score, chars }
}

/// Intersection over union of two axis-aligned boxes [x0, y0, x1, y1].
fn iou(a: &[f64; 4], b: &[f64; 4]) -> f64 {
    let iw = (a[2].min(b[2]) - a[0].max(b[0])).max(0.0);
    let ih = (a[3].min(b[3]) - a[1].max(b[1])).max(0.0);
    let i = iw * ih;
    let u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i;
    if u > 0.0 { i / u } else { 0.0 }
}

/// The CPUs this process may run on (Linux: Cpus_allowed_list). Lambda shows 2 vCPUs from 1,770 MB
/// with no CPU quota inside the guest; std's available_parallelism would also divide a container's
/// CPU quota (the stand-in's --cpus 1.7 at 3,008 MB gives 1), which Lambda does not do.
fn visible_cpus() -> usize {
    if let Ok(s) = std::fs::read_to_string("/proc/self/status") {
        if let Some(l) = s.lines().find(|l| l.starts_with("Cpus_allowed_list:")) {
            let n: usize = l["Cpus_allowed_list:".len()..].trim().split(',').filter(|p| !p.is_empty()).map(|p| {
                match p.split_once('-') {
                    Some((a, b)) => b.trim().parse::<usize>().unwrap_or(0).saturating_sub(a.trim().parse::<usize>().unwrap_or(0)) + 1,
                    None => 1,
                }
            }).sum();
            if n > 0 { return n; }
        }
    }
    std::thread::available_parallelism().map(|n| n.get()).unwrap_or(1)
}

impl Reader {
    pub fn new(c: Cfg, models: &Path, kind: Kind) -> Result<Reader, String> {
        // workers: independent runs at once (detector bands, recogniser batches), one ONNX Runtime
        // session each, 1 intra-op thread each unless `intra` says otherwise
        // Lambda gives MemorySize/1769 CPUs of time: the workers follow that quota (rounded with
        // worker_round), not the visible cores, which Lambda shows from 1,770 MB (2 cores with only
        // 1.16 CPUs of time at 2,048 MB); at most the visible cores and max_workers
        let cap = visible_cpus().min(c.max_workers.max(1));
        let workers = if c.threads > 0 { c.threads } else if c.mb > 0 {
            ((c.mb as f64 / 1769.0 + c.worker_round).floor() as usize).clamp(1, cap)
        } else { cap };
        let threads = c.intra.max(1);
        // ".ort" for a minimal ONNX Runtime build (ORT-format models), else ".onnx"
        let ext = std::env::var("VIN_MODEL_EXT").unwrap_or_else(|_| "onnx".into());
        let m = |tag: &str| models.join(format!("{tag}.{ext}"));
        // `par_models`: the models that get one session per worker (each session holds its own
        // copy of the weights); the others run one job at a time
        let wk = |tag: &str| if c.par_models.split(',').any(|p| p.trim() == tag || p.trim() == "all") { workers } else { 1 };
        let (w_det, w_det2, w_rec, w_fast) = (wk("det"), wk("det2"), wk("rec"), wk("fast"));
        let load_rec = |tag: &str, w: usize| -> Result<Rec, String> {
            Ok(Rec { net: backend::load(kind, &m(tag), threads, w)?, classes: backend::load_classes(&m(tag))? })
        };
        let det = backend::load(kind, &m(&c.det), threads, w_det)?;
        let det2 = if !c.det2.is_empty() && c.det2 != c.det { Some(backend::load(kind, &m(&c.det2), threads, w_det2)?) } else { None };
        let rec = load_rec(&c.rec, w_rec)?;
        let fast = if c.rec_fast.is_empty() { None } else { Some(load_rec(&c.rec_fast, w_fast)?) };
        // the second reader reads one line at a time: one session
        let rec2 = if c.rec2.is_empty() { None } else {
            Some(Rec { net: backend::load(kind, &m(&c.rec2), threads, 1)?, classes: backend::load_classes(&m(&c.rec2))? })
        };
        let mut r = Reader::from_nets(c, kind, det, det2, (rec.net, rec.classes), fast.map(|f| (f.net, f.classes)));
        r.rec2 = rec2;
        Ok(r)
    }

    /// The second recogniser (Cfg.rec2) for a reader made with from_nets.
    pub fn set_rec2(&mut self, net: Box<dyn Net>, classes: Vec<char>) { self.rec2 = Some(Rec { net, classes }); }

    /// A reader on networks made elsewhere (the browser: onnxruntime-web sessions behind `Net`).
    /// det2 is used when Cfg.det2 names a detector other than Cfg.det; fast when Cfg.rec_fast is set.
    #[allow(clippy::type_complexity)]
    pub fn from_nets(c: Cfg, kind: Kind, det: Box<dyn Net>, det2: Option<Box<dyn Net>>, rec: (Box<dyn Net>, Vec<char>),
                     fast: Option<(Box<dyn Net>, Vec<char>)>) -> Reader {
        let rec = Rec { net: rec.0, classes: rec.1 };
        let fast = fast.map(|f| Rec { net: f.0, classes: f.1 });
        let o = Opts {
            hin_inside: c.hin_inside, hin_prefix: c.hin_prefix, vin_windows: c.vin_windows, joined_needs_check: c.joined_needs_check,
            ok_policy: c.ok_policy.clone(), ok_min_char: c.ok_min_char, vin_decode: c.vin_decode, alt_repair: c.alt_repair, alt_min: c.alt_min,
            more_labels: c.more_labels, serial_prefix: c.serial_prefix, vin_window_max: c.vin_window_max,
            short_serial: c.short_serial, maker_fill: c.maker_fill, shape_ok_min_h: c.shape_ok_min_h,
            hin_maker_digits: c.hin_maker_digits, pos10_rule: c.pos10_rule,
        };
        Reader { c, kind, o, det, det2, rec, fast, rec2: None, pass2_tiny: false, view2_on: false, deadline_work: 0.0, st: Stats::default() }
    }

    pub fn backend_name(&self) -> String { format!("vinread-rs {} {}+{}", self.kind.name(), self.c.det, self.c.rec) }

    /// The passes' detector: det, or with `enhance` det2 on a CLAHE copy (pass2_clahe).
    async fn detect(&mut self, im: &Img, enhance: bool) -> Result<Vec<DetBox>, String> {
        let side = if enhance && self.c.det2_side > 0 { self.c.det2_side } else { self.c.det_side };
        let cl = enhance && self.c.pass2_clahe;
        // the second view's first pass uses det2 too (no CLAHE)
        let use2 = (enhance && !self.pass2_tiny) || (!enhance && self.view2_on);
        self.detect_with(im, use2, cl, side, true).await
    }

    /// The detector on a copy whose long side is `side` (`capped`: within det_upscale and
    /// det_upscale_max); `use2`: det2 instead of det; `cl`: on a CLAHE copy.
    async fn detect_with(&mut self, im: &Img, use2: bool, cl: bool, side: usize, capped: bool) -> Result<Vec<DetBox>, String> {
        let c = &self.c;
        let enhance = use2;
        let mut s = side as f64 / im.w.max(im.h) as f64;
        if capped && s > 1.0 && !c.det_upscale { s = 1.0; }
        if capped && s > 1.0 && c.det_upscale_max > 0.0 { s = s.min(c.det_upscale_max); }
        let w = 32usize.max((pyround(im.w as f64 * s / 32.0) * 32.0) as usize);
        let h = 32usize.max((pyround(im.h as f64 * s / 32.0) * 32.0) as usize);
        let mut small = resize(im, w, h);
        if cl { small = grey_to_rgb(&clahe(&to_grey(&small), c.clahe_clip, c.clahe_tiles)); }
        let mut prob = vec![0f32; w * h];
        // bands of at most det_band x det_band_w pixels (wider inputs: fewer rows) bound the memory
        let rows = if c.det_band_w > 0 && w > c.det_band_w { (c.det_band * c.det_band_w / w / 32 * 32).max(64) } else { c.det_band };
        let band = if c.det_band > 0 && h > rows + 2 * c.det_overlap { rows } else { h };
        let ov = if band < h { c.det_overlap } else { 0 };
        let net: &mut Box<dyn Net> = if enhance && self.det2.is_some() { self.det2.as_mut().unwrap() } else { &mut self.det };
        // the bands, `workers` at a time (one at a time keeps the memory of one band)
        let starts: Vec<usize> = (0..h).step_by(band).collect();
        for grp in starts.chunks(net.workers().max(1)) {
            let rows = |y0: usize| (y0.saturating_sub(ov), h.min(y0 + band + ov));
            let jobs: Vec<(Shape, Vec<f32>)> = grp.iter().map(|&y0| {
                let (a, b) = rows(y0);
                ([1, 3, b - a, w], img::to_input_rows(&small, a, b))
            }).collect();
            let t0 = Instant::now();
            let outs = net.run_many(jobs).await?;
            self.st.det_ms += t0.elapsed().as_secs_f64() * 1000.0;
            for (&y0, (_, p)) in grp.iter().zip(outs) {
                let a = rows(y0).0;
                let keep1 = h.min(y0 + band);
                prob[y0 * w..keep1 * w].copy_from_slice(&p[(y0 - a) * w..(keep1 - a) * w]);
            }
        }
        drop(small);
        self.st.det_runs += 1;
        if enhance && self.det2.is_some() { self.st.det2_px += w * h; } else { self.st.det_px += w * h; }
        let mut boxes = db_boxes(&prob, w, h, &self.c);
        let (fx, fy) = (im.w as f64 / w as f64, im.h as f64 / h as f64);
        for b in boxes.iter_mut() {
            for q in b.q.iter_mut() { q[0] = (q[0] * fx).clamp(0.0, im.w as f64); q[1] = (q[1] * fy).clamp(0.0, im.h as f64); }
        }
        boxes.truncate(self.c.max_boxes);
        Ok(boxes)
    }

    fn cut(&self, im: &Img, q: &Quad, margin: f64) -> Img { Reader::cut_strip(&self.c, im, q, margin) }

    /// Strips for many quads; with several workers (native builds) cut on that many threads.
    fn cut_many(&self, im: &Img, qs: &[Quad]) -> Vec<Img> {
        let wk = self.det.workers();
        #[cfg(not(target_arch = "wasm32"))]
        if wk > 1 && qs.len() >= 2 * wk {
            let c = &self.c;
            let per = qs.len().div_ceil(wk);
            return std::thread::scope(|sc| {
                let hs: Vec<_> = qs.chunks(per).map(|part| sc.spawn(move || part.iter().map(|q| Reader::cut_strip(c, im, q, 0.0)).collect::<Vec<_>>())).collect();
                hs.into_iter().flat_map(|h| h.join().unwrap()).collect()
            });
        }
        let _ = wk;
        qs.iter().map(|q| self.cut(im, q, 0.0)).collect()
    }

    /// A strip cut along a box (PIPELINE.md step 4), `margin` x its height wider on each side.
    fn cut_strip(c: &Cfg, im: &Img, q: &Quad, margin: f64) -> Img {
        let (mut tl, mut tr, mut br, mut bl) = (q[0], q[1], q[2], q[3]);
        let end = margin + c.cut_pad;
        if margin > 0.0 || end > 0.0 {
            let along = [tr[0] - tl[0], tr[1] - tl[1]];
            let down = [bl[0] - tl[0], bl[1] - tl[1]];
            let hh = down[0].hypot(down[1]);
            let la = along[0].hypot(along[1]);
            let d = [down[0] / hh.max(1e-6) * hh * margin, down[1] / hh.max(1e-6) * hh * margin];
            let a = [along[0] / la.max(1e-6) * hh * end, along[1] / la.max(1e-6) * hh * end];
            tl = [tl[0] - d[0] - a[0], tl[1] - d[1] - a[1]];
            tr = [tr[0] - d[0] + a[0], tr[1] - d[1] + a[1]];
            br = [br[0] + d[0] + a[0], br[1] + d[1] + a[1]];
            bl = [bl[0] + d[0] - a[0], bl[1] + d[1] - a[1]];
        }
        let bw = ((tr[0] - tl[0]).hypot(tr[1] - tl[1]) + (br[0] - bl[0]).hypot(br[1] - bl[1])) / 2.0;
        let bh = ((bl[0] - tl[0]).hypot(bl[1] - tl[1]) + (br[0] - tr[0]).hypot(br[1] - tr[1])) / 2.0;
        let hh = c.rec_h;
        let ww = (c.rec_max_w as f64).min(8f64.max(pyround(hh as f64 * bw / bh.max(1.0)))) as usize;
        if bh > 1.5 * hh as f64 {
            let nat = quad_sample(im, 1usize.max(pyround(bw) as usize), 1usize.max(pyround(bh) as usize), tl, bl, br, tr);
            return resize(&nat, ww, hh);
        }
        if bh < c.cubic_below { return img::quad_sample_cubic(im, ww, hh, tl, bl, br, tr); }
        quad_sample(im, ww, hh, tl, bl, br, tr)
    }

    /// The identifier-line recognisers trained in this repo (train/, models/vinrec-*.onnx): grey input
    /// [1, 1, 48, W] (W from 16 to 512, padded to a multiple of 32 by repeating the last column),
    /// logits [1, T, 38] over CTC blank + `0-9 A-Z -` (models/README.md, train/README.md).
    /// A model exported with a dynamic batch dimension (name with "-dyn") reads up to `rec_batch`
    /// strips of similar width in one run; the others read one strip a run.
    async fn recognise_vinrec(&mut self, strips: &[&Img], fast: bool) -> Result<Vec<ReadRes>, String> {
        let name = if fast { &self.c.rec_fast } else { &self.c.rec };
        let batch = if name.contains("-dyn") { self.c.rec_batch.max(1) } else { 1 };
        let rec = if fast { self.fast.as_mut().unwrap() } else { &mut self.rec };
        let greys: Vec<(Img, usize)> = strips.iter().map(|s| {
            let g = to_grey(s);
            let w = s.w.clamp(16, 512);
            (if w != s.w { resize(&g, w, 48) } else { g }, w)
        }).collect();
        let mut order: Vec<usize> = (0..strips.len()).collect();
        order.sort_by_key(|&i| greys[i].1);
        let mut out: Vec<Option<ReadRes>> = (0..strips.len()).map(|_| None).collect();
        for idx in order.chunks(batch) {
            let wp = idx.iter().map(|&i| greys[i].1).max().unwrap().div_ceil(32) * 32;
            let n = idx.len();
            let mut x = vec![0f32; n * 48 * wp];
            for (k, &i) in idx.iter().enumerate() {
                let (g, w) = (&greys[i].0, greys[i].1);
                for y in 0..48 {
                    let dst = (k * 48 + y) * wp;
                    for xx in 0..wp { x[dst + xx] = g.px[y * w + xx.min(w - 1)] as f32 / 127.5 - 1.0; }
                }
            }
            let t0 = Instant::now();
            let (sh, mut p) = rec.net.run([n, 1, 48, wp], x).await?;
            let dt = t0.elapsed().as_secs_f64() * 1000.0;
            self.st.rec_ms += dt;
            if fast { self.st.rec_fast_ms += dt; }
            self.st.strips += n;
            self.st.rec_cols += n * wp;
            let (tt, cc) = (sh[1], sh[2]);
            for t in 0..n * tt {  // softmax per time step
                let row = &mut p[t * cc..(t + 1) * cc];
                let m = row.iter().cloned().fold(f32::MIN, f32::max);
                let mut sum = 0f32;
                for v in row.iter_mut() { *v = (*v - m).exp(); sum += *v; }
                for v in row.iter_mut() { *v /= sum; }
            }
            for (k, &i) in idx.iter().enumerate() {
                let frac = wp as f64 / strips[i].w as f64;
                out[i] = Some(ctc_decode(&p[k * tt * cc..(k + 1) * tt * cc], tt, cc, &rec.classes, frac));
            }
        }
        Ok(out.into_iter().map(|r| r.unwrap()).collect())
    }

    async fn recognise(&mut self, strips: &[&Img], fast: bool) -> Result<Vec<ReadRes>, String> {
        let gray = if fast { self.fast.as_ref().unwrap().classes.len() == 38 } else { self.rec.classes.len() == 38 };
        if gray { return self.recognise_vinrec(strips, fast).await; }
        let (rh, batch, cols_max) = (self.c.rec_h, self.c.rec_batch, self.c.rec_cols_max);
        let rec = if fast { self.fast.as_mut().unwrap() } else { &mut self.rec };
        let mut out: Vec<Option<ReadRes>> = (0..strips.len()).map(|_| None).collect();
        let mut order: Vec<usize> = (0..strips.len()).collect();
        order.sort_by_key(|&i| strips[i].w);
        // the batches (strips of similar width), then run 2 x workers batches at a time
        let mut batches: Vec<(Vec<usize>, usize)> = Vec::new();
        let mut g0 = 0;
        while g0 < order.len() {
            let mut idx: Vec<usize> = Vec::new();
            let mut wmax = 0usize;
            let mut g = g0;
            while g < order.len() && idx.len() < batch {
                let w2 = (wmax.max(strips[order[g]].w) + 7) / 8 * 8;
                if !idx.is_empty() && cols_max > 0 && w2 * (idx.len() + 1) > cols_max { break; }
                idx.push(order[g]);
                wmax = wmax.max(strips[order[g]].w);
                g += 1;
            }
            g0 += idx.len();
            batches.push((idx, (wmax + 7) / 8 * 8));
        }
        let wk = rec.net.workers().max(1);
        let group = if wk > 1 { 2 * wk } else { 1 };
        for grp in batches.chunks(group) {
            let jobs: Vec<(Shape, Vec<f32>)> = grp.iter().map(|(idx, ww)| {
                let (n, ww) = (idx.len(), *ww);
                let mut x = vec![0f32; n * 3 * rh * ww];
                for (k, &i) in idx.iter().enumerate() {
                    let a = to_input(strips[i]);
                    let sw = strips[i].w;
                    for ch in 0..3 {
                        for y in 0..rh {
                            let dst = ((k * 3 + ch) * rh + y) * ww;
                            x[dst..dst + sw].copy_from_slice(&a[(ch * rh + y) * sw..(ch * rh + y) * sw + sw]);
                        }
                    }
                }
                ([n, 3, rh, ww], x)
            }).collect();
            let t0 = Instant::now();
            let outs = rec.net.run_many(jobs).await?;
            let dt = t0.elapsed().as_secs_f64() * 1000.0;
            self.st.rec_ms += dt;
            if fast { self.st.rec_fast_ms += dt; }
            for ((idx, ww), (sh, p)) in grp.iter().zip(outs) {
                let n = idx.len();
                self.st.strips += n;
                self.st.rec_cols += n * ww;
                if fast { self.st.fast_cols += n * ww; }
                let (tt, cc) = (sh[1], sh[2]);
                for (k, &i) in idx.iter().enumerate() {
                    let frac = *ww as f64 / strips[i].w as f64;
                    out[i] = Some(ctc_decode(&p[k * tt * cc..(k + 1) * tt * cc], tt, cc, &rec.classes, frac));
                }
            }
        }
        Ok(out.into_iter().map(|r| r.unwrap()).collect())
    }

    /// Boxes to read in a pass with a column budget: identifier-shaped first (3 to 40 times
    /// longer than high), tallest first, then the others, while the budget lasts.
    fn pick_boxes(&self, boxes: &[DetBox], budget: usize) -> Vec<usize> {
        let c = &self.c;
        let mut ks: Vec<(usize, bool, f64, usize)> = boxes.iter().enumerate().map(|(n, b)| {
            let q = &b.q;
            let bw = (q[1][0] - q[0][0]).hypot(q[1][1] - q[0][1]);
            let bh = (q[3][0] - q[0][0]).hypot(q[3][1] - q[0][1]);
            let asp = bw / bh.max(1.0);
            let upright = (q[1][1] - q[0][1]).abs() > (q[1][0] - q[0][0]).abs();
            let cols = (c.rec_max_w as f64).min(8f64.max(pyround(c.rec_h as f64 * asp))) as usize * if upright && c.vertical_both { 2 } else { 1 };
            (n, (3.0..=40.0).contains(&asp), bh, cols)
        }).collect();
        ks.sort_by(|a, b| if a.1 != b.1 { b.1.cmp(&a.1) } else { fcmp(b.2, a.2) });
        let mut out = Vec::new();
        let mut used = 0;
        for k in ks {
            if budget > 0 && used + k.3 > budget { continue; }
            used += k.3;
            out.push(k.0);
        }
        out.sort();
        out
    }

    async fn read_lines(&mut self, im: &Img, boxes_all: &[DetBox], contrast: bool) -> Result<Vec<Line>, String> {
        let budget = if contrast { self.c.rec_budget2 } else { self.c.rec_budget };
        let mut boxes: Vec<&DetBox> = Vec::new();
        for n in self.pick_boxes(boxes_all, budget) {
            let q = &boxes_all[n].q;
            let asp = (q[1][0] - q[0][0]).hypot(q[1][1] - q[0][1]) / 1f64.max((q[3][0] - q[0][0]).hypot(q[3][1] - q[0][1]));
            if contrast && asp < self.c.pass2_min_aspect { continue; }
            boxes.push(&boxes_all[n]);
        }
        struct Job { n: usize, q: Quad, turn: i32 }
        let mut jobs: Vec<Job> = Vec::new();
        for (n, b) in boxes.iter().enumerate() {
            let q = b.q;
            let fl = [q[2], q[3], q[0], q[1]];
            if (q[1][1] - q[0][1]).abs() > (q[1][0] - q[0][0]).abs() {
                jobs.push(Job { n, q, turn: 270 });
                if self.c.vertical_both { jobs.push(Job { n, q: fl, turn: 90 }); }
            } else {
                jobs.push(Job { n, q, turn: 0 });
            }
        }
        let qs: Vec<Quad> = jobs.iter().map(|j| j.q).collect();
        let mut strips = self.cut_many(im, &qs);
        if contrast { for s in strips.iter_mut() { *s = grey_to_rgb(&autocontrast(&to_grey(s))); } }
        let refs: Vec<&Img> = strips.iter().collect();
        let mut res: Vec<ReadRes>;
        if self.fast.is_some() && !strips.is_empty() {
            res = self.recognise(&refs, true).await?;
            let mut bestj: BTreeMap<usize, usize> = BTreeMap::new();
            for (i, j) in jobs.iter().enumerate() {
                let better = match bestj.get(&j.n) {
                    None => true,
                    Some(&k) => res[i].score * res[i].text.len() as f64 > res[k].score * res[k].text.len() as f64,
                };
                if better { bestj.insert(j.n, i); }
            }
            let mut again: Vec<usize> = Vec::new();
            for &i in bestj.values() {
                let a = rules::alnum(&res[i].text);
                if a.len() >= self.c.fast_min && rules::has_digit(&a) { again.push(i); }
                // a label line ("SERIAL NO") misread by the fast reader is read again too
                else if self.c.label_reread && !rules::has_digit(&a) && (5..=14).contains(&a.len())
                    && LABEL_WORDS.iter().any(|w| edits(&a, w) <= 2) { again.push(i); }
            }
            again.sort();
            if self.c.main_budget > 0 {
                // identifier-like readings first (8-20 letters and digits with at least 3 digits,
                // nearest to 17 characters), then the rest, while the column budget lasts
                let key = |i: usize| {
                    let a = rules::alnum(&res[i].text);
                    let d = a.chars().filter(|c| c.is_ascii_digit()).count();
                    let idlike = (8..=20).contains(&a.len()) && d >= 3;
                    (!idlike, (a.len() as i64 - 17).abs())
                };
                again.sort_by_key(|&i| key(i));
                let mut kept = Vec::new();
                let mut used = 0;
                for i in again { if used + strips[i].w <= self.c.main_budget { used += strips[i].w; kept.push(i); } }
                kept.sort();
                again = kept;
            }
            let sub: Vec<&Img> = again.iter().map(|&i| &strips[i]).collect();
            let res2 = if sub.is_empty() { vec![] } else { self.recognise(&sub, false).await? };
            for (k, r2) in again.iter().zip(res2) {
                for j in 0..jobs.len() {
                    if jobs[j].n == jobs[*k].n && j != *k { res[j] = ReadRes { text: String::new(), score: 0.0, chars: vec![] }; }
                }
                res[*k] = r2;
            }
        } else if !strips.is_empty() {
            res = self.recognise(&refs, false).await?;
        } else {
            res = vec![];
        }
        let mut best: BTreeMap<usize, usize> = BTreeMap::new();
        let mut first_order = Vec::new();
        for (i, j) in jobs.iter().enumerate() {
            match best.get(&j.n) {
                None => { best.insert(j.n, i); first_order.push(j.n); }
                Some(&k) => {
                    if res[i].score * res[i].text.len() as f64 > res[k].score * res[k].text.len() as f64 { best.insert(j.n, i); }
                }
            }
        }
        let mut out = Vec::new();
        for n in first_order {
            let i = best[&n];
            if res[i].text.trim_matches(' ').is_empty() { continue; }
            let mut q = jobs[i].q;
            for p in q.iter_mut() { p[0] = r1(p[0]); p[1] = r1(p[1]); }
            out.push(Line { qbox: q, text: res[i].text.clone(), score: res[i].score, chars: res[i].chars.clone(), turn: jobs[i].turn });
        }
        out.sort_by(|a, b| {
            let (ba, bb) = (rules::bounds(&a.qbox), rules::bounds(&b.qbox));
            fcmp2([ba[1], ba[0]], [bb[1], bb[0]])
        });
        Ok(out)
    }

    async fn strip_check(&mut self, im: &Img, cd: &mut Cand, lines: &[Line]) -> Result<(), String> {
        let q = lines[cd.line].qbox;
        let mut found: Vec<(String, f64)> = Vec::new();
        for contrast in [false, true] {
            let mut s = self.cut(im, &q, 0.15);
            if contrast { s = grey_to_rgb(&autocontrast(&to_grey(&s))); }
            let r = self.recognise(&[&s], false).await?.remove(0);
            found = rules::shaped_ids(&r.text, 0, &self.o).into_iter().filter(|f| f.kind == "vin").map(|f| (f.ident, r.score)).collect();
            if !found.is_empty() { break; }
        }
        if found.is_empty() { return Ok(()); }
        let valid: Vec<&(String, f64)> = found.iter()
            .filter(|f| rules::check_digit_ok(&f.0) && rules::CHECK_DIGIT_REGIONS.contains(f.0.chars().next().unwrap())).collect();
        let same: Vec<&(String, f64)> = found.iter().filter(|f| f.0 == cd.text).collect();
        if !valid.is_empty() {
            let mut b = valid[0];
            for v in &valid[1..] { if v.1 > b.1 { b = v; } }   // first of the highest, as std::max_element
            cd.text = b.0.clone();
            cd.score = b.1;
            cd.raw = cd.text.clone();
            cd.method += ", strip re-read";
            rules::judge(cd, &self.o);
        } else if !same.is_empty() {
            cd.score = cd.score.max(same[0].1);
            cd.method += ", strip agrees";
            rules::judge(cd, &self.o);
        } else {
            cd.other_reading = found[0].0.clone();
            cd.status = "review".into();
            cd.reason = format!("two readings of the same line disagree: {} and {}", cd.text, found[0].0);
        }
        Ok(())
    }

    /// Read strips with the second recogniser (Cfg.rec2).
    async fn recognise2(&mut self, strips: &[&Img]) -> Result<Vec<ReadRes>, String> {
        let Some(r2) = self.rec2.as_mut() else { return Ok(vec![]) };
        std::mem::swap(&mut self.rec, r2);
        let out = self.recognise(strips, false).await;
        std::mem::swap(&mut self.rec, self.rec2.as_mut().unwrap());
        out
    }

    /// The rules' choice when line `li` reads `r` instead (None: no candidate).
    fn choice_with(&self, lines: &[Line], li: usize, r: &ReadRes) -> Option<Cand> {
        if r.text.trim().is_empty() { return None; }
        let mut l2 = lines.to_vec();
        l2[li].text = r.text.clone();
        l2[li].score = r.score;
        l2[li].chars = r.chars.clone();
        let mut cs = rules::find_candidates(&l2, &self.o);
        let ci = rules::choose(&mut cs, &self.o)?;
        Some(cs.swap_remove(ci))
    }

    /// Second reader on the chosen line (`rec2_vote`): "check": rec2's reading (as is and
    /// contrast-stretched) replaces a 17-character VIN whose check digit fails when it gives a VIN
    /// with a valid mandatory check digit; "vote": also when rec2 and the main reader on the
    /// contrast-stretched strip agree on an answer that differs from the first reading (review).
    async fn second_reader(&mut self, im: &Img, lines: &[Line], cd: &Cand) -> Result<Option<Cand>, String> {
        let q = lines[cd.line].qbox;
        let s = self.cut(im, &q, 0.0);
        let sc = grey_to_rgb(&autocontrast(&to_grey(&s)));
        let r2 = self.recognise2(&[&s, &sc]).await?;
        let proven = |c: &Cand| c.kind == "vin" && c.checksum == 1 && rules::must_have_check_digit(&c.text);
        let mut alt: Vec<Cand> = r2.iter().filter_map(|r| self.choice_with(lines, cd.line, r)).collect();
        if !proven(cd) {
            // a reading of the same characters (at most 2 edits), not another word of the line
            if let Some(mut c) = alt.iter().find(|c| proven(c) && c.text != cd.text && edits(&c.text, &cd.text) <= 2).cloned() {
                c.method += ", second reader (check digit)";
                return Ok(Some(c));
            }
        }
        if self.c.rec2_vote == "vote" && !alt.is_empty() {
            let r3 = self.recognise(&[&sc], false).await?.remove(0);
            let c2 = alt.swap_remove(0);
            if let Some(c3) = self.choice_with(lines, cd.line, &r3) {
                if c2.text == c3.text && c2.text != cd.text && edits(&c2.text, &cd.text) <= 2 && c2.kind == cd.kind && !proven(cd) {
                    let mut c = c2;
                    if c.status == "ok" { c.status = "review".into(); }
                    c.reason = format!("{}; two readings ({}) against the first ({})", c.reason, c.text, cd.text);
                    c.other_reading = cd.text.clone();
                    c.method += ", second reader (vote)";
                    return Ok(Some(c));
                }
            }
        }
        Ok(None)
    }

    /// Zoom pass: the detector again on an enlarged crop around the chosen line (else the most
    /// identifier-like line), the crop's lines read and the rules applied to them. Returns the
    /// crop's lines and candidates (in photo coordinates) and the chosen one.
    async fn zoom_pass(&mut self, im: &Img, target: Option<&Line>, lines: &[Line]) -> Result<Option<(Vec<Line>, Vec<Cand>, usize)>, String> {
        let target = target.or_else(|| {
            lines.iter().filter(|l| { let a = rules::alnum(&l.text); a.len() >= 6 && rules::has_digit(&a) })
                .min_by(|a, b| {
                    let ka = ((rules::alnum(&a.text).len() as i64 - 17).abs(), -(a.score * 1e6) as i64);
                    let kb = ((rules::alnum(&b.text).len() as i64 - 17).abs(), -(b.score * 1e6) as i64);
                    ka.cmp(&kb)
                })
        });
        let Some(t) = target else { return Ok(None) };
        let b = rules::bounds(&t.qbox);
        let pad = self.c.zoom_pad * rules::box_height(&t.qbox).max(4.0);
        let (x0, y0) = ((b[0] - pad).max(0.0) as usize, (b[1] - pad).max(0.0) as usize);
        let (x1, y1) = ((b[2] + pad).max(0.0).ceil() as usize, (b[3] + pad).max(0.0).ceil() as usize);
        let crop = img::crop(im, x0, y0, x1, y1);
        if crop.w < 16 || crop.h < 16 { return Ok(None); }
        let long = crop.w.max(crop.h) as f64;
        let side = (self.c.zoom_side as f64).min(long * self.c.zoom_up_max).max(32.0) as usize;
        let boxes = self.detect_with(&crop, self.c.zoom_det2, self.c.zoom_clahe, side, false).await?;
        let mut zl = self.read_lines(&crop, &boxes, false).await?;
        let mut cs = rules::find_candidates(&zl, &self.o);
        let Some(ci) = rules::choose(&mut cs, &self.o) else { return Ok(None) };
        if cs[ci].kind == "vin" && cs[ci].text.len() == 17 && cs[ci].checksum == 0 && self.c.strip_reread {
            let mut cd = cs[ci].clone();
            self.strip_check(&crop, &mut cd, &zl).await?;
            cs[ci] = cd;
        }
        let (dx, dy) = (x0 as f64, y0 as f64);
        let shift = |q: &mut Quad| for p in q.iter_mut() { p[0] += dx; p[1] += dy; };
        for l in zl.iter_mut() { shift(&mut l.qbox); }
        for c in cs.iter_mut() { shift(&mut c.qbox); }
        cs[ci].method += ", zoomed re-read";
        Ok(Some((zl, cs, ci)))
    }

    /// Read one photo (native backends: their runs are ready at once).
    pub fn read(&mut self, raw: &[u8]) -> Answer { backend::block_on(self.read_async(raw)) }

    /// Read one photo; the browser awaits the onnxruntime-web runs.
    pub async fn read_async(&mut self, raw: &[u8]) -> Answer {
        self.st = Stats::default();
        let t0 = Instant::now();
        let mut ans = Answer { status: "retake".into(), ..Default::default() };
        let im = match img::decode_capped(raw, self.c.decode_budget()).map(|im| {
            if im.w.max(im.h) > self.c.full_max {
                let s = self.c.full_max as f64 / im.w.max(im.h) as f64;
                resize(&im, 1usize.max(pyround(im.w as f64 * s) as usize), 1usize.max(pyround(im.h as f64 * s) as usize))
            } else { im }
        }) {
            Ok(im) => im,
            Err(e) => { ans.reason = e; ans.decode_s = t0.elapsed().as_secs_f64(); return ans; }
        };
        ans.w = im.w;
        ans.h = im.h;
        ans.decode_s = t0.elapsed().as_secs_f64();
        self.st.decode_ms = ans.decode_s * 1000.0;
        let t1 = Instant::now();
        match self.passes(&im, &mut ans).await {
            Ok(()) => {}
            Err(e) => { ans.status = "retake".into(); ans.reason = format!("error: {e}"); }
        }
        ans.ocr_s = t1.elapsed().as_secs_f64();
        ans
    }

    /// The passes on the photo as it is; then, when they found no VIN and `orient` is on, the
    /// orientation probe on the first pass's boxes, and the passes again on the photo turned
    /// upright when the probe says it lies on its side or upside down (PIPELINE.md).
    /// The work guard (Cfg.work_max) is spent.
    fn over_work(&self) -> bool { self.over_with(0.0) }

    /// The work so far plus `extra` would pass the work guard.
    fn over_with(&self, extra: f64) -> bool {
        let cap = match (self.c.work_max > 0.0, self.deadline_work > 0.0) {
            (true, true) => self.c.work_max.min(self.deadline_work),
            (true, false) => self.c.work_max,
            (false, true) => self.deadline_work,
            _ => return false,
        };
        self.st.work(self.c.work_weights()) + extra > cap
    }

    /// The Lambda invocation's time left (Lambda-Runtime-Deadline-Ms less now), for the work guard:
    /// the optional steps are planned within that time too (as work_max is within the 5 s or 29 s
    /// limit). None: no deadline. A deadline longer than those limits changes nothing.
    pub fn set_deadline_ms(&mut self, remaining_ms: Option<f64>) {
        self.deadline_work = match remaining_ms {
            Some(ms) if self.c.work_unit_ms > 0.0 => {
                let share = if self.c.mb > 0 { self.c.mb as f64 / 1769.0 } else { 1.0 };
                let below: usize = std::env::var("VIN_MIN_ORT_BELOW_MB").ok().and_then(|v| v.parse().ok()).unwrap_or(256);
                let lib = if self.c.mb > 0 && self.c.mb < below { 1.3 } else { 1.0 };
                ((ms.max(0.0) * share / lib * self.c.work_frac - self.c.work_margin_ms) / self.c.work_unit_ms).max(1.0)
            }
            _ => 0.0,
        };
    }

    /// The work of the recognisers so far (to estimate another pass over the same lines).
    fn rec_work(&self) -> f64 {
        let w = self.c.work_weights();
        self.st.work(w) - self.st.det_px as f64 - w[0] * self.st.det2_px as f64
    }

    /// Pixels of the detector's input for an image at a long side of `side` (as detect_with).
    fn det_input_px(&self, im: &Img, side: usize) -> f64 {
        let mut s = side as f64 / im.w.max(im.h) as f64;
        if s > 1.0 && !self.c.det_upscale { s = 1.0; }
        if s > 1.0 && self.c.det_upscale_max > 0.0 { s = s.min(self.c.det_upscale_max); }
        let w = 32f64.max(pyround(im.w as f64 * s / 32.0) * 32.0);
        let h = 32f64.max(pyround(im.h as f64 * s / 32.0) * 32.0);
        w * h
    }

    async fn passes(&mut self, im: &Img, ans: &mut Answer) -> Result<(), String> {
        let rank = |a: &Answer| -> (u8, bool, bool) {
            let s = match a.status.as_str() { "ok" => 2, "review" => 1, _ => 0 };
            (s, !a.text.is_empty(), a.checksum_ok == Some(true))
        };
        let turn = self.passes_one(im, ans, self.c.orient).await?;
        // the photo turned upright, when the answer comes from it
        let mut turned: Option<(Img, i32)> = None;
        // (the turned photo is read anyway when the photo as it is was not read at all)
        // (estimate of the turned read: the work so far again)
        let again = self.st.work(self.c.work_weights());
        if let Some(r) = turn.filter(|_| ans.items.is_empty() || !self.over_with(again)) {
            let im2 = img::rotate_cw(im, r);
            let mut a2 = Answer { status: "retake".into(), w: ans.w, h: ans.h, ..Default::default() };
            self.passes_one(&im2, &mut a2, false).await?;
            let (r2, r1) = (rank(&a2), rank(ans));
            // the photo as it is was not read at all when its text ran up or down (tall_text)
            if ans.items.is_empty() || r2 > r1 || (r2 == r1 && r2.1 && a2.confidence > ans.confidence) {
                *ans = a2;
                turned = Some((im2, r));
            }
        }
        // retry: a weak answer (none, or a last-resort word) and the photo read again with the
        // first detector at retry_side (small text in a wide shot is found at a larger input);
        // the new answer is taken unless it ranks lower
        let weak = ans.text.is_empty() || ans.kind == "other";
        // retry_when "wrong": also a VIN answer that is known to be wrong or incomplete (not 17
        // characters, or a check digit that fails where the region always uses it); the retry's
        // answer then replaces it only when it is a VIN proven by its check digit (proven_vin)
        let wrong = self.c.retry_when == "wrong" && ans.kind == "vin" && ans.status != "ok"
            && (ans.text.len() != 17 || (rules::must_have_check_digit(&ans.text) && ans.checksum_ok == Some(false)));
        let cur = turned.as_ref().map(|t| &t.0).unwrap_or(im);
        // the retry's detector input: retry_side, or retry_fallback when only that fits the work guard
        let mut side = self.c.retry_side;
        if self.over_with(self.det_input_px(cur, side) + self.rec_work()) && self.c.retry_fallback > 0 && self.c.retry_fallback < side {
            side = self.c.retry_fallback;
        }
        let est = self.det_input_px(cur, side) + self.rec_work();
        if self.c.retry && (weak || wrong) && !self.over_with(est) {
            let save = (self.c.det_side, self.c.clahe_pass, self.c.zoom);
            self.c.det_side = side;
            self.c.clahe_pass = self.c.clahe_pass && self.c.retry_pass2;
            self.c.zoom = self.c.zoom && self.c.retry_zoom;
            let mut a3 = Answer { status: "retake".into(), w: ans.w, h: ans.h, ..Default::default() };
            let res = self.passes_one(cur, &mut a3, false).await;
            (self.c.det_side, self.c.clahe_pass, self.c.zoom) = save;
            res?;
            let take = if weak { !a3.text.is_empty() && rank(&a3) >= rank(ans) } else { proven_vin(&a3) && a3.text != ans.text };
            if take {
                a3.method = if a3.method.is_empty() { "retried".into() } else { format!("{}, retried", a3.method) };
                // the photo gave only a weak answer at the normal size: what the retry finds is
                // not proof enough for `ok` (an inspection photo: a misread VIN whose check digit passes)
                if a3.status == "ok" {
                    a3.status = "review".into();
                    a3.reason = format!("{}; found only by the retry at a larger detector input: confirm against the photo", a3.reason);
                }
                *ans = a3;
            }
        }
        // second view (`view2`): the earlier reader's detector (det2, PP-OCRv6 small) on the whole
        // photo at view2_side px, the passes again, when the answer is still weak or a VIN known
        // to be wrong (as for the retry); its answer replaces a weak one when it is a real
        // identifier, and a wrong VIN only when it is a VIN proven by its check digit
        let weak2 = ans.text.is_empty() || ans.kind == "other";
        let wrong2 = ans.kind == "vin" && ans.status != "ok"
            && (ans.text.len() != 17 || (rules::must_have_check_digit(&ans.text) && ans.checksum_ok == Some(false)));
        let est2 = self.c.work_weights()[0] * self.det_input_px(cur, self.c.view2_side) + self.rec_work();
        if self.c.view2 && self.det2.is_some() && (weak2 || wrong2) && !self.over_with(est2) {
            let save = (self.c.det_side, self.c.zoom, self.c.det_band_w);
            self.c.det_side = self.c.view2_side;
            self.c.zoom = false;
            self.c.det_band_w = 0;
            self.view2_on = true;
            let mut a4 = Answer { status: "retake".into(), w: ans.w, h: ans.h, ..Default::default() };
            let res = self.passes_one(cur, &mut a4, false).await;
            (self.c.det_side, self.c.zoom, self.c.det_band_w) = save;
            self.view2_on = false;
            res?;
            let take = if weak2 { !a4.text.is_empty() && a4.kind != "other" } else { proven_vin(&a4) && a4.text != ans.text };
            if take {
                a4.method = if a4.method.is_empty() { "second view".into() } else { format!("{}, second view", a4.method) };
                if a4.status == "ok" {
                    a4.status = "review".into();
                    a4.reason = format!("{}; found only by the second view: confirm against the photo", a4.reason);
                }
                *ans = a4;
            }
        }
        if let Some((im2, r)) = turned {
            ans.orientation = (ans.orientation + r).rem_euclid(360);
            ans.method = if ans.method.is_empty() { format!("photo turned {r} degrees") } else { format!("{}, photo turned {r} degrees", ans.method) };
            ans.w = im2.w;
            ans.h = im2.h;
        }
        Ok(())
    }

    /// Reads up to `orient_boxes` long boxes (text lines, longest side at least 2.5 times the
    /// other, tallest first) both ways along their long side with the first reader. Each reading
    /// votes for its reading direction (right, down, left, up) with score x letters-and-digits.
    /// Returns the clockwise turn that makes the winning direction read left to right: 90 or 270
    /// when that direction is up or down and beats its opposite by `orient_side`, 180 when left
    /// beats right by `orient_flip`; None otherwise.
    async fn probe_orientation(&mut self, im: &Img, boxes: &[DetBox]) -> Result<Option<i32>, String> {
        let len = |a: P2, b: P2| (b[0] - a[0]).hypot(b[1] - a[1]);
        let mut ks: Vec<(f64, Quad)> = boxes.iter().filter_map(|b| {
            let q = b.q;
            let (l, s) = (len(q[0], q[1]), len(q[0], q[3]));
            (l >= 2.5 * s.max(1.0)).then_some((s, q))
        }).collect();
        ks.sort_by(|a, b| fcmp(b.0, a.0));
        ks.truncate(self.c.orient_boxes);
        if ks.is_empty() { return Ok(None); }
        let mut strips = Vec::new();
        let mut dirs = Vec::new();
        let lerp = |a: P2, b: P2, t: f64| [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
        for (s, q) in &ks {
            // the middle of the line, at most orient_len text heights long (enough to see the
            // reading direction, and cheap)
            let l = len(q[0], q[1]);
            let t0 = (1.0 - (self.c.orient_len * s / l).min(1.0)) / 2.0;
            let q = [lerp(q[0], q[1], t0), lerp(q[0], q[1], 1.0 - t0), lerp(q[3], q[2], 1.0 - t0), lerp(q[3], q[2], t0)];
            for qq in [q, [q[2], q[3], q[0], q[1]]] {
                strips.push(self.cut(im, &qq, 0.0));
                dirs.push(dir_turn(&qq));
            }
        }
        let refs: Vec<&Img> = strips.iter().collect();
        let fast = self.fast.is_some();
        let res = self.recognise(&refs, fast).await?;
        let mut vote = [0f64; 4];   // turn 0, 90, 180, 270
        for (r, d) in res.iter().zip(&dirs) {
            vote[(*d / 90) as usize] += r.score * rules::alnum(&r.text).len() as f64;
        }
        let side = if vote[1] + vote[3] > vote[0] + vote[2] {
            let (t, a, b) = if vote[1] >= vote[3] { (90, vote[1], vote[3]) } else { (270, vote[3], vote[1]) };
            (a > self.c.orient_side * b).then_some(t)
        } else {
            (vote[2] > self.c.orient_flip * vote[0]).then_some(180)
        };
        Ok(side)
    }

    /// The passes on one image. With `orient`, after the first pass found no VIN (or, with
    /// orient_when "not_ok", no ok answer), the orientation probe runs on its boxes; when it asks
    /// for a turn, the second pass is skipped and the turn is returned (the caller reads the
    /// turned photo).
    async fn passes_one(&mut self, im: &Img, ans: &mut Answer, orient: bool) -> Result<Option<i32>, String> {
        let mut turn: Option<i32> = None;
        let mut probed = false;
        let mut passes = vec![false];
        if self.c.clahe_pass { passes.push(true); }
        let mut all_lines: Vec<Line> = Vec::new();
        let mut best_lines: Vec<Line> = Vec::new();
        let mut best_cands: Vec<Cand> = Vec::new();
        let mut best: Option<usize> = None;
        let (mut any_text, mut located) = (false, false);
        for enhance in passes {
            let ok_now = best.is_some_and(|b| best_cands[b].status == "ok");
            if enhance && ok_now { break; }
            if enhance && located && self.c.pass2 != "no_ok" { break; }
            // no_id: also skip it when a labelled identifier (serial, HIN, engine number) was found
            if enhance && self.c.pass2 == "no_id" && best.is_some_and(|b| best_cands[b].label) { break; }
            // a text-heavy photo (many columns read already) gets no second pass when this is set
            if enhance && self.c.pass2_max_cols > 0 && self.st.rec_cols > self.c.pass2_max_cols { break; }
            if enhance && (self.c.pass2 == "never" || (self.c.pass2 == "no_answer" && best.is_some())) { break; }
            self.pass2_tiny = false;
            if enhance && self.c.work_max > 0.0 {
                // the second pass: its detector's pixels plus about the reading of the first pass;
                // when det2 does not fit, the first detector (about 7 times cheaper) does the pass
                let side = if self.c.det2_side > 0 { self.c.det2_side } else { self.c.det_side };
                let (px, rw) = (self.det_input_px(im, side), self.rec_work());
                let wdet = if self.det2.is_some() { self.c.work_weights()[0] } else { 1.0 };
                if self.over_with(wdet * px + rw) {
                    if self.det2.is_none() || self.over_with(px + rw) { break; }
                    self.pass2_tiny = true;
                }
            }
            let mut boxes = self.detect(im, enhance).await?;
            if !enhance && orient && tall_text(&boxes) {
                // most text runs up or down: probe before reading, and read the turned photo only
                probed = true;
                turn = self.probe_orientation(im, &boxes).await?;
                if turn.is_some() { break; }
            }
            if enhance && self.c.pass2_skip_iou > 0.0 {
                // the second pass reads only boxes the first pass did not have (overlap below
                // pass2_skip_iou with every first-pass line); the rules see both passes' lines
                let prev: Vec<[f64; 4]> = all_lines.iter().map(|l| rules::bounds(&l.qbox)).collect();
                boxes.retain(|b| { let q = rules::bounds(&b.q); prev.iter().all(|p| iou(p, &q) < self.c.pass2_skip_iou) });
            }
            let mut lines = self.read_lines(im, &boxes, enhance).await?;
            all_lines.extend(lines.iter().cloned());
            any_text = any_text || !lines.is_empty();
            if enhance && self.c.pass2_skip_iou > 0.0 {
                let mut both: Vec<Line> = all_lines[..all_lines.len() - lines.len()].to_vec();
                both.extend(lines);
                both.sort_by(|a, b| {
                    let (ba, bb) = (rules::bounds(&a.qbox), rules::bounds(&b.qbox));
                    fcmp2([ba[1], ba[0]], [bb[1], bb[0]])
                });
                lines = both;
            }
            let mut cands = rules::find_candidates(&lines, &self.o);
            if let Some(ci) = rules::choose(&mut cands, &self.o) {
                if cands[ci].kind == "vin" && cands[ci].text.len() == 17 {
                    located = true;
                    if cands[ci].checksum == 0 && self.c.strip_reread {
                        let mut cd = cands[ci].clone();
                        self.strip_check(im, &mut cd, &lines).await?;
                        cands[ci] = cd;
                    }
                }
                let better = match best { None => true, Some(b) => rules::rank_gt_noscore(&cands[ci], &best_cands[b]) };
                if better {
                    if enhance { cands[ci].method += ", contrast boosted"; }
                    best_cands = cands;
                    best = Some(ci);
                    best_lines = lines;
                }
            }
            if best.is_some_and(|b| best_cands[b].status == "ok") { break; }
            if !enhance && orient && !probed && (!located || self.c.orient_when == "not_ok") {
                turn = self.probe_orientation(im, &boxes).await?;
                if turn.is_some() { break; }
            }
        }
        let not_ok = |best: Option<usize>, cs: &[Cand]| !best.is_some_and(|b| cs[b].status == "ok");
        // "weak": no answer, a last-resort word, a VIN whose check digit fails, or a VIN label
        // followed by fewer than 17 characters
        let weak = |best: Option<usize>, cs: &[Cand]| match best {
            None => true,
            Some(b) => {
                let c = &cs[b];
                c.kind.is_empty() || (c.kind == "vin" && ((c.text.len() == 17 && c.checksum == 0) || (c.text.len() < 17 && c.label)))
            }
        };
        // "last": only no answer or a last-resort word
        let last = |best: Option<usize>, cs: &[Cand]| best.is_none_or(|b| cs[b].kind.is_empty());
        let zoom_now = match self.c.zoom_when.as_str() {
            "weak" => weak(best, &best_cands),
            "last" => last(best, &best_cands),
            _ => not_ok(best, &best_cands),
        };
        if self.c.zoom && turn.is_none() && not_ok(best, &best_cands) && zoom_now && !self.over_work() {
            let target = best.map(|b| best_lines[best_cands[b].line].clone());
            if let Some((zl, zc, zi)) = self.zoom_pass(im, target.as_ref(), &all_lines).await? {
                all_lines.extend(zl.iter().cloned());
                any_text = true;
                if best.is_none_or(|b| rules::rank_gt_noscore(&zc[zi], &best_cands[b])) {
                    best_cands = zc;
                    best = Some(zi);
                    best_lines = zl;
                }
            }
        }
        if self.rec2.is_some() && turn.is_none() && not_ok(best, &best_cands) && !self.over_work() {
            let b = best.unwrap_or(usize::MAX);
            if b != usize::MAX {
                if let Some(c) = self.second_reader(im, &best_lines, &best_cands[b].clone()).await? {
                    best_cands[b] = c;
                }
            }
        }
        ans.items = all_lines.iter().map(|l| (l.text.clone(), l.score, l.qbox)).collect();
        let Some(bi) = best else {
            ans.reason = if any_text { "no identifier found in the text".into() } else { "no text found".into() };
            return Ok(turn);
        };
        let mut b = best_cands[bi].clone();
        rules::repair(&mut b, &self.o);
        rules::final_status(&mut b, &self.o);
        let mut others: Vec<String> = Vec::new();
        if !b.other_reading.is_empty() { others.push(b.other_reading.clone()); }
        let mut ord: Vec<usize> = (0..best_cands.len()).collect();
        ord.sort_by(|&x, &y| rules::rank_cmp(&best_cands[y], &best_cands[x]));
        for i in ord {
            let t = &best_cands[i].text;
            if *t != b.text && !others.contains(t) { others.push(t.clone()); }
        }
        ans.text = b.text.clone();
        ans.kind = rules::out_kind(&b.kind).into();
        ans.confidence = b.score;
        ans.candidates = others;
        ans.checksum_ok = match b.checksum { -1 => None, 0 => Some(false), _ => Some(true) };
        ans.orientation = dir_turn(&best_lines[b.line].qbox);
        ans.status = b.status.clone();
        ans.reason = b.reason.clone();
        ans.method = b.method.clone();
        ans.qbox = Some(b.qbox);
        Ok(turn)
    }
}

/// Label words (letters only, as alnum gives them) for the label re-read (Cfg.label_reread).
const LABEL_WORDS: &[&str] = &["SERIALNO", "SERIALNUMBER", "SERIAL", "CHASSISNO", "CHASSIS", "FRAMENO", "VINNO",
    "HULLID", "HULLNO", "ENGINENO", "ENGINENUMBER", "MOTORNO", "MOTORNR", "FAHRGESTELL", "FAHRGESTELLNR"];

/// A VIN answer proven by its check digit: 17 characters, a region or maker that always uses the
/// check digit, the check digit valid, and at least 2 letters (a ruler or a row of numbers, read as
/// 17 digits, can pass the check digit by chance; every dev VIN has 2
/// letters or more).
fn proven_vin(a: &Answer) -> bool {
    a.kind == "vin" && a.text.len() == 17 && rules::must_have_check_digit(&a.text) && rules::check_digit_ok(&a.text)
        && a.text.chars().filter(|c| c.is_ascii_alphabetic()).count() >= 2
}

/// Levenshtein distance.
fn edits(a: &str, b: &str) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut prev: Vec<usize> = (0..=b.len()).collect();
    for i in 1..=a.len() {
        let mut cur = vec![i; b.len() + 1];
        for j in 1..=b.len() {
            cur[j] = (prev[j] + 1).min(cur[j - 1] + 1).min(prev[j - 1] + (a[i - 1] != b[j - 1]) as usize);
        }
        prev = cur;
    }
    prev[b.len()]
}

/// Text lines (long side at least 2.5 times the short side) that run up or down are longer in
/// total than those that run across.
fn tall_text(boxes: &[DetBox]) -> bool {
    let (mut tall, mut wide) = (0.0, 0.0);
    for b in boxes {
        let q = b.q;
        let (dx, dy) = (q[1][0] - q[0][0], q[1][1] - q[0][1]);
        let l = dx.hypot(dy);
        if l < 2.5 * (q[3][0] - q[0][0]).hypot(q[3][1] - q[0][1]).max(1.0) { continue; }
        if dy.abs() > dx.abs() { tall += l; } else { wide += l; }
    }
    tall > wide
}

/// The clockwise turn of the photo that makes a strip cut along q0 -> q1 read left to right:
/// 0 (reads rightwards), 90 (reads upwards), 180 (leftwards), 270 (downwards).
fn dir_turn(q: &Quad) -> i32 {
    let (dx, dy) = (q[1][0] - q[0][0], q[1][1] - q[0][1]);
    if dx.abs() >= dy.abs() { if dx >= 0.0 { 0 } else { 180 } } else if dy > 0.0 { 270 } else { 90 }
}

fn quad_json(q: &Quad) -> Value { json!(q.iter().map(|p: &P2| [r1(p[0]), r1(p[1])]).collect::<Vec<_>>()) }
fn r4(v: f64) -> f64 { (v * 10000.0).round() / 10000.0 }

impl Answer {
    /// The output contract fields plus method, box and every line read.
    pub fn contract_json(&self) -> serde_json::Map<String, Value> {
        let mut m = serde_json::Map::new();
        m.insert("text".into(), json!(self.text));
        m.insert("vin".into(), json!(self.text));
        m.insert("kind".into(), json!(self.kind));
        m.insert("confidence".into(), json!(r4(self.confidence)));
        m.insert("candidates".into(), json!(self.candidates));
        m.insert("checksum_ok".into(), json!(self.checksum_ok));
        m.insert("orientation".into(), json!(self.orientation));
        m.insert("status".into(), json!(self.status));
        m.insert("reason".into(), json!(self.reason));
        m.insert("method".into(), json!(self.method));
        m.insert("box".into(), self.qbox.as_ref().map(quad_json).unwrap_or(json!([])));
        m.insert("items".into(), json!(self.items.iter().map(|(t, s, q)| json!({"text": t, "score": r4(*s), "box": quad_json(q)})).collect::<Vec<_>>()));
        m
    }

    /// The full answer as the bench API and lambda/handler.py give it (bench fields + contract).
    pub fn bench_json(&self, backend: &str, lambda: Value) -> Value {
        let mut m = self.contract_json();
        let mean = if self.items.is_empty() { 0.0 } else { self.items.iter().map(|i| i.1).sum::<f64>() / self.items.len() as f64 };
        let vins = if self.text.len() == 17 { json!([{"vin": self.text, "check_digit_ok": rules::check_digit_ok(&self.text)}]) } else { json!([]) };
        m.insert("reasons".into(), json!([self.reason]));
        m.insert("skipped_ocr".into(), json!(false));
        m.insert("quality".into(), json!({"verdict": "ok", "flags": [], "metrics": {"long_side": self.w.max(self.h)}, "thresholds": {}, "ms": 0}));
        m.insert("vins".into(), vins);
        m.insert("mean_conf".into(), json!(r4(mean)));
        m.insert("rotation".into(), json!(self.orientation));
        m.insert("orig_size".into(), json!([self.w, self.h]));
        m.insert("timing".into(), json!({"decode_s": r4(self.decode_s), "ocr_s": r4(self.ocr_s), "total_ocr_s": r4(self.ocr_s), "quality_ms": 0}));
        m.insert("backend".into(), json!(backend));
        m.insert("lambda".into(), lambda);
        Value::Object(m)
    }
}
