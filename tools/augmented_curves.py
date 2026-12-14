#!/usr/bin/env python3
"""Score the augmented-set runs and the image-size runs; write curves (CSV, Markdown, PNG).

  python tools/augmented_curves.py --pass full=/root/aug/runs/full --pass lite=/root/aug/runs/lite \
      --pass pc-reader=/root/aug/runs/pc --sizes full=/root/aug/runs/sizes_full \
      --sizes lite=/root/aug/runs/sizes_lite --out measurements/<folder>

A pass is a folder of <transform>.jsonl (tools/run_augmented.py); --sizes is a folder of
<size>.jsonl. The truth of an augmented image is its source photo's (augmented.csv), scored with
extract/vin/evaluate.py's rules (exact, within one edit, confidently wrong, retake, ok and right).
Writes curves.csv (pass, transform, strength, split, n, rates in %, CPU ms), sizes.csv and
curves_tables.md (tables to paste into curves.md); with matplotlib, curves.png and sizes.png.
Test-split rows are for reporting only.
"""
import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'extract/vin'))
import evaluate as ev  # noqa: E402

METRICS = ['exact', 'within1', 'ok_right', 'conf_wrong', 'retake']
SIZE_ORDER = ['640', '1280', '1600', '2000', 'full']


def load_jsonl(path):
    out = {}
    for line in open(path, encoding='utf-8'):
        if line.strip():
            r = json.loads(line)
            out[ev.base(r['file'])] = r
    return out


def rates(items):
    n = len(items)
    d = {'n': n}
    for m in METRICS:
        d[m] = round(100 * sum(o[m] for o, _ in items) / n, 1) if n else ''
    c = sorted(cpu for _, cpu in items if cpu)
    d['cpu_mean'] = round(statistics.mean(c)) if c else ''
    d['cpu_p95'] = round(c[int(0.95 * (len(c) - 1))]) if c else ''
    d['n_conf_wrong'] = sum(o['conf_wrong'] for o, _ in items)
    return d


