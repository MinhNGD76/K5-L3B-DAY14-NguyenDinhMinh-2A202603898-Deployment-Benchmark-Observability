# Day 14 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found

Trong `01-localhost-vs-production/develop/app.py`:

1. **API key và DB credential hardcode** (dòng 17–18: `OPENAI_API_KEY = "sk-..."`, `DATABASE_URL = "postgresql://admin:password123@..."`). Push lên GitHub là lộ secret, lịch sử git giữ mãi.
2. **Không có config management** (dòng 21–22: `DEBUG = True`, `MAX_TOKENS = 500` viết cứng). Đổi giá trị giữa dev/staging/prod phải sửa code và build lại.
3. **Log bằng `print()` và log cả secret** (dòng 34: `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`). Không có level, không có format JSON để log aggregator parse; secret lọt vào log.
4. **Không có health check** (`/health`, `/ready`). Platform không biết agent đã crash hay chưa để restart, load balancer không biết khi nào được route traffic.
5. **Port và host cố định** (dòng 51–52: `host="localhost"`, `port=8000`). `localhost` không nhận kết nối từ ngoài container; Railway/Render inject `PORT` qua env nên app sẽ không nghe đúng cổng.
6. **`reload=True` bật cứng** (dòng 53). Chế độ debug reload không dùng cho production (tốn tài nguyên, theo dõi file).
7. **Không graceful shutdown**: không có lifespan/handler SIGTERM, request đang chạy có thể bị cắt khi platform tắt container.
8. **Input `question` đi qua query string** (`/ask?question=...`): câu hỏi lọt vào access log/URL, không hợp với payload dài; nên dùng JSON body.

### Exercise 1.2: Kết quả chạy bản develop

Chạy `uvicorn app:app --port 8000` trong `develop/` (dùng uvicorn trực tiếp thay `python app.py`), kết quả:

```text
$ curl -i localhost:8000/
HTTP/1.1 200 OK
{"message":"Hello! Agent is running on my machine :)"}

$ curl -i -X POST "localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}

$ curl -i localhost:8000/ask -X POST -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"missing","loc":["query","question"],"msg":"Field required","input":null}]}

$ curl -i localhost:8000/health
HTTP/1.1 404 Not Found
```

Quan sát:
- Nó chạy, nhưng **lệnh curl JSON-body trong CODE_LAB trả 422**: bản develop nhận `question` qua query string, không phải JSON body.
- `/health` trả 404, tức không có health check.
- Log của server in ra secret:

```text
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
```

Kết luận: chạy được trên máy mình không có nghĩa là production-ready.

### Exercise 1.3: Comparison table

Đã chạy bản production (`PORT=8001 python app.py`): `/health` trả `{"status":"ok",...}`, `/ready` trả `{"ready":true}`, `POST /ask` với JSON body trả 200; gửi SIGTERM thì log `Application shutdown complete`.

| Feature | Develop | Production | Why Important? |
|---------|---------|------------|----------------|
| Config | Hardcode trong code (`DEBUG = True`, `MAX_TOKENS = 500`) | Đọc từ env vars qua `config.py` (`Settings`), có `validate()` fail fast | Cùng một image chạy ở dev/staging/prod, chỉ đổi env; không phải sửa code |
| Secrets | `OPENAI_API_KEY = "sk-..."` trong source | `os.getenv("OPENAI_API_KEY")`, `.env` không commit, chỉ có `.env.example` | Secret trong git bị lộ vĩnh viễn; bot quét GitHub tìm key trong vài phút |
| Port / Host | `localhost:8000` cố định | `HOST=0.0.0.0`, `PORT` từ env | Container cần bind `0.0.0.0`; Railway/Render inject `PORT` |
| Health check | Không có (`/health` → 404) | `GET /health` (liveness) và `GET /ready` (readiness, 503 khi chưa sẵn sàng) | Platform restart container chết, load balancer chỉ route vào instance đã ready |
| Logging | `print()`, log cả secret | Structured JSON, chỉ log `question_length`, không log secret | Dễ parse trong Datadog/Loki, không rò secret |
| Shutdown | Tắt đột ngột | `lifespan` + handler SIGTERM, hoàn thành request đang chạy | Deploy/scale không làm rớt request của user |
| Debug reload | `reload=True` cứng | `reload=settings.debug` (mặc định `false`) | Reload chỉ dành cho dev |
| Input | `question` qua query string | JSON body, trả 422 nếu thiếu | Không để nội dung người dùng trong URL/access log |


## Part 2: Docker

### Exercise 2.1: Dockerfile questions (`02-docker/develop/Dockerfile`)

1. **Base image:** `python:3.11` (bản đầy đủ, nặng).
2. **Working directory:** `/app` (`WORKDIR /app`).
3. **Vì sao COPY `requirements.txt` trước:** Docker cache theo từng layer. Dependencies ít đổi, code đổi liên tục. Nếu copy requirements và `pip install` trước, sửa code chỉ build lại từ layer `COPY app.py` trở đi, không phải cài lại thư viện. Nếu `COPY . .` đứng trước thì mỗi lần sửa code đều làm mất cache và cài lại hết.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, dễ bị ghi đè khi `docker run <image> <lệnh khác>`. `ENTRYPOINT` là chương trình cố định của container; tham số truyền thêm khi `docker run` được nối vào sau nó. Hay dùng chung: `ENTRYPOINT` là chương trình, `CMD` là tham số mặc định.

