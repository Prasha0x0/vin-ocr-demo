//! The identifier rules: which text on a plate is the identifier, and how sure the reader may be.
//! Origin: the earlier reader (prior/pc-reader/ocr_vin.py), as ported in extract/vin/rules.py and
//! extract/vin/cpp/vinread.cpp; the switches are measured on dev (docs/RESULTS.md section 2).
use crate::det::Quad;
use crate::img::P2;
use regex::Regex;
use std::collections::BTreeSet;
use std::sync::OnceLock;

pub const OK_SCORE: f64 = 0.90;
pub const OK_SCORE_UNCHECKED: f64 = 0.95;
pub const OK_SCORE_NO_PROOF: f64 = 0.99;
const MIN_ID_LEN: usize = 6;
const MIN_SERIAL_LEN: usize = 4;
const CHASSIS_MAX_LEN: usize = 11;
const MIN_VIN_DIGITS: usize = 3;
pub const CHECK_DIGIT_REGIONS: &str = "12345L";
const CHECKED_MAKERS: &[&str] = &["MH1"];
const LOOK_ALIKE: &[(char, &str)] = &[('H', "LM1N"), ('L', "H1"), ('M', "HN"), ('N', "HM"), ('1', "HL7"), ('7', "1"),
    ('J', "3"), ('3', "J8B"), ('B', "83"), ('8', "B3"), ('D', "0"), ('0', "D"), ('S', "5"), ('5', "S"), ('Z', "2"),
    ('2', "Z"), ('G', "6"), ('6', "G"), ('E', "F"), ('F', "E")];
const KNOWN_WMI: &[&str] = &["1HG", "1FT", "1FA", "1G1", "1GC", "1N4", "2HG", "2T1", "3VW", "4T1", "5YJ", "JHM", "JTD", "JTM",
    "JN1", "JMZ", "KMH", "KNA", "KLA", "KMU", "LGJ", "LSV", "MH1", "MH3", "MH8", "MHK", "MHR", "MR0",
    "NM0", "SB1", "SAL", "TMB", "TMA", "U5Y", "VF1", "VF3", "VF7", "VSS", "WAU", "WBA", "WDB",
    "WDC", "WDD", "WF0", "WME", "WP0", "WVG", "WVW", "W0L", "XWE", "YV1", "ZAR", "ZFA", "ZFF", "ZHW"];
const COUNTRY: &[&str] = &["US", "CA", "FR", "GB", "DE", "IT", "NL", "ES", "SE", "NO", "DK", "FI", "PL", "NZ",
    "AU", "JP", "CN", "TW", "BE", "CH", "AT", "PT", "GR", "HR", "SI", "TR", "IE", "BR", "MX"];

/// The rule switches (a copy of the Cfg fields the rules use).
#[derive(Clone, Debug)]
pub struct Opts {
    pub hin_inside: bool,
    pub hin_prefix: bool,
    pub vin_windows: bool,
    pub joined_needs_check: bool,
    pub ok_policy: String,
    pub ok_min_char: f64,
    pub vin_decode: bool,
    pub alt_repair: bool,
    pub alt_min: f64,
    pub more_labels: bool,      // "Motor No.", "Fahrgestell", "Crassis"-type misreads, a lone "No." at a line start
    pub serial_prefix: bool,    // keep a 1-4 letter word right before the number after a serial/engine label
    pub vin_window_max: usize,  // VIN windows in readings up to this many characters (20 before)
    pub short_serial: bool,     // last resort: the best all-digit word of 5-8 digits (review)
    pub hin_maker_digits: bool, // a HIN maker code may hold digits (older codes: 4WN, MB2), at least one letter
    pub pos10_rule: bool,       // position 10 of a VIN is never U, Z or 0: such a reading is `review`, windows skip it
    pub shape_ok_min_h: f64,   // a VIN found by shape alone (no label) is `ok` only if its text is at least this many px high
    pub maker_fill: bool,       // put back 1-3 lost characters of a checked maker code (MH1) by check digit
}

/// One recognised character: class, probability (best step), position (share of the strip width)
/// and the next 3 classes at that step.
#[derive(Clone, Copy, Debug)]
pub struct Ch { pub c: char, pub p: f64, pub x: f64, pub ac: [char; 3], pub ap: [f32; 3] }

#[derive(Clone, Debug)]
pub struct Line { pub qbox: Quad, pub text: String, pub score: f64, pub chars: Vec<Ch>, pub turn: i32 }

