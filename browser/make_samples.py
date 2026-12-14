"""Sample photos for the public browser demo: the web (Creative Commons) photos with their credits.

Only data/vin/web is used. Inspection photos are customer data and never go into the demo.
Every photo needs a row in data/web_licenses_manifest.csv (source URL, licence, author); a photo
without one is left out. Ground truth comes from data/vin/web_labels_seed.csv (draft labels).

Usage (on a host, with the repo's .venv):
    .venv/bin/python browser/make_samples.py demo/.build/samples
Writes <out>/<name> (the original file, or a re-encoded copy if over 24 MiB), <out>/thumbs/<name>.jpg
(240 px) and <out>/samples.json.
"""
import csv
import io
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'data' / 'vin' / 'web'
MANIFEST = ROOT / 'data' / 'web_licenses_manifest.csv'
LABELS = ROOT / 'data' / 'vin' / 'web_labels_seed.csv'
LIMIT = 24 * 1024 * 1024
KINDS = {'chassis_short': 'serial', 'vin_partial': 'vin'}  # the seed's kinds -> the spec's


def title(t):
    t = (t or '').strip()
    t = t[5:] if t.startswith('File:') else t
    return t.rsplit('.', 1)[0] if '.' in t[-6:] else t


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'demo/.build/samples')
    shutil.rmtree(out, ignore_errors=True)
    (out / 'thumbs').mkdir(parents=True)
    with open(MANIFEST, newline='', encoding='utf-8-sig') as f:
        lic = {r['file']: r for r in csv.DictReader(f)}
    truth = {}
    if LABELS.exists():
        with open(LABELS, newline='', encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                text = (r.get('text') or '').strip()
                if text and '?' not in text and (r.get('confidence') or '').lower() != 'unreadable':
                    truth[Path(r['file']).name] = {'text': text, 'kind': KINDS.get(r.get('kind'), r.get('kind')),
                                                   'confidence': r.get('confidence', ''), 'checked_by': r.get('checked_by', '')}
    rows, skipped = [], []
    for p in sorted(WEB.iterdir()):
        if not p.is_file() or p.suffix.lower() not in {'.jpg', '.jpeg', '.png', '.webp'}:
            continue
        m = lic.get(p.name)
        if not m or not m.get('license') or not m.get('source_url'):
            skipped.append(p.name)
            continue
        im = ImageOps.exif_transpose(Image.open(p))
        if p.stat().st_size <= LIMIT:
            shutil.copy2(p, out / p.name)
        else:
            buf = io.BytesIO()
            im.convert('RGB').save(buf, 'JPEG', quality=92)
            (out / p.name).write_bytes(buf.getvalue())
        th = im.convert('RGB')
        th.thumbnail((240, 240), Image.Resampling.LANCZOS)
        th.save(out / 'thumbs' / f'{p.stem}.jpg', 'JPEG', quality=80)
        rows.append({'name': p.name, 'file': p.name, 'thumb': f'thumbs/{p.stem}.jpg', 'size': list(im.size),
                     'credit': {'title': title(m.get('commons_title')), 'source_url': m['source_url'],
                                'license': m['license'], 'author': (m.get('author') or '').strip()},
                     **({'truth': truth[p.name]} if p.name in truth else {})})
    (out / 'samples.json').write_text(json.dumps(rows, indent=1), encoding='utf-8')
    lic_count = {}
    for r in rows:
        lic_count[r['credit']['license']] = lic_count.get(r['credit']['license'], 0) + 1
    print(f'{len(rows)} samples written to {out}; licences {lic_count}; '
          f'{len(skipped)} left out (no licence row), e.g. {skipped[:3]}')


if __name__ == '__main__':
    main()
