#!/usr/bin/env bash
# Create .venv in the repo root (Python 3.12, all five engines from requirements.txt), then run a
# smoke test on generated photos. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv --seed -p 3.12 .venv
  elif command -v python3.12 >/dev/null 2>&1; then
    python3.12 -m venv .venv
  else
    echo "Need Python 3.12: install uv (https://docs.astral.sh/uv/) or python3.12." >&2
    exit 1
  fi
fi
PY=.venv/bin/python
# uv installs into .venv without touching system or user installs; pip only as a fallback.
if command -v uv >/dev/null 2>&1; then
  PIP=(uv pip install --python "$PY"); REINSTALL=--reinstall; STRATEGY=(--index-strategy unsafe-best-match)
else
  "$PY" -m pip install --upgrade pip
  PIP=("$PY" -m pip install); REINSTALL=--force-reinstall; STRATEGY=()
fi
# PyPI's Linux torch wheel is the CUDA build (several GB); without an NVIDIA GPU use the CPU build.
EXTRA=()
if [ "$(uname -s)" = "Linux" ] && ! command -v nvidia-smi >/dev/null 2>&1; then
  EXTRA=(--extra-index-url https://download.pytorch.org/whl/cpu "${STRATEGY[@]}")
fi
"${PIP[@]}" -r requirements.txt "${EXTRA[@]}"
"${PIP[@]}" $REINSTALL --no-deps opencv-contrib-python==4.10.0.84

if ! command -v tesseract >/dev/null 2>&1; then
  echo "Note: the Tesseract program is not installed (needed only for the tesseract engine):"
  echo "      sudo apt-get install -y tesseract-ocr"
fi

echo "== smoke test"
"$PY" tools/make_test_photos.py data/synthetic
"$PY" tools/ocr_bench_csv.py data/synthetic --engine rapid --truth data/synthetic/labels.csv --out data/synthetic/out
"$PY" lambda/test_handler.py
"$PY" tools/config.py
echo "Setup done. Use $PY for every tool."