#[derive(Clone, Debug, Default)]
pub struct Cand {
    pub kind: String,
    pub text: String,
    pub raw: String,
    pub method: String,
    pub status: String,
    pub reason: String,
    pub other_reading: String,
    pub score: f64,
    pub cmin: f64,
    pub qbox: Quad,
    pub label: bool,
    pub joined: bool,
    pub window: bool,
    pub line: usize,
    pub checksum: i32, // -1 none, 0 false, 1 true
    pub palt: Vec<Vec<(char, f64)>>,
}

#[derive(Clone, Debug)]
pub struct Found { pub kind: String, pub ident: String, pub s: usize, pub e: usize }

struct Res { labels: Vec<(String, Regex)>, labels_more: Vec<(String, Regex)>, vin: Regex, hin: Regex, hin_core: Regex, hin_core_d: Regex }

/// Position 10 (model year) of a VIN is never U, Z or 0 (49 CFR 565.15).
pub fn pos10_ok(v: &str) -> bool { !matches!(v.as_bytes().get(9), Some(b'U' | b'Z' | b'0')) }

/// A HIN core whose maker code may hold digits (older codes such as 4WN, MB2), with at least one letter.
fn hin_core_digits(core: &str) -> bool { res().hin_core_d.is_match(core) && core[..3].chars().any(|c| c.is_ascii_uppercase()) }

fn res() -> &'static Res {
    static R: OnceLock<Res> = OnceLock::new();
    R.get_or_init(|| {
        let num = r"(?:\s*(?:n[o0]\b\.?|number|num\b\.?|#))";
        let l = [("vin", format!(r"vehicle\s+identification{num}?")),
                 ("chassis_short", format!(r"ch[a4]s{{1,2}}[i1l]s{{1,2}}{num}?")),
                 ("vin", format!(r"\bframe{num}")),
                 ("vin", format!(r"\bv\.?[i1l]\.?n\b\.?{num}?")),
                 ("hin", format!(r"\bhull\s*(?:id\b\.?|identification)?{num}?")),
                 ("hin", format!(r"\bh\.?[i1l]\.?n\b\.?{num}?")),
                 ("serial", format!(r"\bserial{num}?")),
                 ("serial", r"\bs\s?/\s?n\b".to_string()),
                 ("engine", format!(r"\beng(?:ine)?\b\.?{num}")),
                 ("serial", format!(r"\bp\.?i\.?n\b\.?{num}?"))];
        let more = [("engine", r"\bmotor\s*(?:n[o0r]\b\.?|nummer|number|#)".to_string()),
                    ("vin", r"\bfahrgestell(?:\s*-?\s*(?:nr|nummer)\b\.?)?".to_string()),
                    ("chassis_short", format!(r"\bc[r][a4]s{{1,2}}[i1l]s{{1,2}}{num}?")),
                    ("serial", r"^\s*n[o0]\b\.?".to_string())];
        let mk = |(k, p): &(&str, String)| (k.to_string(), Regex::new(&format!(r"(?i-u){p}\s*[:.\-]?\s*")).unwrap());
        Res {
            labels: l.iter().map(mk).collect(),
            labels_more: more.iter().map(mk).collect(),
            vin: Regex::new(r"^[A-HJ-NPR-Z0-9]{17}$").unwrap(),
            hin: Regex::new(r"^(?:[A-Z]{2}-)?[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$").unwrap(),
            hin_core: Regex::new(r"^[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$").unwrap(),
            hin_core_d: Regex::new(r"^[A-Z0-9]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$").unwrap(),
        }
    })
}

pub fn alnum(t: &str) -> String { t.chars().map(|c| c.to_ascii_uppercase()).filter(|c| c.is_ascii_alphanumeric()).collect() }
pub fn has_digit(s: &str) -> bool { s.chars().any(|c| c.is_ascii_digit()) }
fn has_alpha_upper(s: &str) -> bool { s.chars().any(|c| c.is_ascii_uppercase()) }
fn strip<'a>(s: &'a str, chars: &str) -> &'a str { s.trim_matches(|c| chars.contains(c)) }
fn vin_re(v: &str) -> bool { res().vin.is_match(v) }
pub fn in_vin(c: char) -> bool { c.is_ascii_digit() || (c.is_ascii_uppercase() && c != 'I' && c != 'O' && c != 'Q') }

