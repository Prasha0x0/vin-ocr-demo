"""The scoreboard's metrics (tools/scoreboard.py), on small hand-made runs."""
import hashlib
import math

import pytest

import scoreboard as sb

PRICES = {'x86_64_gb_s': 0.0000166667, 'arm64_gb_s': 0.0000133334, 'per_request': 0.0000002}


@pytest.fixture(autouse=True)
def no_split():
    """No frozen split and no photo set: every labelled photo is scored."""
    saved = dict(sb.SPLIT), dict(sb.CANON)
    sb.SPLIT.clear()
    sb.CANON.clear()
    yield
    sb.SPLIT.clear(), sb.CANON.clear()
    sb.SPLIT.update(saved[0]), sb.CANON.update(saved[1])


def truth_csv(tmp_path):
    p = tmp_path / 'truth.csv'
    p.write_text('file,text,kind,confidence,checked_by,note\n'
                 'web/a.jpg,ABC-123,vin,high,Ana; Ben,\n'
                 'web/b.jpg,,other,high,,\n'
                 'inspection/c.jpg,QWE987,serial,unreadable,,\n'
                 'web/d.jpg,XYZ789,vin,high,model-medium,\n'
                 'web/e.jpg,AB?123,vin,low,,\n', encoding='utf-8')
    return sb.load_truth(p)


def row(photo, text, status, repeat=0, **kw):
    return {'photo': photo, 'text': text, 'status': status, 'repeat': repeat, **kw}


def test_load_truth_expectations(tmp_path):
    t = truth_csv(tmp_path)
    assert t['web/a.jpg']['text'] == 'ABC123' and t['web/a.jpg']['expect'] == 'answer'
    assert t['web/b.jpg']['expect'] == 'none'
    assert t['inspection/c.jpg']['expect'] == 'retake'       # confidence unreadable
    assert t['web/e.jpg']['expect'] == 'retake'               # a ? in the text
    assert sb.people(t['web/a.jpg']['checked_by']) == {'ana', 'ben'}
    assert sb.people(t['web/d.jpg']['checked_by']) == set()   # machines do not count


def test_outcomes(tmp_path):
    t = truth_csv(tmp_path)
    rows = [row('web/a.jpg', 'abc-123', 'ok'),
            row('web/a.jpg', 'WRONG', 'ok', repeat=1),         # repeats are not scored
            row('web/b.jpg', 'FOO', 'ok'),                      # no identifier, confident answer
            row('c.jpg', '', 'retake'),                         # matched by file name
            row('web/d.jpg', 'XYZ78', 'review'),
            row('web/e.jpg', 'AB1123', 'review'),
            row('web/unlabelled.jpg', 'X', 'ok')]
    o = sb.outcomes(rows, t)
    assert set(o) == {'a.jpg', 'b.jpg', 'c.jpg', 'd.jpg', 'e.jpg'}
    assert o['a.jpg'] == {'exact': True, 'within1': True, 'conf_wrong': False, 'retake': False, 'source': 'web'}
    assert o['b.jpg']['exact'] is False and o['b.jpg']['conf_wrong'] is True and o['b.jpg']['within1'] is False
    assert o['c.jpg']['exact'] is True and o['c.jpg']['retake'] is True
    assert o['d.jpg']['exact'] is False and o['d.jpg']['within1'] is True
    assert o['d.jpg']['conf_wrong'] is False and o['d.jpg']['retake'] is True
    assert o['e.jpg']['exact'] is True                          # unreadable label, no confident answer


def test_best_vin_fallback_when_no_text_field(tmp_path):
    t = truth_csv(tmp_path)
    o = sb.outcomes([{'photo': 'web/a.jpg', 'best_vin': 'ABC123', 'status': 'ok'}], t)
    assert o['a.jpg']['exact'] is True


def test_split_restricts_scoring(tmp_path):
    t = truth_csv(tmp_path)
    sb.SPLIT.update({'a.jpg': 'test', 'b.jpg': 'dev'})
    o = sb.outcomes([row('web/a.jpg', 'ABC123', 'ok'), row('web/b.jpg', 'FOO', 'ok')], t)
    assert set(o) == {'a.jpg'}


def test_nearest_rank_percentiles():
    v = list(range(1, 11))
    assert sb.pct(v, .5) == 6            # index floor(0.5 * 9 + 0.5) = 5
    assert sb.pct(v, .95) == 10
    assert sb.pct(v, 0) == 1
    assert sb.pct([7], .95) == 7
    assert sb.pct([], .5) is None
    assert sb.pct([3, 1, 2], .5) == 2    # sorts first


def test_levenshtein():
    assert sb.lev('ABC', 'ABC') == 0
    assert sb.lev('ABC', 'ABD') == 1
    assert sb.lev('ABC', 'AB') == 1
    assert sb.lev('', 'ABC') == 3


