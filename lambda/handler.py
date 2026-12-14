"""AWS Lambda entry point for the OCR pipeline. It answers in the reference OCR service API's format (see
docs/BENCHMARK.md), so the same client, CSV and scoreboard work against it, plus the specification's output
fields (text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason).

Events it understands:
  * API Gateway REST (v1) or HTTP API (v2) proxy events: the photo is the body (base64 when
    isBase64Encoded), settings are query parameters (rotate, mode, max_side, min_score, kind, gate).
    The answer is an API Gateway proxy response with the JSON as its body.
  * Direct invoke: {"body_b64": "<base64 photo>", "params": {...}} -> the JSON object itself.

Configuration (environment variables): OCR_ENGINE (rapid, paddle, doctr, easyocr, tesseract;
default rapid), DET_SIDE, PADDLE_MODEL, PADDLE_LANG, RAPID_PARAMS, PADDLE_ARGS, DOCTR_ARGS,
EASYOCR_ARGS, TESSERACT_LANG, TESSERACT_PSM, THRESHOLDS (path to a JSON file of quality thresholds).

The engine loads once per execution environment, at import time (Lambda's Init phase), and the
first answer says "cold": true with init_s, like the bench's "lambda" block.
"""
import argparse
import base64
import json
import os
import resource
import sys
import time
from pathlib import Path

_T0 = time.perf_counter()
_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parent / 'tools'):  # in the container image, ocr_bench_csv.py sits next to this file
    if (_p / 'ocr_bench_csv.py').exists():
        sys.path.insert(0, str(_p))
        break
import ocr_bench_csv as bench  # noqa: E402

_env = os.environ.get
ENGINE = _env('OCR_ENGINE', 'rapid')
_ENGINE_ARGS = argparse.Namespace(
    rapid_params=_env('RAPID_PARAMS', '{}'), paddle_lang=_env('PADDLE_LANG', 'en'), paddle_args=_env('PADDLE_ARGS', '{}'),
    doctr_args=_env('DOCTR_ARGS', '{}'), easyocr_args=_env('EASYOCR_ARGS', '{}'), tesseract_cmd=_env('TESSERACT_CMD'),
    tesseract_lang=_env('TESSERACT_LANG', 'eng'), tesseract_psm=int(_env('TESSERACT_PSM', '0')),
    det_side=int(_env('DET_SIDE', '0')), paddle_model=_env('PADDLE_MODEL') or None)
BACKEND, RUN = bench.start_engine(ENGINE, _ENGINE_ARGS)
THRESHOLDS = bench.load_thresholds(_env('THRESHOLDS'))
INIT_S = time.perf_counter() - _T0
_state = {'cold': True}
CHOICES = {'rotate': ['0', '90', '180', '270', 'auto'], 'mode': ['color', 'gray', 'clahe', 'invert'],
           'kind': ['vin', 'signage'], 'gate': ['report', 'enforce']}


def _is_api_gateway(event):
    return isinstance(event, dict) and ('requestContext' in event or 'httpMethod' in event or 'routeKey' in event)


def _photo(event):
    if event.get('body_b64'):
        return base64.b64decode(event['body_b64'])
    body = event.get('body') or ''
    if event.get('isBase64Encoded'):
        return base64.b64decode(body)
    return body.encode('latin-1') if isinstance(body, str) else bytes(body)


def _options(event):
    q = event.get('queryStringParameters') or event.get('params') or {}
    o = {k: q.get(k) if q.get(k) in v else v[0] for k, v in CHOICES.items()}
    o['max_side'] = int(q.get('max_side') or 0)
    o['min_score'] = float(q.get('min_score') or 0)
    return argparse.Namespace(upload_size=0, **o)


def _reply(event, code, obj):
    if _is_api_gateway(event):
        return {'statusCode': code, 'headers': {'content-type': 'application/json'},
                'body': json.dumps(obj, default=lambda o: o.item() if hasattr(o, 'item') else str(o))}
    return obj


def _contract(r):
    """The specification's output fields (phase 4 of the specification, constraint 5 of the specification), added next to
    the bench fields: text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason.
    Only 17-character VINs are found so far; HIN/serial reading is still to do (docs/BENCHMARK.md)."""
    best = bench.best_vin(r['vins'])
    text, conf = (best['vin'] if best else ''), 0.0
    if best:
        for it in r['items']:
            t = bench.norm(it['text']).translate(bench.NOT_IN_VIN)
            if best['vin'] in t or (len(t) >= 5 and t in best['vin']):
                conf = max(conf, float(it['score']))
    return {'text': text, 'vin': text, 'kind': 'vin' if text else '', 'confidence': round(conf, 4),
            'candidates': [v['vin'] for v in r['vins']],
            'checksum_ok': best['check_digit_ok'] if best else None, 'orientation': r.get('rotation', 0),
            'reason': '; '.join(r.get('reasons') or [])}


def handler(event, context=None):
    cold, _state['cold'] = _state['cold'], False
    try:
        raw = _photo(event)
        if not raw:
            return _reply(event, 400, {'message': 'send one photo as the request body'})
        r = bench.analyse_bytes(raw, 'photo', RUN, BACKEND, _options(event), THRESHOLDS)
    except Exception as ex:  # a bad photo or setting: the caller gets the reason
        return _reply(event, 400, {'message': f'{type(ex).__name__}: {ex}'})
    r['items'] = [{'text': t, 'score': s, 'box': b} for b, t, s in r['items']]
    r.update(_contract(r))
    for k in ('wall_s', 'name'):
        r.pop(k, None)
    memory = getattr(context, 'memory_limit_in_mb', None) or _env('AWS_LAMBDA_FUNCTION_MEMORY_SIZE')
    r['lambda'] = {'cold': cold, 'memory_mb': int(memory) if memory else None,
                   'maxrss_mb': round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
                   'init_s': round(INIT_S, 3) if cold else None}
    return _reply(event, 200, r)
