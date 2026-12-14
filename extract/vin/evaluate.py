#!/usr/bin/env python3
"""Evaluate the VIN / HIN / serial reader on labelled photos (the specification's phase 4 metrics).

  python extract/vin/evaluate.py                    # frozen TEST split (the default)
  python extract/vin/evaluate.py --split dev        # dev split, for tuning
  python extract/vin/evaluate.py --split dev --workers 12 --set det_side=640 --name det640
  python extract/vin/evaluate.py --predictions some_results.csv   # score saved answers instead

Prints exact match, within one edit, confidently wrong, retake rate, per kind, per circumstance
(from the tags file) and inspection and web separately, and writes the inference CSV (every
prediction next to its truth) to results/vin_eval/<name>_<split>.csv.

Definitions (the same as tools/scoreboard.py, so both agree):
  answer       the reader's text, capitals and digits only
  exact        answer == truth; for an unreadable label (confidence "unreadable" or a "?" in the
               text) or a photo with no identifier (empty text): no confident answer
  within one   Levenshtein distance <= 1 (for the unreadable / no-identifier photos: as exact)
  conf. wrong  status ok with an answer that is not exact
  retake       status retake or review, or no answer
Rates are over the labelled photos of the chosen split.

Photos are sent as the bench page sends them (upright, long side <= 1600 px, JPEG quality 0.88),
as the Lambda stand-in does. Ground truth: data/vin/web_labels_seed.csv (the specification's format),
plus the author's labels (data/import/pc/labels_split.csv) for photos not in it. Split:
data/vin/split.csv when it exists (photos it does not list are in no split; --split all still
takes every labelled photo), else the author's split column. Tags: data/vin/tags.csv, else
data/import/pc/tags.csv. `ms` in the CSV is CPU time per photo in one process (single thread):
for comparing changes, not a Lambda timing.
"""
import argparse
import csv
import io
import json
import os
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
PHOTO_DIRS = [ROOT / 'data/vin/inspection', ROOT / 'data/vin/web', ROOT / 'data/import/pc/web',
              ROOT / 'data/import/pc/hin_photos', ROOT / 'data/import/pc/Non-VIN']
TRUTH = [ROOT / 'data/vin/web_labels_seed.csv', ROOT / 'data/import/pc/labels_split.csv']
SPLIT = ROOT / 'data/vin/split.csv'
TAGS = [ROOT / 'data/vin/tags.csv', ROOT / 'data/import/pc/tags.csv']
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff', '.heic', '.heif'}


def base(p):
    return str(p).replace('\\', '/').rsplit('/', 1)[-1]


def norm(s):
    return ''.join(c for c in str(s or '').upper() if c.isalnum())


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def load_truth():
    truth, split = {}, {}
    for path in TRUTH:
        if not path.exists():
            continue
        for r in csv.DictReader(open(path, encoding='utf-8-sig')):
            f = base(r['file'])
            if f in truth:
                continue                        # the first file (the specification's) wins
            conf = (r.get('confidence') or '').strip().lower()
            text = norm(r.get('text'))
            expect = 'retake' if conf == 'unreadable' or '?' in (r.get('text') or '') else ('answer' if text else 'none')
            truth[f] = {'text': text, 'kind': (r.get('kind') or '').strip().lower(), 'expect': expect}
            if r.get('split'):
                split[f] = r['split'].strip().lower()
    if SPLIT.exists():
        # the frozen split alone decides (as in tools/scoreboard.py): a photo it does not list (for
        # example one of the author's imports outside data/vin) is in no split, not in dev or test
        split = {}
        for r in csv.DictReader(open(SPLIT, encoding='utf-8-sig')):
            split[base(r['file'])] = r['split'].strip().lower()
    return truth, split


def load_tags():
    for path in TAGS:
        if path.exists():
            return {base(r['file']): {k: v for k, v in r.items() if k != 'file' and v} for r in csv.DictReader(open(path, encoding='utf-8-sig'))}
    return {}


def find_photos():
    out = {}
    for d in PHOTO_DIRS:
        if d.is_dir():
            for p in sorted(d.rglob('*')):
                if p.suffix.lower() in IMAGE_EXT and p.name not in out:
                    out[p.name] = p
    return out


def source_of(path):
    s = str(path).replace('\\', '/')
    return 'inspection' if '/data/vin/inspection/' in s else 'web'