### Exercise 2.2: Build và run bản develop

```text
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
$ docker run -d -p 8000:8000 my-agent:develop
$ curl -i -X POST "localhost:8000/ask?question=What+is+Docker"
HTTP/1.1 200 OK
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
$ curl localhost:8000/health
{"status":"ok","uptime_seconds":3.7,"container":true}
```

Lưu ý: `develop/app.py` nhận `question` qua query string, nên lệnh curl dùng JSON body trong CODE_LAB sẽ trả 422 (giống Part 1).

### Exercise 2.3: Multi-stage build

- **Stage 1 (`builder`):** `python:3.11-slim` + `gcc`, `libpq-dev`, cài dependencies bằng `pip install --user`.
- **Stage 2 (`runtime`):** `python:3.11-slim` sạch, chỉ `COPY --from=builder` thư mục `site-packages` và code; tạo `appuser` không phải root (`uid=999`, kiểm tra bằng `docker exec ... id`), có `HEALTHCHECK`.
- **Vì sao nhỏ hơn:** compiler và build tools ở lại stage builder, không vào image cuối; base `slim` thay cho `python:3.11` đầy đủ.

Kích thước đo bằng `docker images` trên máy này:

| Image | Size (`docker images`) | Size nội dung (`docker image inspect`) |
|-------|------------------------|----------------------------------------|
| `my-agent:develop` (single-stage, `python:3.11`) | 1.67 GB | 426 MB |
| `my-agent:advanced` (multi-stage, slim) | 240 MB | 57 MB |

- Chênh lệch theo cột `docker images`: (1670 − 240) / 1670 ≈ **85.6%** nhỏ hơn.
- Chênh lệch theo size nội dung: (426 − 57) / 426 ≈ **86.5%**.
- Image production 240 MB, dưới ngưỡng 500 MB của đề.

Chạy bản advanced: `docker run -d -p 8000:8000 -e ENVIRONMENT=production my-agent:advanced` →

```text
$ curl localhost:8000/health
{"status":"ok","uptime_seconds":3.8,"version":"2.0.0","timestamp":"2026-11-26T09:28:36.819623"}
$ curl -X POST localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"What is Docker?"}'
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.4: Docker Compose stack

`docker compose up -d --build` (trong `02-docker/production/`) khởi động 4 service, đều `healthy`:

```text
production-agent-1    (healthy)   8000/tcp          (không publish ra ngoài)
production-nginx-1    nginx:alpine   0.0.0.0:80->80, 443->443
production-qdrant-1   qdrant/qdrant:v1.9.0 (healthy)
production-redis-1    redis:7-alpine (healthy)
```

Sơ đồ (mạng bridge `internal`):

```text
 Client ──:80──▶ Nginx ──▶ agent:8000 (FastAPI, uvicorn)
                  │            ├──▶ redis:6379   (session cache, rate limiting)
                  │            └──▶ qdrant:6333  (vector DB cho RAG)
                  └ rate limit 10 r/s/IP (burst 20), security headers
```

- Chỉ Nginx publish cổng ra host; agent, redis, qdrant chỉ gọi nhau qua tên service trong mạng `internal`.
- `agent` có `depends_on` với `condition: service_healthy` nên chỉ start khi redis và qdrant đã healthy.

Kết quả test qua Nginx (cổng 80):

```text
$ curl -i localhost/health
HTTP/1.1 200 OK
Server: nginx
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
{"status":"ok","uptime_seconds":21.3,"version":"2.0.0","timestamp":"2026-11-26T09:29:28.399799"}

$ curl -i -X POST localhost/ask -H "Content-Type: application/json" -d '{"question":"Explain microservices"}'
HTTP/1.1 200 OK
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Thử bắn 40 request tuần tự bằng vòng lặp curl: cả 40 đều 200, chưa chạm 429 vì chạy tuần tự chưa vượt 10 r/s + burst 20. Rate limit sẽ được kiểm lại ở Part 4.

Ghi chú: `docker-compose.yml` cần file `.env.local` (đã nằm trong `.gitignore`); tôi tạo file rỗng để stack chạy được, không commit.

### Debug container

`docker logs <container>` xem log, `docker exec -it <container> sh` vào trong container, `docker compose ps` xem trạng thái và health.

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy agent Part 6

- **Nền tảng chính:** Render (Blueprint, gói Free), deploy `06-lab-complete/` bằng Docker, Redis là Render Key Value `agent-redis`.
- **URL public:** https://production-agent-32fq.onrender.com
- **Biến môi trường:** khai báo trong `06-lab-complete/render.yaml`: `ENVIRONMENT=production`, `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0`, `AGENT_API_KEY` (Render tự sinh, `generateValue: true`), `REDIS_URL` (lấy từ `agent-redis` qua `fromService`). Không có secret nào trong repo; `PORT` do Render cấp.
- **Xem log:** dashboard service → **Logs** (log của app là JSON, mỗi dòng một object) và **Events** (lịch sử deploy).
- **Kết quả 4 lệnh tự kiểm:**

