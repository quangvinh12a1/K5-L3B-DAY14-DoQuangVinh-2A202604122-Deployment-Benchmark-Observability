# Mission Answers — Day 14: Deployment, Benchmark & Observability

**Họ tên:** Đỗ Quang Vinh · **MSSV:** 2A202604122 · **Lớp:** L3B
**Máy làm bài:** Windows 11, Python 3.12 (không có Docker Desktop / WSL2 tại thời điểm làm bài — xem mục "Phần chưa làm được").

Output thật của các lệnh ở Part 1, 4, 5 nằm trong [`evidence_part1_5.txt`](evidence_part1_5.txt) (tạo bằng `bash collect_part1_5_evidence.sh`). Cổng 8000 trên máy đang bị một dự án khác chiếm nên các app mẫu được chạy ở cổng **8010** bằng `uvicorn app:app --port 8010`.

---

## Part 1 — Localhost vs Production

### Exercise 1.1 — Anti-pattern trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secret** (dòng 17): `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` — lộ ngay khi push lên Git, đổi key phải sửa code và deploy lại.
2. **Log ra secret** (dòng 34): `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` — key nằm trong log, ai đọc log cũng thấy.
3. **`DEBUG = True` cố định, không có config management** (dòng 21) — không đổi được theo môi trường.
4. **`print()` thay vì logging có cấu trúc** (dòng 33, 38) — không có level, timestamp, không lọc/tìm được trên hệ thống log.
5. **Không có health check** (dòng 42) — platform không biết khi nào cần restart (bằng chứng: `GET /health -> 404`).
6. **Host/port cứng** (dòng 51–52): `host="localhost", port=8000` — trong container không nhận kết nối từ ngoài, không đọc `PORT` do Railway/Render cấp.
7. **`reload=True`** (dòng 53) — chế độ dev, tốn tài nguyên và không ổn định khi chạy thật; không xử lý SIGTERM.

### Exercise 1.2 — Chạy bản develop

```
$ curl -s -X POST "http://localhost:8010/ask?question=Hello"
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
$ curl -s -o /dev/null -w "GET /health -> %{http_code}\n" http://localhost:8010/health
GET /health -> 404
```

Chạy được, nhưng chưa production-ready: không có health check, secret trong code, port cứng.

### Exercise 1.3 — So sánh develop / production

| Feature | Basic | Advanced | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode trong code | Biến môi trường (`config.py`, `.env`) | Cùng một code chạy được ở dev/staging/prod; secret không nằm trong Git |
| Health check | Không có (404) | `GET /health` + `GET /ready` (`{"ready":true}`) | Platform restart khi chết, load balancer chỉ gửi traffic khi sẵn sàng |
| Logging | `print()`, in cả secret | Logging có cấu trúc, không in secret | Tìm/lọc được, nối được với trace, không lộ thông tin nhạy cảm |
| Shutdown | Đột ngột | Graceful (xử lý SIGTERM, chờ request đang chạy) | Không cắt ngang request của người dùng khi deploy/scale |
| Host / port | `localhost:8000` cứng | `0.0.0.0` + `PORT` từ env | Container nhận được kết nối, chạy được trên Railway/Render |

---

## Part 2 — Docker

### Exercise 2.1 — Dockerfile cơ bản (`02-docker/develop/Dockerfile`)

1. **Base image:** `python:3.11` — image nền chứa OS + Python đầy đủ (bản full, nặng).
2. **Working directory:** `WORKDIR /app` — thư mục làm việc trong container; các lệnh `COPY`, `RUN`, `CMD` sau đó chạy tương đối với nó.
3. **Vì sao `COPY requirements.txt` trước:** Docker cache theo layer; dependencies ít đổi nên đặt trước `COPY` code, sửa code không làm cài lại toàn bộ thư viện.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, bị ghi đè khi `docker run <image> <lệnh khác>`; `ENTRYPOINT` là chương trình cố định, tham số `docker run` được nối vào sau. Hay dùng ENTRYPOINT cho binary, CMD cho tham số mặc định.

### Exercise 2.2–2.4

- **Chưa chạy được:** máy làm bài chưa có Docker Desktop, nên chưa có số MB đo bằng `docker images`, chưa gọi được container và stack Nginx. Không ghi số ước lượng.
- Đọc `02-docker/production/Dockerfile`: multi-stage (`builder` → `runtime`, cùng `python:3.11-slim`), chạy bằng `USER appuser`, có `HEALTHCHECK`. Stage runtime chỉ copy package đã cài, không mang theo compiler/cache nên nhỏ hơn bản develop (`python:3.11` full).
- Sơ đồ stack 2.4 (`02-docker/production/docker-compose.yml`): `client → nginx (reverse proxy, cổng public) → agent` ; `agent → redis` (cache/session) và `agent → qdrant` (vector DB); mạng `internal` nối các service.

---

## Part 3 — Cloud Deployment

