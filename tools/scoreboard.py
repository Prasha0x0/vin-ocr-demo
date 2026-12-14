#!/usr/bin/env python3
"""Score OCR runs (measurements/runs/*, format in tools/runlib.py) against the checked ground truth
and the rules in config/acceptance.json, and say whether every target is met.

  python tools/scoreboard.py                       # table of every run, and the memory-size curve
  python tools/scoreboard.py --auto --check        # choose runs by role and check all targets
  python tools/scoreboard.py --candidate RUN --baselines RUN [RUN ...] --check
  add --report SCOREBOARD.md to also write the output as Markdown (REPORT.md is the written report)

--check: exit code 0 only if every required check passes; the last line printed is then
"ALL TARGETS MET". Otherwise it ends with "NOT MET: <n> of <m> checks failed".

Ground truth: the specification's format (phase 3 of the specification)
  file,text,kind,confidence,checked_by,note     kind: vin | hin | serial | other
  confidence "unreadable" (or a text containing ?) = a photo nobody can read: the right behaviour is retake/review.
  An empty text (not unreadable) = the photo has no identifier: the right behaviour is no answer.
  checked_by: the two people who checked the label, e.g. "Ana; Ben" (machines don't count).
The older repo format photo,truth,status (vin | no_vin | unreadable) is read too.
Photos are matched by file name. The photo set is every image in data/vin/inspection and
data/vin/web (runlib.canonical_photos). Accuracy is scored on the frozen TEST split only
(data/vin/split.csv from tools/sample_for_truth.py; the specification's rule: never tune on it).

Per photo (first call only), with answer = the run row's "text" (else "best_vin"):
  exact              normalised answer equals the truth (for unreadable / no-identifier photos:
                     the run gave no confident answer)
  within one edit    Levenshtein distance <= 1 (a person can fix it)
  confidently wrong  status "ok" with an answer, and the answer is not exact
  retake             status retake or review, or no answer

The groups of checks (numbers in config/acceptance.json):
  SETUP     the photo set is complete; the frozen split exists; every test photo is labelled; enough labelled photos; every
            label checked by two people (checked_by names two people, not machines); every
            required baseline present; every baseline covers every photo of the photo set; every
            stand-in run has the Lambda CPU limits (cpus = MemorySize/1769, visible cores =
            ceil(MemorySize/1769)); every stand-in baseline has enough cold starts.
  REQUIRED  the "gates" with group REQUIRED (the specification's hard limits at 3,008 MB): slowest warm
            photo, peak RAM, image size, no errors, every photo read, deterministic answers,
            the output contract in every row, models baked in (ran offline), enough cold starts,
            accuracy and confidently-wrong rate at least as good as the best baseline.
  BEAT-ALL  the candidate (the passing candidate run with the smallest MemorySize) beats every
            baseline run on the test photos both ran: exact rate (higher; equal only at 100%),
            confidently-wrong rate (lower; equal only at 0%), within-one-edit rate (not lower),
            error rate (not higher), warm p50 and p95 (lower, with the 95% paired-bootstrap
            interval of the difference entirely below zero), median cold start, peak memory,
            package size, cost per 1,000 photos (lower); and it beats every reference baseline
            (the reference measured table) on each number given there.
  STRETCH   the gates with group STRETCH (the specification's limits at Lambda's lowest specs) and the
            fractions of the best baseline values.
"""
import argparse
import csv
import json
import math
import random
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlib  # noqa: E402

ROOT = runlib.ROOT
MACHINE = re.compile(r'^(model|auto|bot|ocr|draft|synthetic|generated|script)', re.I)
SPLIT = {}   # file name -> 'dev' | 'test' (set in main from the split file)
CANON = {}   # file name -> source folder ('inspection' | 'web') for the specification's photo set
SCORE_ON = 'test'


def base(photo):
    return str(photo).replace('\\', '/').rsplit('/', 1)[-1]


def scored(photo):
    """Does this photo count for accuracy? Only the frozen test split (all photos if no split yet)."""
    return not SPLIT or SPLIT.get(base(photo)) == SCORE_ON