fn value(c: char) -> u32 {
    const L: &str = "ABCDEFGHJKLMNPRSTUVWXYZ";
    const V: [u32; 23] = [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9];
    if let Some(d) = c.to_digit(10) { return d; }
    V[L.find(c).unwrap()]
}

pub fn check_digit_ok(v: &str) -> bool {
    const W: [u32; 17] = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2];
    if !vin_re(v) { return false; }
    let t: u32 = v.chars().zip(W).map(|(c, w)| value(c) * w).sum();
    let r = t % 11;
    v.as_bytes()[8] == if r == 10 { b'X' } else { b'0' + r as u8 }
}

pub fn must_have_check_digit(v: &str) -> bool {
    v.chars().next().is_some_and(|c| CHECK_DIGIT_REGIONS.contains(c)) || CHECKED_MAKERS.iter().any(|m| v.starts_with(m))
}
fn known_wmi(v: &str) -> bool { v.len() >= 3 && KNOWN_WMI.contains(&&v[..3]) }

fn as_vin(raw: &str) -> Option<String> {
    if raw.len() != 17 || raw.chars().filter(|c| c.is_ascii_digit()).count() < MIN_VIN_DIGITS { return None; }
    let f: String = raw.chars().map(|c| match c { 'I' => '1', 'O' | 'Q' => '0', x => x }).collect();
    if vin_re(&f) { Some(f) } else { None }
}

fn vin_windows(a: &str, max: usize, pos10: bool) -> Option<String> {
    let mut opts = BTreeSet::new();
    if (18..=max.max(18)).contains(&a.len()) {
        for i in 0..=a.len() - 17 { opts.insert(a[i..i + 17].to_string()); }
        if a.len() == 18 { for i in 0..18 { opts.insert(format!("{}{}", &a[..i], &a[i + 1..])); } }
    } else if a.len() == 16 {
        for i in 0..3 {
            for ch in "ABCDEFGHJKLMNPRSTUVWXYZ0123456789".chars() {
                let v = format!("{}{}{}", &a[..i], ch, &a[i..]);
                if known_wmi(&v) { opts.insert(v); }
            }
        }
    }
    let vins: BTreeSet<String> = opts.iter().filter_map(|o| as_vin(o)).filter(|v| !pos10 || pos10_ok(v)).collect();
    let checked: Vec<&String> = vins.iter().filter(|v| check_digit_ok(v) && must_have_check_digit(v)).collect();
    if checked.len() == 1 { return Some(checked[0].clone()); }
    if !checked.is_empty() { return None; }
    let known: Vec<&String> = vins.iter().filter(|v| known_wmi(v)).collect();
    if known.len() == 1 { Some(known[0].clone()) } else { None }
}

struct Word { w: String, s: usize, e: usize }

fn split_words(t: &str, off: usize) -> Vec<Word> {
    let b = t.as_bytes();
    let mut o = Vec::new();
    let mut i = 0;
    while i < b.len() {
        if b[i].is_ascii_whitespace() { i += 1; continue; }
        let s = i;
        while i < b.len() && !b[i].is_ascii_whitespace() { i += 1; }
        o.push(Word { w: t[s..i].to_string(), s: s + off, e: i + off });
    }
    o
}

pub fn shaped_ids(text: &str, off: usize, o: &Opts) -> Vec<Found> {
    let words = split_words(text, off);
    let r = res();
    let mut out = Vec::new();
    for i in 0..words.len() {
        let w = &words[i];
        let up = w.w.to_ascii_uppercase();
        let printed = strip(&up, ".,:;()[]*").to_string();
        let a = alnum(&w.w);
        if r.hin.is_match(&printed) {
            let id = if !o.hin_inside { printed.clone() } else if o.hin_prefix { alnum(&printed) }
                     else if printed.len() > 2 && printed.as_bytes()[2] == b'-' { printed[3..].to_string() } else { printed.clone() };
            out.push(Found { kind: "hin".into(), ident: id, s: w.s, e: w.e });
        } else if o.hin_inside && a.len() >= 12 + (!o.hin_maker_digits) as usize && a.len() <= 16 {
            for k in 0..=a.len() - 12 {
                let core = &a[k..k + 12];
                if !(r.hin_core.is_match(core) || (o.hin_maker_digits && hin_core_digits(core))) { continue; }
                let cc = if k >= 2 { &a[k - 2..k] } else { "" };
                let dash = !cc.is_empty() && COUNTRY.contains(&cc) && printed.contains(&format!("{cc}-"));
                out.push(Found { kind: "hin".into(), ident: if o.hin_prefix && dash { format!("{cc}{core}") } else { core.to_string() }, s: w.s, e: w.e });
                break;
            }
        }
        if let Some(v) = as_vin(&a) {
            out.push(Found { kind: "vin".into(), ident: v, s: w.s, e: w.e });
        } else if o.vin_windows {
            if let Some(vw) = vin_windows(&a, o.vin_window_max, o.pos10_rule) { out.push(Found { kind: "vin_w".into(), ident: vw, s: w.s, e: w.e }); }
        }
        let mut joined = a.clone();
        let mut j = i;
        while j + 1 < words.len() && joined.len() < 17 {
            j += 1;
            joined.push_str(&alnum(&words[j].w));
            if let Some(v2) = as_vin(&joined) { out.push(Found { kind: "vin".into(), ident: v2, s: w.s, e: words[j].e }); }
        }
    }
    out
}