def test_metrics_rates_and_cost(tmp_path):
    t = truth_csv(tmp_path)
    rows = [row('web/a.jpg', 'ABC123', 'ok', handler_ms=100.4, billed_ms=None, cold=False),
            row('web/b.jpg', '', 'retake', handler_ms=299.2, billed_ms=300, cold=False),
            row('web/d.jpg', 'XYZ780', 'ok', handler_ms=999.0, cold=True, init_ms=500.0),
            row('web/a.jpg', 'ABC123', 'ok', repeat=1, handler_ms=200.0, cold=False, max_rss_mb=120.0)]
    m = sb.metrics({'memory_mb': 1024}, rows, t, PRICES)
    assert m['labelled'] == 3
    assert m['exact'] == pytest.approx(2 / 3)
    assert m['conf_wrong'] == pytest.approx(1 / 3)
    assert m['within1'] == pytest.approx(1.0)
    assert m['error_rate'] == 0
    assert m['init_ms'] == 500.0 and m['cold_samples'] == 1
    assert m['max_rss_mb'] == 120.0
    # warm calls only: 100.4, 299.2, 200.0
    assert m['handler_p50_ms'] == 200.0 and m['handler_max_ms'] == 299.2
    # billed: ceil(100.4) = 101, 300, ceil(200.0) = 200 -> mean 200.333 ms
    mean_s = (101 + 300 + 200) / 3 / 1000
    want = 1000 * (1024 / 1024 * mean_s * PRICES['x86_64_gb_s'] + PRICES['per_request'])
    assert m['cost_per_1000'] == pytest.approx(want)
    m2 = sb.metrics({'memory_mb': 1024, 'arch': 'arm64'}, rows, t, PRICES)
    assert m2['cost_per_1000'] == pytest.approx(1000 * (mean_s * PRICES['arm64_gb_s'] + PRICES['per_request']))


def test_mcnemar_one_sided():
    assert sb.mcnemar_one_sided(0, 0) == 1.0
    assert sb.mcnemar_one_sided(3, 0) == pytest.approx(1 / 8)
    assert sb.mcnemar_one_sided(0, 3) == 1.0
    # 10 wins, 10 losses: P(X >= 10 | n=20) = 0.5 + C(20,10) / 2^21
    assert sb.mcnemar_one_sided(10, 10) == pytest.approx(0.5 + math.comb(20, 10) / 2 ** 21)


def test_bootstrap_deterministic_and_name_free():
    a = {f'p{i:03d}': 100.0 + (i * 37) % 50 for i in range(60)}
    b = {f'p{i:03d}': 140.0 + (i * 53) % 70 for i in range(60)}
    r1 = sb.bootstrap_diff(a, b, .5, 300, .95)
    r2 = sb.bootstrap_diff(a, b, .5, 300, .95)
    assert r1 == r2
    d, lo, hi, n = r1
    assert n == 60 and lo <= d <= hi
    assert d == sb.pct(list(a.values()), .5) - sb.pct(list(b.values()), .5)
    # the same values under other names (the public export's opaque ids): the same interval
    ren = {k: 'insp_' + hashlib.sha256(('salt' + k).encode()).hexdigest()[:12] for k in a}
    assert sb.bootstrap_diff({ren[k]: v for k, v in a.items()}, {ren[k]: v for k, v in b.items()}, .5, 300, .95) == r1
    # a different seed may differ, but stays a valid interval
    d2, lo2, hi2, _ = sb.bootstrap_diff(a, b, .95, 300, .95, seed=7)
    assert lo2 <= hi2
    assert sb.bootstrap_diff({'x': 1}, {'x': 2}, .5, 10, .95) is None   # fewer than 5 shared photos


def test_determinism_counts_errors():
    rows = [row('web/a.jpg', 'A1', 'ok'), row('web/a.jpg', 'A1', 'ok', repeat=1),
            row('web/b.jpg', 'B1', 'ok'), row('web/b.jpg', None, 'error', repeat=1, error='killed'),
            row('web/c.jpg', 'C1', 'ok'), row('web/c.jpg', 'C2', 'ok', repeat=1),
            row('web/d.jpg', 'D1', 'ok')]
    assert sb.determinism(rows) == (3, 2)   # b (error on one call) and c (other answer) changed


def test_compare_beat_all(tmp_path):
    t = truth_csv(tmp_path)
    cand =[row('web/a.jpg', 'ABC123', 'ok', handler_ms=100.0, cold=False),
            row('web/d.jpg', '', 'retake', handler_ms=110.0, cold=False)]
    base = [row('web/a.jpg', 'ABC124', 'ok', handler_ms=300.0, cold=False),
            row('web/d.jpg', 'XYZ789', 'ok', handler_ms=310.0, cold=False)]
    for i in range(6):   # more shared warm photos for the bootstrap (not labelled)
        cand.append(row(f'web/x{i}.jpg', '', 'retake', handler_ms=100.0 + i, cold=False))
        base.append(row(f'web/x{i}.jpg', '', 'retake', handler_ms=300.0 + i, cold=False))
    runs = {'c': ({}, cand), 'b': ({}, base)}
    cfg = {'beat_all': {'bootstrap_resamples': 200, 'confidence': .95}}
    mets = {k: sb.metrics({'memory_mb': 512}, rows, t, PRICES) for k, (_, rows) in runs.items()}
    checks = sb.Checks()
    sb.compare('c', 'b', runs, t, mets, cfg, checks)
    got = {name.split(' vs ')[0]: ok for _, name, ok, _ in checks.items}
    assert got['exact'] is False            # 50% vs 50%: a tie is not a win
    assert got['confidently wrong'] is True  # 0% vs 50%
    assert got['within one edit'] is False   # 50% vs 100%
    assert got['handler_p50_ms'] is True and got['handler_p95_ms'] is True
    assert got['cost_per_1000'] is True