def people(checked_by):
    """The distinct people named in checked_by (machines and drafts don't count)."""
    names = {x.strip().lower() for x in re.split(r'[;,+/&]| and ', checked_by or '') if x.strip()}
    return {x for x in names if not MACHINE.match(x)}


def norm(s):
    return ''.join(c for c in str(s or '').upper() if c.isalnum())


def pct(values, q):  # nearest-rank, the same rule as the bench page
    w = sorted(values)
    return w[min(len(w) - 1, math.floor(q * (len(w) - 1) + 0.5))] if w else None


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def source_of(photo):
    if base(photo) in CANON:
        return CANON[base(photo)]
    parts = photo.replace('\\', '/').split('/')
    return parts[0] if len(parts) > 1 else 'other'


def load_truth(path):
    """photo -> {'text', 'kind', 'expect': answer | none | retake, 'checked_by'}"""
    out = {}
    if not path or not Path(path).exists():
        return out
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        if 'file' in r:  # the specification's format
            conf = (r.get('confidence') or '').strip().lower()
            text = norm(r.get('text'))
            # a label with ? (an unknown character) can't be matched: unreadable until a person fixes it
            expect = 'retake' if conf == 'unreadable' or '?' in (r.get('text') or '') else ('answer' if text else 'none')
            out[r['file'].replace('\\', '/')] = {'text': text, 'kind': (r.get('kind') or '').strip().lower(),
                                                 'expect': expect, 'checked_by': (r.get('checked_by') or '').strip()}
        else:  # the older repo format
            st = (r.get('status') or ('vin' if r.get('truth') else 'unreadable')).strip().lower()
            out[r['photo'].replace('\\', '/')] = {'text': norm(r.get('truth')), 'kind': 'vin',
                                                  'expect': {'vin': 'answer', 'no_vin': 'none'}.get(st, 'retake'),
                                                  'checked_by': (r.get('checked_by') or '').strip()}
    return out


def truth_for(truth, photo):
    if photo in truth:
        return truth[photo]
    base = photo.rsplit('/', 1)[-1]
    hits = [v for k, v in truth.items() if k.rsplit('/', 1)[-1] == base]
    return hits[0] if len(hits) == 1 else None


def answer_of(row):
    return norm(row['text']) if 'text' in row else norm(row.get('best_vin'))


def outcomes(rows, truth):
    """photo -> {'exact', 'within1', 'conf_wrong', 'retake', 'source'} for labelled photos of the
    scored split (first call). Keyed by file name, as photos are matched everywhere else (runs
    record the path relative to the folder they were run on, which differs between tools)."""
    out = {}
    for r in rows:
        if r.get('repeat', 0) != 0 or base(r['photo']) in out or not scored(r['photo']):
            continue
        t = truth_for(truth, r['photo'])
        if not t:
            continue
        ans = answer_of(r)
        status = (r.get('status') or '').lower()
        retake = status in ('retake', 'review', 'error') or not ans
        confident = bool(ans) and status == 'ok'
        if t['expect'] == 'answer':
            exact = ans == t['text']
            within1 = bool(ans) and lev(ans, t['text']) <= 1
        else:  # no identifier, or unreadable: right = no confident answer
            exact = within1 = not confident
        out[base(r['photo'])] = {'exact': exact, 'within1': within1, 'conf_wrong': confident and not exact,
                           'retake': retake, 'source': source_of(r['photo'])}
    return out


def wilson(k, n, z=1.96):
    if not n:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def per_photo_warm(rows):
    by = {}
    for r in rows:
        if not r.get('cold') and r.get('handler_ms') is not None and not r.get('error'):
            by.setdefault(base(r['photo']), []).append(r['handler_ms'])  # matched by file name
    return {p: statistics.median(v) for p, v in by.items()}


def determinism(rows):
    """(photos with repeats, photos whose answers differ between repeats). A call with an error
    counts as the status "error", so a photo that fails on one call and answers on another is
    not deterministic (the error-rate check sees first calls only)."""
    by, counts = {}, {}
    for r in rows:
        counts[r['photo']] = counts.get(r['photo'], 0) + 1
        key = ('', 'error') if r.get('error') else (answer_of(r), (r.get('status') or '').lower())
        by.setdefault(r['photo'], set()).add(key)
    repeated = [p for p, n in counts.items() if n > 1]
    return len(repeated), sum(1 for p in repeated if len(by.get(p, ())) > 1)


