// Finding the identifier in the OCR lines.
// * findVins / bestVin: the bench's 17-character VIN search (tools/ocr_bench_csv.py find_vins).
// * readIdentifier: every identifier kind (VIN, short VIN / chassis number, HIN, serial, engine
//   number), ported from an earlier reader (prior/pc-reader/ocr_vin.py: labels, shapes,
//   judge, rank, check-digit repair). One OCR pass; no strip re-read. Swap this module for the
//   candidate's logic (extract/vin/) when it is ready.

const VALUE = { A: 1, B: 2, C: 3, D: 4, E: 5, F: 6, G: 7, H: 8, J: 1, K: 2, L: 3, M: 4, N: 5, P: 7, R: 9, S: 2, T: 3, U: 4, V: 5, W: 6, X: 7, Y: 8, Z: 9 };
const WEIGHT = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2];
const VIN_RE = /^[A-HJ-NPR-Z0-9]{17}$/;
const HIN_RE = /^(?:[A-Z]{2}-)?[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$/;
const fixVin = (s) => s.replace(/[OQ]/g, '0').replace(/I/g, '1');

export function checkDigitOk(vin) {
  if (!VIN_RE.test(vin)) return false;
  let t = 0;
  for (let i = 0; i < 17; i++) { const c = vin[i]; t += (c >= '0' && c <= '9' ? +c : VALUE[c]) * WEIGHT[i]; }
  const r = t % 11;
  return vin[8] === (r === 10 ? 'X' : String(r));
}

export const norm = (s) => String(s).toUpperCase().replace(/[^A-Z0-9]/g, '');
const clean = (t) => { const s = norm(t); return s.startsWith('VIN') ? s.slice(3) : s; };

// The bench's VIN search: a box of exactly 17 characters, a VIN split over two neighbouring boxes,
// then a 17-character run inside one longer word.
export function findVins(texts) {
  const whole = texts.map(clean);
  const words = texts.flatMap((t) => t.split(/\s+/).filter(Boolean).map(clean));
  const exact = whole.filter((s) => s.length === 17);
  const split = whole.slice(0, -1).map((a, i) => [a, whole[i + 1]]).filter(([a, b]) => a && b && (a + b).length === 17).map(([a, b]) => a + b);
  const inside = [];
  for (const s of words) if (s.length > 17) for (let i = 0; i + 17 <= s.length; i++) inside.push(s.slice(i, i + 17));
  const out = [], seen = new Set();
  for (const raw of [...exact, ...split, ...inside]) {
    const v = fixVin(raw);
    if (seen.has(v) || !VIN_RE.test(v)) continue;
    if ((raw.match(/\d/g) || []).length < 3 || !/[A-Z]/.test(v)) continue;
    seen.add(v);
    out.push({ vin: v, check_digit_ok: checkDigitOk(v) });
  }
  return out;
}

export const bestVin = (vins) => (vins || []).find((v) => v.check_digit_ok) || (vins || [])[0] || null;

// ---------------------------------------------------------------- every identifier kind
const MIN_ID_LEN = 6, MIN_SERIAL_LEN = 4, CHASSIS_MAX_LEN = 11, MIN_VIN_DIGITS = 3;
const OK_SCORE = 0.90, OK_SCORE_UNCHECKED = 0.95, OK_SCORE_NO_PROOF = 0.99;
const CHECK_DIGIT_REGIONS = '12345L', CHECKED_MAKERS = ['MH1'];
const LOOK_ALIKE = { H: 'LM1N', L: 'H1', M: 'HN', N: 'HM', 1: 'HL7', 7: '1', J: '3', 3: 'J8B', B: '83', 8: 'B3', D: '0', 0: 'D', S: '5', 5: 'S', Z: '2', 2: 'Z', G: '6', 6: 'G', E: 'F', F: 'E' };
const NUM = String.raw`(?:\s*(?:n[o0]\b\.?|number|num\b\.?|#))`;
const LABELS = [
  ['vin', String.raw`vehicle\s+identification` + NUM + '?'],
  ['chassis_short', String.raw`ch[a4]s{1,2}[i1l]s{1,2}` + NUM + '?'],
  ['vin', String.raw`\bframe` + NUM],
  ['vin', String.raw`\bv\.?[i1l]\.?n\b\.?` + NUM + '?'],
  ['hin', String.raw`\bhull\s*(?:id\b\.?|identification)?` + NUM + '?'],
  ['hin', String.raw`\bh\.?[i1l]\.?n\b\.?` + NUM + '?'],
  ['serial', String.raw`\bserial` + NUM + '?'],
  ['serial', String.raw`\bs\s?\/\s?n\b`],
  ['engine', String.raw`\beng(?:ine)?\b\.?` + NUM],
  ['serial', String.raw`\bp\.?i\.?n\b\.?` + NUM + '?'],
].map(([k, p]) => [k, new RegExp(p + String.raw`\s*[:.\-]?\s*`, 'i')]);
const STATUS_RANK = { ok: 2, review: 1, retake: 0 };
const KIND_RANK = { vin: 3, hin: 2, chassis_short: 2, serial: 1, engine: 0, '': 0 };
// kinds as the ground truth names them (vin, hin, serial, other)
export const LABEL_KIND = { vin: 'vin', hin: 'hin', chassis_short: 'serial', serial: 'serial', engine: 'serial', '': 'other' };

const strip = (w) => w.toUpperCase().replace(/^[.,:;()[\]*]+|[.,:;()[\]*]+$/g, '');
const mustHaveCheckDigit = (v) => CHECK_DIGIT_REGIONS.includes(v[0]) || CHECKED_MAKERS.some((m) => v.startsWith(m));

function asVin(raw) {
  if (raw.length !== 17 || (raw.match(/\d/g) || []).length < MIN_VIN_DIGITS) return null;
  const f = fixVin(raw);
  return VIN_RE.test(f) ? f : null;
}

function splitWords(text, offset = 0) {
  const out = [], re = /\S+/g;
  let m;
  while ((m = re.exec(text))) out.push([m[0], m.index + offset, m.index + m[0].length + offset]);
  return out;
}

function shapedIds(text, offset = 0) {
  const words = splitWords(text, offset), out = [];
  words.forEach(([w, s, e], i) => {
    const printed = strip(w);
    if (HIN_RE.test(printed)) out.push(['hin', printed, s, e]);
    const v = asVin(norm(w));
    if (v) out.push(['vin', v, s, e]);
    let joined = norm(w), j = i;
    while (j + 1 < words.length && joined.length < 17) {
      j++; joined += norm(words[j][0]);
      const vj = asVin(joined);
      if (vj) out.push(['vin', vj, s, words[j][2]]);
    }
  });
  return out;
}

const pickChecked = (list) => list.slice().sort((a, b) => (checkDigitOk(a[1]) ? 0 : 1) - (checkDigitOk(b[1]) ? 0 : 1) || a[2] - b[2])[0];

function afterLabel(kind, text, offset = 0) {
  if (kind === 'chassis_short') {
    const vins = shapedIds(text, offset).filter((c) => c[0] === 'vin');
    if (vins.length) return pickChecked(vins);
  }
  const shaped = shapedIds(text, offset).filter((c) => c[0] === kind);
  if (shaped.length) return pickChecked(shaped);
  for (const [w, s, e] of splitWords(text, offset)) {
    const printed = strip(w), a = norm(printed);
    if (!/\d/.test(a)) continue;
    if ((kind === 'serial' || kind === 'engine') && a.length >= MIN_SERIAL_LEN) return [kind, printed, s, e];
    if ((kind === 'vin' || kind === 'hin') && a.length >= MIN_ID_LEN) return [kind, a, s, e];
    if (kind === 'chassis_short' && a.length >= MIN_ID_LEN && a.length <= CHASSIS_MAX_LEN) return [kind, a, s, e];
  }
  return null;
}

const bounds = (box) => { const xs = box.map((p) => p[0]), ys = box.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };

// Corners of characters [start, end) of a line box, by their share of the text
function partCorners(box, text, start, end) {
  if (start === 0 && end === text.length) return box.map((p) => p.slice());
  const n = Math.max(text.length, 1), fs = start / n, fe = end / n;
  const [tl, tr, br, bl] = box, lerp = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  return [lerp(tl, tr, fs), lerp(tl, tr, fe), lerp(bl, br, fe), lerp(bl, br, fs)];
}

function findCandidates(lines) {
  const cands = [];
  const add = (found, box, text, score, method, label) => {
    const [kind, ident, s, e] = found;
    cands.push({ kind, text: ident, raw: text.slice(s, e), score, box: partCorners(box, text, s, e), method, label,
      joined: /\s/.test(text.slice(s, e).trim()) });
  };
  lines.forEach(({ box, text, score }, i) => {
    for (const [kind, pattern] of LABELS) {
      const m = pattern.exec(text);
      if (!m) continue;
      const end = m.index + m[0].length;
      const found = afterLabel(kind, text.slice(end), end);
      if (found) { add(found, box, text, score, 'label, same line', true); break; }
      if (splitWords(text.slice(end)).some(([w]) => norm(w).length >= MIN_ID_LEN && /\d/.test(w))) break;
      const [x1, y1, x2, y2] = bounds(box), h = y2 - y1;
      const others = lines.map((l, j) => [j, ...bounds(l.box)]).filter(([j]) => j !== i);
      const right = others.filter(([, bx1, by1, , by2]) => bx1 >= x2 - h && Math.min(y2, by2) - Math.max(y1, by1) > 0.4 * h).map(([j, bx1]) => [bx1 - x2, j]);
      const below = others.filter(([, bx1, by1, bx2]) => by1 >= y2 - 0.3 * h && by1 - y2 < 3 * h && bx1 < x2 + 2 * h && bx2 > x1 - 2 * h).map(([j, , by1]) => [by1 - y2, j]);
      outer: for (const [group, method] of [[right, 'label, to the right'], [below, 'label, below']]) {
        for (const [, j] of group.sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
          const l = lines[j];
          if (LABELS.some(([, p]) => p.test(l.text))) continue;
          const f = afterLabel(kind, l.text);
          if (f) { add(f, l.box, l.text, l.score, method, true); break outer; }
        }
      }
      break;
    }
  });
  for (const { box, text, score } of lines) {
    for (const f of shapedIds(text)) if (!cands.some((c) => c.text === f[1])) add(f, box, text, score, 'shape', false);
  }
  if (!cands.length) {
    let best = null;
    for (const { box, text, score } of lines) {
      for (const [w, s, e] of splitWords(text)) {
        const a = norm(w);
        if (a.length >= 8 && /\d/.test(a) && /[A-Z]/.test(a) && (!best || a.length > best[0] || (a.length === best[0] && score > best[1]))) best = [a.length, score, ['', a, s, e], box, text];
      }
    }
    if (best) add(best[2], best[3], best[4], best[1], 'longest word', false);
  }
  return cands;
}

function judge(c) {
  const { kind, text, score, label } = c, low = `OCR confidence ${score.toFixed(2)} is below `;
  c.checksum_ok = null;
  if (kind === 'vin' && text.length === 17) {
    c.checksum_ok = checkDigitOk(text);
    const where = label ? 'after a VIN label' : 'found by its shape';
    if (c.checksum_ok) return score >= OK_SCORE ? ['ok', `17 characters ${where}, check digit valid`] : ['review', `check digit valid but ${low}${OK_SCORE}`];
    if (CHECK_DIGIT_REGIONS.includes(text[0])) return ['review', 'check digit fails for a North American or Chinese VIN: a misread is likely'];
    if (label && score >= OK_SCORE_UNCHECKED) return ['ok', '17 characters after a VIN label; check digit not used in this region'];
    if (!label && c.joined) return ['review', '17 characters made by joining separate words, no VIN label and no valid check digit: may be ordinary text'];
    if (!label && score >= OK_SCORE_NO_PROOF) return ['ok', '17 characters found by its shape, read with very high confidence; check digit not used in this region'];
    if (!label) return ['review', `17 characters, check digit not used in this region, no VIN label and ${low}${OK_SCORE_NO_PROOF}`];
    return ['review', `check digit not used in this region and ${low}${OK_SCORE_UNCHECKED}`];
  }
  if (kind === 'vin') return ['review', `after a VIN label but ${text.length} characters: short, partial or pre-1981 VIN`];
  if (kind === 'chassis_short') return ['review', `${text.length} characters after a Chassis label: a short chassis number, no check exists`];
  if (kind === 'hin') {
    if (!HIN_RE.test(text)) return ['review', `after a HIN label but not in the 12-character HIN format (${text.length} characters)`];
    return score >= OK_SCORE_UNCHECKED ? ['ok', 'HIN format valid (a HIN has no check digit)'] : ['review', `HIN format valid but ${low}${OK_SCORE_UNCHECKED}`];
  }
  if (kind === 'engine') return ['review', "engine number after a label: it is not the vehicle's identifier"];
  if (kind === 'serial') return score >= OK_SCORE_UNCHECKED ? ['ok', 'serial after a label (a serial has no check)'] : ['review', `serial after a label but ${low}${OK_SCORE_UNCHECKED}`];
  return ['review', 'longest word with letters and digits; no label, cannot be verified'];
}

function rank(c) {
  const vehicle = ['vin', 'hin', 'chassis_short'].includes(c.kind) && (c.label || c.checksum_ok === true || c.status === 'ok');
  return [vehicle ? 1 : 0, STATUS_RANK[c.status], KIND_RANK[c.kind], c.checksum_ok === true ? 1 : 0, c.label ? 1 : 0, c.score];
}
const cmp = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i]; return 0; };

