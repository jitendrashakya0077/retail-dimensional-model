#!/usr/bin/env bash
# One command to see the whole thing work.
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install --quiet -r requirements.txt
export DBT_PROFILES_DIR="$PWD"
python scripts/run_demo.py
