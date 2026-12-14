#!/usr/bin/env bash
# Chạy các ví dụ Part 1, 4, 5 (bản Python, không cần Docker) và ghi output vào evidence_part1_5.txt.
# Chạy từ gốc repo: bash collect_part1_5_evidence.sh   (biến PY trỏ tới python có fastapi/uvicorn/pyjwt)
set -u
ROOT=$(pwd)
PY="${PY:-$ROOT/06-lab-complete/.venv/Scripts/python}"
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
OUT="$ROOT/evidence_part1_5.txt"
: > "$OUT"

# Cổng 8000 trên máy làm bài đang bị dự án khác chiếm, nên chạy app của lab ở cổng riêng.
PORT_LAB="${PORT_LAB:-8010}"
up() { for _ in $(seq 1 80); do curl -s -o /dev/null "http://localhost:$PORT_LAB/health" && return 0; sleep 0.25; done; }
start() {
  local dir="$1"; shift
  pushd "$dir" > /dev/null
  env "$@" PORT="$PORT_LAB" "$PY" -m uvicorn app:app --host 127.0.0.1 --port "$PORT_LAB" > "$ROOT/.evidence_server.log" 2>&1 &
  popd > /dev/null
  up; sleep 0.5
}
stop() {  # chỉ tắt tiến trình đang giữ cổng của lab
  powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort $PORT_LAB -State Listen -EA SilentlyContinue | ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force }" 2>/dev/null
  sleep 1
}
run() { echo "\$ $1" >> "$OUT"; eval "$1" >> "$OUT" 2>&1; echo >> "$OUT"; }
section() { printf '\n## %s\n\n' "$1" >> "$OUT"; }

section "Part 1 — develop (question qua query)"
start 01-localhost-vs-production/develop
run 'curl -s -i -X POST "http://localhost:$PORT_LAB/ask?question=Hello" | head -1'
run 'curl -s -X POST "http://localhost:$PORT_LAB/ask?question=Hello"'
run 'curl -s -o /dev/null -w "GET /health -> %{http_code}\n" http://localhost:$PORT_LAB/health'
stop

section "Part 1 — production"
[ -f 01-localhost-vs-production/production/.env ] || cp 01-localhost-vs-production/production/.env.example 01-localhost-vs-production/production/.env
start 01-localhost-vs-production/production
run 'curl -s http://localhost:$PORT_LAB/health'
run 'curl -s http://localhost:$PORT_LAB/ready'
run 'curl -s -X POST http://localhost:$PORT_LAB/ask -H "Content-Type: application/json" -d "{\"question\":\"Hello\"}"'
echo "(3 dòng log đầu của server)" >> "$OUT"; head -3 "$ROOT/.evidence_server.log" >> "$OUT"
stop

section "Part 4 — develop (API key)"
start 04-api-gateway/develop AGENT_API_KEY=secret-key-123
run 'curl -s -i -X POST http://localhost:$PORT_LAB/ask -H "Content-Type: application/json" -d "{\"question\":\"Hello\"}" | head -1'
run 'curl -s -i -X POST http://localhost:$PORT_LAB/ask -H "X-API-Key: wrong" -H "Content-Type: application/json" -d "{\"question\":\"Hello\"}" | head -1'
run 'curl -s -i -X POST http://localhost:$PORT_LAB/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d "{\"question\":\"Hello\"}" | head -1'
stop

section "Part 4 — production (JWT, rate limit, cost guard)"
start 04-api-gateway/production
TOKEN=$(curl -s -X POST http://localhost:$PORT_LAB/auth/token -H "Content-Type: application/json" \
  -d '{"username":"student","password":"demo123"}' | "$PY" -c "import sys,json; print(json.load(sys.stdin).get('access_token',''))")
echo "POST /auth/token (student/demo123) -> token dài ${#TOKEN} ký tự (đã che)" >> "$OUT"
run 'curl -s -i -X POST http://localhost:$PORT_LAB/ask -H "Content-Type: application/json" -d "{\"question\":\"Explain JWT\"}" | head -1'
for i in $(seq 1 12); do
  code=$(curl -s -o "$ROOT/.body.json" -w "%{http_code}" -X POST http://localhost:$PORT_LAB/ask -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" -d "{\"question\":\"Test $i\"}")
  echo "request $i -> HTTP $code" >> "$OUT"
done
echo "(body của request cuối)" >> "$OUT"; cat "$ROOT/.body.json" >> "$OUT" 2>/dev/null; rm -f "$ROOT/.body.json"; echo >> "$OUT"
stop

section "Part 5 — develop (health / ready)"
start 05-scaling-reliability/develop
run 'curl -s http://localhost:$PORT_LAB/health'
run 'curl -s -i http://localhost:$PORT_LAB/ready | head -1'
stop
rm -f "$ROOT/.evidence_server.log"
echo "done -> $OUT"
