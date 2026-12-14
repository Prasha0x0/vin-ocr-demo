#!/usr/bin/env bash
# Smoke test of the candidate image in the Runtime Interface Emulator with Lambda's limits for one
# MemorySize, no network (models baked in): one cold start, then every photo of a folder once.
# Prints, per call, status, text, handler time, maxrss, and the init line. Not a scoreboard run
# (tools/standin_bench.py makes those). Timed: holds the timing lock.
#   extract/vin/lambda/rie_smoke.sh <image> <MemorySize> <photo folder (bench-sized photos)>
set -euo pipefail
IMG=${1:?image}; M=${2:?MemorySize}; DIR=$(cd "${3:?photo folder}" && pwd)
LOCK=${LOCK:-/tmp/vin-timing.lock}
CPUS=$(awk -v m="$M" 'BEGIN{printf "%.4f", m/1769}'); VIS=$(( (M + 1768) / 1769 ))
EV=$(mktemp -d)
for f in "$DIR"/*; do printf '{"body_b64": "%s"}' "$(base64 -w0 "$f")" > "$EV/$(basename "$f").json"; done
run() {
  local name=cand-smoke-$$
  docker run -d --name "$name" --network none --memory "${M}m" --memory-swap "${M}m" --cpus "$CPUS" \
    --cpuset-cpus "0-$((VIS - 1))" -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE="$M" -v "$EV:/ev:ro" "$IMG" > /dev/null
  sleep 1
  for e in "$EV"/*.json; do
    local t0 t1 out
    t0=$(date +%s%N)
    out=$(docker exec "$name" curl -s -XPOST localhost:8080/2015-03-31/functions/function/invocations -d @"/ev/$(basename "$e")" || echo '{}')
    t1=$(date +%s%N)
    echo "$(basename "$e" .json) client_ms=$(( (t1 - t0) / 1000000 )) $(echo "$out" | grep -o '"status": *"[a-z]*"\|"text": *"[^"]*"\|"maxrss_mb": *[0-9]*\|"init_s": *[0-9.]*' | head -4 | tr '\n' ' ')"
  done
  docker logs "$name" 2>&1 | grep -E "INIT REPORT|^REPORT|Max Memory|error|Error" | head -40
  docker inspect -f 'OOMKilled={{.State.OOMKilled}} exit={{.State.ExitCode}}' "$name"
  docker rm -f "$name" > /dev/null
}
if [ "$LOCK" = none ]; then  # functional check only (not timed), e.g. on the control host
  IMG=$IMG M=$M CPUS=$CPUS VIS=$VIS EV=$EV run
else
  flock "$LOCK" bash -c "$(declare -f run); IMG='$IMG' M='$M' CPUS='$CPUS' VIS='$VIS' EV='$EV' run"
fi
rm -rf "$EV"
