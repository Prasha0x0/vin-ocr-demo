//! Settings. Every field can be set with an environment variable VIN_<NAME> (VIN_DET_SIDE=768).
//! The defaults are the settings kept on the dev split (docs/RESULTS.md section 2).

#[derive(Clone, Debug)]
pub struct Cfg {
    pub det: String,
    pub det2: String,          // detector of the second (contrast) pass; "" = det
    pub rec: String,
    pub rec_fast: String,      // cheap recogniser of the cascade; "" = off
    pub det_side: usize,
    pub det2_side: usize,      // 0 = det_side
    pub det_upscale: bool,
    pub full_max: usize,
    pub decode_mb: usize,      // memory for decoding one photo (MB); 0 = from the MemorySize (Cfg::decode_budget)
    pub thresh: f64,
    pub box_thresh: f64,
    pub unclip: f64,
    pub min_size: f64,
    pub max_boxes: usize,
    pub rec_h: usize,
    pub rec_max_w: usize,
    pub rec_batch: usize,
    pub rec_cols_max: usize,   // recogniser batch: at most this many strips x padded width (0 = off)
    pub vertical_both: bool,
    pub strip_reread: bool,
    pub clahe_pass: bool,
    pub pass2_clahe: bool,
    pub pass2: String,         // no_vin | no_ok | no_answer | never
    pub pass2_min_aspect: f64,
    pub clahe_clip: f64,
    pub clahe_tiles: usize,
    pub threads: usize,        // workers (runs at once, one session each); 0 = the visible cores, at most max_workers
    pub max_workers: usize,
    pub worker_round: f64,     // workers = floor(MemorySize / 1769 + worker_round), within 1 and the visible cores
    pub mb: usize,             // the Lambda MemorySize (AWS_LAMBDA_FUNCTION_MEMORY_SIZE; 0 = none)
    pub intra: usize,          // ONNX Runtime intra-op threads per session
    pub par_models: String,    // models with one session per worker: det, det2, rec, fast (comma list) or all
    pub det_band: usize,       // detector on bands of this many rows (0 = whole copy)
    pub det_overlap: usize,
    pub det_band_w: usize,     // inputs wider than this get bands of fewer rows (same pixels); 0 = off
    pub cut_pad: f64,          // strips cut this share of the box height longer at each end
    pub fast_min: usize,       // cascade: re-read boxes with at least this many letters and digits
    pub rec_budget: usize,     // strip columns read in the first pass (0 = all)
    pub rec_budget2: usize,    // ... in the contrast pass
    pub main_budget: usize,    // columns the main recogniser re-reads in the cascade (0 = all)
    // rule switches
    pub hin_inside: bool,
    pub hin_prefix: bool,
    pub vin_windows: bool,
    pub joined_needs_check: bool,
    pub ok_policy: String,     // all | no_unchecked_kinds | checked
    pub ok_min_char: f64,
    pub vin_decode: bool,
    pub alt_repair: bool,
    pub alt_min: f64,
    pub more_labels: bool,
    pub serial_prefix: bool,
    pub vin_window_max: usize,
    pub short_serial: bool,
    pub maker_fill: bool,
    pub shape_ok_min_h: f64,
    pub hin_maker_digits: bool,
    pub pos10_rule: bool,
    pub pass2_skip_iou: f64,   // second pass: skip boxes overlapping a first-pass line this much (0 = off)
    pub cubic_below: f64,      // strips of boxes lower than this (px) are enlarged with bicubic sampling (0 = off)
    // work limits by Lambda MemorySize: below lite_below_mb the lite_* values replace the others
    pub lite_below_mb: usize,
    pub lite_rec_budget: usize,
    pub lite_rec_budget2: usize,
    pub lite_main_budget: usize,
    pub lite_det2: String,     // "keep" = det2 unchanged
    pub lite_max_boxes: usize, // 0 = max_boxes unchanged
    pub pass2_max_cols: usize, // skip the second pass when the first read more strip columns than this (0 = off)
    pub lite_pass2_max_cols: usize,
    pub lite_det_upscale_max: f64,
    pub lite_pass2: String,    // "keep" = pass2 unchanged
    pub det_upscale_max: f64,  // a small photo is enlarged for the detector at most this many times (0 = no cap)
    // orientation step (reader.rs probe_orientation): when no VIN was found on the photo as it is
    pub orient: bool,
    pub orient_when: String,   // "no_vin": only when no 17-character VIN was located; "not_ok": whenever the answer is not ok
    pub orient_boxes: usize,   // long boxes read both ways
    pub orient_len: f64,       // of each, the middle part this many text heights long
    pub orient_side: f64,      // up or down must beat the opposite direction this many times
    pub orient_flip: f64,      // left must beat right this many times to turn the photo 180 degrees
    // zoom pass (reader.rs zoom_pass): when the answer is not ok, the detector again on an
    // enlarged crop around the chosen line (or the most identifier-like line)
    pub zoom: bool,
    pub zoom_side: usize,      // the crop's long side for the detector
    pub zoom_up_max: f64,      // at most this many times enlarged
    pub zoom_pad: f64,         // the crop reaches this many line heights around the line
    pub zoom_det2: bool,       // the second-pass detector (det2) instead of det
    pub zoom_clahe: bool,
    pub zoom_when: String,     // "not_ok": every answer that is not ok; "weak": no answer, a last-resort word, or a VIN without a valid check digit
    // retry (reader.rs passes): a weak answer (none, or a last-resort word) and the photo is read
    // again with the first detector at retry_side
    pub retry: bool,
    pub retry_side: usize,
    pub retry_pass2: bool,     // the retry may run the second (contrast) pass too
    pub retry_zoom: bool,      // the retry may run the zoom too
    pub retry_when: String,    // "weak": none or a last-resort word; "wrong": also a VIN known to be wrong or incomplete (reader.rs passes)
    pub retry_fallback: usize, // the retry at this smaller input when retry_side does not fit the work guard (0 = off)
    pub label_reread: bool,    // the main reader also re-reads label-like lines without digits ("SERIAL NO")
    // second view (reader.rs passes): after the retry, an answer still weak or a VIN known to be
    // wrong, and the passes run again with det2 (det small) as the first detector at view2_side
    pub view2: bool,
    pub view2_side: usize,
    // second recogniser (rec2): reads the chosen line again when the answer is not ok
    pub rec2: String,          // model tag; "" = off
    pub rec2_vote: String,     // "check": only a VIN with a valid check digit replaces; "vote": also two readings against one
    // work guard: optional steps (second pass, turned re-read after an answer, zoom, second
    // reader) are skipped once the photo's work (reader.rs Stats::work) passes work_max (0 = off)
    pub work_max: f64,
    pub work_w: String,        // "det2,main,fast" weights of Stats::work
    // with a MemorySize, work_max (when 0) follows from the time limit at that size: (limit x
    // MemorySize / 1769 - work_margin_ms) / work_unit_ms; limit 5 s from 256 MB, 29 s below
    pub work_unit_ms: f64,     // CPU ms of one work unit (the timing host under the 256 MB quota, docs/RESULTS.md)
    pub work_margin_ms: f64,
    pub work_frac: f64,        // the share of the time limit the guard plans for
    // extra work of the bigger tiers ("name=value;..."): full_set from mid_below_mb (and without a
    // MemorySize), top_set also from top_from_mb
    pub full_set: String,
    pub top_from_mb: usize,
    pub top_set: String,
    // extra work of the lite tier from lite_set_from_mb, and of the mid tier
    pub lite_set_from_mb: usize,
    pub lite_set: String,
    pub mid_set: String,
    // middle tier (lite_below_mb <= MemorySize < mid_below_mb)
    pub mid_below_mb: usize,
    pub mid_pass2_max_cols: usize,
    pub mid_max_boxes: usize,
}