def metrics(meta, rows, truth, prices):
    photos = {r['photo'] for r in rows}
    first = [r for r in rows if r.get('repeat', 0) == 0]
    errs = sum(1 for r in first if r.get('error'))
    oc = outcomes(rows, truth)
    n = len(oc)

    def rate(key, sub=None):
        vals = [v for v in oc.values() if sub is None or v['source'] == sub]
        return sum(1 for v in vals if v[key]) / len(vals) if vals else None

    warm = [r['handler_ms'] for r in rows if not r.get('cold') and r.get('handler_ms') is not None and not r.get('error')]
    inits = [r['init_ms'] for r in rows if r.get('cold') and r.get('init_ms') is not None]
    rss = [r['max_rss_mb'] for r in rows if r.get('max_rss_mb') is not None]
    mems = [r['memory_mb'] for r in rows if r.get('memory_mb')]
    memory = meta.get('memory_mb') or (max(set(mems), key=mems.count) if mems else None)
    reps, unstable = determinism(rows)
    names = {base(p) for p in photos}
    contract_bad = [r['photo'] for r in first if not r.get('error') and (
        any(k not in r for k in runlib.CONTRACT) or (r.get('status') or '').lower() not in ('ok', 'retake', 'review'))]
    m = {'photos': len(photos), 'expected_photos': (meta.get('photo_set') or {}).get('count'),
         'canonical_missing': sorted(set(CANON) - names), 'contract_bad': contract_bad,
         'cpus': meta.get('cpus'), 'visible_cpus': meta.get('visible_cpus'), 'offline': meta.get('offline'),
         'error_rate': errs / len(first) if first else None, 'labelled': n,
         'exact': rate('exact'), 'within1': rate('within1'), 'conf_wrong': rate('conf_wrong'), 'retake': rate('retake'),
         'exact_by_source': {s: rate('exact', s) for s in sorted({v['source'] for v in oc.values()})},
         'handler_p50_ms': pct(warm, .5), 'handler_p95_ms': pct(warm, .95), 'handler_max_ms': max(warm) if warm else None,
         'init_ms': statistics.median(inits) if inits else None, 'cold_samples': len(inits),
         'max_rss_mb': max(rss) if rss else None, 'memory_mb': memory, 'package_mb': meta.get('package_mb'),
         'repeated_photos': reps, 'unstable_photos': unstable, 'cost_per_1000': None}
    m['exact_ci'] = wilson(sum(v['exact'] for v in oc.values()), n)
    billed = [r.get('billed_ms') or math.ceil(r['handler_ms']) for r in rows
              if not r.get('cold') and r.get('handler_ms') is not None and not r.get('error')]
    if memory and billed:
        price = prices.get(f"{meta.get('arch') or 'x86_64'}_gb_s", prices['x86_64_gb_s'])
        m['cost_per_1000'] = 1000 * (memory / 1024 * statistics.mean(billed) / 1000 * price + prices['per_request'])
    return m


def mcnemar_one_sided(wins, losses):
    """P(at least `wins` successes in wins+losses fair coin flips): small = candidate truly better."""
    n = wins + losses
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(wins, n + 1)) / 2 ** n


def bootstrap_diff(a, b, q, n, conf, seed=1):
    """Paired bootstrap over shared photos: interval of quantile_q(a) - quantile_q(b).
    The photos are ordered by their value pairs, not by name, so renamed photos (the public
    export's opaque ids) give the same interval; photos with equal pairs are interchangeable."""
    keys = sorted(set(a) & set(b), key=lambda k: (a[k], b[k]))
    if len(keys) < 5:
        return None
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        s = [keys[rng.randrange(len(keys))] for _ in keys]
        diffs.append(pct([a[k] for k in s], q) - pct([b[k] for k in s], q))
    return (pct([a[k] for k in keys], q) - pct([b[k] for k in keys], q),
            pct(diffs, (1 - conf) / 2), pct(diffs, 1 - (1 - conf) / 2), len(keys))


