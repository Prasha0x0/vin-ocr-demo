#!/usr/bin/env python3
r"""
Run RapidOCR, PaddleOCR, docTR (OnnxTR), EasyOCR and/or Tesseract on your photos and
write the same CSV as the "reference OCR service" batch report (its "Download
CSV" button), so your results line up column for column with the bench's AWS results.

For a web page like the bench (pick a photo, see the boxes, compare engines, Download CSV),
run tools/ocr_bench_server.py, which sits next to this file and uses it.

Every engine goes through the same steps (upload resize, quality check, rotation,
preprocessing, VIN search, CSV). Only the make_<engine>() function differs: it turns
that engine's output into the same list of (box, text, score).

Columns (same order and quoting as bench_photo_check_report.csv):
  photo, status, reasons, quality_verdict, sharpness, mean_luma, contrast,
  glare_frac, long_side, boxes, mean_conf, best_vin, vin_check_ok, total_s,
  handler_s, backend

What is copied from the bench page and what is not:
  * Copied: the browser's upload resize (long side 1600 px, JPEG quality 0.88),
    the rotate / preprocess / OCR max side / min score options, the 17-character
    VIN search with check digit, the "best VIN" rule, handler_s = decode + OCR,
    and the p50/p95 latency formula.
  * Not copied, because the bench does it on its server and the page does not
    show how: the quality metrics and thresholds, how status is decided, and how
    "auto" rotation picks a winner. This script uses its own versions of those
    (see quality() and decide_status()). Treat the quality columns as hints and
    compare engines on best_vin, boxes, mean_conf and timing.
    The bench's API answer includes quality.thresholds; save that object as a
    JSON file and pass --thresholds to use the same numbers.

Install: one environment for all five engines, with versions tested together: run
scripts/setup.sh (Linux/macOS) or scripts/setup.ps1 (Windows) from the repo root, or see the
top of requirements.txt. Tesseract itself is a separate program (apt install tesseract-ocr;
on Windows the UB Mannheim installer).

Or install only the engines you want, in any environment:
  pip install opencv-python numpy pillow
  pip install rapidocr onnxruntime        # or the older: pip install rapidocr_onnxruntime
  pip install paddleocr paddlepaddle      # PaddleOCR 2.x and 3.x both work
  pip install "onnxtr[cpu]"               # docTR, ONNX version ("onnxtr[gpu]" for CUDA);
                                          # plain python-doctr also works
  pip install easyocr                     # pulls in PyTorch
  pip install pytesseract                 # plus the Tesseract program
  pip install pillow-heif                 # optional, for iPhone .heic photos

Examples:
  python ocr_bench_csv.py photos/                       # every engine installed here
  python ocr_bench_csv.py photos/ --engine rapid paddle --truth data/vin/web_labels_seed.csv
  python ocr_bench_csv.py photos/ --bench bench_photo_check_report.csv --rotate auto

When you ask for more than one engine, each runs in its own Python process, one after
another, so engines that share an environment cannot slow down or crash each other.

Speed (check on your own photos that the VINs stay the same):
  --det-side 960        photos bigger than 960 px: text detector on a 960 px copy, text
                        still read at full size; smaller photos unchanged
                        (RapidOCR, PaddleOCR, EasyOCR)
  --paddle-model small  PaddleOCR 3.x with the smaller PP-OCRv6 models
  --baseline results    compare with an earlier run: same best VIN on how many photos,
                        and the time before and after
  python ocr_bench_csv.py photos/ --out results
  python ocr_bench_csv.py photos/ --det-side 960 --paddle-model small --out results_fast --baseline results

Engines in different venvs: run once per venv with --engine and the same --out.
Each run adds its engine(s); bench_compare.csv always shows every engine in --out.
  (venv with RapidOCR)   python ocr_bench_csv.py photos/ --engine rapid   --out results
  (venv with PaddleOCR)  python ocr_bench_csv.py photos/ --engine paddle  --out results
  (venv with docTR)      python ocr_bench_csv.py photos/ --engine doctr   --out results
  (venv with EasyOCR)    python ocr_bench_csv.py photos/ --engine easyocr --out results
  (venv with Tesseract)  python ocr_bench_csv.py photos/ --engine tesseract --out results

Output (in --out, default the current folder):
  bench_photo_check_report_<engine>.csv   same format as the bench CSV, one per engine
                                         (rapidocr, paddleocr, doctr, easyocr, tesseract)
  bench_ocr_<engine>.json                 every text each engine read, with scores
  bench_compare.csv                       one row per photo, engines side by side
                                         (and the bench's CSV, if you pass --bench)
To start over, delete the folder or use a new --out.

"boxes" means different things per engine: RapidOCR, PaddleOCR, docTR and Tesseract
return one box per text line, EasyOCR often one box per word.

--truth takes the specification's ground truth (file,text,kind,confidence,checked_by,note, e.g.
data/vin/web_labels_seed.csv) or a CSV with the columns photo,truth; photos are matched by file name.
"""
import argparse
import csv
import io
import json
import math
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

try:  # iPhone photos
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:
    pass

COLUMNS = ['photo', 'status', 'reasons', 'quality_verdict', 'sharpness', 'mean_luma', 'contrast',
           'glare_frac', 'long_side', 'boxes', 'mean_conf', 'best_vin', 'vin_check_ok', 'total_s',
           'handler_s', 'backend']
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff', '.heic', '.heif'}
LEVEL = {'ok': 0, 'review': 1, 'retake': 2}