```text
GET  /health                 → 200
GET  /ready                  → 200   (Redis kết nối được)
POST /ask (không có key)     → 401
POST /ask (có X-API-Key)     → 200
```

- **Sự cố khi deploy và cách sửa:** lần deploy đầu fail với `go.mod file not found` vì Render build nhầm `Dockerfile` ở gốc repo (app Go của Part 2) thay vì `06-lab-complete/Dockerfile`. Sửa bằng cách chỉ rõ trong `render.yaml`: `dockerfilePath: ./06-lab-complete/Dockerfile` và `dockerContext: ./06-lab-complete`; deploy sau đó thành công (`Live`). Hai deploy lỗi vẫn hiện trong lịch sử ở `screenshots/dashboard.png`.
- Ảnh: `screenshots/dashboard.png`, `screenshots/running.png`, `screenshots/test.png`. Chi tiết: [DEPLOYMENT.md](DEPLOYMENT.md).

### So sánh `railway.toml` và `render.yaml` (của `06-lab-complete/`)

| | `railway.toml` | `render.yaml` |
|---|---|---|
| Phạm vi | Chỉ cấu hình **build và deploy của một service**: `builder = "DOCKERFILE"`, `healthcheckPath = "/health"`, `restartPolicyType` | Mô tả **cả hạ tầng** (Blueprint): web service **và** Redis (`keyvalue`) **và** biến môi trường |
| Build | `builder = "DOCKERFILE"` (mặc định Railway tự dò, hoặc Nixpacks nếu không có Dockerfile) | `runtime: docker` + `dockerfilePath` (không Dockerfile thì `runtime: python` + `buildCommand`/`startCommand`) |
| Health check | `healthcheckPath`, `healthcheckTimeout` | `healthCheckPath` |
| Redis | **Không khai báo được trong file**: thêm Redis như một service riêng trên Railway rồi đặt `REDIS_URL` trỏ tới nó (biến tham chiếu) | Khai báo ngay trong file: `type: keyvalue`; `REDIS_URL` lấy bằng `fromService` ... `property: connectionString` |
| Secret | Không có trong file; đặt bằng `railway variables set` hoặc dashboard | `generateValue: true` (Render tự sinh `AGENT_API_KEY`) hoặc `sync: false` (tự nhập trên dashboard); giá trị thật không nằm trong file |
| Cách deploy | CLI: `railway up` đẩy code từ máy lên, không bắt buộc GitHub | Kết nối repo GitHub, Render đọc `render.yaml` và deploy mỗi lần push (`autoDeploy`) |
| Restart | `restartPolicyType = "ON_FAILURE"` + số lần thử | Render tự restart theo health check, không cấu hình trong file này |
| Free tier | Credit dùng thử, hết thì trả tiền | Free web service tự ngủ sau thời gian không có request (cold start) |

**Vì sao khác:** Railway thiên về "project + service" thao tác bằng CLI/dashboard, file cấu hình chỉ chỉnh cách build/deploy. Render thiên về Infrastructure as Code: một file khai báo toàn bộ stack để dựng lại giống hệt từ repo. Cả hai đều phải bảo đảm app lắng nghe `$PORT` do nền tảng cấp (xử lý trong `CMD` của Dockerfile) và health check trỏ `/health`, đúng với ý ở Part 1.

### Exercise 3.3: Pipeline Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Chỉ đọc, không deploy (không cần tài khoản GCP):

1. **`cloudbuild.yaml`** chạy khi push lên `main`, gồm 4 bước nối tiếp bằng `waitFor`: **test** (`pytest tests/` trong `python:3.11-slim`) → **build** image Docker (tag theo `$COMMIT_SHA` và `latest`, `--cache-from` để tái dùng layer) → **push** lên Container Registry → **deploy** bằng `gcloud run deploy` (region `asia-southeast1`, min 1 / max 10 instance, 512Mi, timeout 60s, secret `OPENAI_API_KEY` lấy từ Secret Manager). Test fail thì dừng ở bước 1, không có image mới.
2. **`service.yaml`** là định nghĩa service dạng Knative (IaC): autoscale `minScale: 1` (tránh cold start) đến `maxScale: 10`, mỗi instance nhận tối đa 80 request đồng thời, `PORT=8000`, secret từ Secret Manager (`secretKeyRef`), `livenessProbe` gọi `/health` và `startupProbe` gọi `/ready`: đúng cặp liveness/readiness đã học ở Part 5.
3. Điểm cần chú ý: `cloudbuild.yaml` gọi `pytest tests/` nhưng thư mục này không có `tests/` (bước test sẽ fail nếu chạy thật), và `service.yaml` còn placeholder `PROJECT_ID`. Đây là file mẫu để đọc hiểu pipeline.

## Part 4: API Security

### Exercise 4.1: API key authentication (`04-api-gateway/develop/app.py`)