def upload_bytes(raw, side=1600):
    """What the bench page sends (tools/ocr_bench_csv.upload_bytes): upright, long side <= side, JPEG 0.88."""
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    s = min(1.0, side / max(im.size))
    if s == 1.0:
        return raw
    im = im.convert('RGB').resize((round(im.width * s), round(im.height * s)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=88)
    return buf.getvalue()


_READER = None


def _init(cfg):
    global _READER
    from reader import Reader
    _READER = Reader(**cfg)


def _read(path):
    raw = upload_bytes(Path(path).read_bytes())
    t = time.process_time()
    r = _READER.read(raw)
    r['cpu_ms'] = (time.process_time() - t) * 1000
    r.pop('lines', None)
    return base(path), r


def outcome(t, r):
    ans, status = norm(r.get('text')), (r.get('status') or '').lower()
    confident = bool(ans) and status == 'ok'
    if t['expect'] == 'answer':
        exact = ans == t['text']
        within1 = bool(ans) and lev(ans, t['text']) <= 1
    else:
        exact = within1 = not confident
    return {'exact': exact, 'within1': within1, 'conf_wrong': confident and not exact,
            'retake': status in ('retake', 'review', 'error') or not ans, 'ok_right': confident and exact}


def table(rows, title, key):
    groups = defaultdict(list)
    for r in rows:
        for g in key(r):
            groups[g].append(r)
    print(f'\n{title}')
    print(f"  {'group':28s} {'n':>4s} {'exact':>7s} {'within1':>8s} {'ok+right':>8s} {'cwrong':>7s} {'retake':>7s}")
    for g in sorted(groups):
        v = groups[g]
        n = len(v)
        f = lambda k: f"{100 * sum(x[k] for x in v) / n:6.1f}%"  # noqa: E731
        print(f"  {g[:28]:28s} {n:4d} {f('exact'):>7s} {f('within1'):>8s} {f('ok_right'):>8s} {f('conf_wrong'):>7s} {f('retake'):>7s}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--split', default='test', help='test (default), dev, or all')
    ap.add_argument('--workers', type=int, default=1)
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE', help='reader setting (JSON value)')
    ap.add_argument('--name', default='reader')
    ap.add_argument('--predictions', help='score this CSV (columns file/photo, text, status) instead of running the reader')
    ap.add_argument('--out', default=str(ROOT / 'results' / 'vin_eval'))
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--write-upload', metavar='DIR', help='only write the split\'s labelled photos, as the bench page sends them, into DIR (input for vinread --batch)')
    a = ap.parse_args()

    truth, split = load_truth()
    tags = load_tags()
    photos = find_photos()
    want = sorted(f for f in truth if f in photos and (a.split == 'all' or split.get(f) == a.split))
    if a.limit:
        want = want[:a.limit]
    if not want:
        sys.exit(f'no labelled photos in split {a.split!r}')
    if a.write_upload:
        d = Path(a.write_upload)
        d.mkdir(parents=True, exist_ok=True)
        for f in want:
            (d / f).write_bytes(upload_bytes(photos[f].read_bytes()))
        print(f'{len(want)} photos written to {d}')
        return
    cfg = {}
    for kv in a.set:
        k, v = kv.split('=', 1)
        try:
            cfg[k] = json.loads(v)
        except json.JSONDecodeError:
            cfg[k] = v

    t0 = time.time()
    if a.predictions:
        preds = {}
        if a.predictions.endswith('.jsonl'):   # vinread --batch output (one JSON object per line)
            for line in open(a.predictions, encoding='utf-8'):
                if line.strip():
                    r = json.loads(line)
                    preds[base(r['file'])] = r
        rows_in = [] if a.predictions.endswith('.jsonl') else csv.DictReader(open(a.predictions, encoding='utf-8-sig'))
        for r in rows_in:
            preds[base(r.get('file') or r.get('photo') or r.get('filename'))] = {
                'text': r.get('text') if 'text' in r else r.get('vin'), 'status': r.get('status'), 'reason': r.get('reason', '')}
    else:
        if a.workers > 1:
            import multiprocessing as mp
            cfg.setdefault('threads', 1)
            with mp.get_context('fork').Pool(a.workers, _init, (cfg,)) as pool:
                preds = dict(pool.imap_unordered(_read, [photos[f] for f in want], chunksize=1))
        else:
            _init(cfg)
            preds = dict(_read(photos[f]) for f in want)

    if a.predictions:
        missing = [f for f in want if f not in preds]
        if missing:
            print(f'note: {len(missing)} labelled photos of the split have no prediction in the file; scored without them')
        want = [f for f in want if f in preds]
    rows = []
    for f in want:
        r = preds.get(f) or {'text': '', 'status': 'error', 'reason': 'not read'}
        t = truth[f]
        o = outcome(t, r)
        tg = tags.get(f, {})
        rows.append({'file': f, 'source': source_of(photos[f]), 'split': split.get(f, ''), 'truth': t['text'],
                     'truth_kind': t['kind'], 'expect': t['expect'], 'text': norm(r.get('text')), 'kind': r.get('kind', ''),
                     'status': r.get('status', ''), 'confidence': r.get('confidence', ''), 'checksum_ok': r.get('checksum_ok', ''),
                     'orientation': r.get('orientation', ''), 'reason': r.get('reason', ''), 'method': r.get('method', ''),
                     'candidates': ' | '.join(r.get('candidates') or []), 'cpu_ms': round(r.get('cpu_ms', 0) or 0, 1),
                     **{f'tag_{k}': v for k, v in tg.items()}, **o})

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'{a.name}_{a.split}.csv'
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    pct = lambda k: 100 * sum(r[k] for r in rows) / n  # noqa: E731
    ms = [r['cpu_ms'] for r in rows if r['cpu_ms']]
    print(f'{a.name} on the {a.split} split: {n} labelled photos ({time.time() - t0:.0f} s); settings {json.dumps(cfg)}')
    print(f"exact {pct('exact'):.1f}%  within-1 {pct('within1'):.1f}%  ok-and-right {pct('ok_right'):.1f}%  "
          f"confidently wrong {pct('conf_wrong'):.1f}% ({sum(r['conf_wrong'] for r in rows)})  retake {pct('retake'):.1f}%")
    if ms:
        ms.sort()
        print(f'CPU ms per photo: mean {statistics.mean(ms):.0f}, p50 {ms[len(ms) // 2]:.0f}, p95 {ms[int(0.95 * (len(ms) - 1))]:.0f}, max {ms[-1]:.0f}')
    table(rows, 'By source set', lambda r: [r['source']])
    table(rows, 'By kind (ground truth)', lambda r: [r['truth_kind'] or '(none)'])
    tag_keys = sorted({k for r in rows for k in r if k.startswith('tag_')})
    for k in tag_keys:
        table(rows, f'By circumstance: {k[4:]}', lambda r, k=k: [r.get(k) or '(untagged)'])
    print(f'\ninference CSV: {path}')


if __name__ == '__main__':
    main()
