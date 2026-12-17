#!/usr/bin/env bash
# Local, zero-cost benchmark on a Mac with Ollama and measured Apple Silicon power.
#   bash scripts/mac_benchmark.sh            # suggested models for this Mac, all 200 tasks
#   MODELS="qwen3:1.7b llama3.2:3b" TASKS=benchmarks/tasks.jsonl bash scripts/mac_benchmark.sh
# Needs: Ollama (https://ollama.com, free), Python 3.10+, and macmon for sudo-less power
# readings (brew install macmon). Keep the Mac plugged in, lid open, other apps closed.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=benchmarks/mac
mkdir -p "$OUT"
command -v ollama >/dev/null || { echo "Ollama is not installed: brew install ollama  (or download from ollama.com)"; exit 1; }
curl -s http://localhost:11434/api/version >/dev/null || { (ollama serve >/tmp/ollama.log 2>&1 &); sleep 3; }
command -v macmon >/dev/null || echo "macmon not found: power will only be measured if sudo works for powermetrics (brew install macmon)"
python3 -m pip install -q codecarbon==3.3.3 >/dev/null 2>&1 || true
python3 scripts/hardware_profile.py > "$OUT/hardware.json"
cat "$OUT/hardware.json"
if [ -z "${MODELS:-}" ]; then
  MODELS=$(python3 -c "import json;print(' '.join(m['tag'] for m in json.load(open('$OUT/hardware.json'))['suggested_models']))")
fi
echo "Models: $MODELS"
for m in $MODELS; do ollama pull "$m"; done
TASKS=${TASKS:-benchmarks/tasks_200.jsonl}
# caffeinate keeps the Mac awake for the whole run
caffeinate -i python3 benchmarks/run_benchmark.py --backend ollama --models $MODELS --trials ${TRIALS:-1} --temperature 0 \
  --tasks "$TASKS" --checkpoint "$OUT/rows.jsonl" --out "$OUT/results_mac.json" --power --baseline-s ${BASELINE_S:-60} \
  --hardware "$OUT/hardware.json"
echo "Done. Results: $OUT/results_mac.json"
