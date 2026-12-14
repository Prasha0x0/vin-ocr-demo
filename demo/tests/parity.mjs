// Compares the JavaScript RapidOCR port with Python RapidOCR on the same pixels (Node, onnxruntime-web
// WebAssembly). Input: the folder written by browser/parity_dump.py.
//   node tests/parity.mjs <dump dir> [models dir=.build/models] [fn=rapid|rapid-v4]
import fs from 'node:fs';
import path from 'node:path';
import * as ort from 'onnxruntime-web';
import { PPOCR, cropBox } from '../src/engine/ppocr.js';
import { makeImg } from '../src/engine/image.js';
import { findVins, bestVin, norm } from '../src/engine/identify.js';
import { FUNCTIONS } from '../src/functions.js';

const [dump, models = '.build/models', fn = 'rapid'] = process.argv.slice(2);
const cfg = FUNCTIONS[fn], m = (p) => path.join(models, path.basename(p));
const eng = await PPOCR.create(ort, { det: m(cfg.det), rec: m(cfg.rec), cls: m(cfg.cls), dict: m(cfg.dict) }, {}, undefined,
  async (p) => new Uint8Array(fs.readFileSync(p)));
const ref = JSON.parse(fs.readFileSync(path.join(dump, 'reference.json'), 'utf8'));
let sameList = 0, sameVin = 0, nItems = 0, nMatched = 0, maxBox = 0, maxScore = 0, ms = 0, boxesExact = 0, recSame = 0, recN = 0;
const diffs = [], recDiffs = [];
for (const r of ref) {
  const img = makeImg(r.w, r.h, 3, new Uint8Array(fs.readFileSync(path.join(dump, r.name + '.bgr'))));
  const t = performance.now();
  const { items } = await eng.run(img);
  ms += performance.now() - t;
  const py = r[fn], a = py.map((x) => x[1]), b = items.map((x) => x.text);
  // recognition alone: crop Python's boxes, then classify and read them in JavaScript
  if (py.length) {
    let crops = py.map((x) => cropBox(img, x[0].map(([px, py2]) => [px, py2])));
    crops = await eng.classify(crops);
    const rec = await eng.recognize(crops);
    py.forEach((x, k) => { recN++; if (rec[k][0] === x[1]) recSame++; else recDiffs.push(`${x[1]} -> ${rec[k][0]}`); });
  }
  for (const [box] of py) if (items.some((it) => it.box.every((p, k) => p[0] === box[k][0] && p[1] === box[k][1]))) boxesExact++;
  if (JSON.stringify(a) === JSON.stringify(b)) sameList++;
  else diffs.push({ name: r.name, python: a, js: b });
  const va = bestVin(findVins(a)), vb = bestVin(findVins(b));
  if ((va && va.vin) === (vb && vb.vin)) sameVin++;
  nItems += py.length;
  const used = new Set();
  for (const [box, text, score] of py) {
    const j = items.findIndex((it, k) => !used.has(k) && it.text === text);
    if (j < 0) continue;
    used.add(j); nMatched++;
    maxScore = Math.max(maxScore, Math.abs(items[j].score - score));
    for (let p = 0; p < 4; p++) for (let q = 0; q < 2; q++) maxBox = Math.max(maxBox, Math.abs(items[j].box[p][q] - box[p][q]));
  }
}
console.log(JSON.stringify({ fn, photos: ref.length, same_text_list: sameList, same_best_vin: sameVin,
  python_lines: nItems, lines_matched_by_text: nMatched, boxes_exact: boxesExact, max_box_diff_px: maxBox, max_score_diff: +maxScore.toFixed(5),
  rec_on_python_boxes_same: `${recSame}/${recN}`, rec_diffs: recDiffs.slice(0, 10),
  js_ms_per_photo: Math.round(ms / ref.length) }, null, 1));
for (const d of diffs.slice(0, 12)) {
  const A = new Set(d.python.map(norm)), Bs = new Set(d.js.map(norm));
  console.log(`- ${d.name}: only python ${JSON.stringify(d.python.filter((x) => !Bs.has(norm(x))))} only js ${JSON.stringify(d.js.filter((x) => !A.has(norm(x))))}`);
}