class Checks:
    def __init__(self):
        self.items = []

    def add(self, group, name, ok, detail):
        self.items.append((group, name, ok, detail))
        return ok

    def failed(self, groups):
        return [i for i in self.items if i[0] in groups and i[2] is False]


def fmt(v, unit='', nd=0):
    if v is None:
        return '-'
    return f'{v:.{nd}f}{unit}' if isinstance(v, float) else f'{v}{unit}'


def pc(v):
    return '-' if v is None else f'{v * 100:.1f}%'


def compare(cid, bid, runs, truth, mets, cfg, checks, group='BEAT-ALL'):
    (_, crows), (_, brows) = runs[cid], runs[bid]
    c, b = mets[cid], mets[bid]
    ok_all, tag = True, f'vs {bid}'
    co, bo = outcomes(crows, truth), outcomes(brows, truth)
    shared = sorted(set(co) & set(bo))
    if not shared:
        return checks.add(group, f'accuracy {tag}', False, 'no labelled photos in common (ground truth missing?)')

    def share(o, k):
        return sum(o[p][k] for p in shared) / len(shared)

    ce, be = share(co, 'exact'), share(bo, 'exact')
    wins = sum(1 for p in shared if co[p]['exact'] and not bo[p]['exact'])
    losses = sum(1 for p in shared if bo[p]['exact'] and not co[p]['exact'])
    ok_all &= checks.add(group, f'exact {tag}', ce > be or ce == be == 1.0,
                         f'{ce:.1%} vs {be:.1%} on {len(shared)} photos; wins {wins}, losses {losses}, '
                         f'McNemar one-sided p={mcnemar_one_sided(wins, losses):.3g}')
    cw, bw = share(co, 'conf_wrong'), share(bo, 'conf_wrong')
    ok_all &= checks.add(group, f'confidently wrong {tag}', cw < bw or cw == bw == 0.0, f'{cw:.1%} vs {bw:.1%}')
    c1, b1 = share(co, 'within1'), share(bo, 'within1')
    ok_all &= checks.add(group, f'within one edit {tag}', c1 >= b1, f'{c1:.1%} vs {b1:.1%}')
    if b['error_rate'] is not None and c['error_rate'] is not None:
        ok_all &= checks.add(group, f'error rate {tag}', c['error_rate'] <= b['error_rate'], f"{pc(c['error_rate'])} vs {pc(b['error_rate'])}")
    cwarm, bwarm = per_photo_warm(crows), per_photo_warm(brows)
    for q, name in ((.5, 'handler_p50_ms'), (.95, 'handler_p95_ms')):
        if not bwarm:
            continue
        r = bootstrap_diff(cwarm, bwarm, q, cfg['beat_all'].get('bootstrap_resamples', 2000), cfg['beat_all'].get('confidence', .95))
        if r is None:
            ok_all &= checks.add(group, f'{name} {tag}', False, 'fewer than 5 shared warm photos')
        else:
            d, lo, hi, nn = r
            ok_all &= checks.add(group, f'{name} {tag}', hi < 0, f'difference {d:+.0f} ms, 95% CI [{lo:+.0f}, {hi:+.0f}] on {nn} photos')
    for name, unit in (('init_ms', ' ms'), ('max_rss_mb', ' MB'), ('package_mb', ' MB'), ('cost_per_1000', ' $')):
        if b[name] is None:
            continue
        ok_all &= checks.add(group, f'{name} {tag}', c[name] is not None and c[name] < b[name],
                             f'{fmt(c[name], unit, 3)} vs {fmt(b[name], unit, 3)}' if c[name] is not None
                             else f'candidate did not measure it (baseline {fmt(b[name], unit, 3)})')
    return ok_all