# My own first guesses. Replace them with the bench's numbers via --thresholds.
DEFAULT_THRESHOLDS = {
    'blur_lap': 100.0,        # Laplacian variance below this = soft
    'blur_tile_sharp': 0.25,  # share of 4x4 tiles that must be sharp
    'motion_ratio': 4.0,      # stronger edges in one direction than the other
    'dark_mean': 60.0,        # mean brightness (0-255) below this = too dark
    'bright_mean': 210.0,     # above this = overexposed
    'low_contrast': 30.0,     # p95 - p5 brightness below this = flat
    'glare_frac': 0.03,       # share of near-white pixels
    'glare_blob': 0.01,       # share of the largest near-white spot
    'min_side': 640,          # long side in pixels
}


# ---------------------------------------------------------------- engines
def _version(dist):
    try:
        from importlib.metadata import version

        return version(dist)
    except Exception:
        return '?'


def _rapid_enums(params):
    """RapidOCR 3.x wants its enum types for model choices; JSON gives strings, so convert them:
    {"Det.ocr_version": "PP-OCRv4", "Det.model_type": "mobile"} works from the command line."""
    if not params:
        return params
    import rapidocr
    kinds = {'ocr_version': 'OCRVersion', 'model_type': 'ModelType', 'engine_type': 'EngineType'}
    langs = {'Det': 'LangDet', 'Cls': 'LangCls', 'Rec': 'LangRec'}
    out = {}
    for k, v in params.items():
        part, _, field = k.partition('.')
        enum = getattr(rapidocr, kinds.get(field) or (langs.get(part) if field == 'lang_type' else '') or '_', None)
        out[k] = enum(v) if enum is not None and isinstance(v, str) else v
    return out


def make_rapid(params, det_side=0):
    """Returns (name, run) where run(bgr ndarray) -> [(box, text, score), ...].
    det_side: for photos whose long side is bigger than this, run the text detector on a copy
    shrunk to det_side; the text itself is still read from crops of the full photo. Smaller
    photos are left exactly as by default (RapidOCR enlarges them for the detector, short
    side up to 736 px, which helps small photos). Two engines, picked per photo."""
    try:
        from rapidocr import RapidOCR  # rapidocr 2.x / 3.x
    except ImportError:
        RapidOCR = None
    tag = f' det{det_side}' if det_side else ''
    pick = lambda img, default, capped: capped if det_side and max(img.shape[:2]) > det_side else default
    if RapidOCR is not None:
        params = _rapid_enums(params)
        eng = RapidOCR(params=params) if params else RapidOCR()
        eng_cap = RapidOCR(params={'Det.limit_type': 'max', 'Det.limit_side_len': det_side, **(params or {})}) \
            if det_side else None

        def run(img):
            out = pick(img, eng, eng_cap)(img)
            boxes, txts, scores = getattr(out, 'boxes', None), getattr(out, 'txts', None), getattr(out, 'scores', None)
            if boxes is None or txts is None:
                return []
            return [(np.asarray(b).tolist(), str(t), float(s)) for b, t, s in zip(boxes, txts, scores)]

        models = ''.join(f' {params[k].value}' for k in ('Det.ocr_version',) if params and hasattr(params.get(k), 'value'))
        return f'rapidocr-{_version("rapidocr")}{models}{tag}', run

    from rapidocr_onnxruntime import RapidOCR  # rapidocr_onnxruntime 1.x
    eng = RapidOCR(**(params or {}))
    eng_cap = RapidOCR(**{'det_limit_type': 'max', 'det_limit_side_len': det_side, **(params or {})}) \
        if det_side else None

    def run(img):
        res, _ = pick(img, eng, eng_cap)(img)
        return [(np.asarray(b).tolist(), str(t), float(s)) for b, t, s in (res or [])]

    return f'rapidocr_onnxruntime-{_version("rapidocr_onnxruntime")}{tag}', run


def make_paddle(lang, extra, det_side=0, model=None):
    """det_side: as in make_rapid. model: PP-OCRv6 size for PaddleOCR 3.x (medium, small, tiny)."""
    # PaddleOCR 3.x downloads models through ModelScope, whose logging code imports PyTorch
    # whenever it is installed. PaddlePaddle and PyTorch in one process fight over CPU threads
    # (about 4x slower here; on Windows both can load Intel's OpenMP DLL and abort). PaddleOCR
    # does not need PyTorch, and runs in its own process when several engines are asked for,
    # so PyTorch is hidden from this process.
    if 'torch' not in sys.modules:
        sys.modules['torch'] = None
    import paddleocr
    from paddleocr import PaddleOCR

    ver = getattr(paddleocr, '__version__', None) or _version('paddleocr')
    major = int(re.match(r'\d+', ver).group()) if re.match(r'\d+', ver) else 3
    tag = (f' {model}' if model and major >= 3 else '') + (f' det{det_side}' if det_side else '')
    if major >= 3:
        kw = dict(use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=True)
        if model:  # naming the models replaces what lang would pick
            kw.update(text_detection_model_name=f'PP-OCRv6_{model}_det',
                      text_recognition_model_name=f'PP-OCRv6_{model}_rec')
        elif lang:
            kw['lang'] = lang
        kw.update(extra or {})
        eng = PaddleOCR(**kw)
        cap = dict(text_det_limit_type='max', text_det_limit_side_len=det_side) if det_side else {}

        def run(img):  # as in make_rapid: only photos bigger than det_side get the smaller detector input
            items = []
            for r in eng.predict(img, **(cap if cap and max(img.shape[:2]) > det_side else {})):
                polys = r.get('rec_polys')
                if polys is None:
                    polys = r.get('dt_polys', [])
                for b, t, s in zip(polys, r.get('rec_texts', []), r.get('rec_scores', [])):
                    items.append((np.asarray(b).tolist(), str(t), float(s)))
            return items
    else:
        kw = dict(use_angle_cls=True, show_log=False)
        if lang:
            kw['lang'] = lang
        if det_side:  # PaddleOCR 2.x already shrinks to 960 by default and never enlarges
            kw.update(det_limit_type='max', det_limit_side_len=det_side)
        if model:
            print('[paddle] --paddle-model needs PaddleOCR 3.x; ignored', file=sys.stderr)
        kw.update(extra or {})
        eng = PaddleOCR(**kw)

        def run(img):
            res = eng.ocr(img, cls=True)
            page = res[0] if res else None
            return [(np.asarray(b).tolist(), str(ts[0]), float(ts[1])) for b, ts in (page or [])]

    return f'paddleocr-{ver}{tag}', run


