#!/usr/bin/env bash
# Part 7 Bước 1 (Exercise 7.1–7.3) chạy local: dựng v1 (8001), v2 (8002), load test, MOCK_SLOW_RATE, eval.
# Chạy trong thư mục develop/:  bash run_part7_local.sh [fixed]
#   không tham số: load test + eval_v1 + eval_v2
#   fixed        : chỉ chạy eval cuối (sau khi sửa KNOWLEDGE_BASE) -> reports/eval_v2_fixed.json
set -u
PY="${PY:-python}"
[ -x .venv/Scripts/python ] && PY=.venv/Scripts/python
[ -x .venv/bin/python ] && PY=.venv/bin/python
mkdir -p reports logs
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1

start() {  # start <version> <port> [MOCK_SLOW_RATE]
  AGENT_VERSION="$1" PORT="$2" MOCK_SLOW_RATE="${3:-0.03}" "$PY" app.py > "logs/agent_$1_$2_${3:-default}.log" 2>&1 &
  echo $!
  for _ in $(seq 1 50); do curl -sf "http://localhost:$2/health" >/dev/null && return 0; sleep 0.2; done
}
stop() { kill "$1" 2>/dev/null; wait "$1" 2>/dev/null; }

if [ "${1:-}" = "fixed" ]; then
  V2=$(start v2 8002 | head -1)
  "$PY" eval/run_eval.py --url http://localhost:8002 --min-accuracy 1.0 --baseline reports/eval_v2.json \
    --out reports/eval_v2_fixed.json; echo "exit=$?"
  stop "$V2"; exit 0
fi

V1=$(start v1 8001 | head -1)
V2=$(start v2 8002 | head -1)
for c in 1 10 50 100; do
  "$PY" load_test.py --url http://localhost:8002 --requests 300 --concurrency "$c" --out "reports/load_v2_c${c}.json"
  echo "load c=$c exit=$?"
done
"$PY" eval/run_eval.py --url http://localhost:8001 --out reports/eval_v1.json; echo "eval v1 exit=$?"
"$PY" eval/run_eval.py --url http://localhost:8002 --out reports/eval_v2.json --baseline reports/eval_v1.json; echo "eval v2 exit=$?"
stop "$V1"; stop "$V2"

for rate in 0 0.03 0.1; do
  V2=$(start v2 8002 "$rate" | head -1)
  "$PY" load_test.py --url http://localhost:8002 --requests 300 --concurrency 20 --out "reports/load_v2_slow_${rate}.json"
  echo "slow=$rate exit=$?"
  stop "$V2"
done
