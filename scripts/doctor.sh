#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
exec "${PYTHON:-python3}" -B "$ROOT_DIR/scripts/stack_doctor.py" "$@"