def gate(g, rid, mets, best, checks):
    """The checks of one gate on one run."""
    m, grp, name, ok_all = mets[rid], g['group'], g['name'], True

    def add(what, ok, detail):
        return checks.add(grp, f'{name}: {what}', ok, detail)

    if g.get('full_set', True):
        miss = m['canonical_missing']
        ok_all &= add('every photo read', bool(CANON) and not miss,
                      f"{len(CANON) - len(miss)} of {len(CANON)} photos of data/vin/inspection + web ({rid})"
                      + (f'; missing e.g. {miss[0]}' if miss else ''))
    if 'max_error_rate' in g:
        ok_all &= add('errors', m['error_rate'] is not None and m['error_rate'] <= g['max_error_rate'],
                      f"{pc(m['error_rate'])} (limit {g['max_error_rate']:.0%})")
    for key, metric, unit in (('max_handler_ms', 'handler_max_ms', 'ms'), ('max_p95_ms', 'handler_p95_ms', 'ms'),
                              ('max_init_ms', 'init_ms', 'ms'), ('max_rss_mb', 'max_rss_mb', 'MB'), ('max_package_mb', 'package_mb', 'MB')):
        if key in g:
            ok_all &= add(metric, m[metric] is not None and m[metric] <= g[key], f"{fmt(m[metric], ' ' + unit)} (limit {g[key]} {unit})")
    if g.get('contract'):
        bad = m['contract_bad']
        ok_all &= add('output contract', m['photos'] > 0 and not bad,
                      f"{len(bad)} rows lack one of {', '.join(runlib.CONTRACT)} or a status ok/retake/review"
                      + (f' (e.g. {bad[0]})' if bad else ''))
    if g.get('offline'):
        ok_all &= add('models baked in (ran offline)', m['offline'] is True,
                      f"run.json offline = {m['offline']} (run the container with --network none)")
    if 'min_cold_samples' in g:
        ok_all &= add('cold starts measured', m['cold_samples'] >= g['min_cold_samples'],
                      f"{m['cold_samples']} cold starts with an init time (need {g['min_cold_samples']})")
    if g.get('deterministic'):
        ok_all &= add('deterministic', m['repeated_photos'] >= 5 and m['unstable_photos'] == 0,
                      f"{m['unstable_photos']} of {m['repeated_photos']} repeated photos changed answer (need >= 5 repeated)")
    if g.get('accuracy_ge_best'):
        ok_all &= add('exact >= best baseline', m['exact'] is not None and best['exact'] is not None and m['exact'] >= best['exact'],
                      f"{pc(m['exact'])} vs {pc(best['exact'])}")
    if g.get('confidently_wrong_le_best'):
        ok_all &= add('confidently wrong <= best baseline', m['conf_wrong'] is not None and best['conf_wrong'] is not None
                      and m['conf_wrong'] <= best['conf_wrong'], f"{pc(m['conf_wrong'])} vs {pc(best['conf_wrong'])}")
    return ok_all


