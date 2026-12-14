#!/usr/bin/env python3
"""Turn the output folder of tools/ocr_bench_csv.py (bench_ocr_<engine>.json and
bench_photo_check_report_<engine>.csv) into runs in measurements/runs/ (see tools/runlib.py),
one run per engine, so tools/scoreboard.py can compare them.

  python tools/import_ocr_json.py results/ --prefix local-default --platform local-process   # role historical
  (role historical by default: a plain local process is not a Lambda measurement; baselines for the
  scoreboard come from the stand-in, docs/BENCHMARK.md)
  python tools/import_ocr_json.py measurements/2026-12-13_user-pc_default-run/raw \
      --prefix userpc-2026-12-13 --role historical --platform user-pc
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlib  # noqa: E402
import ocr_bench_csv as bench  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('folder', help='an --out folder of ocr_bench_csv.py')
    ap.add_argument('--prefix', required=True, help='run ids become <prefix>-<engine>')
    ap.add_argument('--role', default='historical', choices=['baseline', 'candidate', 'historical'])
    ap.add_argument('--platform', default='local-process')
    ap.add_argument('--notes', default='')
    ap.add_argument('--overwrite', action='store_true')
    ap.add_argument('--runs-dir', default=str(runlib.RUNS), help='where runs are saved')
    ap.add_argument('--measured-on', help='where the data was measured, if not this machine (e.g. "user PC, Windows")')
    ap.add_argument('--measured-at', help='when it was measured (ISO date), if known')
    a = ap.parse_args()
    folder = Path(a.folder)
    found = sorted(folder.glob('bench_ocr_*.json'))
    if not found:
        sys.exit(f'No bench_ocr_*.json in {folder}')
    for f in found:
        engine = f.stem[len('bench_ocr_'):]
        recs = json.loads(f.read_text(encoding='utf-8'))
        handler = {}
        rep = folder / f'bench_photo_check_report_{engine}.csv'
        if rep.exists():
            for r in csv.DictReader(open(rep, encoding='utf-8')):
                if r.get('handler_s'):
                    handler[r['photo']] = float(r['handler_s']) * 1000
        backend = recs[0]['backend'] if recs else engine
        meta = {'role': a.role, 'pipeline': backend, 'engine': engine, 'platform': a.platform, 'memory_mb': None,
                'arch': None, 'cpus': None, 'package_mb': None, 'settings': {'source': str(folder)},
                'photo_set': {'dir': str(folder), 'count': len(recs)},
                'notes': a.notes or f'imported from {f.name} by tools/import_ocr_json.py'}
        if a.measured_on:
            meta['host'] = {'measured_on': a.measured_on, 'imported_on': runlib.host_info()['host_id']}
        if a.measured_at:
            meta['measured_at'] = a.measured_at
        w = runlib.RunWriter(f'{a.prefix}-{engine}', meta, runs_dir=a.runs_dir, overwrite=a.overwrite)
        for d in recs:
            texts = d.get('texts') or []
            w.add({'photo': d['photo'], 'repeat': 0, 'best_vin': d.get('best_vin'), 'vin_check_ok': d.get('vin_check_ok'),
                   'vins': bench.find_vins([t for t, _ in texts]), 'texts': texts, 'status': d.get('status'),
                   'error': (d.get('reasons') or [None])[0] if d.get('status') == 'error' else None,
                   'handler_ms': handler.get(d['photo']), 'billed_ms': None,
                   'total_ms': d['total_s'] * 1000 if d.get('total_s') is not None else None,
                   'cold': False, 'init_ms': None, 'max_rss_mb': None, 'memory_mb': None})
        print(f'{w.close()}  ({len(recs)} photos)')


if __name__ == '__main__':
    main()