fn after_label(kind: &str, text: &str, off: usize, o: &Opts) -> Option<Found> {
    let ids = shaped_ids(text, off, o);
    let pick = |v: &[&Found]| -> Found {
        let mut b = v[0];
        for c in &v[1..] {
            let (cb, bb) = (!check_digit_ok(&c.ident), !check_digit_ok(&b.ident));
            if (cb as u8) < (bb as u8) || (cb == bb && c.s < b.s) { b = c; }
        }
        b.clone()
    };
    if kind == "chassis_short" {
        let v: Vec<&Found> = ids.iter().filter(|c| c.kind == "vin" || c.kind == "vin_w").collect();
        if !v.is_empty() { return Some(pick(&v)); }
    }
    let v: Vec<&Found> = ids.iter().filter(|c| c.kind == kind || (kind == "vin" && c.kind == "vin_w")).collect();
    if !v.is_empty() { return Some(pick(&v)); }
    let words = split_words(text, off);
    for (wi, w) in words.iter().enumerate() {
        let up = w.w.to_ascii_uppercase();
        let printed = strip(&up, ".,:;()[]*").to_string();
        let a = alnum(&printed);
        if !has_digit(&a) { continue; }
        if (kind == "serial" || kind == "engine") && a.len() >= MIN_SERIAL_LEN {
            // a short letter prefix printed apart ("ABC 12345678") belongs to the serial
            if o.serial_prefix && wi == 1 {
                let p = alnum(&words[0].w);
                if (1..=4).contains(&p.len()) && p.chars().all(|c| c.is_ascii_uppercase()) && p.len() == words[0].w.trim().len() {
                    return Some(Found { kind: kind.into(), ident: format!("{p}{printed}"), s: words[0].s, e: w.e });
                }
            }
            return Some(Found { kind: kind.into(), ident: printed, s: w.s, e: w.e });
        }
        if (kind == "vin" || kind == "hin") && a.len() >= MIN_ID_LEN { return Some(Found { kind: kind.into(), ident: a, s: w.s, e: w.e }); }
        if kind == "chassis_short" && a.len() >= MIN_ID_LEN && a.len() <= CHASSIS_MAX_LEN { return Some(Found { kind: kind.into(), ident: a, s: w.s, e: w.e }); }
    }
    None
}

/// Height of a box in its reading frame (start-top to start-bottom), in photo pixels.
pub fn box_height(q: &Quad) -> f64 { (q[3][0] - q[0][0]).hypot(q[3][1] - q[0][1]) }

pub fn bounds(b: &Quad) -> [f64; 4] {
    let (mut x0, mut y0, mut x1, mut y1) = (1e18f64, 1e18f64, -1e18f64, -1e18f64);
    for p in b { x0 = x0.min(p[0]); y0 = y0.min(p[1]); x1 = x1.max(p[0]); y1 = y1.max(p[1]); }
    [x0, y0, x1, y1]
}