def make_doctr(extra):
    """docTR. Uses OnnxTR (the ONNX version, pip install onnxtr) if installed, else python-doctr.
    One item per text line (its words joined by spaces, score = mean word confidence),
    so it lines up with RapidOCR and PaddleOCR, which also return lines."""
    try:
        from onnxtr.models import ocr_predictor

        model = ocr_predictor(**(extra or {}))
        name = f'onnxtr-{_version("onnxtr")}'
    except ImportError:
        from doctr.models import ocr_predictor

        model = ocr_predictor(**{'pretrained': True, **(extra or {})})
        name = f'doctr-{_version("python-doctr")}'

    def run(img):
        page = model([cv2.cvtColor(img, cv2.COLOR_BGR2RGB)]).pages[0]  # docTR wants RGB
        h, w = page.dimensions
        items = []
        for block in page.blocks:
            for line in block.lines:
                words = [wd for wd in line.words if wd.value.strip()]
                if not words:
                    continue
                g = np.asarray(line.geometry, dtype=float)
                if g.shape == (2, 2):  # straight box ((xmin, ymin), (xmax, ymax)), relative
                    (x0, y0), (x1, y1) = g
                    g = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
                items.append(((g * [w, h]).tolist(), ' '.join(wd.value for wd in words),
                              float(np.mean([wd.confidence for wd in words]))))
        return items

    return name, run


def make_easyocr(extra, det_side=0):
    """EasyOCR. English by default; it uses the GPU if PyTorch can see one.
    det_side: as in make_rapid (EasyOCR calls it canvas_size). EasyOCR never enlarges photos by
    default, so photos smaller than det_side are unchanged."""
    import easyocr

    reader = easyocr.Reader(**{'lang_list': ['en'], 'verbose': False, **(extra or {})})
    read_kw = {'canvas_size': det_side} if det_side else {}

    def run(img):  # EasyOCR reads a 3-channel array as BGR, like OpenCV
        return [(np.asarray(b, dtype=float).tolist(), str(t), float(s))
                for b, t, s in reader.readtext(img, **read_kw)]

    return f'easyocr-{_version("easyocr")}' + (f' det{det_side}' if det_side else ''), run


