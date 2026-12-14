// Compares the JavaScript candidate reader with extract/vin/reader.py on the same pixels (Node,
// onnxruntime-web WebAssembly). Input: the folder written by browser/candidate_parity_dump.py.
//   node tests/candidate_parity.mjs <dump dir> [models dir=.build/models]
import fs from 'node:fs';
import path from 'node:path';
import * as ort from 'onnxruntime-web';
import { CandidateReader } from '../src/engine/candidate.js';
import { makeImg } from '../src/engine/image.js';

const [dump, models = '.build/models'] = process.argv.slice(2);
const m = (f) => path.join(models, f);
const reader = await CandidateReader.create(ort, { det: m('det_v6tiny.onnx'), rec: m('rec_v6small.onnx'), classes: m('rec_v6small.classes.json') },
  {}, {}, async (p) => new Uint8Array(fs.readFileSync(p)));
const ref = JSON.parse(fs.readFileSync(path.join(dump, 'reference.json'), 'utf8'));
let sameText = 0, sameStatus = 0, sameLines = 0, ms = 0;
const diffs = [];
for (const r of ref) {
  const img = makeImg(r.w, r.h, 3, new Uint8Array(fs.readFileSync(path.join(dump, r.name + '.bgr'))));
  const t = performance.now();
  const { items, answer } = await reader.read(img);
  ms += performance.now() - t;
  if (answer.text === r.text) sameText++; else diffs.push(`${r.name}: python ${r.text || '-'} (${r.status}), js ${answer.text || '-'} (${answer.status})`);
  if (answer.status === r.status) sameStatus++;
  if (JSON.stringify(items.map((i) => i.text)) === JSON.stringify(r.lines)) sameLines++;
}
console.log(JSON.stringify({ photos: ref.length, same_text: sameText, same_status: sameStatus, same_lines: sameLines, js_ms_per_photo: Math.round(ms / ref.length),
  python_ms_per_photo: Math.round(ref.reduce((a, r) => a + r.ms, 0) / ref.length) }, null, 1));
for (const d of diffs.slice(0, 15)) console.log('- ' + d);