impl Default for Cfg {
    fn default() -> Self {
        Cfg {
            det: "det_v6tiny".into(),
            det2: "det_v6small".into(),
            rec: "rec_v6small".into(),
            rec_fast: "rec_v6tiny".into(),
            det_side: 768,
            det2_side: 640,         // dev row u3: as accurate as 768 and cheaper
            det_upscale: true,
            full_max: 2000,
            decode_mb: 0,
            thresh: 0.3,
            box_thresh: 0.5,
            unclip: 1.6,
            min_size: 3.0,
            max_boxes: 80,
            rec_h: 48,
            rec_max_w: 1600,
            rec_batch: 8,
            rec_cols_max: 1024,     // dev rows C1769, C256: +1 on half A each, less memory (2,048 before)
            vertical_both: true,
            strip_reread: true,
            clahe_pass: true,
            pass2_clahe: true,
            pass2: "no_vin".into(),
            pass2_min_aspect: 0.0,
            clahe_clip: 3.0,
            clahe_tiles: 8,
            threads: 0,
            max_workers: 4,
            worker_round: 0.5,
            mb: 0,
            intra: 1,
            par_models: "det".into(),   // the other sessions are not copied (memory; rec tiny in parallel gained no time)
            det_band: 256,
            det_overlap: 64,
            det_band_w: 768,        // the retry and zoom inputs (1,280 px wide): dev row F4, peak 165 -> 143 MB
            cut_pad: 0.3,
            fast_min: 6,
            rec_budget: 0,
            rec_budget2: 0,
            main_budget: 0,
            hin_inside: true,
            hin_prefix: true,
            vin_windows: true,
            joined_needs_check: true,
            ok_policy: "no_unchecked_kinds".into(),
            ok_min_char: 0.0,
            vin_decode: false,
            alt_repair: false,
            alt_min: 0.01,
            more_labels: true,      // dev rows s1-s5 and t1 (docs/RESULTS.md)
            serial_prefix: true,
            vin_window_max: 24,
            short_serial: true,
            maker_fill: true,
            hin_maker_digits: false,
            pos10_rule: false,
            shape_ok_min_h: 20.0,  // small text is no proof (image_1625, 256 px photo: B for 8 read at 0.99)
            cubic_below: 0.0,
            pass2_skip_iou: 0.0,
            // MemorySize tiers (applied automatically from AWS_LAMBDA_FUNCTION_MEMORY_SIZE; no
            // MemorySize = the full path): below 1,024 MB the dev row L9 limits, 1,024-1,768 MB a
            // middle tier, 1,769 MB (one full vCPU) and above the full path.
            lite_below_mb: 1024,
            lite_rec_budget: 0,
            lite_rec_budget2: 0,
            lite_main_budget: 1500,     // dev rows L9, V2, V3 (docs/RESULTS.md): 76.3% exact, 0 confidently wrong
            lite_pass2: "no_id".into(),
            lite_det2: "keep".into(),
            lite_max_boxes: 30,     // rows B256, B512: the same answers as 40 on both halves, less work on text-heavy photos
            pass2_max_cols: 0,
            lite_pass2_max_cols: 5000,
            lite_det_upscale_max: 0.0,
            det_upscale_max: 0.0,
            orient: true,
            orient_when: "no_vin".into(),
            orient_boxes: 6,
            orient_len: 10.0,
            orient_side: 1.5,
            orient_flip: 1.5,
            zoom: false,
            zoom_side: 960,
            zoom_up_max: 3.0,
            zoom_pad: 2.0,
            zoom_det2: true,
            zoom_clahe: false,
            zoom_when: "not_ok".into(),
            retry: false,
            retry_side: 960,
            retry_pass2: true,
            retry_zoom: true,
            // dev rows Vw1769, Vw1024 (+1 on half A each, half B the same), wide shots WVw1769 (+1 / +1)
            retry_when: "wrong".into(),
            retry_fallback: 0,
            label_reread: true,     // dev row lr: +1 (a "SERIAL NO" label misread by the fast reader)
            view2: false,
            view2_side: 992,
            rec2: String::new(),
            rec2_vote: "check".into(),
            work_max: 0.0,
            work_w: "7.35,296,64".into(),     // docs/RESULTS.md on the timing host's 256 MB times (docs/RESULTS.md)
            work_unit_ms: 2.727e-4,
            // the timing host run e10db0e5: with (limit - 250 ms) one dev photo took 4.9 s at 256 MB and 6.0 s
            // at 320 MB (its CPU was 1.65 times the planned work's): plan for a share of the limit,
            // with room above that dev photo's ratio
            work_frac: 0.65,
            work_margin_ms: 100.0,
            // the tiers' extra work (docs/RESULTS.md "Scaling with resources"): the retry from 512 MB
            // (guarded), at 1,280 px (in the lite tier 960 px when 1,280 does not fit); the zoom from 1,769 MB
            // (full: dev row E4; top: the same work on 2 workers. E1, the retry with its own second
            // pass and zoom, reads 1 dev photo more for 34% more CPU: with 2 workers at 3,008 MB it
            // was slower than the full tier at 1,769 MB, so it is not a tier)
            full_set: "retry=1;retry_side=1280;retry_pass2=0;retry_zoom=0;zoom=1;zoom_det2=0;zoom_when=last;zoom_side=1280".into(),
            top_from_mb: 2654,
            top_set: String::new(),
            lite_set_from_mb: 512,
            // the retry at 1,280 px, at 960 px when 1,280 does not fit the work guard: dev rows Vf512
            // (512 MB: the same; wide shots +4 / +4, augmented +3) and T768s (768 MB: +1 / +3); without
            // the fallback the guard skips the larger retry too often at 512 MB (Vw512s: -3 / -1)
            lite_set: "retry=1;retry_side=1280;retry_fallback=960".into(),
            // the retry at 1,280 px from 1,024 MB: dev row Vw1024s (+1 / +2 on the halves), wide
            // shots WVw1024s (+13 / +3); at 512 MB the work guard then skips it more often (Vw512s: -3 / -1)
            mid_set: "retry=1;retry_side=1280".into(),
            mid_below_mb: 1769,
            mid_pass2_max_cols: 10000,
            mid_max_boxes: 60,
        }
    }
}

