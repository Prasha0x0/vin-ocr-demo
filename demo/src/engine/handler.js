// The Lambda handler, in the browser: the same steps as tools/ocr_bench_csv.py analyse_bytes()
// and the same JSON as lambda/handler.py (the bench API fields of an existing HTTP OCR service plus the output contract:
// text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason).
// `run(img)` is the OCR engine: a BGR image in, {items: [{box, text, score}]} out.
import { rotate, preprocess, limitSide } from './image.js';
import { quality, DEFAULT_THRESHOLDS } from './quality.js';
import { findVins, readIdentifier, passRank, clearlyBetter, LABEL_KIND } from './identify.js';

export const CHOICES = { rotate: ['0', '90', '180', '270', 'auto'], mode: ['color', 'gray', 'clahe', 'invert'],
  kind: ['vin', 'signage'], gate: ['report', 'enforce'] };
const LEVEL = { ok: 0, review: 1, retake: 2 };
const worst = (a, b) => (LEVEL[b] > LEVEL[a] ? b : a);

export function options(query) {
  const o = {};
  for (const [k, v] of Object.entries(CHOICES)) o[k] = v.includes(query[k]) ? query[k] : v[0];
  o.max_side = parseInt(query.max_side || '0', 10) || 0;
  o.min_score = parseFloat(query.min_score || '0') || 0;
  return o;
}

// OCR one rotation; boxes come back in the coordinates of the rotated full-size photo
async function ocrOnce(run, img, deg, o) {
  const t = performance.now();
  const r = rotate(img, deg);
  const x = limitSide(preprocess(r, o.mode), o.max_side);
  const k = r.w / x.w;
  const { items, timing, answer } = await run(x);
  const scale = (b) => (k === 1 || !b ? b : b.map(([px, py]) => [px * k, py * k]));
  const out = items.filter((i) => i.score >= o.min_score).map((i) => ({ text: i.text, score: i.score, box: scale(i.box) }));
  // an engine with its own identifier rules (the candidate reader) gives its answer too
  return { items: out, s: (performance.now() - t) / 1000, engine_ms: timing, answer: answer ? { ...answer, box: scale(answer.box) } : null };
}

// img: decoded BGR photo; decode_s: seconds spent decoding it
export async function analyse(img, decode_s, query, run, backend, T = DEFAULT_THRESHOLDS) {
  const o = options(query);
  const q = quality(img, T);
  q.thresholds = T;
  const skipped = o.gate === 'enforce' && q.verdict === 'retake';
  let items = [], ocr_s = 0, total_ocr_s = 0, used = 0, engine_ms = null, answer = null;
  const tried = {};
  if (!skipped) {
    if (o.rotate === 'auto') {
      let best = null;
      for (const deg of [0, 90, 180, 270]) {
        const r = await ocrOnce(run, img, deg, o);
        total_ocr_s += r.s;
        tried[String(deg)] = { n: r.items.length, chars: r.items.reduce((a, i) => a + i.text.length, 0) };
        if (!best || clearlyBetter(passRank(r.items, o.kind), passRank(best.items, o.kind))) best = { ...r, deg };
      }
      ({ items, s: ocr_s, deg: used, engine_ms, answer } = best);
    } else {
      used = parseInt(o.rotate, 10);
      ({ items, s: ocr_s, engine_ms, answer } = await ocrOnce(run, img, used, o));
      total_ocr_s = ocr_s;
    }
  }
  const vins = findVins(items.map((i) => i.text));
  // bench status (decide_status in ocr_bench_csv.py), for kind=vin: 17-character VINs only
  const reasons = q.flags.map((f) => f.reason);
  let benchStatus = q.verdict;
  if (skipped) reasons.push('OCR skipped: quality gate says retake');
  else if (!items.length) { reasons.push('No text found'); benchStatus = worst(benchStatus, 'review'); }
  else if (o.kind === 'vin') {
    if (!vins.length) { reasons.push('No 17-character VIN found'); benchStatus = worst(benchStatus, 'review'); }
    else if (!(vins.find((v) => v.check_digit_ok) || vins[0]).check_digit_ok) { reasons.push('VIN check digit fails'); benchStatus = worst(benchStatus, 'review'); }
  }
  const r = {
    status: benchStatus, reasons, quality: q, items, vins,
    mean_conf: items.length ? Math.round(items.reduce((a, i) => a + i.score, 0) / items.length * 1000) / 1000 : null,
    rotation: used, tried, orig_size: [img.w, img.h], skipped_ocr: skipped, backend,
    timing: { decode_s, ocr_s, total_ocr_s, quality_ms: q.ms, engine_ms },
  };
  Object.assign(r, answer && o.kind === 'vin' ? engineContract(r, answer) : contract(r, o, skipped));
  return r;
}

// The contract from an engine that chose the identifier itself (the candidate reader). Its status
// stays its own (the candidate's rules); the bench status and quality flags stay in their fields.
function engineContract(r, a) {
  return {
    bench_status: r.status, status: a.status, reason: a.reason, text: a.text, vin: a.text, kind: a.kind, kind_detail: a.kind_detail || '',
    confidence: a.confidence, candidates: a.candidates, checksum_ok: a.checksum_ok,
    orientation: (r.rotation + (a.orientation || 0)) % 360, answer_box: a.box, method: a.method,
  };
}

// The output contract. Every identifier kind is read (identify.js). A wrong answer is worse
// than "unsure": `status` is ok only when the identifier rules accept the reading; a photo the
// quality check calls "retake" never gets ok. The bench's own status stays in `bench_status`.
function contract(r, o, skipped) {
  const id = skipped || o.kind !== 'vin' ? null : readIdentifier(r.items);
  let status, reason;
  if (skipped) { status = 'retake'; reason = 'OCR skipped: the quality check says retake'; }
  else if (!r.items.length) { status = 'retake'; reason = 'No text found'; }
  else if (!id) { status = o.kind === 'vin' ? 'retake' : r.status; reason = o.kind === 'vin' ? 'No identifier found in the text' : r.reasons.join('; '); }
  else {
    status = id.status; reason = id.reason;
    if (status === 'ok' && r.quality.verdict === 'retake') { status = 'review'; reason += '; the quality check says retake'; }
  }
  const text = id ? id.text : '';
  return {
    bench_status: r.status, status, reason,
    text, vin: text, kind: id ? LABEL_KIND[id.kind] : '', kind_detail: id ? id.kind || 'longest word' : '',
    confidence: id ? Math.round(id.score * 1e4) / 1e4 : 0, candidates: id ? id.candidates : [],
    checksum_ok: id ? id.checksum_ok : null, orientation: r.rotation,
    answer_box: id ? id.box : null, method: id ? id.method : '',
  };
}