- **Nền tảng chính:** chưa deploy — cần tài khoản Railway hoặc Render của người làm bài (đăng nhập CLI / kết nối GitHub). Config đã viết sẵn trong `06-lab-complete/railway.toml` và `06-lab-complete/render.yaml`. URL sẽ ghi vào [`DEPLOYMENT.md`](DEPLOYMENT.md) khi deploy.
- **So sánh `railway.toml` với `render.yaml`:**
  - `railway.toml` chỉ mô tả **một service**: `[build] builder = "DOCKERFILE"` + `[deploy] healthcheckPath`, restart policy. Biến môi trường và Redis đặt ngoài file (dashboard / `railway variables set`), Redis là một service riêng tạo trên dashboard rồi tham chiếu `${{Redis.REDIS_URL}}`.
  - `render.yaml` là **Blueprint cho cả hạ tầng**: khai báo web service (`runtime: docker`, `healthCheckPath`) **và** Redis (`type: keyvalue`) trong cùng file, nối bằng `fromService ... connectionString`; secret khai bằng `generateValue: true` / `sync: false` thay vì ghi giá trị.
  - Vì sao khác: Railway thiên về "config-as-code cho build/deploy của một service", phần còn lại cấu hình trên dashboard; Render coi file là nguồn sự thật cho toàn bộ stack để tạo lại được bằng một lần "New Blueprint".
- **Exercise 3.3 — pipeline Cloud Run** (`cloudbuild.yaml`, `service.yaml`): (1) Cloud Build chạy bước `test` trong `python:3.11-slim`; (2) `docker build` image, tag `$COMMIT_SHA` và `latest`, dùng `--cache-from` để tái dùng layer; (3) `docker push` lên `gcr.io/$PROJECT_ID/ai-agent`; (4) `gcloud run deploy` image mới. `service.yaml` đặt `minScale 1` (tránh cold start), `maxScale 10`, `containerConcurrency 80`, giới hạn CPU/RAM (1 CPU / 512Mi), secret lấy qua `secretKeyRef` thay vì ghi trong file.

---

## Part 4 — API Security

### Exercise 4.1 — API key (`04-api-gateway/develop`)

- Key được kiểm trong dependency `verify_api_key` (đọc header `X-API-Key` bằng `APIKeyHeader`), gắn vào `/ask` bằng `Depends(verify_api_key)`.
- Thiếu key → **401**, sai key → **403** (bản mẫu tách hai mã; bản Part 6 của tôi trả 401 cho cả hai theo yêu cầu chấm).
- Rotate key: key đọc từ biến `AGENT_API_KEY`, nên đổi biến trên nền tảng rồi restart/redeploy; muốn không gián đoạn thì cho phép tạm hai key (cũ + mới) trong thời gian chuyển.

```
$ curl -s -i -X POST http://localhost:8010/ask -H "Content-Type: application/json" -d "{\"question\":\"Hello\"}" | head -1
HTTP/1.1 401 Unauthorized
$ curl -s -i -X POST http://localhost:8010/ask -H "X-API-Key: wrong" ... | head -1
HTTP/1.1 403 Forbidden
$ curl -s -i -X POST http://localhost:8010/ask -H "X-API-Key: secret-key-123" ... | head -1
HTTP/1.1 200 OK
```

### Exercise 4.2 — JWT (`04-api-gateway/production`)

Lấy token ở `POST /auth/token` với `student` / `demo123` (token 168 ký tự, đã che). Gọi `/ask` không có `Authorization: Bearer` → `HTTP/1.1 401 Unauthorized`; có token → 200. JWT là token có chữ ký, chứa user và thời điểm hết hạn; server kiểm chữ ký nên không cần tra DB mỗi request.

### Exercise 4.3 — Rate limiting

- Thuật toán: **sliding window log** — mỗi user một `deque` timestamp, bỏ timestamp cũ hơn 60 s, đủ `max_requests` thì chặn (`rate_limiter.py` dòng 36–45).
- Giới hạn: **10 request / 60 giây** cho tài khoản `student`.
- Bypass cho admin: tạo limiter riêng với giới hạn cao hơn cho role admin (role đọc từ claim trong JWT), hoặc bỏ qua kiểm tra khi role = admin.

```
request 1 -> HTTP 200   …   request 10 -> HTTP 200
request 11 -> HTTP 429
request 12 -> HTTP 429
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
```

### Exercise 4.4 — Cost guard

Bản mẫu (`cost_guard.py`) cộng chi phí theo token cho từng user trong ngày, chặn bằng **402** khi vượt `daily_budget_usd` ($1/user/ngày) hoặc ngân sách toàn hệ thống ($10/ngày), có cảnh báo khi gần hết. Bản mẫu lưu trong RAM; bản Part 6 của tôi (`06-lab-complete/app/cost_guard.py`) lưu trong **Redis**: `check_budget()` đọc `cost:day:<YYYY-MM-DD>` và `cost:month:<YYYY-MM>` trước khi gọi LLM, `record_cost()` cộng bằng `INCRBYFLOAT` sau khi gọi, key tự hết hạn (2 ngày / 32 ngày) nên reset theo ngày/tháng. Rate limit bảo vệ **tốc độ** (chống spam, quá tải), cost guard bảo vệ **tiền** (một client gửi chậm nhưng câu dài vẫn có thể đốt ngân sách) — cần cả hai.