fn env(name: &str) -> Option<String> {
    std::env::var(format!("VIN_{}", name.to_uppercase())).ok()
}

/// Cfg::set_named and Cfg::NAMES over every field.
macro_rules! named {
    ($($f:ident),*) => {
        impl Cfg {
            /// The names of the settings (VIN_<NAME> in capitals).
            pub const NAMES: &'static [&'static str] = &[$(stringify!($f)),*];
            /// Set one setting by its name (lower case); false for an unknown name.
            pub fn set_named(&mut self, name: &str, v: &str) -> bool {
                match name { $( stringify!($f) => { set_field(&mut self.$f, v); true } )* _ => false }
            }
        }
    };
}

named!(det, det2, rec, rec_fast, det_side, det2_side, det_upscale, full_max, decode_mb, thresh, box_thresh, unclip,
       min_size, max_boxes, rec_h, rec_max_w, rec_batch, rec_cols_max, vertical_both, strip_reread,
       clahe_pass, pass2_clahe, pass2, pass2_min_aspect, clahe_clip, clahe_tiles, threads, max_workers, worker_round, intra, par_models, det_band,
       det_overlap, det_band_w, cut_pad, fast_min, rec_budget, rec_budget2, main_budget, hin_inside, hin_prefix,
       vin_windows, joined_needs_check, ok_policy, ok_min_char, vin_decode, alt_repair, alt_min,
       more_labels, serial_prefix, vin_window_max, short_serial, maker_fill, shape_ok_min_h, hin_maker_digits, pos10_rule, cubic_below, pass2_skip_iou,
       lite_below_mb, lite_rec_budget, lite_rec_budget2, lite_main_budget, lite_det2, lite_max_boxes,
       pass2_max_cols, lite_pass2_max_cols, lite_det_upscale_max, lite_pass2, det_upscale_max, mid_below_mb,
       mid_pass2_max_cols, mid_max_boxes, orient, orient_when, orient_boxes, orient_len, orient_side, orient_flip,
       zoom, zoom_side, zoom_up_max, zoom_pad, zoom_det2, zoom_clahe, zoom_when, retry, retry_side, retry_pass2, retry_zoom, retry_when, retry_fallback, label_reread, view2, view2_side, rec2, rec2_vote, work_max, work_w, work_unit_ms, work_margin_ms, work_frac, full_set, top_from_mb, top_set, lite_set_from_mb, lite_set, mid_set);

