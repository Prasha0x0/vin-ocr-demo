"""Time many photos in the Lambda container, from INSIDE it.

    podman exec vin python /work/invoke_folder.py /photos [how_many]

/photos is the photo folder, mounted into the container. It sends photos
spread evenly over the folder (default 20), one after another, and prints the
time, status and orientation for each, then a summary.

The first photo is sent once before timing starts, so every time is warm.
"""
import base64
import json
import os
import statistics
import sys
import time
import urllib.request

URL = "http://localhost:8080/2015-03-31/functions/function/invocations"
TYPES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
LIMIT_SECONDS = 5.0


def send(path):
    with open(path, "rb") as f:
        event = json.dumps({"image_b64": base64.b64encode(f.read()).decode()}).encode()
    start = time.perf_counter()
    with urllib.request.urlopen(urllib.request.Request(URL, data=event), timeout=300) as r:
        answer = json.loads(r.read())
    return time.perf_counter() - start, answer


folder = sys.argv[1]
how_many = int(sys.argv[2]) if len(sys.argv) > 2 else 20
photos = sorted(f for f in os.listdir(folder) if f.lower().endswith(TYPES))
if not photos:
    sys.exit(f"No photos in {folder}")
photos = photos[::max(1, len(photos) // how_many)][:how_many]

send(os.path.join(folder, photos[0]))            # warm-up, not counted

print(f"{'seconds':>8}  {'status':7} {'turn':>4}  {'ram_mb':>6}  photo")
times = []
for name in photos:
    seconds, a = send(os.path.join(folder, name))
    times.append((seconds, name))
    print(f"{seconds:8.2f}  {a.get('status', '?'):7} {a.get('orientation', ''):>4}  "
          f"{a.get('peak_ram_mb', ''):>6}  {name}")

only = sorted(t for t, _ in times)
slow = [(t, n) for t, n in times if t > LIMIT_SECONDS]
print(f"\n{len(only)} photos, all warm")
print(f"  fastest  {only[0]:.2f} s")
print(f"  typical  {statistics.median(only):.2f} s (median)")
print(f"  slowest  {only[-1]:.2f} s")
print(f"  over {LIMIT_SECONDS:.0f} s   {len(slow)} of {len(only)}")
for t, n in slow:
    print(f"    {t:.2f} s  {n}")