- **Key được check ở đâu:** hàm `verify_api_key` (dependency `Security(APIKeyHeader(name="X-API-Key"))`), gắn vào `/ask` bằng `Depends(verify_api_key)`. Key đúng lấy từ env `AGENT_API_KEY`.
- **Sai key thì sao:** không gửi header → **401** `Missing API key`; gửi sai key → **403** `Invalid API key`.
- **Rotate key:** đổi giá trị `AGENT_API_KEY` rồi restart/redeploy, key cũ lập tức vô hiệu. Không cần sửa code vì key nằm trong env, không hardcode. Muốn đổi không gián đoạn thì cho phép 2 key cùng hợp lệ trong thời gian chuyển tiếp (code hiện tại chỉ hỗ trợ một key).

Chạy với `AGENT_API_KEY=secret-key-123`:

```text
$ curl -i localhost:8000/ask -X POST -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i localhost:8000/ask -X POST -H "X-API-Key: wrong" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

$ curl -i localhost:8000/ask -X POST -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

### Exercise 4.2: JWT authentication (`04-api-gateway/production/`)

Luồng: `POST /auth/token` với `student` / `demo123` → server kiểm tra user (`authenticate_user`), ký JWT HS256 bằng `JWT_SECRET` với payload `sub`, `role`, `iat`, `exp` (60 phút) → client gửi `Authorization: Bearer <token>` → `verify_token` giải mã, kiểm tra chữ ký và hạn, lấy `username`/`role`. Server không cần tra DB mỗi request (stateless). Token hết hạn → 401; token sai chữ ký → 403; thiếu token → 401.

```text
$ curl -i localhost:8000/ask -X POST -H "Content-Type: application/json" -d '{"question":"Hi"}'
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

$ curl localhost:8000/auth/token -X POST -H "Content-Type: application/json" -d '{"username":"student","password":"demo123"}'
{"access_token":"<TOKEN>","token_type":"bearer","expires_in_minutes":60,"hint":"Include in header: Authorization: Bearer <TOKEN>"}

$ curl -i localhost:8000/ask -X POST -H "Authorization: Bearer <TOKEN>" -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
HTTP/1.1 200 OK
{"question":"Explain JWT","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":9,"budget_remaining_usd":1.6e-05}}

$ curl -i localhost:8000/ask -X POST -H "Authorization: Bearer abc.def.ghi" ...
HTTP/1.1 403 Forbidden
{"detail":"Invalid token."}

$ curl -i localhost:8000/admin/stats -H "Authorization: Bearer <TOKEN của student>"
HTTP/1.1 403 Forbidden
{"detail":"Admin only"}
```

### Exercise 4.3: Rate limiting (`rate_limiter.py`)

- **Algorithm:** Sliding Window (mỗi user một `deque` timestamp; trước mỗi request bỏ timestamp cũ hơn 60 giây, đếm số còn lại).
- **Limit:** `rate_limiter_user` = 10 request / 60 giây; `rate_limiter_admin` = 100 request / 60 giây.
- **Bypass cho admin:** không bypass hoàn toàn mà dùng limiter riêng nới hơn: `app.py` chọn `rate_limiter_admin` khi `role == "admin"` (tài khoản `teacher`, role lấy từ JWT).
- Hạn chế: state nằm trong RAM của một process, chạy nhiều instance thì mỗi instance đếm riêng; production nên chuyển sang Redis (xem Part 5).

Vòng lặp curl bằng token `student` (request 1 là lệnh 200 ở 4.2, vòng lặp gọi tiếp request 2–15):

```text
2: 200  ... 10: 200
11: 429 {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
12: 429 ... 15: 429
```

```text
$ curl -i localhost:8000/ask -X POST -H "Authorization: Bearer <TOKEN>" -H "Content-Type: application/json" -d '{"question":"again"}'
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795685775
retry-after: 59
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

Đúng 10 request đầu qua (200), từ request thứ 11 bị 429 kèm header `Retry-After`.

### Exercise 4.4: Cost guard

**Cách làm trong repo (`cost_guard.py`, in-memory):** trước khi gọi LLM, `check_budget(user)` kiểm tra tổng chi phí hôm nay của user: nếu ≥ $1/ngày thì trả **402**; nếu tổng toàn hệ thống ≥ $10/ngày thì trả **503**; từ 80% ngân sách thì ghi log cảnh báo. Sau khi gọi LLM, `record_usage` cộng token và quy ra tiền theo giá GPT-4o-mini ($0.15/1M input, $0.60/1M output). Key theo ngày (`day`) nên sang ngày mới tự reset. Kết quả `/me/usage` sau 10 request: `cost_usd = 0.000186`, `budget_used_pct = 0.0`.

**Bản tôi implement theo đề (Redis, $10/tháng/user):**

```python
import redis
from datetime import datetime

r = redis.Redis(decode_responses=True)
MONTHLY_BUDGET_USD = 10.0

def check_budget(user_id: str, estimated_cost: float) -> bool:
    key = f"budget:{user_id}:{datetime.now().strftime('%Y-%m')}"
    new_total = r.incrbyfloat(key, estimated_cost)   # atomic: tăng rồi đọc tổng mới
    if new_total > MONTHLY_BUDGET_USD:
        r.incrbyfloat(key, -estimated_cost)          # hoàn lại, request bị từ chối
        return False
    r.expire(key, 32 * 24 * 3600)                    # tự dọn sau ~1 tháng
    return True
```

Khác bản mẫu trong CODE_LAB (đọc `get` rồi mới `incrbyfloat`): hai request đồng thời có thể cùng đọc "còn budget" rồi cùng vượt. Dùng `INCRBYFLOAT` (atomic) để tăng rồi so sánh tổng mới, vượt thì trừ lại. Key chứa `YYYY-MM` nên sang tháng mới tự thành key mới (reset đầu tháng); `expire` dọn key cũ.

Đã chạy thử với Redis 7 thật (container tạm):

```text
1st $4:           True
2nd $5:           True    (tổng 9)
3rd $2 (9+2>10):  False   (bị từ chối, tổng vẫn 9)
4th $1 (9+1=10):  True
5th $0.01:        False
other user $5:    True    (mỗi user một key riêng)
stored: 10  ttl>0: True
```

**Rate limit và cost guard khác nhau:** rate limit bảo vệ tốc độ (chặn gọi dồn dập, chống DoS và lạm dụng), nhưng một user gọi đủ 10 request/phút suốt cả ngày với prompt dài vẫn có thể đốt rất nhiều tiền. Cost guard bảo vệ tiền (tổng chi tiêu có trần). Cần cả hai.

### Quan sát thêm (không sửa, chỉ ghi lại)

- Trong response của `/ask`, trường `usage.budget_remaining_usd` thực ra là `usage.total_cost_usd` (số tiền **đã dùng**: `1.6e-05`), nên tên trường gây hiểu nhầm; số còn lại thật nằm ở `/me/usage` (`budget_remaining_usd: 0.999814`).
- `security_headers` có xóa header `server` nhưng response vẫn có `server: uvicorn`, vì uvicorn thêm header này sau middleware.
- Mật khẩu demo và `JWT_SECRET` mặc định nằm trong code (`auth.py`), chỉ chấp nhận cho demo; production phải đặt `JWT_SECRET` qua env.

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)