impl Cfg {
    /// Bytes a photo's decode may use (img::decode_capped): decode_mb, else from the MemorySize
    /// (3/4 of the MemorySize less 96 MB for the runtime, the models and the request, which leaves
    /// room for the copy shrunk to full_max; at least 16 MB), else 1 GB. 128 MB: 24 MB (a 1,600 px
    /// JPEG needs 6 MB, a 4,032 x 3,024 one is decoded at half size); 512 MB: 312 MB.
    pub fn decode_budget(&self) -> usize {
        let mb = if self.decode_mb > 0 { self.decode_mb } else if self.mb > 0 { (self.mb.saturating_sub(96) * 3 / 4).max(16) } else { 1024 };
        mb << 20
    }

    /// The weights of work_w (det2, main, fast).
    pub fn work_weights(&self) -> [f64; 3] {
        let v: Vec<f64> = self.work_w.split(',').filter_map(|x| x.trim().parse().ok()).collect();
        if v.len() == 3 { [v[0], v[1], v[2]] } else { [4.0, 60.0, 20.0] }
    }
}

trait SetFrom { fn set_from(&mut self, v: &str); }
impl SetFrom for usize { fn set_from(&mut self, v: &str) { if let Ok(x) = v.trim().parse() { *self = x } } }
impl SetFrom for f64 { fn set_from(&mut self, v: &str) { if let Ok(x) = v.trim().parse() { *self = x } } }
impl SetFrom for bool { fn set_from(&mut self, v: &str) { *self = v == "1" || v == "true" } }
impl SetFrom for String { fn set_from(&mut self, v: &str) { *self = v.to_string() } }
fn set_field<T: SetFrom>(f: &mut T, v: &str) { f.set_from(v) }