def strength_key(s):
    try:
        return float(s)
    except ValueError:
        return 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pass', dest='passes', action='append', default=[], metavar='NAME=DIR')
    ap.add_argument('--sizes', action='append', default=[], metavar='NAME=DIR')
    ap.add_argument('--aug', default=str(ROOT / 'data/vin/augmented'))
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    truth, _ = ev.load_truth()
    md = []

    # ---- augmented set
    aug = {r['augmented_file']: r for r in csv.DictReader(open(Path(a.aug) / 'augmented.csv', encoding='utf-8'))}
    rows = []
    for spec in a.passes:
        name, d = spec.split('=', 1)
        groups = defaultdict(list)
        for p in sorted(Path(d).glob('*.jsonl')):
            for f, r in load_jsonl(p).items():
                meta = aug.get(f)
                if not meta or meta['source_file'] not in truth:
                    continue
                o = ev.outcome(truth[meta['source_file']], r)
                s = str(json.loads(meta['params'])['strength'])
                for sp in (meta['split'], 'all'):
                    groups[(meta['transform'], s, sp)].append((o, r.get('cpu_ms', 0)))
        for (t, s, sp), items in groups.items():
            rows.append({'pass': name, 'transform': t, 'strength': s, 'split': sp, **rates(items)})
    order = list(dict.fromkeys(r['transform'] for r in csv.DictReader(open(Path(a.aug) / 'augmented.csv', encoding='utf-8'))))
    rows.sort(key=lambda r: (r['pass'], r['split'], order.index(r['transform']) if r['transform'] in order else 99, strength_key(r['strength'])))
    if rows:
        cols = ['pass', 'transform', 'strength', 'split', 'n', *METRICS, 'n_conf_wrong', 'cpu_mean', 'cpu_p95']
        with open(out / 'curves.csv', 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        idx = {(r['pass'], r['transform'], r['strength'], r['split']): r for r in rows}
        passes = list(dict.fromkeys(r['pass'] for r in rows))
        for sp in ('test', 'dev'):
            md.append(f'\n### Augmented {sp} photos: exact % (delta to `none` of the same pass), confidently wrong count, retake %\n')
            head = '| Transform | Strength | ' + ' | '.join(f'{p} exact | {p} within-1 | {p} cwrong | {p} retake' for p in passes) + ' | n |'
            md.append(head)
            md.append('|' + '---|' * (3 + 4 * len(passes)))
            keys = sorted({(r['transform'], r['strength']) for r in rows if r['split'] == sp},
                          key=lambda k: (order.index(k[0]) if k[0] in order else 99, strength_key(k[1])))
            for t, s in keys:
                cells, n = [], ''
                for p in passes:
                    r = idx.get((p, t, s, sp))
                    ref = idx.get((p, 'none', '0', sp))
                    if not r:
                        cells.append('- | - | - | -')
                        continue
                    n = r['n'] if not n else n
                    dl = f" ({r['exact'] - ref['exact']:+.1f})" if ref and t != 'none' else ''
                    cells.append(f"{r['exact']:.1f}{dl} | {r['within1']:.1f} | {r['n_conf_wrong']} | {r['retake']:.1f}")
                md.append(f'| {t} | {s} | ' + ' | '.join(cells) + f' | {n} |')
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            ts = [t for t in order if t != 'none']
            fig, axs = plt.subplots(4, 5, figsize=(20, 14))
            for ax, t in zip(axs.flat, ts):
                for p in passes:
                    for sp, style in (('test', '-'), ('dev', ':')):
                        pts = sorted(((strength_key(s), r['exact']) for (pp, tt, s, spp), r in idx.items() if pp == p and tt == t and spp == sp))
                        ref = idx.get((p, 'none', '0', sp))
                        if pts:
                            ax.plot([x for x, _ in pts], [y for _, y in pts], style, marker='o', label=f'{p} {sp}')
                        if ref and sp == 'test':
                            ax.axhline(ref['exact'], color='grey', lw=0.5)
                ax.set_title(t)
                ax.set_ylim(0, 100)
            axs.flat[0].legend(fontsize=7)
            for ax in list(axs.flat)[len(ts):]:
                ax.axis('off')
            fig.suptitle('Exact match % by transform strength (solid: test photos, dotted: dev photos; grey line: unchanged test photos)')
            fig.tight_layout()
            fig.savefig(out / 'curves.png', dpi=70)
        except ImportError:
            pass

    # ---- image-size set (dev photos, file names as the originals)
    srows = []
    _, split = ev.load_truth()
    for spec in a.sizes:
        name, d = spec.split('=', 1)
        for size in SIZE_ORDER:
            p = Path(d) / f'{size}.jsonl'
            if not p.exists():
                continue
            items = [(ev.outcome(truth[f], r), r.get('cpu_ms', 0)) for f, r in load_jsonl(p).items() if f in truth and split.get(f) == 'dev']
            srows.append({'pass': name, 'size': size, **rates(items)})
    if srows:
        cols = ['pass', 'size', 'n', *METRICS, 'n_conf_wrong', 'cpu_mean', 'cpu_p95']
        with open(out / 'sizes.csv', 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(srows)
        md.append('\n### Image size (dev photos)\n')
        md.append('| Pass | Upload long side | n | Exact | Within 1 | ok and right | Confidently wrong | Retake | CPU ms mean | CPU ms p95 |')
        md.append('|---|---|---|---|---|---|---|---|---|---|')
        for r in srows:
            md.append(f"| {r['pass']} | {r['size']} | {r['n']} | {r['exact']:.1f} | {r['within1']:.1f} | {r['ok_right']:.1f} | "
                      f"{r['conf_wrong']:.1f} ({r['n_conf_wrong']}) | {r['retake']:.1f} | {r['cpu_mean']} | {r['cpu_p95']} |")
    (out / 'curves_tables.md').write_text('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
