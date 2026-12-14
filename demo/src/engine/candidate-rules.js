// The candidate's identifier rules, ported from extract/vin/rules.py (same names, same order, same
// reasons). Lines are {box, text, score, chars: [[char, prob, x_frac], ...], turn}. The switches
// (OPTS) have the same names and defaults as rules.OPTS; the reader sets them from its settings.
export const OPTS = { hin_inside: false, vin_windows: false, joined_needs_check: false, ok_policy: 'all', serial_ok: true, ok_min_char: 0.0 };

const MIN_ID_LEN = 6, MIN_SERIAL_LEN = 4, CHASSIS_MAX_LEN = 11, MIN_VIN_DIGITS = 3;
const OK_SCORE = 0.90, OK_SCORE_UNCHECKED = 0.95, OK_SCORE_NO_PROOF = 0.99;
export const CHECK_DIGIT_REGIONS = '12345L';
const CHECKED_MAKERS = ['MH1'];
const LOOK_ALIKE = { H: 'LM1N', L: 'H1', M: 'HN', N: 'HM', 1: 'HL7', 7: '1', J: '3', 3: 'J8B', B: '83', 8: 'B3', D: '0', 0: 'D', S: '5', 5: 'S', Z: '2', 2: 'Z', G: '6', 6: 'G', E: 'F', F: 'E' };
const KNOWN_WMI = ['1HG', '1FT', '1FA', '1G1', '1GC', '1N4', '2HG', '2T1', '3VW', '4T1', '5YJ', 'JHM', 'JTD', 'JTM',
  'JN1', 'JMZ', 'KMH', 'KNA', 'KLA', 'KMU', 'LGJ', 'LSV', 'MH1', 'MH3', 'MH8', 'MHK', 'MHR', 'MR0',
  'NM0', 'SB1', 'SAL', 'TMB', 'TMA', 'U5Y', 'VF1', 'VF3', 'VF7', 'VSS', 'WAU', 'WBA', 'WDB',
  'WDC', 'WDD', 'WF0', 'WME', 'WP0', 'WVG', 'WVW', 'W0L', 'XWE', 'YV1', 'ZAR', 'ZFA', 'ZFF', 'ZHW'];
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
const VALUES = { A: 1, B: 2, C: 3, D: 4, E: 5, F: 6, G: 7, H: 8, J: 1, K: 2, L: 3, M: 4, N: 5, P: 7, R: 9, S: 2, T: 3, U: 4, V: 5, W: 6, X: 7, Y: 8, Z: 9 };
const WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2];
const VIN_RE = /^[A-HJ-NPR-Z0-9]{17}$/;
const HIN_RE = /^(?:[A-Z]{2}-)?[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$/;
const HIN_CORE = /^[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}$/;
const STATUS_RANK = { ok: 2, review: 1, retake: 0 };
const KIND_RANK = { vin: 3, hin: 2, chassis_short: 2, serial: 1, engine: 0, '': 0 };
export const OUT_KIND = { vin: 'vin', hin: 'hin', chassis_short: 'serial', serial: 'serial', engine: 'serial', '': 'other' };

export const alnum = (t) => String(t).toUpperCase().replace(/[^A-Z0-9]/g, '');
const vinFix = (s) => s.replace(/I/g, '1').replace(/[OQ]/g, '0');
const strip = (w) => w.toUpperCase().replace(/^[.,:;()[\]*]+|[.,:;()[\]*]+$/g, '');
const fmt = (v, n) => v.toFixed(n);

export function checkDigitOk(vin) {
  if (!VIN_RE.test(vin)) return false;
  let t = 0;
  for (let i = 0; i < 17; i++) { const c = vin[i]; t += (c >= '0' && c <= '9' ? +c : VALUES[c]) * WEIGHTS[i]; }
  const r = t % 11;
  return vin[8] === (r === 10 ? 'X' : String(r));
}
export const mustHaveCheckDigit = (v) => CHECK_DIGIT_REGIONS.includes(v[0]) || CHECKED_MAKERS.some((m) => v.startsWith(m));

function repairOneCharacter(vin) {
  const fixes = [];
  [...vin].forEach((ch, i) => { for (const o of LOOK_ALIKE[ch] || '') { const f = vin.slice(0, i) + o + vin.slice(i + 1); if (checkDigitOk(f) && mustHaveCheckDigit(f)) fixes.push([f, `character ${i + 1} changed from ${ch} to ${o}`]); } });
  return fixes.length === 1 ? fixes[0] : null;
}
function completeMaker(text) {
  if (text.length !== 16) return null;
  const fixes = new Map();
  for (const mk of CHECKED_MAKERS) for (let i = 0; i < 3; i++) {
    if (text.slice(0, 2) === mk.slice(0, i) + mk.slice(i + 1)) { const f = mk + text.slice(2); if (checkDigitOk(f)) fixes.set(f, `lost character ${i + 1} (${mk[i]}) put back`); }
  }
  return fixes.size === 1 ? [...fixes.entries()][0] : null;
}
export function repair(c) {
  if (c.status === 'ok') return;
  let found;
  if (c.kind === 'vin' && c.text.length === 17 && c.checksum_ok === false) found = repairOneCharacter(c.text);
  else if ((c.kind === '' || c.kind === 'vin') && c.text.length === 16) found = completeMaker(c.text);
  else return;
  if (!found) return;
  c.other_reading = c.other_reading || c.text;
  c.text = found[0];
  Object.assign(c, { kind: 'vin', checksum_ok: true, status: 'review', method: c.method + ', repaired with the check digit',
    reason: `${found[1]} so that the check digit is valid: confirm against the photo` });
}

export function asVin(raw) {
  if (raw.length !== 17 || (raw.match(/\d/g) || []).length < MIN_VIN_DIGITS) return null;
  const f = vinFix(raw);
  return VIN_RE.test(f) ? f : null;
}
function splitWords(text, offset = 0) {
  const out = [], re = /\S+/g;
  let m;
  while ((m = re.exec(text))) out.push([m[0], m.index + offset, m.index + m[0].length + offset]);
  return out;
}
function vinWindows(a) {
  const opts = new Set();
  if (a.length >= 18 && a.length <= 20) {
    for (let i = 0; i + 17 <= a.length; i++) opts.add(a.slice(i, i + 17));
    if (a.length === 18) for (let i = 0; i < 18; i++) opts.add(a.slice(0, i) + a.slice(i + 1));
  } else if (a.length === 16) {
    for (let i = 0; i < 3; i++) for (const ch of 'ABCDEFGHJKLMNPRSTUVWXYZ0123456789') { const v = a.slice(0, i) + ch + a.slice(i); if (KNOWN_WMI.includes(v.slice(0, 3))) opts.add(v); }
  }
  const vins = new Set([...opts].map(asVin).filter(Boolean));
  const checked = [...vins].filter((v) => checkDigitOk(v) && mustHaveCheckDigit(v));
  if (checked.length === 1) return checked[0];
  if (checked.length) return null;
  const known = [...vins].filter((v) => KNOWN_WMI.includes(v.slice(0, 3)));
  return known.length === 1 ? known[0] : null;
}
export function shapedIds(text, offset = 0) {
  const words = splitWords(text, offset), out = [];
  words.forEach(([w, s, e], i) => {
    const printed = strip(w), a = alnum(w);
    if (HIN_RE.test(printed)) out.push(['hin', OPTS.hin_inside && printed[2] === '-' ? printed.slice(3) : printed, s, e]);
    else if (OPTS.hin_inside && a.length > 12 && a.length <= 16 && HIN_CORE.test(a.slice(-12))) out.push(['hin', a.slice(-12), s, e]);
    const v = asVin(a);
    if (v) out.push(['vin', v, s, e]);
    else if (OPTS.vin_windows) { const vw = vinWindows(a); if (vw) out.push(['vin_w', vw, s, e]); }
    let joined = a, j = i;
    while (j + 1 < words.length && joined.length < 17) {
      j++; joined += alnum(words[j][0]);
      const vj = asVin(joined);
      if (vj) out.push(['vin', vj, s, words[j][2]]);
    }
  });
  return out;
}
const pickChecked = (list) => list.slice().sort((x, y) => (checkDigitOk(x[1]) ? 0 : 1) - (checkDigitOk(y[1]) ? 0 : 1) || x[2] - y[2])[0];
function afterLabel(kind, text, offset = 0) {
  if (kind === 'chassis_short') { const v = shapedIds(text, offset).filter((c) => c[0] === 'vin' || c[0] === 'vin_w'); if (v.length) return pickChecked(v); }
  const shaped = shapedIds(text, offset).filter((c) => c[0] === kind || (kind === 'vin' && c[0] === 'vin_w'));
  if (shaped.length) return pickChecked(shaped);
  for (const [w, s, e] of splitWords(text, offset)) {
    const printed = strip(w), a = alnum(printed);
    if (!/\d/.test(a)) continue;
    if ((kind === 'serial' || kind === 'engine') && a.length >= MIN_SERIAL_LEN) return [kind, printed, s, e];
    if ((kind === 'vin' || kind === 'hin') && a.length >= MIN_ID_LEN) return [kind, a, s, e];
    if (kind === 'chassis_short' && a.length >= MIN_ID_LEN && a.length <= CHASSIS_MAX_LEN) return [kind, a, s, e];
  }
  return null;
}
export const bounds = (box) => { const xs = box.map((p) => p[0]), ys = box.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
function partBox(line, start, end) {
  const { box, text } = line;
  if ((start === 0 && end === text.length) || !line.chars || !line.chars.length) return box.map((p) => [+p[0], +p[1]]);
  const xs = line.chars.map((c) => c[2]), n = xs.length;
  const lo = start < n ? xs[start] : 0, hi = end > 0 && end <= n ? xs[end - 1] : 1, pad = 0.5 / Math.max(n, 1);
  const fs = Math.max(0, lo - pad), fe = Math.min(1, hi + pad);
  const [tl, tr, br, bl] = box, lerp = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  return [lerp(tl, tr, fs), lerp(tl, tr, fe), lerp(bl, br, fe), lerp(bl, br, fs)];
}
function findCandidates(lines) {
  const cands = [];
  const add = ([kind, ident, s, e], line, method, label) => {
    const text = line.text, win = kind === 'vin_w';
    const probs = (line.chars || []).slice(s, e).filter((c) => c[0] !== ' ').map((c) => c[1]);
    cands.push({ kind: win ? 'vin' : kind, text: ident, raw: text.slice(s, e), score: line.score, cmin: probs.length ? Math.min(...probs) : line.score,
      box: partBox(line, s, e), method: method + (win ? ', window' : ''), label, line, window: win, joined: /\s/.test(text.slice(s, e).trim()) });
  };
  lines.forEach((line, i) => {
    const text = line.text;
    for (const [kind, pattern] of LABELS) {
      const m = pattern.exec(text);
      if (!m) continue;
      const end = m.index + m[0].length;
      const found = afterLabel(kind, text.slice(end), end);
      if (found) { add(found, line, 'label, same line', true); break; }
      if (splitWords(text.slice(end)).some(([w]) => alnum(w).length >= MIN_ID_LEN && /\d/.test(w))) break;
      const [x1, y1, x2, y2] = bounds(line.box), h = y2 - y1;
      const others = lines.map((o, j) => [j, ...bounds(o.box)]).filter(([j]) => j !== i);
      const right = others.filter(([, bx1, by1, , by2]) => bx1 >= x2 - h && Math.min(y2, by2) - Math.max(y1, by1) > 0.4 * h).map(([j, bx1]) => [bx1 - x2, j]);
      const below = others.filter(([, bx1, by1, bx2]) => by1 >= y2 - 0.3 * h && by1 - y2 < 3 * h && bx1 < x2 + 2 * h && bx2 > x1 - 2 * h).map(([j, , by1]) => [by1 - y2, j]);
      outer: for (const [group, method] of [[right, 'label, to the right'], [below, 'label, below']]) {
        for (const [, j] of group.sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
          if (LABELS.some(([, p]) => p.test(lines[j].text))) continue;
          const f = afterLabel(kind, lines[j].text);
          if (f) { add(f, lines[j], method, true); break outer; }
        }
      }
      break;
    }
  });
  for (const line of lines) for (const f of shapedIds(line.text)) if (!cands.some((c) => c.text === f[1])) add(f, line, 'shape', false);
  if (!cands.length) {
    let best = null;
    for (const line of lines) for (const [w, s, e] of splitWords(line.text)) {
      const a = alnum(w);
      if (a.length >= 8 && /\d/.test(a) && /[A-Z]/.test(a) && (!best || a.length > best[0] || (a.length === best[0] && line.score > best[1]))) best = [a.length, line.score, ['', a, s, e], line];
    }
    if (best) add(best[2], best[3], 'longest word', false);
  }
  return cands;
}
export function judge(c) {
  const [status, reason] = judgeInner(c);
  if (status === 'ok' && (c.cmin ?? 1) < OPTS.ok_min_char) return ['review', `${reason}, but one character was read with confidence ${fmt(c.cmin, 2)} (below ${OPTS.ok_min_char})`];
  return [status, reason];
}
function judgeInner(c) {
  const { kind, text, score, label } = c, low = `OCR confidence ${fmt(score, 2)} is below `;
  c.checksum_ok = null;
  if (kind === 'vin' && text.length === 17) {
    c.checksum_ok = checkDigitOk(text);
    const where = label ? 'after a VIN label' : 'found by its shape';
    if (c.window) return ['review', `17 characters taken out of a reading of ${alnum(c.raw).length}: confirm against the photo`];
    if (OPTS.joined_needs_check && c.joined && !c.checksum_ok) return ['review', '17 characters made by joining separate words, no valid check digit: may be ordinary text'];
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
  if (kind === 'serial') {
    if (!OPTS.serial_ok) return ['review', 'serial after a label: a serial has no check, so a person confirms it'];
    return score >= OK_SCORE_UNCHECKED ? ['ok', 'serial after a label (a serial has no check)'] : ['review', `serial after a label but ${low}${OK_SCORE_UNCHECKED}`];
  }
  return ['review', 'longest word with letters and digits; no label, cannot be verified'];
}
export function rank(c) {
  const vehicle = ['vin', 'hin', 'chassis_short'].includes(c.kind) && (c.label || c.checksum_ok === true || c.status === 'ok');
  return [vehicle ? 1 : 0, STATUS_RANK[c.status], KIND_RANK[c.kind], c.checksum_ok === true ? 1 : 0, c.label ? 1 : 0, c.score];
}
export const cmpRank = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i]; return 0; };
export function finalStatus(c) {
  if (c.status !== 'ok' || OPTS.ok_policy === 'all') return;
  const proven = c.kind === 'vin' && c.checksum_ok === true && mustHaveCheckDigit(c.text);
  if (OPTS.ok_policy === 'no_unchecked_kinds' && c.kind === 'vin') return;
  if (OPTS.ok_policy === 'checked' && proven) return;
  c.status = 'review';
  c.reason += '; no check exists for this answer, so a person confirms it';
}
export function choose(lines) {
  const cands = findCandidates(lines);
  for (const c of cands) [c.status, c.reason] = judge(c);
  if (!cands.length) return [null, []];
  const best = cands.reduce((a, c) => (cmpRank(rank(c), rank(a)) > 0 ? c : a));
  const valid = [...new Set(cands.filter((c) => c.kind === 'vin' && c.checksum_ok).map((c) => c.text))].sort();
  if (best.status === 'ok' && best.kind === 'vin' && valid.length > 1) { best.status = 'review'; best.reason = 'two different valid VINs in the photo: ' + valid.join(', '); }
  return [best, cands];
}
