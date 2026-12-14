# Deployment — Day 14 (agent Part 6)

**Trạng thái: CHƯA DEPLOY.** Deploy cần tài khoản Railway hoặc Render của người làm bài (đăng nhập CLI / kết nối GitHub), chưa có tại thời điểm làm bài. Config đã sẵn sàng; phần dưới là các bước sẽ làm và chỗ điền URL.

## Nền tảng và config

- Nền tảng chính dự kiến: **Railway** (`06-lab-complete/railway.toml`: `builder = "DOCKERFILE"`, `healthcheckPath = "/health"`). Phương án thay thế: **Render** Blueprint (`06-lab-complete/render.yaml`: web service Docker + Redis `keyvalue`, `AGENT_API_KEY` dùng `generateValue: true`).
- Thư mục deploy: `06-lab-complete/`.

## Các bước (Railway)

```bash
npm i -g @railway/cli
cd 06-lab-complete
railway login
railway init
# tạo Redis trong project (dashboard: New → Database → Redis), rồi:
railway variables set AGENT_API_KEY=<key-tự-sinh> ENVIRONMENT=production RATE_LIMIT_PER_MINUTE=10 DAILY_BUDGET_USD=1.0 MONTHLY_BUDGET_USD=10.0
railway variables set 'REDIS_URL=${{Redis.REDIS_URL}}'
railway up
railway domain
```

## Biến môi trường đặt trên nền tảng (không ghi trong code)

| Biến | Giá trị |
|---|---|
| `AGENT_API_KEY` | đặt trên nền tảng (không ghi ở đây) |
| `REDIS_URL` | tham chiếu Redis của nền tảng |
| `ENVIRONMENT` | `production` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` / `MONTHLY_BUDGET_USD` | `1.0` / `10.0` |
| `PORT` | do nền tảng cấp |

## URL public

- URL: **(chưa có — điền sau khi deploy)**

## Lệnh tự kiểm (CP6)

```bash
export BASE=<URL public>
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # 200
python 06-lab-complete/check_production_ready.py --public-url "$BASE"
```

Kết quả: chưa có. Ảnh `screenshots/dashboard.png`, `running.png`, `test.png`: chưa có.