Bản develop đã có sẵn hai endpoint, tôi đọc và chạy kiểm tra:

- **`GET /health` (liveness):** trả 200 khi process còn sống, kèm `uptime_seconds`, `version`, `checks.memory`. Platform gọi định kỳ, fail thì **restart container**.
- **`GET /ready` (readiness):** trả 200 khi `_is_ready = True` (sau startup), trả **503** khi đang khởi động hoặc đang shutdown. Load balancer dùng để quyết định **có route traffic vào instance này hay không** (không restart).
- Khác nhau: liveness trả lời "process có chết không", readiness trả lời "có nhận được request lúc này không". Instance đang nạp model hoặc mất Redis thì vẫn sống (không cần restart) nhưng chưa ready (không nên nhận traffic). Nếu gộp làm một, instance chỉ tạm bận cũng bị restart liên tục.

```text
$ curl -i localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":1.8,"version":"1.0.0","environment":"development","timestamp":"...","checks":{"memory":{"status":"ok","note":"psutil not installed"}}}

$ curl -i localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true,"in_flight_requests":1}
```

(`in_flight_requests: 1` chính là request `/ready` đang xử lý.) Bản production (`production/app.py`) làm `/ready` kiểm tra thêm Redis: `ping()` lỗi thì trả 503 `Redis not available`.

### Exercise 5.2: Graceful shutdown

Cách `develop/app.py` làm: middleware `track_requests` đếm `_in_flight_requests`; khi nhận SIGTERM, uvicorn ngừng nhận kết nối mới, chạy phần shutdown của `lifespan`: đặt `_is_ready = False` (readiness trả 503 để load balancer ngừng gửi request mới), chờ tối đa 30 giây cho `_in_flight_requests` về 0, rồi thoát. `uvicorn.run(..., timeout_graceful_shutdown=30)` cho phép thời gian chờ đó.

Thử đúng như đề: gửi request `/ask` (mock LLM mất ~3 giây), ngay sau đó `kill -TERM <pid>`:

```text
[http=200 total=3.02s]
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

```text
INFO:     Shutting down
INFO:     127.0.0.1:36296 - "POST /ask?question=Long+task HTTP/1.1" 200 OK
INFO:     Waiting for application shutdown.
... Graceful shutdown initiated...
... Shutdown complete
INFO:     Finished server process
```

Request đang chạy vẫn hoàn thành (200 sau 3.02 giây) rồi server mới tắt. Ghi chú: `handle_sigterm` trong code chỉ log; việc đợi request là do uvicorn.

### Exercise 5.3: Stateless design

- **Vì sao state trong RAM hỏng khi chạy nhiều instance:** mỗi instance có bộ nhớ riêng. Turn 1 của user vào instance A (lưu history trong dict của A), turn 2 qua load balancer sang instance B thì B không có history. Instance bị restart/scale-in cũng làm mất toàn bộ state của nó.
- **Cách làm trong `production/app.py`:** history lưu ở Redis qua `save_session` / `load_session` / `append_to_history` (key `session:<id>`, `SETEX` TTL 1 giờ, giữ tối đa 20 message). Agent không giữ gì giữa các request, nên bất kỳ instance nào cũng phục vụ được bất kỳ session nào, và instance chết đi không mất dữ liệu. Client chỉ cần gửi `session_id`.
- Code có nhánh fallback dict trong RAM nếu Redis không kết nối được: tiện cho chạy local nhưng không scale được, response có trường `storage` để biết đang dùng cái nào.

### Exercise 5.4: Load balancing

Chạy từ `05-scaling-reliability/production/` (tạo `.env.local` rỗng trước):

```bash
docker compose -p k5-day14-scaling up -d --build --scale agent=3
```

Kết quả: 3 agent + redis + nginx, đều `healthy`; chỉ Nginx mở cổng (`8080->80`).

Gọi 12 request `POST /chat` (không gửi session): mỗi instance nhận đúng 4 request, phân phối round-robin đều:

```text
      4 instance-6e5cbc
      4 instance-9151aa
      4 instance-a8bfe1
