"""extract/vin/evaluate.py on a tiny synthetic truth (saved answers, --predictions)."""
import csv
import sys

import pytest

import evaluate as ev


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """data/vin/{inspection,web}, an earlier import outside the photo set, labels and the split."""
    d = tmp_path / 'data'
    for p in ('vin/inspection/i1.jpg', 'vin/inspection/i2.jpg', 'vin/web/w1.jpg', 'vin/web/w2.jpg',
              'import/pc/web/x1.jpg'):
        (d / p).parent.mkdir(parents=True, exist_ok=True)
        (d / p).write_bytes(b'')
    (d / 'vin/web_labels_seed.csv').write_text(
        'file,text,kind,confidence,checked_by,note\n'
        'inspection/i1.jpg,1HGCM82633A004352,vin,high,,\n'
        'inspection/i2.jpg,,other,high,,\n'
        'web/w1.jpg,ABC12345,serial,high,,\n'
        'web/w2.jpg,SER99,serial,unreadable,,\n', encoding='utf-8')
    (d / 'import/pc').mkdir(parents=True, exist_ok=True)
    (d / 'import/pc/labels_split.csv').write_text('file,text,kind,split\nx1.jpg,ZZZ999,vin,test\n', encoding='utf-8')
    (d / 'vin/split.csv').write_text('file,group,split\ninspection/i1.jpg,g1,test\ninspection/i2.jpg,g2,test\n'
                                     'web/w1.jpg,g3,dev\nweb/w2.jpg,g4,dev\n', encoding='utf-8')
    monkeypatch.setattr(ev, 'PHOTO_DIRS', [d / 'vin/inspection', d / 'vin/web', d / 'import/pc/web'])
    monkeypatch.setattr(ev, 'TRUTH', [d / 'vin/web_labels_seed.csv', d / 'import/pc/labels_split.csv'])
    monkeypatch.setattr(ev, 'SPLIT', d / 'vin/split.csv')
    monkeypatch.setattr(ev, 'TAGS', [d / 'vin/tags.csv'])
    preds = tmp_path / 'preds.csv'
    preds.write_text('file,text,status,reason\n'
                     'i1.jpg,1HGCM82633A004352,ok,\n'
                     'i2.jpg,,retake,\n'
                     'w1.jpg,ABC12346,ok,\n'
                     'w2.jpg,SER99,review,\n'
                     'x1.jpg,ZZZ999,ok,\n', encoding='utf-8')
    return tmp_path, preds


def run(monkeypatch, capsys, tmp_path, preds, split):
    out = tmp_path / 'out'
    monkeypatch.setattr(sys, 'argv', ['evaluate.py', '--split', split, '--predictions', str(preds), '--out', str(out), '--name', 't'])
    ev.main()
    text = capsys.readouterr().out
    rows = list(csv.DictReader(open(out / f't_{split}.csv', encoding='utf-8')))
    return text, {r['file']: r for r in rows}


def test_frozen_split_only(tree, monkeypatch):
    truth, split = ev.load_truth()
    assert split == {'i1.jpg': 'test', 'i2.jpg': 'test', 'w1.jpg': 'dev', 'w2.jpg': 'dev'}
    assert 'x1.jpg' in truth    # the earlier import's label is still read (for --split all)


def test_test_split(tree, monkeypatch, capsys):
    tmp_path, preds = tree
    text, rows = run(monkeypatch, capsys, tmp_path, preds, 'test')
    assert set(rows) == {'i1.jpg', 'i2.jpg'}           # x1.jpg is not in the frozen split
    assert 'on the test split: 2 labelled photos' in text
    assert 'exact 100.0%' in text and 'confidently wrong 0.0% (0)' in text
    assert rows['i1.jpg']['source'] == 'inspection'


def test_dev_split(tree, monkeypatch, capsys):
    tmp_path, preds = tree
    text, rows = run(monkeypatch, capsys, tmp_path, preds, 'dev')
    assert set(rows) == {'w1.jpg', 'w2.jpg'}
    w1, w2 = rows['w1.jpg'], rows['w2.jpg']
    assert (w1['exact'], w1['within1'], w1['conf_wrong'], w1['retake']) == ('False', 'True', 'True', 'False')
    assert (w2['exact'], w2['conf_wrong'], w2['retake']) == ('True', 'False', 'True')   # unreadable: review is right
    assert 'exact 50.0%' in text and 'within-1 100.0%' in text and 'confidently wrong 50.0% (1)' in text


def test_all_split_takes_every_labelled_photo(tree, monkeypatch, capsys):
    tmp_path, preds = tree
    _, rows = run(monkeypatch, capsys, tmp_path, preds, 'all')
    assert set(rows) == {'i1.jpg', 'i2.jpg', 'w1.jpg', 'w2.jpg', 'x1.jpg'}


def test_outcome_rules_match_scoreboard():
    import scoreboard as sb
    t = {'text': 'ABC123', 'expect': 'answer', 'kind': 'vin'}
    for text, status in (('ABC123', 'ok'), ('ABC124', 'ok'), ('ABC12', 'review'), ('', 'retake'), ('ABC123', 'retake')):
        e = ev.outcome(t, {'text': text, 'status': status})
        sb.SPLIT.clear()
        s = sb.outcomes([{'photo': 'a.jpg', 'text': text, 'status': status}], {'a.jpg': t})['a.jpg']
        assert {k: e[k] for k in ('exact', 'within1', 'conf_wrong', 'retake')} == {k: s[k] for k in ('exact', 'within1', 'conf_wrong', 'retake')}
