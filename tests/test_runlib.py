"""The run format (tools/runlib.py): write, read back, never overwrite by accident."""
import json

import pytest

import runlib


def test_round_trip(tmp_path):
    w = runlib.RunWriter('r1', {'role': 'historical', 'engine': 'x', 'memory_mb': 512}, runs_dir=tmp_path)
    rows = [{'photo': 'web/a.jpg', 'repeat': 0, 'text': 'ABC', 'status': 'ok', 'handler_ms': 12.5},
            {'photo': 'inspection/b.jpg', 'repeat': 0, 'text': '', 'status': 'retake', 'handler_ms': None, 'cold': True}]
    for r in rows:
        w.add(r)
    # rows are on disk before close (an interrupted run keeps them)
    assert len((tmp_path / 'r1' / 'results.jsonl').read_text().splitlines()) == 2
    meta_open = json.loads((tmp_path / 'r1' / 'run.json').read_text())
    assert 'finished_at' not in meta_open and meta_open['run_id'] == 'r1'
    w.close(notes='done')
    meta, back = runlib.load_run(tmp_path / 'r1')
    assert back == rows
    assert meta['rows'] == 2 and meta['notes'] == 'done' and meta['finished_at'] and meta['started_at']
    assert meta['memory_mb'] == 512 and meta['role'] == 'historical'
    assert 'host_id' in meta['host'] and len(meta['host']['host_id']) == 10
    assert set(runlib.all_runs(tmp_path)) == {'r1'}


def test_existing_run_is_not_overwritten(tmp_path):
    runlib.RunWriter('r1', {}, runs_dir=tmp_path).close()
    with pytest.raises(SystemExit):
        runlib.RunWriter('r1', {}, runs_dir=tmp_path)
    runlib.RunWriter('r1', {'role': 'x'}, runs_dir=tmp_path, overwrite=True).close()
    assert runlib.load_run(tmp_path / 'r1')[0]['role'] == 'x'


def test_canonical_photos_and_photo_set(tmp_path):
    for p in ('inspection/b.JPEG', 'inspection/sub/c.png', 'web/a.jpg', 'web/notes.txt', 'augmented/x.jpg'):
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes(b'')
    assert runlib.canonical_photos(tmp_path) == ['inspection/b.JPEG', 'inspection/sub/c.png', 'web/a.jpg']
    s1 = runlib.photo_set([(None, 'b'), (None, 'a')], tmp_path)
    s2 = runlib.photo_set([(None, 'a'), (None, 'b')], tmp_path)
    assert s1 == s2 and s1['count'] == 2
