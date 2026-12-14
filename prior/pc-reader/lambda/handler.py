"""AWS Lambda entry point for the VIN / HIN / serial reader.

Event (JSON):   {"image_b64": "<the photo file, base64 encoded>"}
Answer (JSON):  {vin, text, kind, confidence, candidates, checksum_ok,
                 orientation, status, reason, seconds, peak_ram_mb}

The models are loaded once, when the container starts (the cold start).
Nothing is kept between calls: the photo is written to /tmp, read, deleted.
"""

import base64
import os
import resource
import tempfile
import time

from rapidocr import RapidOCR

import ocr_vin

ENGINE = RapidOCR()  # loaded once per container, not once per photo

# Set the environment variable VIN_ROTATE=0 to switch off the passes that turn
# the photo by 90 and 270 degrees. Faster in the worst case; a sideways photo
# then comes back as `retake`.
ROTATE = os.environ.get("VIN_ROTATE", "1") != "0"


def handler(event, context):
    start = time.perf_counter()
    try:
        data = base64.b64decode(event["image_b64"], validate=True)
    except Exception:
        return {"vin": "", "text": "", "kind": "", "confidence": 0.0, "candidates": [],
                "checksum_ok": None, "orientation": 0, "status": "retake",
                "reason": "the event needs `image_b64`: the photo file, base64 encoded"}

    fd, path = tempfile.mkstemp(suffix=".img", dir="/tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        r = ocr_vin.read_identifier(ENGINE, path, rotate=ROTATE)
    finally:
        os.remove(path)

    return {"vin": r["vin"], "text": r["vin"], "kind": r["kind"], "confidence": r["confidence"],
            "candidates": r["candidates"], "checksum_ok": r["checksum_ok"],
            "orientation": r["orientation"], "status": r["status"], "reason": r["reason"],
            "seconds": round(time.perf_counter() - start, 2),
            # the most memory this container has used so far (Linux reports it in KB)
            "peak_ram_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}