fn part_box(l: &Line, s: usize, e: usize) -> Quad {
    let n = l.chars.len();
    if (s == 0 && e == l.text.len()) || n == 0 { return l.qbox; }
    let lo = if s < n { l.chars[s].x } else { 0.0 };
    let hi = if e > 0 && e <= n { l.chars[e - 1].x } else { 1.0 };
    let pad = 0.5 / n.max(1) as f64;
    let (fs, fe) = ((lo - pad).max(0.0), (hi + pad).min(1.0));
    let lerp = |a: P2, b: P2, f: f64| [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    let q = &l.qbox;
    [lerp(q[0], q[1], fs), lerp(q[0], q[1], fe), lerp(q[3], q[2], fe), lerp(q[3], q[2], fs)]
}

pub fn find_candidates(lines: &[Line], o: &Opts) -> Vec<Cand> {
    let r = res();
    let mut cands: Vec<Cand> = Vec::new();
    let add = |cands: &mut Vec<Cand>, f: &Found, li: usize, method: &str, label: bool| {
        let l = &lines[li];
        let window = f.kind == "vin_w";
        let mut c = Cand {
            kind: if window { "vin".into() } else { f.kind.clone() },
            text: f.ident.clone(),
            raw: l.text[f.s..f.e].to_string(),
            score: l.score,
            qbox: part_box(l, f.s, f.e),
            method: format!("{method}{}", if window { ", window" } else { "" }),
            label, line: li, window, checksum: -1, ..Default::default()
        };
        c.cmin = 2.0;
        let mut pos = Vec::new();
        for k in f.s..f.e.min(l.chars.len()) {
            if l.chars[k].c != ' ' { c.cmin = c.cmin.min(l.chars[k].p); }
            if l.chars[k].c.is_ascii_alphanumeric() { pos.push(k); }
        }
        if c.cmin > 1.5 { c.cmin = l.score; }
        if c.kind == "vin" && !window && pos.len() == 17 && c.text.len() == 17 {
            let mut dec = String::new();
            let tb: Vec<char> = c.text.chars().collect();
            for &k in &pos {
                let h = &l.chars[k];
                let u = h.c.to_ascii_uppercase();
                let mut alts: Vec<(char, f64)> = Vec::new();
                let mut alt_best: Option<char> = None;
                for a in 0..3 {
                    let au = h.ac[a].to_ascii_uppercase();
                    if !in_vin(au) || au == u || alts.iter().any(|x| x.0 == au) { continue; }
                    alts.push((au, h.ap[a] as f64));
                    if alt_best.is_none() { alt_best = Some(au); }
                }
                c.palt.push(alts);
                let idx = dec.len();
                dec.push(if in_vin(u) { u } else if o.vin_decode && alt_best.is_some() { alt_best.unwrap() } else { tb[idx] });
            }
            if o.vin_decode && dec != c.text && vin_re(&dec) { c.text = dec.clone(); c.method += ", VIN alphabet decoding"; }
            if c.text != dec { c.palt.clear(); }
        }
        c.joined = strip(&c.raw, " ").contains(' ');
        cands.push(c);
    };
    let labels: Vec<&(String, Regex)> = r.labels.iter().chain(if o.more_labels { r.labels_more.iter() } else { [].iter() }).collect();
    for i in 0..lines.len() {
        let text = &lines[i].text;
        for (kind, re) in labels.iter().map(|x| (x.0.as_str(), &x.1)) {
            let m = match re.find(text) { Some(m) => m, None => continue };
            let end = m.end();
            if let Some(f) = after_label(kind, &text[end..], end, o) { add(&mut cands, &f, i, "label, same line", true); break; }
            if split_words(&text[end..], 0).iter().any(|w| alnum(&w.w).len() >= MIN_ID_LEN && has_digit(&w.w)) { break; }
            let b = bounds(&lines[i].qbox);
            let (x1, y1, x2, y2) = (b[0], b[1], b[2], b[3]);
            let h = y2 - y1;
            let (mut right, mut below): (Vec<(f64, usize)>, Vec<(f64, usize)>) = (vec![], vec![]);
            for j in 0..lines.len() {
                if j == i { continue; }
                let q = bounds(&lines[j].qbox);
                if q[0] >= x2 - h && y2.min(q[3]) - y1.max(q[1]) > 0.4 * h { right.push((q[0] - x2, j)); }
                if q[1] >= y2 - 0.3 * h && q[1] - y2 < 3.0 * h && q[0] < x2 + 2.0 * h && q[2] > x1 - 2.0 * h { below.push((q[1] - y2, j)); }
            }
            let srt = |v: &mut Vec<(f64, usize)>| v.sort_by(|a, b| crate::det::fcmp(a.0, b.0).then(a.1.cmp(&b.1)));
            srt(&mut right);
            srt(&mut below);
            'groups: for (grp, method) in [(&right, "label, to the right"), (&below, "label, below")] {
                for &(_, j) in grp.iter() {
                    let t = &lines[j].text;
                    if labels.iter().any(|x| x.1.is_match(t)) { continue; }
                    if let Some(f2) = after_label(kind, t, 0, o) { add(&mut cands, &f2, j, method, true); break 'groups; }
                }
            }
            break;
        }
    }
    for i in 0..lines.len() {
        for f in shaped_ids(&lines[i].text, 0, o) {
            if !cands.iter().any(|c| c.text == f.ident) { add(&mut cands, &f, i, "shape", false); }
        }
    }
    if cands.is_empty() {
        let mut best: Option<(usize, usize, f64, Found)> = None;
        for (i, l) in lines.iter().enumerate() {
            for w in split_words(&l.text, 0) {
                let a = alnum(&w.w);
                if a.len() >= 8 && has_digit(&a) && has_alpha_upper(&a) {
                    let better = match &best { None => true, Some((_, bl, bs, _)) => a.len() > *bl || (a.len() == *bl && l.score > *bs) };
                    if better { best = Some((i, a.len(), l.score, Found { kind: String::new(), ident: a, s: w.s, e: w.e })); }
                }
            }
        }
        if let Some((i, _, _, f)) = best { add(&mut cands, &f, i, "longest word", false); }
    }
    if cands.is_empty() && o.short_serial {
        // an unlabelled short serial: the best-read all-digit word of 5 to 8 digits (review)
        let mut best: Option<(usize, f64, Found)> = None;
        for (i, l) in lines.iter().enumerate() {
            for w in split_words(&l.text, 0) {
                let a = alnum(&w.w);
                if (5..=8).contains(&a.len()) && a.chars().all(|c| c.is_ascii_digit()) && best.as_ref().is_none_or(|b| l.score > b.1) {
                    best = Some((i, l.score, Found { kind: String::new(), ident: a, s: w.s, e: w.e }));
                }
            }
        }
        if let Some((i, _, f)) = best { add(&mut cands, &f, i, "short number", false); }
    }
    cands
}

/// C++ `ostream << double` (6 significant digits, no trailing zeros) for the reason texts.
fn g(v: f64) -> String {
    let s = format!("{v}");
    if s.len() > 8 { format!("{:.6}", v).trim_end_matches('0').trim_end_matches('.').to_string() } else { s }
}

pub fn judge(c: &mut Cand, o: &Opts) {
    judge_(c, o);
    if c.status == "ok" && c.cmin < o.ok_min_char {
        c.status = "review".into();
        c.reason += &format!(", but one character was read with confidence {:.2} (below {})", c.cmin, g(o.ok_min_char));
    }
}

fn judge_(c: &mut Cand, o: &Opts) {
    c.checksum = -1;
    if c.kind == "vin" && c.text.len() == 17 { c.checksum = check_digit_ok(&c.text) as i32; }
    let (s, r) = verdict(c, o);
    c.status = s.to_string();
    c.reason = r;
}

fn verdict(c: &Cand, o: &Opts) -> (&'static str, String) {
    let (kind, text, score, label) = (c.kind.as_str(), c.text.as_str(), c.score, c.label);
    let low = format!("OCR confidence {score:.2} is below ");
    if kind == "vin" && text.len() == 17 {
        let ok = c.checksum == 1;
        let where_ = if label { "after a VIN label" } else { "found by its shape" };
        if c.window { return ("review", format!("17 characters taken out of a reading of {}: confirm against the photo", alnum(&c.raw).len())); }
        if o.pos10_rule && !pos10_ok(text) {
            return ("review", "position 10 (model year) cannot be U, Z or 0: a misread is likely".into());
        }
        if o.joined_needs_check && c.joined && !ok {
            return ("review", "17 characters made by joining separate words, no valid check digit: may be ordinary text".into());
        }
        if ok {
            if score >= OK_SCORE && (label || box_height(&c.qbox) >= o.shape_ok_min_h) {
                return ("ok", format!("17 characters {where_}, check digit valid"));
            }
            if score >= OK_SCORE {
                return ("review", format!("check digit valid, but the text is only {:.0} px high and has no VIN label", box_height(&c.qbox)));
            }
            return ("review", format!("check digit valid but {low}{}", g(OK_SCORE)));
        }
        if CHECK_DIGIT_REGIONS.contains(text.chars().next().unwrap()) {
            return ("review", "check digit fails for a North American or Chinese VIN: a misread is likely".into());
        }
        if label && score >= OK_SCORE_UNCHECKED { return ("ok", "17 characters after a VIN label; check digit not used in this region".into()); }
        if !label && c.joined {
            return ("review", "17 characters made by joining separate words, no VIN label and no valid check digit: may be ordinary text".into());
        }
        if !label && score >= OK_SCORE_NO_PROOF && box_height(&c.qbox) >= o.shape_ok_min_h {
            return ("ok", "17 characters found by its shape, read with very high confidence; check digit not used in this region".into());
        }
        if !label { return ("review", format!("17 characters, check digit not used in this region, no VIN label and {low}{}", g(OK_SCORE_NO_PROOF))); }
        return ("review", format!("check digit not used in this region and {low}{}", g(OK_SCORE_UNCHECKED)));
    }
    match kind {
        "vin" => ("review", format!("after a VIN label but {} characters: short, partial or pre-1981 VIN", text.len())),
        "chassis_short" => ("review", format!("{} characters after a Chassis label: a short chassis number, no check exists", text.len())),
        "hin" => {
            if !res().hin.is_match(text) { ("review", format!("after a HIN label but not in the 12-character HIN format ({} characters)", text.len())) }
            else if score >= OK_SCORE_UNCHECKED { ("ok", "HIN format valid (a HIN has no check digit)".into()) }
            else { ("review", format!("HIN format valid but {low}{}", g(OK_SCORE_UNCHECKED))) }
        }
        "engine" => ("review", "engine number after a label: it is not the vehicle's identifier".into()),
        "serial" => {
            if score >= OK_SCORE_UNCHECKED { ("ok", "serial after a label (a serial has no check)".into()) }
            else { ("review", format!("serial after a label but {low}{}", g(OK_SCORE_UNCHECKED))) }
        }
        _ => ("review", "longest word with letters and digits; no label, cannot be verified".into()),
    }
}

fn status_rank(s: &str) -> i32 { match s { "ok" => 2, "review" => 1, _ => 0 } }
fn kind_rank(k: &str) -> i32 { match k { "vin" => 3, "hin" | "chassis_short" => 2, "serial" => 1, _ => 0 } }

/// (vehicle id, status, kind, valid check digit, label) and then the score.
fn rank5(c: &Cand) -> (bool, i32, i32, bool, bool) {
    let vid = (c.kind == "vin" || c.kind == "hin" || c.kind == "chassis_short") && (c.label || c.checksum == 1 || c.status == "ok");
    (vid, status_rank(&c.status), kind_rank(&c.kind), c.checksum == 1, c.label)
}
pub fn rank_cmp(a: &Cand, b: &Cand) -> std::cmp::Ordering {
    rank5(a).cmp(&rank5(b)).then(a.score.partial_cmp(&b.score).unwrap_or(std::cmp::Ordering::Equal))
}
pub fn rank_gt_noscore(a: &Cand, b: &Cand) -> bool { rank5(a) > rank5(b) }

pub fn choose(cands: &mut [Cand], o: &Opts) -> Option<usize> {
    for c in cands.iter_mut() { judge(c, o); }
    if cands.is_empty() { return None; }
    let mut best = 0;
    for i in 1..cands.len() { if rank_cmp(&cands[i], &cands[best]) == std::cmp::Ordering::Greater { best = i; } }
    let valid: BTreeSet<String> = cands.iter().filter(|c| c.kind == "vin" && c.checksum == 1).map(|c| c.text.clone()).collect();
    let b = &mut cands[best];
    if b.status == "ok" && b.kind == "vin" && valid.len() > 1 {
        b.status = "review".into();
        b.reason = format!("two different valid VINs in the photo: {}", valid.into_iter().collect::<Vec<_>>().join(", "));
    }
    Some(best)
}

fn repair_one(vin: &str) -> Option<(String, String)> {
    let v: Vec<char> = vin.chars().collect();
    let mut found = None;
    let mut n = 0;
    for i in 0..17 {
        let Some((_, alts)) = LOOK_ALIKE.iter().find(|(c, _)| *c == v[i]) else { continue };
        for o in alts.chars() {
            let mut f = v.clone();
            f[i] = o;
            let fs: String = f.into_iter().collect();
            if check_digit_ok(&fs) && must_have_check_digit(&fs) {
                if n == 0 { found = Some((fs, format!("character {} changed from {} to {}", i + 1, v[i], o))); }
                n += 1;
            }
        }
    }
    if n == 1 { found } else { None }
}

fn complete_maker(t: &str) -> Option<(String, String)> {
    if t.len() != 16 { return None; }
    let mut fixes = BTreeSet::new();
    for m in CHECKED_MAKERS {
        for i in 0..3 {
            let cut = format!("{}{}", &m[..i], &m[i + 1..]);
            if t[..2] == cut {
                let f = format!("{m}{}", &t[2..]);
                if check_digit_ok(&f) { fixes.insert((f, format!("lost character {} ({}) put back", i + 1, &m[i..i + 1]))); }
            }
        }
    }
    if fixes.len() == 1 { fixes.into_iter().next() } else { None }
}

/// A checked maker code (MH1) with 2 or 3 characters lost at the start ("1JF...", "JF..."), or
/// with its H read as M ("MM1..."), put back when the check digit then passes.
fn fill_maker(t: &str) -> Option<(String, String)> {
    let t = alnum(t);
    let mut fixes = BTreeSet::new();
    for m in CHECKED_MAKERS {
        for k in 2..=3 {
            if t.len() + k == 17 && t.starts_with(&m[k..]) {
                let f = format!("{}{}", &m[..k], t);
                if check_digit_ok(&f) { fixes.insert((f, format!("lost maker code characters {} put back", &m[..k]))); }
            }
        }
        if t.len() == 17 && t.starts_with("MM") && &m[..2] == "MH" {
            let f = format!("MH{}", &t[2..]);
            if f.starts_with(m) && check_digit_ok(&f) { fixes.insert((f, "maker code MM read as MH".to_string())); }
        }
    }
    if fixes.len() == 1 { fixes.into_iter().next() } else { None }
}

/// The ok_policy switch, on the chosen answer only.
pub fn final_status(c: &mut Cand, o: &Opts) {
    if c.status != "ok" || o.ok_policy == "all" { return; }
    let proven = c.kind == "vin" && c.checksum == 1 && must_have_check_digit(&c.text);
    if o.ok_policy == "no_unchecked_kinds" && c.kind == "vin" { return; }
    if o.ok_policy == "checked" && proven { return; }
    c.status = "review".into();
    c.reason += "; no check exists for this answer, so a person confirms it";
}

/// A reading one character off, repaired with the check digit; always `review`.
pub fn repair(c: &mut Cand, o: &Opts) {
    if c.status == "ok" { return; }
    let mut found: Option<(String, String)> = None;
    if c.kind == "vin" && c.text.len() == 17 && c.checksum == 0 && o.alt_repair && c.palt.len() == 17 {
        let tb: Vec<char> = c.text.chars().collect();
        let mut n = 0;
        let mut bestp = 0.0;
        for i in 0..17 {
            for &(ch, p) in &c.palt[i] {
                if p < o.alt_min { continue; }
                let mut f = tb.clone();
                f[i] = ch;
                let fs: String = f.into_iter().collect();
                if check_digit_ok(&fs) && must_have_check_digit(&fs) {
                    n += 1;
                    if p > bestp {
                        bestp = p;
                        found = Some((fs, format!("character {} changed from {} to {} (the recogniser's second choice)", i + 1, tb[i], ch)));
                    }
                }
            }
        }
        if n != 1 { found = None; }
    }
    if found.is_none() && c.kind == "vin" && c.text.len() == 17 && c.checksum == 0 { found = repair_one(&c.text); }
    else if found.is_none() && (c.kind.is_empty() || c.kind == "vin") && c.text.len() == 16 { found = complete_maker(&c.text); }
    if found.is_none() && o.maker_fill && (c.kind.is_empty() || c.kind == "vin") { found = fill_maker(&c.text); }
    let Some((fixed, what)) = found else { return };
    if c.other_reading.is_empty() { c.other_reading = c.text.clone(); }
    c.text = fixed;
    c.kind = "vin".into();
    c.checksum = 1;
    c.status = "review".into();
    c.method += ", repaired with the check digit";
    c.reason = format!("{what} so that the check digit is valid: confirm against the photo");
}

pub fn out_kind(k: &str) -> &'static str {
    match k { "vin" => "vin", "hin" => "hin", "chassis_short" | "serial" | "engine" => "serial", _ => "other" }
}