```

Nginx dùng upstream `agent:8000`, Docker DNS trả về IP của cả 3 container. `proxy_next_upstream error timeout http_503` cho phép thử instance khác khi một instance lỗi.

**Thử tắt một instance:** tạo session ở turn 1, rồi `docker stop k5-day14-scaling-agent-1`, gửi tiếp 6 request với cùng `session_id`: cả 6 đều 200, do hai instance còn lại phục vụ; history cuối cùng có **14 message** (7 lượt) đủ cả phần trước và sau khi tắt. Log instance bị tắt ghi `shutting down` → `Application shutdown complete`.

### Exercise 5.5: Test stateless

`python test_stateless.py` (gửi 5 câu trong cùng một session):

```text
Request 1: [instance-a8bfe1]
Request 2: [instance-9151aa]
Request 3: [instance-6e5cbc]
Request 4: [instance-a8bfe1]
Request 5: [instance-9151aa]
Instances used: {'instance-9151aa', 'instance-a8bfe1', 'instance-6e5cbc'}
✅ All requests served despite different instances!
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

Giải thích: 5 câu được 3 instance khác nhau xử lý nhưng history vẫn đủ **10 message** (5 user + 5 assistant) theo đúng thứ tự, vì state ở Redis chứ không ở RAM của instance. Nếu state nằm trong RAM thì mỗi instance chỉ thấy 1–2 message của session này. Xong tôi chạy `docker compose -p k5-day14-scaling down`; không còn container nào.

### Quan sát thêm (không sửa)

- Trường `turn` trong response của `/chat` lệch 1: câu hỏi đầu của session hiển thị `turn` = 2, vì code đã `append_to_history` cho câu hỏi hiện tại rồi mới đếm số message user và còn cộng thêm 1. History lưu đúng, chỉ có số `turn` hiển thị sai.
- `develop/app.py` mong đợi `psutil` cho `checks.memory`, nhưng `requirements.txt` không có nên health check luôn rơi vào nhánh `psutil not installed`.
- `production/docker-compose.yml` vừa có `deploy.replicas: 3` vừa dùng `--scale agent=3`; hai cách cho cùng kết quả.

## Part 6: Final Project (`06-lab-complete/`)

### Cách làm từng tiêu chí

| # | Tiêu chí | Cách làm | File |
|---|----------|----------|------|
| 1 | Dockerfile | Multi-stage: `builder` tạo virtualenv `/opt/venv` từ `requirements.txt` (COPY requirements trước code), `runtime` là `python:3.11-slim` chỉ copy venv + `app/` + `utils/`, chạy user `agent` non-root, có `HEALTHCHECK` đọc `$PORT`. `CMD ["sh","-c","exec uvicorn ... --port ${PORT:-8000} --workers 2 --timeout-graceful-shutdown 8"]`: `exec` để uvicorn là PID 1 nhận SIGTERM. Image 63 MB (script đo) | `Dockerfile` |
| 2 | Compose | `agent` (build từ Dockerfile, `env_file: .env` với `required: false`, `REDIS_URL=redis://redis:6379/0`, `depends_on` redis `service_healthy`) + `redis:7-alpine` có healthcheck | `docker-compose.yml` |
| 3 | `.dockerignore` | Loại `.env`, `.env.*` (giữ `.env.example`), `__pycache__`, `venv`, `.git`, `*.md`, `benchmark-observability/` | `.dockerignore` |
| 4 | `/health` | Luôn 200, không gọi Redis | `app/main.py` |
| 5 | `/ready` | 200 khi `redis_healthy()` (ping), 503 khi Redis mất kết nối hoặc app đang tắt | `app/main.py`, `app/redis_client.py` |
| 6 | API key | `APIKeyHeader(auto_error=False)`, so sánh bằng `hmac.compare_digest`, thiếu/sai → 401; key rỗng phía server thì từ chối tất cả | `app/auth.py` |
| 7 | Rate limit | Sliding window 60 giây bằng Redis sorted set theo hash của API key (pipeline `MULTI/EXEC` gồm xóa cũ → thêm → đếm → TTL, vượt thì gỡ request vừa thêm); 429 kèm `Retry-After` | `app/rate_limiter.py` |
| 8 | Cost guard | Cộng chi phí theo token vào key `cost:<ngày UTC>` bằng `INCRBYFLOAT`; tổng ≥ `DAILY_BUDGET_USD` → 402 | `app/cost_guard.py` |
| 9 | Config | `Settings` đọc `PORT`, `ENVIRONMENT`, `AGENT_API_KEY`, `REDIS_URL`, `RATE_LIMIT_PER_MINUTE`, `DAILY_BUDGET_USD` từ env; không có secret trong code; production mà thiếu `AGENT_API_KEY` thì fail ngay lúc khởi động | `app/config.py`, `.env.example` |
| 10 | Log JSON | `JsonFormatter` (`ts`, `lvl`, `event`, `logger` + field thêm) gắn vào root logger; middleware ghi mỗi request (`method`, `path`, `status`, `ms`); không log key thật, chỉ log hash 16 ký tự | `app/main.py` |
| 11 | Graceful shutdown | Không tự đăng ký handler SIGTERM (tránh chặn handler của uvicorn); uvicorn ngừng nhận kết nối, đợi request đang chạy xong rồi chạy phần sau `yield` của `lifespan` (đặt cờ để `/ready` trả 503, ghi log) | `app/main.py` |
| 12 | Deploy config | `railway.toml` (`builder = "DOCKERFILE"`, `healthcheckPath = "/health"`) và `render.yaml` (web docker, `dockerfilePath`/`dockerContext` trỏ tới `06-lab-complete/` vì gốc repo có một Dockerfile khác; `keyvalue` Redis; `AGENT_API_KEY` dùng `generateValue: true`). `render.yaml` đã được dùng để deploy thật lên Render (xem Part 3) | `railway.toml`, `render.yaml` |