function repair(c) {
  if (c.status === 'ok') return;
  let found = null;
  if (c.kind === 'vin' && c.text.length === 17 && c.checksum_ok === false) {
    const fixes = [];
    [...c.text].forEach((ch, i) => {
      for (const o of LOOK_ALIKE[ch] || '') {
        const f = c.text.slice(0, i) + o + c.text.slice(i + 1);
        if (checkDigitOk(f) && mustHaveCheckDigit(f)) fixes.push([f, `character ${i + 1} changed from ${ch} to ${o}`]);
      }
    });
    if (fixes.length === 1) found = fixes[0];
  } else if ((c.kind === '' || c.kind === 'vin') && c.text.length === 16) {
    const fixes = new Map();
    for (const mk of CHECKED_MAKERS) for (let i = 0; i < 3; i++) {
      if (c.text.slice(0, 2) === mk.slice(0, i) + mk.slice(i + 1)) {
        const f = mk + c.text.slice(2);
        if (checkDigitOk(f)) fixes.set(f, `lost character ${i + 1} (${mk[i]}) put back`);
      }
    }
    if (fixes.size === 1) found = [...fixes.entries()][0];
  }
  if (!found) return;
  c.other_reading = c.other_reading || c.text;
  [c.text, c.reason] = [found[0], `${found[1]} so that the check digit is valid: confirm against the photo`];
  Object.assign(c, { kind: 'vin', checksum_ok: true, status: 'review', method: c.method + ', repaired with the check digit' });
}

