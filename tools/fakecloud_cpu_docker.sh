#!/bin/sh
# Container CLI wrapper for fakecloud (set FAKECLOUD_CONTAINER_CLI to this file's path): gives every
# Lambda container that fakecloud creates Lambda's CPU share FROM ITS START, which fakecloud itself
# doesn't set (docs/BENCHMARK.md):
#   --cpus MemorySize/1769 and --cpuset-cpus 0..ceil(MemorySize/1769)-1
# MemorySize comes from the container's AWS_LAMBDA_FUNCTION_MEMORY_SIZE variable when fakecloud passes
# it, else from its --memory limit minus the /tmp size (FAKECLOUD_TMP_MB, default 512; fakecloud
# adds /tmp to the limit). Commands other than create/run, and containers without --memory, pass
# through unchanged. Every limit applied is appended to $FAKECLOUD_CPU_LOG when that is set.
# Two optional function environment variables (set in the function's Environment; fakecloud passes
# them to the container) change the rule for that function only:
#   STANDIN_CPUSET=4-5        use these cores instead of 0..n-1 (same count), so several functions
#                             can run side by side on disjoint cores (tools/standin_bench.py --cpuset)
#   STANDIN_EXACT_MEMORY=1    set the container's memory limit to exactly MemorySize (no /tmp
#                             allowance, no swap), so running out of memory fails as on Lambda
# Note: any other container fakecloud starts with --memory (RDS, ECS) gets the same rule.
REAL=${REAL_DOCKER:-docker}
if [ "$1" = create ] || [ "$1" = run ]; then
  mem=""; lambda_mem=""; has_cpus=""; prev=""; cpuset=""; exact=""
  for a in "$@"; do
    [ "$prev" = "--memory" ] && mem=$a
    case "$a" in
      --memory=*) mem=${a#--memory=} ;;
      AWS_LAMBDA_FUNCTION_MEMORY_SIZE=*) lambda_mem=${a#*=} ;;
      STANDIN_CPUSET=*) cpuset=${a#*=} ;;
      STANDIN_EXACT_MEMORY=1) exact=1 ;;
      --cpus|--cpus=*|--cpuset-cpus|--cpuset-cpus=*) has_cpus=1 ;;
    esac
    prev=$a
  done
  if [ -n "$mem" ] && [ -z "$has_cpus" ]; then
    if [ -z "$lambda_mem" ]; then
      case "$mem" in
        *m|*M) lambda_mem=$(( ${mem%[mM]} - ${FAKECLOUD_TMP_MB:-512} )) ;;
        *g|*G) lambda_mem=$(( ${mem%[gG]} * 1024 - ${FAKECLOUD_TMP_MB:-512} )) ;;
        *) lambda_mem=$(( mem / 1048576 - ${FAKECLOUD_TMP_MB:-512} )) ;;
      esac
    fi
    [ "$lambda_mem" -lt 128 ] && lambda_mem=128
    cpus=$(awk -v m="$lambda_mem" 'BEGIN { printf "%.3f", m / 1769 }')
    visible=$(( (lambda_mem + 1768) / 1769 ))
    [ -n "$cpuset" ] || cpuset="0-$((visible - 1))"
    cmd=$1; shift
    if [ -n "$exact" ]; then  # rewrite --memory / --memory-swap to exactly MemorySize
      count=$#; prev=""
      for a in "$@"; do
        b=$a
        case "$prev" in --memory|--memory-swap) b="${lambda_mem}m" ;; esac
        case "$a" in
          --memory=*) b="--memory=${lambda_mem}m" ;;
          --memory-swap=*) b="--memory-swap=${lambda_mem}m" ;;
        esac
        set -- "$@" "$b"
        prev=$a
      done
      shift "$count"
    fi
    [ -n "$FAKECLOUD_CPU_LOG" ] && echo "$(date -u +%FT%TZ) MemorySize=$lambda_mem cpus=$cpus cpuset=$cpuset exact_memory=${exact:-0}" >> "$FAKECLOUD_CPU_LOG"
    exec "$REAL" "$cmd" --cpus "$cpus" --cpuset-cpus "$cpuset" "$@"
  fi
fi
exec "$REAL" "$@"