### Vì sao `/health` trả 200 khi Redis chết còn `/ready` trả 503

- **`/health` (liveness)** trả lời "process có còn sống không" và nền tảng dùng để **restart** container nếu fail. Redis chết không phải lỗi của process agent; restart agent không sửa được Redis, chỉ làm cả đàn instance restart liên tục (restart loop) đúng lúc hệ thống đã yếu.
- **`/ready` (readiness)** trả lời "lúc này có nên gửi traffic vào instance này không". Thiếu Redis thì `/ask` không kiểm tra được rate limit/budget nên không phục vụ được; trả 503 để load balancer ngừng route vào, nhưng **không** restart. Khi Redis về, `/ready` tự trả 200 lại.
- Kiểm chứng bằng Compose thật: `docker compose stop redis` → `/ready` = 503, `/health` = 200, `/ask` = 503 `Backing store unavailable`. Tôi chọn **fail closed**: mất Redis thì từ chối `/ask` thay vì bỏ qua giới hạn (bỏ qua nghĩa là có thể bị gọi vô hạn và đốt tiền).

### Kiểm tra thêm bằng tay (ngoài script chấm)

`docker compose up --build` với `.env` tạm (`RATE_LIMIT_PER_MINUTE=3`, file đã xóa sau khi thử):

```text
POST /ask x4 với key đúng → 200, 200, 200, 429
HTTP/1.1 429 Too Many Requests
retry-after: 60
{"detail":{"error":"Rate limit exceeded","limit":3,"window_seconds":60}}

redis-cli keys '*'  →  cost:2026-11-26 , rate:30b3837ba0f7eb3f   (key được băm, không lộ API key)

{"ts": "...", "lvl": "INFO", "event": "llm_call", "logger": "agent", "key": "30b3837ba0f7eb3f", "input_tokens": 6, "output_tokens": 32, "cost_usd": 2.01e-05}

docker compose stop agent → 0.96s
```

Lưu ý: Compose chỉ nạp `AGENT_API_KEY` từ file `.env` (đúng như bản khung quy định), không lấy từ biến shell. Lần thử đầu tôi đặt biến trên dòng lệnh nên mọi request bị 401; bài thử lại bằng `.env` thì đúng.

### Output `check_production_ready.py` (chạy đầy đủ, có Docker)

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

Chi tiết số đo từ script: image 63 MB; 429 sau 5 request thành công (`RATE_LIMIT_PER_MINUTE=5`) và restart agent vẫn bị 429; cost guard trả 402 ở request đầu tiên với budget 0.000001 USD; 17 dòng log đều là JSON hợp lệ; `docker stop` exit code 0 trong 0.8 giây.

### Hạn chế đã biết

- `check_budget` và `record_cost` là hai bước riêng (đọc rồi mới cộng), nên vài request đồng thời cùng lúc có thể vượt budget một chút; chấp nhận được với giới hạn mềm theo ngày.
- Chi phí tính theo ước lượng 2 token/từ vì mock LLM không trả số token thật.
- Cost guard là ngân sách chung toàn hệ thống theo ngày (hàm `check_budget()` của bản khung không có tham số user), không phải theo từng user như Part 4.

## AI log

Ghi lại mỗi lần dùng AI (Claude Code) cho câu trả lời trong bài.

