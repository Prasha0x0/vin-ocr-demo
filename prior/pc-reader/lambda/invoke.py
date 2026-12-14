"""Send a test event to the Lambda container from INSIDE it.

Used when the container runs with no network at all (--network none), where
a port cannot be opened to Windows. Run it with:

    podman exec vin python /work/invoke.py /work/event.json [times]

It sends the same event `times` times (default 2: the second call is warm)
and prints each answer.
"""
import sys
import time
import urllib.request

URL = "http://localhost:8080/2015-03-31/functions/function/invocations"

with open(sys.argv[1], "rb") as f:
    event = f.read()
times = int(sys.argv[2]) if len(sys.argv) > 2 else 2

answers = []
for n in range(1, times + 1):
    start = time.perf_counter()
    with urllib.request.urlopen(urllib.request.Request(URL, data=event), timeout=120) as r:
        answer = r.read().decode()
    answers.append(answer.split('"seconds"')[0])
    print(f"call {n}: {time.perf_counter() - start:.2f} s in total\n  {answer}")
print("same answer every time:", len(set(answers)) == 1)
