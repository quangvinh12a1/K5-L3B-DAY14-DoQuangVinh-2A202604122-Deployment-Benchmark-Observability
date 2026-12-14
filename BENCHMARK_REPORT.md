# Benchmark & Observability Report — Day 14

> Mọi con số lấy từ file trong `reports/` (JSON của `load_test.py` và `eval/run_eval.py`). Phần 4–5 (stack Docker) chưa làm được, ghi rõ bên dưới.

**Họ tên:** Đỗ Quang Vinh (2A202604122)
**Ngày chạy:** 2026-12-14
**Môi trường:** Windows 11, Python 3.12, chạy local không Docker (agent `develop/app.py` 1 process, mock LLM); script chạy lại được: `06-lab-complete/benchmark-observability/develop/run_part7_local.sh`

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Mock LLM trả trong ~200 ms (p50 ≈ 190–200 ms); 500 ms chừa chỗ cho retrieval + mạng mà người dùng chat vẫn thấy nhanh. Đặt theo p95 vì average che mất tail (mục 2.2) |
| Error rate `/ask` | < 2 % | Mock có lỗi 503 ngẫu nhiên (~0,3–1,3% trong các lần chạy); 2% là ngân sách lỗi chấp nhận được cho pilot, vượt thì phải xem lại |
| Accuracy trên golden dataset | ≥ 85 % (gate CI), mục tiêu 100% trước khi deploy | v1 chỉ 4,3%, v2 91,3%; 85% chặn được bản tệ như v1 mà không chặn vì 1–2 câu dao động; bản cuối đạt 100% |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2, 300 request mỗi mức)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 3.94 | 199.7 | 243.4 | 1721.5 | 0.33% | PASS |
| 10 | 36.87 | 195.4 | 417.3 | 1674.8 | 1.00% | PASS |
| 50 | 102.5 | 203.2 | 539.4 | 1718.1 | 1.33% | FAIL (p95) |
| 100 | 48.28 | 622.5 | 3990.3 | 4450.0 | 1.33% | FAIL (p95) |

(nguồn: `reports/load_v2_c1.json` … `load_v2_c100.json`)

**Nhận xét:** RPS tăng gần tuyến tính từ 1 → 10 (3,9 → 36,9) vì mỗi request chủ yếu là chờ I/O (mock sleep ~200 ms) và agent async xử lý song song được. Từ 10 → 50 chỉ còn tăng 2,8 lần (102,5 RPS) và p95 vượt SLO; ở 100 RPS **giảm** còn 48,3 trong khi p50 lên 622 ms và p95 gần 4 s: một process trên máy Windows đã bão hoà (hàng đợi event loop / CPU), request phải xếp hàng nên latency tăng thay vì throughput. Muốn tăng tiếp phải scale ngang (nhiều worker / instance).

### 2.2 Tail latency (concurrency 20, 300 request)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 205.8 | 424.2 | 498.3 |
| 0.03 (mặc định) | 254.7 | 466.5 | 1709.5 |
| 0.1 | 379.0 | 1702.1 | 1937.3 |

(nguồn: `reports/load_v2_slow_0.json`, `load_v2_slow_0.03.json`, `load_v2_slow_0.1.json`)

**Nhận xét:** p99 nhạy nhất: chỉ 3% request chậm đã đẩy p99 từ 498 lên 1.710 ms (×3,4) trong khi avg chỉ tăng 24%; ở 10% request chậm thì đến lượt p95 nhảy lên 1.702 ms. SLO không nên đặt theo average vì 1–3% người dùng chờ gần 2 giây vẫn bị average "pha loãng" thành ~250 ms; p95/p99 cho thấy trải nghiệm của nhóm người dùng tệ nhất.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`, 23 câu)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100% (23/23) |
| Avg tokens / câu | 56.4 | 109.0 | 117.1 |
| Tổng cost (USD) | 0.000395 | 0.00076 | 0.00082 |
| Cost / câu đúng (USD) | 0.00039495 | 0.00003619 | 0.00003566 |
| Quality gate | FAIL (accuracy < 80%) | PASS (≥ 80%, 0 regression so với v1) | PASS (≥ 100%, 0 regression so với v2) |

(nguồn: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`)

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| security-02 ("JWT khác gì API key trong xác thực?") | `token`, `hết hạn`, `chữ ký` | Thêm entry `KNOWLEDGE_BASE` với từ khoá `jwt`, `api key`, `xác thực`: JWT là token có chữ ký, có thời điểm hết hạn; API key là chuỗi bí mật cố định |
| scaling-03 ("Kubernetes HPA scale dựa trên những chỉ số nào?") | `cpu`, `memory`, `custom metrics` | Thêm entry với từ khoá `hpa`, `kubernetes`, `autoscal`: HPA scale theo CPU, memory và custom metrics |

