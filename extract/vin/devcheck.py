#!/usr/bin/env python3
"""Two checks of a reader's dev predictions (JSONL lines with `file`, `text`, `status`, `orientation`).

  python extract/vin/devcheck.py --halves runs/W256.jsonl [--halves runs/other.jsonl ...]
  python extract/vin/devcheck.py --aug runs/aug_X.jsonl [--aug-csv data/vin/augmented/augmented.csv]

--halves: the dev split in two halves by group (data/vin/split.csv `group`; a group's half is the
parity of the first byte of its MD5), exact and confidently wrong for each half. A change is kept
only when it helps on both halves (or is general by construction).
--aug: the augmented dev copies (tools/make_augmented.py), scored with their source photo's truth
(evaluate.py's rules), per transform and strength, with the orientations the reader reported.
Never use test photos here.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate as ev  # noqa: E402


def load(path):
    out = {}
    for line in open(path, encoding='utf-8'):
        if line.strip():
            r = json.loads(line)
            out[ev.base(r['file'])] = r
    return out


def half_of(group):
    return hashlib.md5(group.encode()).digest()[0] % 2


def halves(paths):
    truth, split = ev.load_truth()
    group = {ev.base(r['file']): r['group'] for r in csv.DictReader(open(ev.SPLIT, encoding='utf-8-sig'))}
    for p in paths:
        pred = load(p)
        cells = []
        for h in (0, 1):
            fs = [f for f in truth if split.get(f) == 'dev' and f in group and half_of(group[f]) == h]
            os_ = [ev.outcome(truth[f], pred.get(f, {})) for f in fs]
            n = len(os_)
            cells.append(f"half {'AB'[h]}: n {n}, exact {100 * sum(o['exact'] for o in os_) / n:.1f}%"
                         f" ({sum(o['exact'] for o in os_)}), conf wrong {sum(o['conf_wrong'] for o in os_)}")
        print(f"{Path(p).stem}: " + '; '.join(cells))


def aug(paths, aug_csv):
    truth, _ = ev.load_truth()
    meta = {r['augmented_file']: r for r in csv.DictReader(open(aug_csv, encoding='utf-8'))}
    for p in paths:
        pred = load(p)
        g = defaultdict(list)
        for f, r in pred.items():
            m = meta.get(f)
            if not m or m['split'] != 'dev' or m['source_file'] not in truth:
                continue
            s = json.loads(m['params'])['strength']
            g[(m['transform'], s)].append((ev.outcome(truth[m['source_file']], r), r.get('orientation')))
        print(f"== {Path(p).stem}")
        tot = Counter()
        for (t, s), items in sorted(g.items(), key=lambda kv: (kv[0][0], float(kv[0][1]) if not isinstance(kv[0][1], str) else 0)):
            n = len(items)
            ex = sum(o['exact'] for o, _ in items)
            cw = sum(o['conf_wrong'] for o, _ in items)
            tot['n'] += n; tot['exact'] += ex; tot['cw'] += cw
            ori = Counter(o for _, o in items)
            print(f"  {t:12s} {str(s):>5s}: n {n:3d}, exact {100 * ex / n:5.1f}% ({ex}), conf wrong {cw}, orientation {dict(ori)}")
        print(f"  all: n {tot['n']}, exact {tot['exact']}, conf wrong {tot['cw']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--halves', action='append', default=[])
    ap.add_argument('--aug', action='append', default=[])
    ap.add_argument('--aug-csv', default=str(ROOT / 'data/vin/augmented/augmented.csv'))
    a = ap.parse_args()
    if a.halves:
        halves(a.halves)
    if a.aug:
        aug(a.aug, a.aug_csv)


if __name__ == '__main__':
    main()
