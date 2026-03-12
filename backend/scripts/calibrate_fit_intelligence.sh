#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/venv/bin/python}"
ENV_FILE="$ROOT_DIR/../.env"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

DATASET_ROOT="${1:-$ROOT_DIR/data/DeepFashion2/deepfashion2_original_images}"
SPLIT="${2:-validation}"
CATEGORIES="${3:-pants,shorts}"
LIMIT="${4:-400}"

OUT_PATH="$ROOT_DIR/data/eval/deepfashion2_eval_${SPLIT}_$(echo "$CATEGORIES" | tr ',' '_').json"
CAL_PATH="$ROOT_DIR/data/deepfashion2_reliability_calibration.json"

"$PYTHON_BIN" "$ROOT_DIR/evaluate_deepfashion2.py" \
  --dataset-root "$DATASET_ROOT" \
  --split "$SPLIT" \
  --categories "$CATEGORIES" \
  --limit "$LIMIT" \
  --device "${DEEPFASHION2_HRNET_DEVICE:-mps}" \
  --out "$OUT_PATH" \
  --calibration-out "$CAL_PATH"

echo "Evaluation report: $OUT_PATH"
echo "Calibration file: $CAL_PATH"
