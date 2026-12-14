"""In-process test of lambda/handler.py (no Docker, no AWS): run from the repo root with
  python lambda/test_handler.py
It makes a synthetic plate, then calls the handler as API Gateway v1, v2 and direct invoke would.
"""
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lambda'))


class Context:
    memory_limit_in_mb = '256'


def main():
    tmp = Path(tempfile.mkdtemp())
    subprocess.run([sys.executable, str(ROOT / 'tools' / 'make_test_photos.py'), str(tmp)], check=True, capture_output=True)
    photo = (tmp / 'clean.jpg').read_bytes()
    import handler  # loads the engine (OCR_ENGINE, default rapid)
    b64 = base64.b64encode(photo).decode()

    r1 = handler.handler({'httpMethod': 'POST', 'requestContext': {}, 'isBase64Encoded': True, 'body': b64,
                          'queryStringParameters': {'rotate': '0', 'kind': 'vin'}}, Context())
    assert r1['statusCode'] == 200, r1
    d1 = json.loads(r1['body'])
    assert d1['lambda']['cold'] is True and d1['lambda']['memory_mb'] == 256 and d1['lambda']['init_s'] > 0, d1['lambda']
    assert d1['vins'] and d1['vins'][0]['vin'] == '1HGCM82633A004352', d1['vins']
    for key in ('status', 'reasons', 'quality', 'vins', 'items', 'mean_conf', 'rotation', 'tried', 'orig_size', 'timing'):
        assert key in d1, key
    for key in ('text', 'vin', 'kind', 'confidence', 'candidates', 'checksum_ok', 'orientation', 'reason'):  # the contract
        assert key in d1, key
    assert d1['text'] == '1HGCM82633A004352' and d1['checksum_ok'] is True and 0 < d1['confidence'] <= 1, d1['confidence']

    r2 = handler.handler({'routeKey': 'POST /ocr', 'requestContext': {}, 'isBase64Encoded': True, 'body': b64,
                          'queryStringParameters': {'rotate': 'auto'}}, Context())
    d2 = json.loads(r2['body'])
    assert d2['lambda']['cold'] is False and d2['lambda']['init_s'] is None and len(d2['tried']) == 4, d2['lambda']

    d3 = handler.handler({'body_b64': b64, 'params': {'max_side': '960'}}, Context())
    assert isinstance(d3, dict) and d3['vins'][0]['vin'] == '1HGCM82633A004352'

    bad = handler.handler({'httpMethod': 'POST', 'requestContext': {}, 'isBase64Encoded': True,
                           'body': base64.b64encode(b'not an image').decode()}, Context())
    assert bad['statusCode'] == 400, bad
    print(f'OK: {handler.BACKEND}, init {handler.INIT_S:.2f} s, API Gateway v1/v2, direct invoke and a bad photo all '
          f'answered as expected; peak memory {d3["lambda"]["maxrss_mb"]} MB')


if __name__ == '__main__':
    main()