def main():
    import signal
    if hasattr(signal, 'SIGPIPE'):  # quiet exit when piped into head
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs-dir', default=str(runlib.RUNS))
    ap.add_argument('--acceptance', default=str(ROOT / 'config' / 'acceptance.json'))
    ap.add_argument('--truth', help='ground truth CSV (default: truth_csv in the acceptance file)')
    ap.add_argument('--auto', action='store_true', help='choose candidates and baselines by role')
    ap.add_argument('--candidate', help='use this run as the BEAT-ALL candidate')
    ap.add_argument('--baselines', nargs='*')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--split', help='frozen split CSV (default: split_csv in the acceptance file)')
    ap.add_argument('--photo-root', default=str(runlib.PHOTO_ROOT), help='folder holding inspection/ and web/')
    ap.add_argument('--report', metavar='SCOREBOARD.md', help='also write the output to this Markdown file')
    a = ap.parse_args()

    cfg = json.loads(Path(a.acceptance).read_text())
    truth_path = a.truth or (ROOT / cfg['truth_csv'])
    truth = load_truth(truth_path)
    split_path = Path(a.split or (ROOT / cfg.get('split_csv', 'data/vin/split.csv')))
    if split_path.exists():
        SPLIT.update({base(r['file']): r['split'].strip().lower() for r in csv.DictReader(open(split_path, encoding='utf-8'))})
    CANON.update({base(p): p.split('/', 1)[0] for p in runlib.canonical_photos(a.photo_root)})
    runs = runlib.all_runs(a.runs_dir)
    if not runs:
        sys.exit(f'No runs in {a.runs_dir}')
    mets = {rid: metrics(m, rows, truth, cfg['prices_usd']) for rid, (m, rows) in runs.items()}
    out = []

    def say(s=''):
        print(s)
        out.append(s)

    n_test = sum(1 for v in SPLIT.values() if v == SCORE_ON)
    say(f'Ground truth: {truth_path} ({len(truth)} photos)' if truth else f'Ground truth: MISSING ({truth_path})')
    say(f'Photo set: {len(CANON)} photos in {a.photo_root}/inspection + web' if CANON else f'Photo set: MISSING ({a.photo_root})')
    say(f'Scored on: the frozen {SCORE_ON} split, {n_test} photos ({split_path})' if SPLIT
        else f'Scored on: every labelled photo (frozen split MISSING: {split_path})')
    say()
    say(f"{'run':32s} {'role':10s} {'platform':17s} {'mem':>5s} {'cpu':>4s} {'vis':>3s} {'photos':>6s} {'err':>5s} {'exact':>6s} {'w/in1':>6s} "
        f"{'cwrong':>6s} {'retake':>6s} {'p50':>6s} {'p95':>6s} {'init':>6s} {'rss':>5s} {'pkg':>6s} {'$/1000':>7s}  exact by source")
    for rid, (m, _) in sorted(runs.items(), key=lambda kv: (kv[1][0].get('role', ''), kv[0])):
        x = mets[rid]
        say(f"{rid[:32]:32s} {m.get('role', ''):10s} {m.get('platform', '')[:17]:17s} {fmt(x['memory_mb']):>5s} "
            f"{fmt(x['cpus'], '', 2):>4s} {fmt(x['visible_cpus']):>3s} {x['photos']:>6d} "
            f"{pc(x['error_rate']):>5s} {pc(x['exact']):>6s} {pc(x['within1']):>6s} {pc(x['conf_wrong']):>6s} {pc(x['retake']):>6s} "
            f"{fmt(x['handler_p50_ms']):>6s} {fmt(x['handler_p95_ms']):>6s} {fmt(x['init_ms']):>6s} {fmt(x['max_rss_mb']):>5s} "
            f"{fmt(x['package_mb'], '', 1):>6s} {fmt(x['cost_per_1000'], '', 4):>7s}  "
            + ' '.join(f'{s} {pc(v)}' for s, v in x['exact_by_source'].items()))
    say(f'(rates on labelled photos of the {SCORE_ON} split; cpu = CPU limit, vis = visible cores; p50/p95/init in ms '
        '(warm handler time; init = median cold start); rss and pkg in MB)')

    # the memory-size curve: every Lambda run (stand-in or real), grouped by pipeline
    curve = sorted((r for r in runs if mets[r]['memory_mb']), key=lambda r: (runs[r][0].get('pipeline', ''), mets[r]['memory_mb'], r))
    if curve:
        say()
        say('Memory-size curve (each Lambda run; cost per 1,000 photos from warm billed time)')
        say(f"{'pipeline':36s} {'mem':>5s} {'cpu':>5s} {'p50':>6s} {'p95':>6s} {'max':>6s} {'init':>6s} {'rss':>5s} {'exact':>6s} {'$/1000':>7s}  run")
        for r in curve:
            x = mets[r]
            say(f"{runs[r][0].get('pipeline', '')[:36]:36s} {x['memory_mb']:>5d} {fmt(x['cpus'], '', 2):>5s} {fmt(x['handler_p50_ms']):>6s} "
                f"{fmt(x['handler_p95_ms']):>6s} {fmt(x['handler_max_ms']):>6s} {fmt(x['init_ms']):>6s} {fmt(x['max_rss_mb']):>5s} "
                f"{pc(x['exact']):>6s} {fmt(x['cost_per_1000'], '', 4):>7s}  {r}")

    def write_report():
        if a.report:
            Path(a.report).write_text('# Scoreboard\n\n```\n' + '\n'.join(out) + '\n```\n', encoding='utf-8')

    if not (a.check or a.auto or a.candidate):
        write_report()
        return

    role = lambda rid: runs[rid][0].get('role')  # noqa: E731
    baselines = a.baselines if a.baselines is not None else [r for r in runs if role(r) == 'baseline']
    cands = [a.candidate] if a.candidate else [r for r in runs if role(r) == 'candidate']
    checks = Checks()
    say()

    # SETUP
    if not baselines:
        checks.add('SETUP', 'baselines', False, 'no baseline runs (role "baseline")')
    if not cands:
        checks.add('SETUP', 'candidates', False, 'no candidate runs (role "candidate")')
    per = {k: sum(1 for v in CANON.values() if v == k) for k in runlib.CANONICAL}
    short = {k: (per[k], n) for k, n in cfg.get('photo_set_min', {}).items() if k in per and per[k] < n}
    checks.add('SETUP', 'photo set complete', bool(CANON) and not short,
               ', '.join(f'{k} {per[k]}' for k in per) + ' photos' + (
                   ' (expected at least ' + ', '.join(f'{k} {n}' for k, (_, n) in short.items())
                   + ': unpack vin-ocr-bench-inspection.zip into the same folder?)' if short else ''))
    checks.add('SETUP', 'frozen test split', n_test > 0, f'{n_test} test photos in {split_path}' if SPLIT
               else f'{split_path} missing: run tools/sample_for_truth.py data/vin')
    unl = sorted(b for b, v in SPLIT.items() if v == SCORE_ON and b in CANON and truth_for(truth, b) is None)
    checks.add('SETUP', 'every test photo labelled', n_test > 0 and not unl,
               f'{len(unl)} of {n_test} test photos have no label' + (f' (e.g. {unl[0]})' if unl else ''))
    checks.add('SETUP', 'ground truth size', len(truth) >= cfg.get('truth_min_labelled', 1),
               f"{len(truth)} labelled photos (need {cfg.get('truth_min_labelled', 1)})")
    need = cfg.get('checked_by_min_people', 2) if cfg.get('require_human_check') else 0
    if need:
        unchecked = [k for k, v in truth.items() if len(people(v['checked_by'])) < need]
        ok = bool(truth) and not unchecked
        deferred = cfg.get('human_check_deferred')
        detail = (f'{len(unchecked)} of {len(truth)} labels name fewer than {need} people in checked_by'
                  + (f' (e.g. {unchecked[0]})' if unchecked else ''))
        if not ok and deferred:
            # A decision the author made (docs/BENCHMARK.md): shown as DEFERRED, never as PASS.
            ok, detail = None, f"{detail}; deferred by {deferred.get('by')} on {deferred.get('date')}: {deferred.get('reason')}"
        checks.add('SETUP', f'every label checked by {need} people', ok, detail)
    for req in cfg.get('required_baselines', []):
        hits = [b for b in baselines if all(re.search(rx, str(runs[b][0].get(k, '')), re.I) for k, rx in req['match'].items())]
        checks.add('SETUP', f"baseline present: {req['label']}", bool(hits), ', '.join(hits) or 'no matching baseline run')
    for b in baselines:
        miss = mets[b]['canonical_missing']
        if miss:
            checks.add('SETUP', f'baseline {b} covers the photo set', False,
                       f"{len(CANON) - len(miss)} of {len(CANON)} photos; missing e.g. {miss[0]}")
    sc = cfg.get('standin_cpu', {})
    for r in baselines + cands:
        meta, x = runs[r][0], mets[r]
        if not str(meta.get('platform', '')).startswith('standin') or not sc:
            continue
        mem = x['memory_mb']
        if not mem:
            checks.add('SETUP', f'stand-in {r}: MemorySize', False, 'memory_mb not recorded')
            continue
        want = mem / sc.get('mb_per_vcpu', 1769)
        ok = x['cpus'] is not None and abs(x['cpus'] - want) <= sc.get('tolerance', 0.05) * want
        vis = math.ceil(mem / sc.get('mb_per_vcpu', 1769))
        ok_v = x['visible_cpus'] == vis
        if not (ok and ok_v):
            checks.add('SETUP', f'stand-in {r}: Lambda CPU limits', False,
                       f"cpus {fmt(x['cpus'], '', 3)} (want {want:.3f}), visible {fmt(x['visible_cpus'])} (want {vis}) at {mem} MB")
        if r in baselines and x['cold_samples'] < cfg.get('baseline_min_cold_samples', 0):
            checks.add('SETUP', f'stand-in baseline {r}: cold starts', False,
                       f"{x['cold_samples']} cold starts (need {cfg['baseline_min_cold_samples']})")

    best = {'exact': max((mets[b]['exact'] for b in baselines if mets[b]['exact'] is not None), default=None),
            'conf_wrong': min((mets[b]['conf_wrong'] for b in baselines if mets[b]['conf_wrong'] is not None), default=None)}

    # BEAT-ALL: the passing candidate with the smallest MemorySize
    chosen, best_try = None, None
    for cid in sorted(cands, key=lambda r: (mets[r]['memory_mb'] or 10 ** 9, runs[r][0].get('started_at', ''))):
        trial = Checks()
        ok = all([compare(cid, bid, runs, truth, mets, cfg, trial) for bid in baselines]) if baselines else False
        for ref in cfg.get('reference_baselines', []):
            for key, val in ref.items():
                if key in mets[cid] and key != 'memory_mb' and isinstance(val, (int, float)):
                    v = mets[cid][key]
                    ok &= trial.add('BEAT-ALL', f"{key} vs reference: {ref['label']}", v is not None and v < val, f"{fmt(v, '', 3)} vs {val}")
        nf = len(trial.failed({'BEAT-ALL'}))
        if best_try is None or nf < best_try[1]:
            best_try = (cid, nf, trial)
        if ok:
            chosen = (cid, trial)
            break
    cid, trial = chosen if chosen else ((best_try[0], best_try[2]) if best_try else (None, None))
    if trial:
        checks.items += trial.items

    # gates (REQUIRED and STRETCH): for each, the matching candidate run that passes, else the closest
    for g in cfg.get('gates', []):
        match = [r for r in cands if mets[r]['memory_mb'] is not None and
                 (mets[r]['memory_mb'] == g['memory_mb'] if 'memory_mb' in g else mets[r]['memory_mb'] <= g['memory_mb_max'])]
        if not match:
            want = f"MemorySize {g['memory_mb']} MB" if 'memory_mb' in g else f"MemorySize <= {g['memory_mb_max']} MB"
            checks.add(g['group'], f"{g['name']}: run", False, f'no candidate run with {want}')
            continue
        best_g = None
        for r in sorted(match, key=lambda r: (mets[r]['memory_mb'], runs[r][0].get('started_at', ''))):
            t = Checks()
            ok = gate(g, r, mets, best, t)
            nf = len(t.failed({g['group']}))
            if best_g is None or nf < best_g[1]:
                best_g = (r, nf, t)
            if ok:
                break
        checks.items += best_g[2].items

    st = cfg.get('stretch', {})
    if cid:
        c = mets[cid]
        for name, frac in st.get('vs_best_baseline', {}).items():
            vals = [mets[b][name] for b in baselines if mets[b][name] is not None] + \
                   [ref[name] for ref in cfg.get('reference_baselines', []) if isinstance(ref.get(name), (int, float))]
            if vals:
                lim = min(vals) * frac
                checks.add('STRETCH', f'{name} <= {frac:g} x best baseline', c[name] is not None and c[name] <= lim,
                           f"{fmt(c[name], '', 3)} vs limit {lim:.3f}")

    groups = {'SETUP', 'REQUIRED', 'BEAT-ALL'} | ({'STRETCH'} if st.get('required') else set())
    say(f"Candidate: {cid or '-'}{'' if chosen else ' (no candidate passes BEAT-ALL yet; showing the closest)'}")
    say(f"Baselines: {', '.join(baselines) or '-'}")
    say()
    for g, name, ok, detail in checks.items:
        say(f"{'DEFERRED' if ok is None else 'PASS' if ok else 'FAIL'}  [{g}] {name}: {detail}")
    failed = checks.failed(groups)
    n = len([i for i in checks.items if i[0] in groups])
    say()
    n_def = len([i for i in checks.items if i[0] in groups and i[2] is None])
    say(f'{n_def} check(s) DEFERRED by a decision of the author (docs/BENCHMARK.md)' if n_def else '')
    say('ALL TARGETS MET' if not failed else f'NOT MET: {len(failed)} of {n} checks failed')
    write_report()
    if a.check:
        sys.exit(0 if not failed else 1)


if __name__ == '__main__':
    main()
