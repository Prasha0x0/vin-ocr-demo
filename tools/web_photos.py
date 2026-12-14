#!/usr/bin/env python3
"""Get the public web photos of the benchmark from Wikimedia Commons, and score the reader on them.

  python3 tools/web_photos.py download photos/            # the Wikimedia Commons photos (68)
  python3 tools/web_photos.py score results.jsonl         # vinread --batch output against the labels
  python3 tools/web_photos.py score measurements/runs/<run>/results.jsonl --only photos   # a run, same photos

download: reads data/web_photo_credits.csv and downloads each photo that has a Commons title
(column commons_title) to <folder>/<file>: a copy 1,600 px wide from the Commons API (the
original when it is smaller), one request a second, with waits when Wikimedia limits the rate.
A photo that is already in the folder is skipped, so you can stop and start again. The other web
photos come from two Roboflow Universe datasets (source_url); download those from the dataset pages.

score: reads the JSON lines of `vinread --batch` (or of a run's results.jsonl) and compares the
answer of each web photo with measurements/labels/truth.csv, with the scoreboard's rules:
- exact: the answer (capitals and digits only) is the same as the label; for a photo with no
  identifier or an unreadable one, the reader gives no `ok` answer;
- confidently wrong: the status is `ok` and the answer is not exact.
It prints the counts for all photos and for the test split (measurements/labels/split.csv), and
every photo that is not exact. Only the Python standard library is used.
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREDITS = ROOT / 'data' / 'web_photo_credits.csv'
TRUTH = ROOT / 'measurements' / 'labels' / 'truth.csv'
SPLIT = ROOT / 'measurements' / 'labels' / 'split.csv'
API = 'https://commons.wikimedia.org/w/api.php'
WIDTH = 1600   # the benchmark sent every photo at 1,600 px on the long side
CLIENT = 'vin-ocr-demo-photo-download/1.0 (https://github.com/Prasha0x0/vin-ocr-demo; one request a second)'


def get(url, tries=6):
    """GET with a wait and a new try on HTTP 429 and 503 (Wikimedia's rate limit)."""
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': CLIENT}), timeout=120) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or n == tries - 1:
                raise
            wait = int(e.headers.get('Retry-After') or 0) or 5 * 2 ** n
            print(f'  HTTP {e.code}, waiting {wait} s', file=sys.stderr)
            time.sleep(min(wait, 120))


def norm(s):
    return ''.join(c for c in str(s or '').upper() if c.isalnum())


def download(folder):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    rows = [r for r in csv.DictReader(open(CREDITS, encoding='utf-8')) if r['commons_title'].startswith('File:')]
    got = skipped = failed = 0
    for i, r in enumerate(rows, 1):
        dst = out / r['file']
        if dst.exists() and dst.stat().st_size > 0:
            skipped += 1
            continue
        try:
            q = urllib.parse.urlencode({'action': 'query', 'titles': r['commons_title'], 'prop': 'imageinfo',
                                        'iiprop': 'url', 'iiurlwidth': WIDTH, 'format': 'json'})
            info = json.loads(get(API + '?' + q))
            ii = next(iter(info['query']['pages'].values()))['imageinfo'][0]
            time.sleep(1.0)
            data = get(ii.get('thumburl') or ii['url'])
            tmp = dst.with_suffix(dst.suffix + '.part')
            tmp.write_bytes(data)
            tmp.replace(dst)
            got += 1
            print(f'[{i}/{len(rows)}] {r["file"]}  {len(data) // 1024} KiB  {r["license"]}, {r["author"]}')
        except Exception as e:   # one failed photo must not stop the others
            failed += 1
            print(f'[{i}/{len(rows)}] {r["file"]}  FAILED: {e}', file=sys.stderr)
        time.sleep(1.0)
    print(f'downloaded {got}, already there {skipped}, failed {failed}, in {out}')
    return 1 if failed else 0


def score(results, only=None):
    keep = {p.name for p in Path(only).iterdir()} if only else None
    truth = {}
    for r in csv.DictReader(open(TRUTH, encoding='utf-8')):
        if not r['file'].startswith('web/'):
            continue
        conf = (r.get('confidence') or '').strip().lower()
        text = norm(r['text'])
        expect = 'retake' if conf == 'unreadable' or '?' in (r['text'] or '') else ('answer' if text else 'none')
        truth[r['file'][4:]] = (text, expect)
    split = {r['file'][4:]: r['split'] for r in csv.DictReader(open(SPLIT, encoding='utf-8')) if r['file'].startswith('web/')}
    tally = {'all': [0, 0, 0], 'test': [0, 0, 0]}   # photos, exact, confidently wrong
    misses, seen = [], set()
    for line in open(results, encoding='utf-8'):
        if not line.strip():
            continue
        r = json.loads(line)
        name = str(r.get('file') or r.get('photo') or '').replace('\\', '/').rsplit('/', 1)[-1]
        if name not in truth or name in seen or r.get('repeat', 0) or (keep is not None and name not in keep):
            continue
        seen.add(name)
        text, expect = truth[name]
        ans = norm(r.get('text'))
        ok = bool(ans) and (r.get('status') or '').lower() == 'ok'
        exact = ans == text if expect == 'answer' else not ok
        for k in ('all', 'test') if split.get(name) == 'test' else ('all',):
            tally[k][0] += 1
            tally[k][1] += exact
            tally[k][2] += ok and not exact
        if not exact:
            misses.append(f'  {name}: read "{ans}" ({r.get("status")}), label "{text}"{" (no identifier)" if expect != "answer" else ""}')
    for k, (n, e, w) in tally.items():
        if n:
            print(f'{k:>4}: {n} labelled web photos, exact {e} ({100 * e / n:.1f}%), confidently wrong {w} ({100 * w / n:.1f}%)')
    if not seen:
        print('no labelled web photo in', results)
        return 1
    print(f'not exact ({len(misses)}):')
    print('\n'.join(misses))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('download', help='download the Wikimedia Commons photos').add_argument('folder')
    sp = sub.add_parser('score', help='score vinread --batch output on the web photos')
    sp.add_argument('results')
    sp.add_argument('--only', metavar='FOLDER', help='score only the photos that are in this folder')
    a = ap.parse_args()
    sys.exit(download(a.folder) if a.cmd == 'download' else score(a.results, a.only))


if __name__ == '__main__':
    main()