Sửa ở cả `develop/utils/mock_llm.py` và `production/utils/mock_llm.py`; eval cuối chạy với `--baseline reports/eval_v2.json` không có câu nào regression.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:** v2 tốn gấp ~2 lần token mỗi câu (109 so với 56) và tổng cost gấp ~2 lần vì đưa context retrieval vào prompt, nhưng cost **trên mỗi câu đúng** rẻ hơn ~11 lần (0,000036 so với 0,000395 USD) vì v1 gần như luôn sai. So hai phiên bản phải dùng "cost / câu đúng": nhìn "cost / câu" sẽ chọn nhầm v1. Về latency, p95 của eval v2 dao động (1.728 ms ở lần đầu do request chậm ngẫu nhiên, 246 ms ở lần sau), nên latency phải đo bằng load test nhiều request chứ không bằng 23 câu eval.

**Quality gate trong CI (Exercise 7.3):** job [`.github/workflows/eval-gate.yml`](.github/workflows/eval-gate.yml) dựng agent v2 rồi chạy `python eval/run_eval.py --min-accuracy 0.85 --baseline reports/eval_v2.json`. `run_eval.py` thoát với **exit code 1** khi accuracy dưới ngưỡng hoặc có regression, làm step fail; đặt job này là *required status check* trong branch protection thì PR không merge được.

---

## 4. Observability stack (production)

**Chưa làm được:** máy làm bài không có Docker Desktop / WSL2, nên chưa bật được stack Prometheus + Grafana + Jaeger + Locust (`docker compose -p k5-day14-observability ...`). Chưa có ảnh và chưa có số liệu; không điền số ước lượng.

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải — chưa có (cần Docker)
- [ ] Một trace chậm trong Jaeger — chưa có
- [ ] Một trace lỗi trong Jaeger — chưa có
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang firing — chưa có

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | chưa chạy | chưa chạy | chưa chạy |
| B | `MOCK_SLOW_RATE=0.3` | chưa chạy | chưa chạy | chưa chạy |
| C | `LLM_MODEL=mock-llm-large` | chưa chạy | chưa chạy | chưa chạy |
| D | `docker pause` 1 instance | chưa chạy | chưa chạy | chưa chạy |
| E | `AGENT_VERSION=v1` | chưa chạy | chưa chạy | chưa chạy |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?** Lỗi chất lượng không làm metric hạ tầng đỏ (latency, error rate vẫn tốt — đúng như mục 3: v1 nhanh hơn v2 nhưng chỉ đúng 4,3%). Cần: (1) eval golden dataset làm quality gate trước mỗi deploy (mục 3) và chạy định kỳ trên bản đang chạy; (2) metric chất lượng online như retrieval hit ratio, tỉ lệ người dùng hỏi lại / bấm "không hữu ích", kiểm mẫu câu trả lời; (3) alert theo version khi các metric đó lệch so với phiên bản trước.

### 4.3 Debug bằng trace

Chưa có (cần stack Jaeger chạy trong Docker).

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Chưa chạy (cần Docker). Chưa có `benchmark-results/scale_1_stats.csv`, `scale_3_stats.csv`.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. Throughput không tăng mãi theo concurrency: một process đạt đỉnh ~102 RPS ở concurrency 50 rồi tụt còn 48 RPS ở 100 trong khi p95 lên ~4 s — điểm bão hoà phải đo, không đoán.
  2. Tail latency nhạy hơn average nhiều: 3% request chậm làm p99 ×3,4 nhưng avg chỉ +24%, nên SLO đặt theo p95/p99.
  3. Chất lượng phải đo riêng bằng eval + quality gate: v1 nhanh hơn nhưng chỉ đúng 4,3%; so phiên bản bằng "cost / câu đúng".
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa? Alert p95 `/ask` > 500 ms trong 5 phút và error rate > 2%; alert cost theo giờ vượt ngân sách; metric retrieval hit ratio và accuracy eval định kỳ theo `agent_version`; alert khi Redis không sẵn sàng (`/ready` 503) quá 1 phút; dashboard số request bị 429/402 để biết rate limit hay budget đang chặn người dùng thật.