// lines: [{box, text, score}] -> the best identifier with every candidate (null when none)
export function readIdentifier(lines) {
  const cands = findCandidates(lines);
  for (const c of cands) [c.status, c.reason] = judge(c);
  if (!cands.length) return null;
  const best = cands.reduce((a, c) => (cmp(rank(c), rank(a)) > 0 ? c : a));
  const valid = [...new Set(cands.filter((c) => c.kind === 'vin' && c.checksum_ok).map((c) => c.text))];
  if (best.status === 'ok' && best.kind === 'vin' && valid.length > 1) {
    best.status = 'review'; best.reason = 'two different valid VINs in the photo: ' + valid.sort().join(', ');
  }
  repair(best);
  const others = best.other_reading ? [best.other_reading] : [];
  for (const c of cands.slice().sort((a, b) => cmp(rank(b), rank(a)))) if (c.text !== best.text && !others.includes(c.text)) others.push(c.text);
  return { ...best, candidates: others, all: cands };
}

// How much text an OCR pass read: used to pick an angle with rotate=auto (ocr_bench_csv.py rank)
export function passRank(items, kind) {
  const vins = findVins(items.map((i) => i.text));
  return [kind === 'vin' && vins.some((v) => v.check_digit_ok) ? 1 : 0, items.reduce((a, i) => a + i.score * i.text.length, 0)];
}
export const clearlyBetter = (n, o) => n[0] > o[0] || (n[0] === o[0] && n[1] > o[1] * 1.05);
