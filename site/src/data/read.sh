#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
docker run --rm -v "$PWD:/w:ro" --entrypoint /var/runtime/bootstrap ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350 --batch /w/plate.jpg