def make_tesseract(cmd, lang, psm):
    """Tesseract through pytesseract. One item per text line (Tesseract's own line grouping),
    score = mean word confidence / 100, so it lines up with RapidOCR, PaddleOCR and docTR."""
    import os
    import shutil

    import pytesseract

    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    elif not shutil.which('tesseract') and os.name == 'nt':  # Windows installer does not add it to PATH
        for p in (r'C:\Program Files\Tesseract-OCR\tesseract.exe', r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe'):
            if Path(p).exists():
                pytesseract.pytesseract.tesseract_cmd = p
                break
    try:
        ver = str(pytesseract.get_tesseract_version()).split()[0]
    except pytesseract.TesseractNotFoundError:
        raise RuntimeError('the Tesseract program was not found. Install it, or pass --tesseract-cmd '
                           r'"C:\Program Files\Tesseract-OCR\tesseract.exe"') from None
    config = f'--psm {psm}' if psm else ''

    def run(img):
        d = pytesseract.image_to_data(cv2.cvtColor(img, cv2.COLOR_BGR2RGB), lang=lang, config=config,
                                      output_type=pytesseract.Output.DICT)
        lines = {}
        for i, text in enumerate(d['text']):
            conf = float(d['conf'][i])
            if d['level'][i] != 5 or not str(text).strip() or conf < 0:  # words only
                continue
            key = (d['page_num'][i], d['block_num'][i], d['par_num'][i], d['line_num'][i])
            lines.setdefault(key, []).append((str(text).strip(), conf / 100, d['left'][i], d['top'][i],
                                              d['left'][i] + d['width'][i], d['top'][i] + d['height'][i]))
        items = []
        for words in lines.values():
            x0, y0 = min(wd[2] for wd in words), min(wd[3] for wd in words)
            x1, y1 = max(wd[4] for wd in words), max(wd[5] for wd in words)
            items.append(([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], ' '.join(wd[0] for wd in words),
                          float(np.mean([wd[1] for wd in words]))))
        return items

    return f'tesseract-{ver}', run


# ---------------------------------------------------------------- VIN
VIN_VALUE = {**{str(d): d for d in range(10)},
             'A': 1, 'B': 2, 'C': 3, 'D': 4, 'E': 5, 'F': 6, 'G': 7, 'H': 8, 'J': 1, 'K': 2, 'L': 3, 'M': 4,
             'N': 5, 'P': 7, 'R': 9, 'S': 2, 'T': 3, 'U': 4, 'V': 5, 'W': 6, 'X': 7, 'Y': 8, 'Z': 9}
VIN_WEIGHT = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
VIN_CHARS = re.compile(r'[A-HJ-NPR-Z0-9]{17}')
NOT_IN_VIN = str.maketrans({'O': '0', 'Q': '0', 'I': '1'})  # letters a VIN never uses


def check_digit_ok(vin):
    r = sum(VIN_VALUE[c] * w for c, w in zip(vin, VIN_WEIGHT)) % 11
    return vin[8] == ('X' if r == 10 else str(r))


def _clean(text):
    s = re.sub(r'[^A-Z0-9]', '', text.upper())
    return s[3:] if s.startswith('VIN') else s


def find_vins(texts):
    """17-character VIN candidates, in this order: a box that reads exactly 17 characters
    (spaces and dashes ignored), a VIN split over two neighbouring boxes, then a 17-character
    run inside one longer word. Words are never joined, so plate captions such as
    "HULL IDENTIFICATION NUMBER" cannot turn into fake VINs."""
    whole = [_clean(t) for t in texts]
    words = [_clean(w) for t in texts for w in t.split()]
    exact = [s for s in whole if len(s) == 17]
    split = [a + b for a, b in zip(whole, whole[1:]) if a and b and len(a + b) == 17]
    inside = [s[i:i + 17] for s in words if len(s) > 17 for i in range(len(s) - 16)]
    out, seen = [], set()
    for raw in exact + split + inside:
        v = raw.translate(NOT_IN_VIN)  # OCR often reads 0 as O and 1 as I
        if v in seen or not VIN_CHARS.fullmatch(v):
            continue
        if len(re.findall(r'\d', raw)) < 3 or not re.search(r'[A-Z]', v):  # skip plain words and long numbers
            continue
        seen.add(v)
        out.append({'vin': v, 'check_digit_ok': check_digit_ok(v)})
    return out


def best_vin(vins):  # same rule as the bench page
    return next((v for v in vins if v['check_digit_ok']), vins[0] if vins else None)


def norm(s):
    return re.sub(r'[^A-Z0-9]', '', str(s).upper())


# ---------------------------------------------------------------- image steps
def upload_bytes(raw, side):
    """What the bench's browser sends: upright, long side <= side, JPEG quality 0.88."""
    if not side:
        return raw
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    s = min(1.0, side / max(im.size))
    if s == 1.0:
        return raw
    im = im.convert('RGB').resize((round(im.width * s), round(im.height * s)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=88)
    return buf.getvalue()


def decode(data):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:  # e.g. HEIC sent at original size
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB')
        img = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    return img


def preprocess(img, mode):
    if mode == 'color':
        return img
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if mode == 'clahe':
        g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    elif mode == 'invert':
        g = 255 - g
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def limit_side(img, side):
    h, w = img.shape[:2]
    if not side or max(h, w) <= side:
        return img
    s = side / max(h, w)
    return cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)


ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def rotate(img, deg):
    return cv2.rotate(img, ROTATE[deg]) if deg else img


# ---------------------------------------------------------------- quality (my own version)
def quality(img, T):
    t0 = time.perf_counter()
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    lap = cv2.Laplacian(g, cv2.CV_64F)
    sharpness = float(lap.var())
    tiles = [lap[i * h // 4:(i + 1) * h // 4, j * w // 4:(j + 1) * w // 4] for i in range(4) for j in range(4)]
    tiles = [t for t in tiles if t.size]
    sharp_tile_frac = sum(float(t.var()) >= T['blur_lap'] for t in tiles) / max(1, len(tiles))
    gx = cv2.Sobel(g, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_64F, 0, 1, ksize=3)
    ex, ey = float((gx * gx).mean()), float((gy * gy).mean())
    motion_ratio = max(ex, ey) / max(min(ex, ey), 1e-9)
    mean_luma = float(g.mean())
    p5, p95 = np.percentile(g, [5, 95])
    contrast = float(p95 - p5)
    glare = (g >= 250).astype(np.uint8)
    glare_frac = float(glare.mean())
    glare_blob = 0.0
    if glare.any():
        _, _, stats, _ = cv2.connectedComponentsWithStats(glare, connectivity=8)
        glare_blob = float(stats[1:, cv2.CC_STAT_AREA].max()) / g.size
    long_side = max(h, w)

    flags = []
    add = lambda level, reason: flags.append({'level': level, 'reason': reason})
    if sharpness < T['blur_lap']:
        if sharp_tile_frac < T['blur_tile_sharp']:
            add('retake', f'Blurry (sharpness {sharpness:.0f} < {T["blur_lap"]:.0f})')
        else:
            add('review', f'Soft overall (sharpness {sharpness:.0f}), {sharp_tile_frac:.0%} of tiles sharp')
        if motion_ratio > T['motion_ratio']:
            add('review', f'Possible motion blur (directional ratio {motion_ratio:.1f})')
    if mean_luma < T['dark_mean']:
        add('retake', f'Too dark (mean brightness {mean_luma:.0f})')
    elif mean_luma > T['bright_mean']:
        add('review', f'Overexposed (mean brightness {mean_luma:.0f})')
    if contrast < T['low_contrast']:
        add('review', f'Low contrast ({contrast:.0f})')
    if glare_blob > T['glare_blob']:
        add('retake', f'Glare spot covers {glare_blob:.1%} of the photo')
    elif glare_frac > T['glare_frac']:
        add('review', f'Glare on {glare_frac:.1%} of the photo')
    if long_side < T['min_side']:
        add('retake', f'Resolution too low ({long_side} px long side)')

    verdict = max((f['level'] for f in flags), key=LEVEL.get, default='ok')
    return {
        'verdict': verdict, 'flags': flags, 'ms': round((time.perf_counter() - t0) * 1000),
        'metrics': {'sharpness': round(sharpness, 1), 'sharp_tile_frac': round(sharp_tile_frac, 3),
                    'motion_ratio': round(motion_ratio, 2), 'mean_luma': round(mean_luma, 1),
                    'contrast': round(contrast, 1), 'glare_frac': round(glare_frac, 4),
                    'glare_blob': round(glare_blob, 4), 'long_side': long_side},
    }


def decide_status(q, items, vins, kind, skipped):
    reasons = [f['reason'] for f in q['flags']]
    level = q['verdict']
    if skipped:
        reasons.append('OCR skipped: quality gate says retake')
    elif not items:
        reasons.append('No text found')
        level = max(level, 'review', key=LEVEL.get)
    elif kind == 'vin':
        if not vins:
            reasons.append('No 17-character VIN found')
            level = max(level, 'review', key=LEVEL.get)
        elif not best_vin(vins)['check_digit_ok']:
            reasons.append('VIN check digit fails')
            level = max(level, 'review', key=LEVEL.get)
    return level, reasons


# ---------------------------------------------------------------- one photo
def ocr_once(run, img, deg, a):
    """OCR one rotation. Boxes come back in the coordinates of the rotated full-size photo,
    also when --max-side shrank the copy the engine saw (the web page draws them on the photo)."""
    t = time.perf_counter()
    r = rotate(img, deg)
    x = limit_side(preprocess(r, a.mode), a.max_side)
    k = r.shape[1] / x.shape[1]
    items = [(b if k == 1 else (np.asarray(b, dtype=float) * k).tolist(), txt, s)
             for b, txt, s in run(x) if s >= a.min_score]
    return items, time.perf_counter() - t


def rank(items, kind):
    vins = find_vins([t for _, t, _ in items])
    has_valid = kind == 'vin' and any(v['check_digit_ok'] for v in vins)
    return (has_valid, sum(s * len(t) for _, t, s in items))


def clearly_better(new, old):
    """For --rotate auto: a check-valid VIN wins; otherwise the new angle must read 5% more text
    (confidence x characters), so near-ties keep the earlier angle (0 degrees first)."""
    return new[0] > old[0] or (new[0] == old[0] and new[1] > old[1] * 1.05)


def analyse(path, name, run, backend, a, T):
    t0 = time.perf_counter()
    return analyse_bytes(path.read_bytes(), name, run, backend, a, T, t0)


def analyse_bytes(raw, name, run, backend, a, T, t0=None):
    """One photo, given as file bytes. Used by this script and by ocr_bench_server.py."""
    t0 = t0 or time.perf_counter()
    sent = upload_bytes(raw, a.upload_size)
    t1 = time.perf_counter()
    img = decode(sent)
    decode_s = time.perf_counter() - t1
    q = quality(img, T)
    q['thresholds'] = T

    skipped = a.gate == 'enforce' and q['verdict'] == 'retake'
    items, ocr_s, total_ocr_s, used, tried = [], 0.0, 0.0, 0, {}
    if not skipped:
        if a.rotate == 'auto':
            best = None
            for deg in (0, 90, 180, 270):
                it, s = ocr_once(run, img, deg, a)
                total_ocr_s += s
                tried[str(deg)] = {'n': len(it), 'chars': sum(len(t) for _, t, _ in it)}
                if best is None or clearly_better(rank(it, a.kind), rank(best[0], a.kind)):
                    best = (it, s, deg)
            items, ocr_s, used = best
        else:
            used = int(a.rotate)
            items, ocr_s = ocr_once(run, img, used, a)
            total_ocr_s = ocr_s

    vins = find_vins([t for _, t, _ in items])
    status, reasons = decide_status(q, items, vins, a.kind, skipped)
    return {
        'name': name, 'status': status, 'reasons': reasons, 'quality': q, 'items': items, 'vins': vins,
        'mean_conf': round(sum(s for _, _, s in items) / len(items), 3) if items else None,
        'rotation': used, 'tried': tried, 'orig_size': [img.shape[1], img.shape[0]], 'skipped_ocr': skipped,
        'backend': backend,
        'timing': {'decode_s': decode_s, 'ocr_s': ocr_s, 'total_ocr_s': total_ocr_s, 'quality_ms': q['ms']},
        'wall_s': time.perf_counter() - t0,
    }


# ---------------------------------------------------------------- CSV
def js(v):  # how the bench's JavaScript prints a value into the CSV
    if v is None:
        return ''
    if v is True or v is False:
        return 'true' if v else 'false'
    return v


def csv_row(r):
    q = r.get('quality') or {}
    m = q.get('metrics') or {}
    v = best_vin(r.get('vins') or [])
    t = r.get('timing')
    return [js(x) for x in [
        r['name'], r['status'], '; '.join(r.get('reasons') or []), q.get('verdict'), m.get('sharpness'),
        m.get('mean_luma'), m.get('contrast'), m.get('glare_frac'), m.get('long_side'), len(r.get('items') or []),
        r.get('mean_conf'), v and v['vin'], v and v['check_digit_ok'], round(r.get('wall_s') or 0, 3),
        f"{t['decode_s'] + t['total_ocr_s']:.3f}" if t else None, r.get('backend')]]


def write_csv(path, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator='\n')
        w.writerow(COLUMNS)
        w.writerows(rows)


def pct(values, q):  # same percentile rule as the bench page
    w = sorted(values)
    return w[min(len(w) - 1, math.floor(q * (len(w) - 1) + 0.5))] if w else None


def record(r):
    """What is kept per photo in bench_ocr_<engine>.json, for the side-by-side file."""
    v = best_vin(r['vins'])
    return {'photo': r['name'], 'status': r['status'], 'reasons': r['reasons'], 'backend': r['backend'],
            'best_vin': v and v['vin'], 'vin_check_ok': v and v['check_digit_ok'], 'boxes': len(r['items']),
            'mean_conf': r.get('mean_conf'), 'total_s': round(r['wall_s'], 3),
            'texts': [[t, round(s, 3)] for _, t, s in r['items']]}


def truth_found(d, truth):  # the bench's rule: the true value appears inside one box's text
    g = norm(truth)
    return any(g in norm(t) for t, _ in d['texts']) if g else None


ENGINES = {'rapid': 'rapidocr', 'paddle': 'paddleocr', 'doctr': 'doctr', 'easyocr': 'easyocr',
           'tesseract': 'tesseract'}  # --engine value: name used in the file names
ENGINE_ORDER = list(ENGINES.values())
PER_ENGINE = ['status', 'best_vin', 'vin_check_ok', 'boxes', 'mean_conf', 'total_s']


def load_runs(folder):
    return {f.stem[len('bench_ocr_'):]: {d['photo']: d for d in json.loads(f.read_text(encoding='utf-8'))}
            for f in Path(folder).glob('bench_ocr_*.json')}


def combine(out, names, truth, bench, baseline=None):
    """Summary and bench_compare.csv from every bench_ocr_*.json in the output folder, so engines
    run at different times (or from different venvs) end up side by side."""
    runs = load_runs(out)
    base = load_runs(baseline) if baseline else {}
    engines = sorted(runs, key=lambda e: (ENGINE_ORDER.index(e) if e in ENGINE_ORDER else 99, e))
    names = list(names)
    for e in engines:
        names += [n for n in runs[e] if n not in names]

    print(f'\nSummary of every engine in {out.resolve()}')
    for e in engines:
        ds = list(runs[e].values())
        c = {k: sum(d['status'] == k for d in ds) for k in ('ok', 'review', 'retake', 'error')}
        valid = sum(bool(d['vin_check_ok']) for d in ds)
        w = [d['total_s'] for d in ds if d['status'] != 'error']
        line = (f'{e:10s} OK {c["ok"]}  REVIEW {c["review"]}  RETAKE {c["retake"]}  errors {c["error"]}  '
                f'valid-check-digit VIN {valid}/{len(ds)}  '
                f'p50 {pct(w, .5) or 0:.2f} s  p95 {pct(w, .95) or 0:.2f} s')
        if truth:
            known = [(d, truth[Path(d['photo']).name]) for d in ds if Path(d['photo']).name in truth]
            found = sum(bool(truth_found(d, t)) for d, t in known)
            exact = sum(d['best_vin'] == norm(t) for d, t in known)
            line += f'  truth found {found}/{len(known)}  best VIN exact {exact}/{len(known)}'
        print(f'{line}  [{ds[0]["backend"] if ds else ""}]')
        if e in base:  # did a faster setting change what was read?
            b = base[e]
            common = [d for d in ds if d['photo'] in b]
            diff = [d['photo'] for d in common if d['best_vin'] != b[d['photo']]['best_vin']]
            bw = [d['total_s'] for d in b.values() if d['status'] != 'error']
            print(f'{"":10s} vs --baseline: same best VIN on {len(common) - len(diff)}/{len(common)} photos'
                  + (f' (different: {", ".join(diff[:5])}{", ..." if len(diff) > 5 else ""})' if diff else '')
                  + f'; p50 {pct(bw, .5) or 0:.2f} s -> {pct(w, .5) or 0:.2f} s'
                  + f'  [{next(iter(b.values()))["backend"] if b else ""}]')

    head = ['photo'] + (['truth'] if truth else [])
    if bench:
        head += [f'bench_{k}' for k in PER_ENGINE]
    for e in engines:
        head += [f'{e}_{k}' for k in PER_ENGINE] + ([f'{e}_truth_found'] if truth else [])
    lines = []
    for name in names:
        key = Path(name).name
        row = [name] + ([truth.get(key, '')] if truth else [])
        if bench:
            b = bench.get(key, {})
            row += [b.get(k, '') for k in PER_ENGINE]
        for e in engines:
            d = runs[e].get(name)
            row += [d[k] for k in PER_ENGINE] if d else [None] * len(PER_ENGINE)
            if truth:
                row.append(truth_found(d, truth[key]) if d and key in truth else None)
        lines.append([js(x) for x in row])
    with open(out / 'bench_compare.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator='\n')
        w.writerow(head)
        w.writerows(lines)
    return engines


# ---------------------------------------------------------------- main
def collect(inputs):
    out = []
    for p in map(Path, inputs):
        if p.is_dir():
            out += [(f, f.relative_to(p).as_posix()) for f in sorted(p.rglob('*'))
                    if f.is_file() and f.suffix.lower() in IMAGE_EXT]
        elif p.is_file():
            out.append((p, p.name))
        else:
            sys.exit(f'Not found: {p}')
    return out


def read_truth(path):
    """photo file name -> true text. Reads the specification's format (file,text,kind,confidence,checked_by,note;
    unreadable rows are skipped) or this repo's older photo,truth format."""
    with open(path, newline='', encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    if rows and 'file' in rows[0] and 'text' in rows[0]:
        return {Path(r['file']).name: r['text'].strip() for r in rows
                if (r.get('confidence') or '').strip().lower() != 'unreadable' and '?' not in (r.get('text') or '')}
    if not rows or 'photo' not in rows[0] or 'truth' not in rows[0]:
        sys.exit(f'{path}: needs a header row with the columns file,text (the specification\'s format) or photo,truth')
    return {Path(r['photo']).name: r['truth'].strip() for r in rows}


def read_bench(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return {Path(r['photo']).name: r for r in csv.DictReader(f)}


def start_engine(e, a):
    """Load one engine and run it once on a throwaway image. The first call loads models; the
    bench reports that separately as a Lambda cold start, so it stays out of the timing columns."""
    warm = np.full((96, 480, 3), 255, np.uint8)
    cv2.putText(warm, '1HGCM82633A004352', (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    if e == 'rapid':
        backend, run = make_rapid(json.loads(a.rapid_params), a.det_side)
    elif e == 'doctr':
        backend, run = make_doctr(json.loads(a.doctr_args))
    elif e == 'easyocr':
        backend, run = make_easyocr(json.loads(a.easyocr_args), a.det_side)
    elif e == 'tesseract':
        backend, run = make_tesseract(a.tesseract_cmd, a.tesseract_lang, a.tesseract_psm)
    else:
        extra = json.loads(a.paddle_args)
        try:
            backend, run = make_paddle(a.paddle_lang or None, extra, a.det_side, a.paddle_model)
            run(warm)
            return backend, run
        except ImportError:
            raise
        except Exception as ex:
            if 'enable_mkldnn' in extra:
                raise
            # paddlepaddle 3.3 on some CPUs: "ConvertPirAttribute2RuntimeAttribute not support"
            print(f'[paddle] first run failed ({str(ex).splitlines()[0][:120]}); '
                  'retrying with enable_mkldnn=False (slower)', file=sys.stderr)
            backend, run = make_paddle(a.paddle_lang or None, {**extra, 'enable_mkldnn': False},
                                       a.det_side, a.paddle_model)
            backend += ' (mkldnn off)'
    run(warm)
    return backend, run


def run_engine(e, a, T, photos, out):
    """Run one engine on every photo and write its CSV and JSON. Returns its name, or None if skipped."""
    t = time.perf_counter()
    try:
        backend, run = start_engine(e, a)
    except ImportError as ex:
        print(f'[{e}] skipped, not installed: {ex}', file=sys.stderr)
        return None
    except Exception as ex:
        print(f'[{e}] skipped, failed to start: {ex}', file=sys.stderr)
        return None
    print(f'[{backend}] ready in {time.perf_counter() - t:.1f} s (model load + warm-up, not counted below)')

    rows = []
    for i, (path, name) in enumerate(photos, 1):
        try:
            r = analyse(path, name, run, backend, a, T)
        except Exception as ex:
            r = {'name': name, 'error': str(ex), 'status': 'error', 'reasons': [str(ex)], 'items': [],
                 'vins': [], 'wall_s': 0, 'backend': backend}
        rows.append(r)
        v = best_vin(r['vins'])
        print(f'  {i}/{len(photos)} {name}: {r["status"]}'
              f'{"  " + v["vin"] + (" (check OK)" if v["check_digit_ok"] else "") if v else ""}  {r["wall_s"]:.2f} s',
              flush=True)
    short = ENGINES[e]
    write_csv(out / f'bench_photo_check_report_{short}.csv', [csv_row(r) for r in rows])
    (out / f'bench_ocr_{short}.json').write_text(json.dumps([record(r) for r in rows], indent=1), encoding='utf-8')
    return short


NOT_RUN = 64  # exit code of a child process whose engine is not installed


def run_each_in_own_process(engines):
    """Run each engine in a fresh Python process (this same Python and script), one after another.
    Engines that share one environment can clash inside one process (on Windows, PaddlePaddle and
    PyTorch can both load Intel's OpenMP DLL and abort), and a crash then only loses that engine.
    It also frees each engine's memory before the next one starts."""
    import subprocess

    rest, skip = [], False  # the command line without --engine and its values
    for tok in sys.argv[1:]:
        if skip and not tok.startswith('-'):
            continue
        skip = False
        if tok == '--engine':
            skip = True
        elif not tok.startswith('--engine=') and tok != '--one':
            rest.append(tok)
    ran = []
    for e in engines:
        print(f'\n=== {ENGINES[e]}', flush=True)
        rc = subprocess.run([sys.executable, str(Path(__file__).resolve()), *rest, '--engine', e, '--one']).returncode
        if rc == 0:
            ran.append(ENGINES[e])
        elif rc != NOT_RUN:
            print(f'[{e}] stopped with exit code {rc}; nothing from it was saved this time', file=sys.stderr, flush=True)
    return ran


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs', nargs='+', help='photo files or folders (folders are searched recursively)')
    ap.add_argument('--engine', nargs='+', choices=list(ENGINES), default=list(ENGINES),
                    help='engines to run (default: all; ones not installed in this Python are skipped)')
    ap.add_argument('--out', default='.', help='folder for the CSV files')
    ap.add_argument('--kind', choices=['vin', 'signage'], default='vin', help='bench "Photo is"')
    ap.add_argument('--gate', choices=['report', 'enforce'], default='report', help='bench "Quality gate"')
    ap.add_argument('--rotate', choices=['0', '90', '180', '270', 'auto'], default='0', help='bench "Rotate"')
    ap.add_argument('--mode', choices=['color', 'gray', 'clahe', 'invert'], default='color',
                    help='bench "Preprocess"')
    ap.add_argument('--upload-size', type=int, default=1600,
                    help='bench "Upload size": long side the browser shrinks to, 0 = original (default 1600)')
    ap.add_argument('--max-side', type=int, default=0, help='bench "OCR max side", 0 = original')
    ap.add_argument('--min-score', type=float, default=0.0, help='bench "Min score"')
    ap.add_argument('--bench', help="the bench's own CSV, to put next to yours in bench_compare.csv")
    add_engine_args(ap)
    ap.add_argument('--baseline', help='an earlier --out folder: the summary then says, per engine, on how '
                                       'many photos the best VIN is the same as there, and the time before and after')
    ap.add_argument('--one', action='store_true', help=argparse.SUPPRESS)  # set for each engine's own process
    a = ap.parse_args()

    T = load_thresholds(a.thresholds)
    photos = collect(a.inputs)
    if not photos:
        sys.exit('No photos found')
    truth = read_truth(a.truth) if a.truth else {}
    bench = read_bench(a.bench) if a.bench else {}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    if len(a.engine) > 1 and not a.one:
        ran = run_each_in_own_process(a.engine)
    else:
        ran = [s for s in (run_engine(e, a, T, photos, out) for e in a.engine) if s]
        if a.one:  # started by run_each_in_own_process: the parent writes the summary
            sys.exit(0 if ran else NOT_RUN)

    if not ran:
        sys.exit('No engine ran. Install rapidocr, paddleocr, onnxtr, easyocr or pytesseract in this Python.')
    engines = combine(out, [n for _, n in photos], truth, bench, a.baseline)
    print(f'\nWrote {", ".join(f"bench_photo_check_report_{e}.csv" for e in ran)}; '
          f'bench_compare.csv now has: {", ".join(engines)}')
    missing = [e for e in ENGINE_ORDER if e not in engines]
    if missing:
        print(f'Not in it yet: {", ".join(missing)}. To add one, run this again with --engine '
              '(from a Python that has it installed) and the same --out.')



def load_thresholds(path):
    T = dict(DEFAULT_THRESHOLDS)
    if path:
        T.update(json.loads(Path(path).read_text()))
    return T


def add_engine_args(ap):
    """Options shared with ocr_bench_server.py: truth, thresholds and how each engine is set up."""
    ap.add_argument('--thresholds', help='JSON file with quality thresholds (the bench API returns them)')
    ap.add_argument('--truth', help="ground truth: the specification's file,text,... CSV (e.g. data/vin/web_labels_seed.csv) or photo,truth")
    ap.add_argument('--paddle-lang', default='en', help='PaddleOCR lang (default en; use "" for its default)')
    ap.add_argument('--paddle-args', default='{}', help='extra PaddleOCR(...) arguments as JSON')
    ap.add_argument('--rapid-params', default='{}', help='RapidOCR params as JSON, e.g. {"Global.max_side_len": 2000}')
    ap.add_argument('--doctr-args', default='{}',
                    help='extra ocr_predictor(...) arguments as JSON, e.g. {"det_arch": "db_resnet50", "reco_arch": "parseq"}')
    ap.add_argument('--easyocr-args', default='{}',
                    help='extra easyocr.Reader(...) arguments as JSON, e.g. {"gpu": false}')
    ap.add_argument('--tesseract-cmd', help=r'path to tesseract.exe if it is not on PATH '
                                            r'(C:\Program Files\Tesseract-OCR is found on its own)')
    ap.add_argument('--tesseract-lang', default='eng', help='Tesseract language (default eng)')
    ap.add_argument('--tesseract-psm', type=int, default=0,
                    help="Tesseract page segmentation mode, e.g. 11 for sparse text (default: Tesseract's own, 3)")
    ap.add_argument('--det-side', type=int, default=0,
                    help='speed: for photos bigger than this (long side, e.g. 960), run the text detector on '
                         'a copy shrunk to this size; the text is still read from the full photo, and smaller '
                         'photos are handled as by default. RapidOCR, PaddleOCR and EasyOCR (docTR and '
                         "Tesseract have no separate setting). 0 = each engine's default")
    ap.add_argument('--paddle-model', choices=['medium', 'small', 'tiny'],
                    help='speed: PaddleOCR 3.x PP-OCRv6 model size (default: what --paddle-lang picks, '
                         'which for en is medium)')


if __name__ == '__main__':
    main()
