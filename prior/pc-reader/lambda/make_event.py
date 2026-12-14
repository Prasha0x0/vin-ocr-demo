"""Turn a photo into a Lambda test event:  python make_event.py <photo> [event.json]"""
import base64
import json
import sys

out = sys.argv[2] if len(sys.argv) > 2 else "event.json"
with open(sys.argv[1], "rb") as f:
    event = {"image_b64": base64.b64encode(f.read()).decode()}
with open(out, "w") as f:
    json.dump(event, f)
print(f"saved {out} ({len(event['image_b64']) / 1e6:.1f} MB; a Lambda event may be at most 6 MB)")