impl Cfg {
    /// Defaults, then VIN_* environment variables, then the work limits for the Lambda MemorySize
    /// (AWS_LAMBDA_FUNCTION_MEMORY_SIZE).
    pub fn from_env() -> Cfg {
        let mut c = Cfg::default();
        for n in Cfg::NAMES { if let Some(v) = env(n) { c.set_named(n, &v); } }
        let mb = std::env::var("AWS_LAMBDA_FUNCTION_MEMORY_SIZE").ok().and_then(|m| m.trim().parse::<usize>().ok()).unwrap_or(0);
        c.mb = mb;
        c.apply_tier(mb);
        if mb > 0 && c.work_max == 0.0 && c.work_unit_ms > 0.0 {
            // the minimal library (below VIN_MIN_ORT_BELOW_MB, 256) needs about 1.3 times the CPU
            let below: usize = std::env::var("VIN_MIN_ORT_BELOW_MB").ok().and_then(|v| v.parse().ok()).unwrap_or(256);
            let lib = if mb < below { 1.3 } else { 1.0 };
            let limit_ms = if mb < 256 { 29000.0 } else { 5000.0 } * mb as f64 / 1769.0 / lib;
            c.work_max = ((limit_ms * c.work_frac - c.work_margin_ms) / c.work_unit_ms).max(1.0);
        }
        c
    }

    /// Apply "name=value;name=value" (a tier's extra work); names set by a VIN_* variable keep
    /// that value.
    fn apply_set(&mut self, spec: &str) {
        for kv in spec.split(';').map(str::trim).filter(|s| !s.is_empty()) {
            if let Some((k, v)) = kv.split_once('=') {
                let k = k.trim();
                if env(k).is_none() { self.set_named(k, v.trim()); }
            }
        }
    }

    /// The tier's settings for a MemorySize (0 = none: the full tier). Below lite_below_mb the
    /// lite limits (and lite_set from lite_set_from_mb), below mid_below_mb the mid limits and
    /// mid_set (a lite_* or mid_* value of 0 leaves the setting as is); from mid_below_mb the full
    /// tier's extra work (full_set), and from top_from_mb also top_set.
    pub fn apply_tier(&mut self, mb: usize) {
        let c = self;
        if mb == 0 || mb >= c.mid_below_mb {
            let (f, t) = (c.full_set.clone(), c.top_set.clone());
            c.apply_set(&f);
            if mb >= c.top_from_mb { c.apply_set(&t); }
        } else if mb < c.lite_below_mb {
            if c.lite_rec_budget > 0 { c.rec_budget = c.lite_rec_budget; }
            if c.lite_rec_budget2 > 0 { c.rec_budget2 = c.lite_rec_budget2; }
            if c.lite_main_budget > 0 { c.main_budget = c.lite_main_budget; }
            if c.lite_det2 != "keep" { c.det2 = c.lite_det2.clone(); }
            if c.lite_max_boxes > 0 { c.max_boxes = c.lite_max_boxes; }
            if c.lite_pass2_max_cols > 0 { c.pass2_max_cols = c.lite_pass2_max_cols; }
            if c.lite_det_upscale_max > 0.0 { c.det_upscale_max = c.lite_det_upscale_max; }
            if c.lite_pass2 != "keep" { c.pass2 = c.lite_pass2.clone(); }
            if mb >= c.lite_set_from_mb { let s = c.lite_set.clone(); c.apply_set(&s); }
        } else {
            if c.mid_pass2_max_cols > 0 { c.pass2_max_cols = c.mid_pass2_max_cols; }
            if c.mid_max_boxes > 0 { c.max_boxes = c.mid_max_boxes; }
            let s = c.mid_set.clone();
            c.apply_set(&s);
        }
    }

    /// Which tier a MemorySize falls in (for the answer's backend text and the docs).
    pub fn tier(&self, mb: Option<usize>) -> &'static str {
        match mb {
            Some(m) if m > 0 && m < self.lite_below_mb => "lite",
            Some(m) if m > 0 && m < self.mid_below_mb => "mid",
            Some(m) if m >= self.top_from_mb => "top",
            _ => "full",
        }
    }
}