---

## Part 5 — Scaling & Reliability

- **5.1 Health / readiness:** `/health` (liveness) chỉ trả lời "process còn sống" — fail thì platform restart. `/ready` (readiness) trả lời "có nhận traffic được không" (phụ thuộc như Redis đã kết nối) — fail thì load balancer ngừng gửi traffic nhưng **không** restart. Bằng chứng bản develop: `/health` trả `{"status":"degraded", ... "memory":{"used_percent":97.6}}` (RAM máy làm bài đang cao) và `/ready` → `HTTP/1.1 200 OK`.
- **5.2 Graceful shutdown:** khi nhận SIGTERM, ngừng nhận request mới, chờ request đang chạy xong rồi thoát với exit code 0. Nếu tự đăng ký handler SIGTERM thì phải gọi lại handler cũ của uvicorn, không thì process không bao giờ tắt. Part 6 của tôi không thay handler của uvicorn, chỉ dùng lifespan để đánh dấu "draining" và chờ request đang chạy về 0.
- **5.3 Stateless:** state trong RAM hỏng khi chạy nhiều instance vì mỗi instance có bộ nhớ riêng: request 1 của user vào instance A, request 2 vào instance B thì mất session. Bản production lưu session / history trong Redis nên instance nào cũng đọc được.
- **5.4–5.5 (Nginx + 3 instance, `test_stateless.py`):** **chưa chạy được** vì máy chưa có Docker. Theo code, Nginx round-robin 3 instance; `test_stateless.py` gửi 5 câu cùng một session rồi đọc history — kỳ vọng thấy các câu trả lời đến từ nhiều `instance_id` khác nhau mà history vẫn đủ 5 lượt, vì history nằm trong Redis.

---

## Part 6 — Final Project: output `check_production_ready.py`

Chạy trong `06-lab-complete/` bằng `python check_production_ready.py --skip-docker` (máy chưa có Docker nên không chạy được chế độ đầy đủ):

```
  📋 Checklist Deliverable
     ⚠️  Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ⚠️  Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ⚠️  Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 9/12 tiêu chí đạt · 37/37 checks passed
  ⚠️  Chưa kiểm tra được: Dockerfile (multi-stage, < 500 MB), Rate limiting, Graceful shutdown
```

Ba mục ⚠️ **không phải lỗi** mà là chưa kiểm được trên máy này: build/đo image cần Docker; kiểm "state rate limit còn sau restart" cần Redis (Docker hoặc `redis-server`); kiểm SIGTERM cần Linux/WSL2. Mọi check đã chạy được đều đạt (37/37). Chưa đạt `PASS 12/12` cho tới khi chạy lại trên máy có Docker.

---

## Phần chưa làm được (trung thực)

| Phần | Lý do | Cần gì |
|---|---|---|
| Part 2.2–2.4, 5.4–5.5, đo image, `PASS 12/12` | Máy không có Docker Desktop / WSL2 | Cài WSL2 + Docker Desktop, chạy lại `check_production_ready.py` |
| Part 3 / CP6 deploy, `DEPLOYMENT.md`, ảnh `screenshots/` | Cần tài khoản Railway hoặc Render của người làm bài | Đăng nhập, deploy `06-lab-complete/`, đặt `AGENT_API_KEY` + Redis trên nền tảng |
| Part 7 Bước 2 (Grafana, Jaeger, alerts, Locust scale) | Cần Docker | Chạy stack `-p k5-day14-observability` theo CP8 |

---

## AI log

| Việc | Công cụ | Ghi chú |
|---|---|---|
| Đọc đề, viết code Part 6 (`app/*.py`, Dockerfile, compose, deploy config) | Claude Code (Claude Opus 5.5) | Kiểm bằng `check_production_ready.py --static-only` rồi `--skip-docker` (37/37 checks đạt) |
| Script chạy Part 7 Bước 1 (`develop/run_part7_local.sh`), sửa `KNOWLEDGE_BASE` | Claude Code | Số trong `BENCHMARK_REPORT.md` lấy thẳng từ `reports/*.json` |
| Thu bằng chứng Part 1/4/5 (`collect_part1_5_evidence.sh`), soạn câu trả lời | Claude Code | AI ban đầu tắt nhầm tiến trình bọc ngoài nên server mẫu còn chạy; phát hiện qua `netstat` và chỉ tắt đúng tiến trình của lab. Lần chạy đầu ghi report bằng cp1252 trên Windows làm `eval_v1.json` rỗng; chạy lại với `PYTHONUTF8=1` |
