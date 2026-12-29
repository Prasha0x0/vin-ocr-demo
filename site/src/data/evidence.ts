// Frozen rows from docs/SCORES.md, "Against every baseline" and "Results by MemorySize".
export const source = 'https://github.com/Prasha0x0/vin-ocr-demo/blob/cc5fb66/docs/SCORES.md';
export const rule = 'https://github.com/Prasha0x0/vin-ocr-demo/blob/cc5fb66/extract/vin/REQUIREMENTS.md';
export const live = 'https://vin-ocr-demo.pages.dev/';
export const benchmark = {test:156,dev:360,testExact:'69.9%',devExact:'81.7%',withinOne:'81.4%',wrong:'0.6%',wrongCount:1, memory:'1,769'};
// Recomputed with tools/scoreboard.py outcomes() on measurements/runs/standin-fc-cand-7cfa5350-1769.
export const outcomes = {test:{exactText:92,nearText:110,abstain:17,review:100},dev:{exactText:243,abstain:51}};
export const runSource='https://github.com/Prasha0x0/vin-ocr-demo/tree/69fb3fc/measurements/runs/standin-fc-cand-7cfa5350-1769';
export const protocolSource='https://github.com/Prasha0x0/vin-ocr-demo/blob/69fb3fc/measurements/README.md';
export const comparisons = [
  ['Rust reader','1,769','69.9%','396','2,384','133','$0.025'],
  ['Rust reader','3,008','69.9%','342','1,825','165','$0.033'],
  ['Earlier reader','3,008','70.5%','3,149','7,276','1,239','$0.176'],
  ['RapidOCR v4','3,008','53.2%','2,181','7,548','3,050','$0.142'],
  ['RapidOCR default','3,008','51.9%','2,862','7,251','2,412','$0.157'],
  ['PaddleOCR','3,008','57.7%','1,685','8,343','2,799','$0.153'],
  ['docTR','3,008','23.1%','1,592','3,277','2,380','$0.090'],
  ['EasyOCR','3,008','20.5%','2,389','14,325','3,022','$0.309'],
  ['Tesseract','3,008','14.1%','358','1,391','160','$0.029'],
  ['Existing HTTP OCR service (anonymised), HTTPS defaults','3,008 (reported)','35.9%','922','2,982','1,226','$0.058']
];