| Checkpoint | Hỏi gì | Nhận gì | Kiểm tra / tự sửa |
|---|---|---|---|
| CP1 (Part 1) | Triển khai CP1: tìm anti-pattern, chạy bản develop, so sánh với production | Bản nháp mục Part 1: 8 anti-pattern, bảng so sánh, câu trả lời thảo luận | Chạy thật `develop/app.py` và `production/app.py` bằng curl. Thấy lệnh curl JSON trong CODE_LAB trả 422 nên ghi lại đúng kết quả. Số dòng trong bản nháp đầu bị lệch, đối chiếu bằng `grep -n` rồi sửa (17–18, 21–22, 34, 51–52, 53) |
| CP2 (Part 2) | Triển khai CP2: Dockerfile, build, multi-stage, Compose | Bản nháp mục Part 2, trả lời 4 câu 2.1, sơ đồ stack | Tự build 2 image và đo `docker images` (1.67 GB vs 240 MB, ≈85.6%). Build lần đầu lỗi credential của Docker Desktop trong WSL, chạy lại thì được. Chạy `docker compose up`, 4 service healthy. Vòng lặp 40 request qua Nginx không ra 429, ghi đúng như vậy |
| CP3 (Part 4) | Triển khai CP3: API key, JWT, rate limit, cost guard | Bản nháp mục Part 4 và hàm `check_budget` bằng Redis | Chạy thật các trường hợp 401/403/200/429 (che token). Chạy thử `check_budget` với Redis thật, 7 trường hợp ra đúng. Đọc code và ghi thêm 3 điểm lạ (tên trường `budget_remaining_usd`, header `server`, secret mặc định) |
| CP4 (Part 5) | Triển khai CP4: health check, graceful shutdown, stateless, load balancing | Bản nháp mục Part 5, giải thích liveness/readiness và stateless | Chạy thật bản develop (health, ready, SIGTERM khi request đang chạy: vẫn 200 sau 3.02 giây). Dựng stack `-p k5-day14-scaling --scale agent=3`, 12 request chia đều 4/4/4, chạy `test_stateless.py` (10 message qua 3 instance), tự `docker stop` một instance rồi gửi tiếp 6 request đều 200. Ghi thêm lỗi lệch số `turn` trong `/chat` |
| CP5 (Part 6) | Triển khai CP5: hoàn thiện các TODO trong `06-lab-complete/` đến `PASS 12/12` | Code cho `config`, `auth`, `redis_client`, `rate_limiter`, `cost_guard`, `main`, Dockerfile multi-stage, compose, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml` | Chạy `--static-only` sớm (28/28), rồi chạy đầy đủ: lần đầu lỗi vì máy thiếu thư viện `redis` (chưa `pip install -r requirements.txt`), cài vào venv rồi chạy lại ra `PASS 12/12`. Tự dựng `docker compose` thử 429, kiểm tra key Redis, tắt Redis (`/ready` 503, `/health` 200, `/ask` 503). Lần thử Compose đầu bị 401 do tôi đặt key bằng biến shell thay vì `.env`, thử lại đúng thì được |
| CP6 (Part 3) | Triển khai CP6: deploy agent Part 6 lên cloud | Phần so sánh `railway.toml` / `render.yaml`, phân tích pipeline Cloud Run (3.3), mẫu `DEPLOYMENT.md` | Tự đọc lại các file cấu hình và `ls` thư mục Cloud Run để xác nhận không có `tests/`. Deploy thật do tôi tự làm trên tài khoản Render (AI không deploy). Lần đầu fail vì Render build nhầm `Dockerfile` Go ở gốc repo; AI đọc log, chỉ ra nguyên nhân và sửa `dockerfilePath`/`dockerContext` trong `render.yaml`, tôi commit và deploy lại thành công. Sau đó tôi tự chạy 4 lệnh và chụp ảnh |
| CP7 (Part 7, Bước 1) | Triển khai CP7: load test, eval, quality gate, điền `BENCHMARK_REPORT.md` | Thêm metric `agent_question_length_chars` vào `develop/app.py`, thêm 2 tài liệu (JWT, HPA) vào `KNOWLEDGE_BASE`, bản nháp `BENCHMARK_REPORT.md` mục 1–3 | Tự chạy agent v1/v2, 4 mức concurrency (chạy 2 lần, hai lần khớp nhau), 3 mức `MOCK_SLOW_RATE`, eval v1/v2/v2_fixed; mọi số trong báo cáo lấy từ file JSON trong `reports/`. Thấy RPS dao động giữa các lần chạy (41 → 99.8 req/s ở c=50), đo CPU server (~30 % một lõi) nên không kết luận nút thắt mà ghi rõ là chưa xác định. Chạy `run_eval.py` của v1 với baseline v2 để lấy exit code 1. Chưa thêm file workflow CI vào repo |
| CP8 (Part 7, Bước 2) | Triển khai CP8: observability stack, scale benchmark, trace, alert, điền báo cáo | Sửa `PYTHONUSERBASE` trong `production/Dockerfile`, số liệu và bản nháp mục 4–6 `BENCHMARK_REPORT.md`, script poll alert | Stack lỗi ngay lần đầu (`No module named uvicorn`): tự đọc log, sửa Dockerfile theo cách đã dùng ở Part 5. Phát hiện benchmark scale đầu tiên sai (Prometheus `count(up)` cho thấy 2 agent) vì `docker compose run` kéo lại replica, bỏ và chạy lại với `--no-deps`. So Jaeger với log trên 1500 trace, thấy 24 trace lệch ~1912 ms nên chỉ dùng trace khớp hai nguồn. Mọi thời gian firing đo bằng poll `/api/v1/alerts` mỗi 5 giây. Thí nghiệm C không đo sạch được (cost alert đã firing sẵn), ghi đúng như vậy. Ảnh chụp màn hình do tôi tự chụp |
