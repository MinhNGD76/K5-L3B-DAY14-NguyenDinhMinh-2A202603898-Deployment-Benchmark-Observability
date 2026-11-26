# Deployment Information

## Public URL

https://production-agent-32fq.onrender.com

## Platform

Render (Blueprint từ repo GitHub, gói Free), deploy thư mục `06-lab-complete/` bằng Docker (cấu hình: `06-lab-complete/render.yaml`).
Redis: Render Key Value `agent-redis` (khai báo trong cùng `render.yaml`), nối vào agent bằng biến `REDIS_URL` (`fromService` ... `connectionString`).

Lưu ý: gói Free tự ngủ khi không có request, request đầu tiên có thể chậm 50 giây hoặc hơn.

## Test Commands

Đặt `BASE` là URL public và `AGENT_API_KEY` là key đã đặt trên nền tảng (không dán key thật vào file này):

```bash
BASE=https://production-agent-32fq.onrender.com
AGENT_API_KEY=<key-da-dat-tren-nen-tang>

# 1. Health (liveness) → 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"

# 2. Ready (có Redis) → 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"

# 3. Không có key → 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -d '{"question":"Hello"}'

# 4. Có key → 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'
```

Kết quả đã chạy: `200` `200` `401` `200` (xem `screenshots/test.png`)

Kiểm tra đầy đủ bằng script chấm:

```bash
cd 06-lab-complete
python check_production_ready.py --public-url https://production-agent-32fq.onrender.com
```

## Environment Variables Set

Đặt trên nền tảng, **không** ghi giá trị vào code hay repo:

| Biến | Giá trị | Ghi chú |
|------|---------|---------|
| `PORT` | do Render cấp | `CMD` của Dockerfile đọc `${PORT:-8000}` |
| `ENVIRONMENT` | `production` (đặt trong `render.yaml`) | production mà thiếu `AGENT_API_KEY` thì app từ chối khởi động |
| `AGENT_API_KEY` | Render tự sinh (`generateValue: true`), không ghi ở đây | client gửi trong header `X-API-Key` |
| `REDIS_URL` | lấy từ Key Value `agent-redis` | rate limit và cost guard lưu ở đây |
| `RATE_LIMIT_PER_MINUTE` | `10` | |
| `DAILY_BUDGET_USD` | `1.0` | |

## Screenshots

- [Deployment dashboard](screenshots/dashboard.png)
- [Service running (events)](screenshots/running.png)
- [Test results](screenshots/test.png)
