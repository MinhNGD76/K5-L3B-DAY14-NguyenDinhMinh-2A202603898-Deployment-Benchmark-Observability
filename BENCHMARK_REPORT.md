# Benchmark & Observability Report — Day 14

> Copy file này thành `BENCHMARK_REPORT.md` trong repo của bạn và điền đầy đủ.
> Mọi con số phải lấy từ report JSON / CSV / screenshot thật, không ước lượng.

**Họ tên:** Nguyễn Đình Minh (MSSV 2A202603898)
**Ngày chạy:** 2026-11-26
**Môi trường:** laptop AMD Ryzen 5 5600H, WSL2 (Ubuntu) 4 vCPU / ~3.7 GB RAM, Python 3.11, agent `develop/` chạy bằng `python app.py` (một process uvicorn), load test chạy trên cùng máy. Máy chạy chung với VS Code, Docker Desktop và Windows host nên số đo có nhiễu (xem mục 2.3).

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Request thành công bình thường mất ~200 ms (p50 ≈ 190 ms), ngưỡng 500 ms cho dư ~2.5 lần; người dùng chat chấp nhận được dưới nửa giây. Đây cũng là ngưỡng mặc định của `load_test.py` |
| Error rate `/ask` | < 2 % | Mock LLM cố ý lỗi ~1 % (`MOCK_ERROR_RATE`), nên 2 % là mức gấp đôi nền: còn chỗ cho dao động nhưng vẫn bắt được sự cố thật. Cũng là ngưỡng mặc định của `load_test.py` |
| Accuracy trên golden dataset | ≥ 85 % | Cùng ngưỡng với job CI của Exercise 7.3. Bản v2 sau khi sửa đạt 100 % nên còn dư để bắt regression |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.15 | 193.9 | 222.3 | 1698.1 | 1.00% | PASS |
| 10 | 47.01 | 189.9 | 223.5 | 1667.7 | 1.33% | PASS |
| 50 | 42.64 | 309.2 | 3577.4 | 4875.9 | 1.00% | FAIL (p95) |
| 100 | 38.7 | 1267.4 | 5514.7 | 5969.6 | 0.67% | FAIL (p95) |

Mỗi mức: 300 request, `python load_test.py --url http://localhost:8002 --requests 300 --concurrency N --out reports/load_v2_cN.json`. File: `reports/load_v2_c1.json`, `..._c10.json`, `..._c50.json`, `..._c100.json`. Lệnh trả exit code 1 ở c=50 và c=100 vì vi phạm SLO p95.

**Nhận xét:** RPS tăng gần tuyến tính chỉ trong khoảng 1 → 10 (4.15 → 47.0 req/s, vì mỗi request mất ~0.2 s nên 1 luồng ≈ 5 req/s, 10 luồng ≈ 50 req/s). Từ 10 lên 50 rồi 100, RPS **không tăng nữa** (42.6 rồi 38.7) trong khi latency tăng mạnh: p50 194 → 309 → 1267 ms, p95 223 → 3577 → 5515 ms. Thêm luồng chỉ làm request xếp hàng chờ, không thêm được công việc xong. SLO p95 < 500 ms bị vỡ từ c=50. Error rate không tăng theo tải (0.7 – 1.3 %, đúng bằng nền 1 % của mock), tức hệ thống chậm đi chứ chưa lỗi thêm.

Chưa xác định chắc chắn nút thắt gây ra mức bão hòa ~40 req/s: tôi chỉ đo được một lần CPU của server khoảng 30 % một lõi (lần đó đạt 99.8 req/s), nên chưa chứng minh được server bão hòa CPU. Giả thuyết còn lại là client load test (một process Python) chạy chung máy 4 vCPU và các lô 300 request ngắn bị kéo thấp bởi vài request chậm (xem 2.3).

### 2.2 Tail latency

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 197.6 | 238.8 | 265.4 |
| 0.03 (mặc định) | 239.7 | 244.7 | 1710.5 |
| 0.1 | 343.1 | 1691.8 | 1721.9 |

Mỗi lần restart v2 với `MOCK_SLOW_RATE` tương ứng rồi chạy `--requests 300 --concurrency 20 --out reports/load_v2_slow_<rate>.json`. Throughput tương ứng: 98.1, 61.9, 47.9 req/s.

**Nhận xét:** p99 là chỉ số nhạy nhất với request chậm: ở 3 % chậm p99 nhảy từ 265 ms lên 1711 ms (×6.4) trong khi p95 gần như không đổi (239 → 245 ms), còn avg chỉ tăng 197.6 → 239.7 ms (+21 %), nhìn vẫn "ổn". Lý do: request chậm cộng thêm ~1.5 s, nhưng chỉ chiếm 3 % nên nằm ngoài top 5 % của p95 và bị trung bình pha loãng; chỉ khi tỉ lệ chậm lên 10 % (vượt 5 %) thì p95 mới vọt lên 1692 ms. Vì vậy SLO không nên đặt theo average: average che giấu hẳn nhóm người dùng gặp trải nghiệm xấu, trong khi p95/p99 phản ánh đúng họ; SLO chỉ theo p95 cũng sẽ bỏ sót đuôi 3 % (phải thêm p99). Ở mức 0.1 `load_test.py` trả exit code 1 vì vi phạm SLO p95.

### 2.3 Độ tin cậy của số đo

- Chạy lại đủ 4 mức concurrency hai lần: lần 1 cho c=50: 41.1 req/s, p95 3553 ms; c=100: 39.9 req/s, p95 5443 ms; lần 2 (số trong bảng) cho 42.6 và 3577 ms, 38.7 và 5515 ms. Hai lần khớp nhau, kết luận "bão hòa ~40 req/s" lặp lại được ở chế độ 300 request.
- Nhưng hai lần chạy riêng 10 giây ở c=50 (chế độ `--duration 10`, không lưu report) cho 43.4 và 99.8 req/s: kết quả phụ thuộc cách chạy và độ nhiễu của máy. Với `MOCK_SLOW_RATE=0`, c=20 đạt 98.1 req/s (bảng 2.2). Do đó 300 request là mẫu nhỏ: mỗi worker chỉ làm ~6 request nên vài request chậm 1.5 s kéo dài tổng thời gian và làm RPS thấp đi. Cần đọc các con số RPS như xu hướng, không phải năng lực tối đa của agent.
- p50/p95 trong bảng 2.1 chỉ có tính so sánh tương đối giữa các mức concurrency trên cùng máy này.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 56.8 | 109.0 | 114.7 |
| Tổng cost (USD) | 0.0004 | 0.000759 | 0.0008 |
| Cost / câu đúng (USD) | 0.00039975 | 0.00003616 | 0.00003478 |
| Quality gate | FAIL (ngưỡng 80 %) | PASS (ngưỡng 80 %, không regression) | PASS (ngưỡng 100 %, không regression) |

File: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`. Lệnh cuối: `python eval/run_eval.py --url http://localhost:8002 --min-accuracy 1.0 --baseline reports/eval_v2.json --out reports/eval_v2_fixed.json` in `Quality gate (accuracy ≥ 100%, không regression): ✅ PASS`.

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` ("JWT khác gì API key trong xác thực?") | `token`, `hết hạn`, `chữ ký` | KB không có tài liệu nào khớp "jwt" nên agent trả câu trả lời chung chung. Thêm vào `KNOWLEDGE_BASE` (`develop/utils/mock_llm.py`) một tài liệu kích hoạt bởi `jwt`, nói JWT là token có chữ ký số, chứa thời điểm hết hạn, và API key là chuỗi cố định không tự hết hạn |
| `scaling-03` ("Kubernetes HPA scale dựa trên những chỉ số nào?") | `cpu`, `memory`, `custom metrics` | Tương tự: thêm tài liệu kích hoạt bởi `hpa`, `kubernetes`, `autoscal`, nêu HPA scale theo CPU, memory hoặc custom metrics. Không sửa `golden_dataset.jsonl` |

Kết quả: 21/23 → 23/23, 2 câu được cải thiện, **0 regression** so với baseline v2.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- **Chất lượng:** v1 đúng 1/23 (4.3 %), v2 đúng 21/23 (91.3 %), sau khi sửa KB đúng 23/23. Retrieval là thứ làm nên khác biệt.
- **Chi phí:** v2 dùng 109.0 token/câu so với 56.8 của v1 (gấp 1.9 lần) vì prompt có thêm tài liệu, nên tổng cost cao gấp 1.9 lần (0.000759 so với 0.0004 USD).
- **Latency:** v2 chậm hơn một chút: p95 trong lần eval là 212 ms so với 188 ms của v1 (+24.5 ms, bước retrieval ~20 ms). Eval chỉ có 23 câu nên số này không đủ để kết luận về latency; latency phải lấy từ load test.
- **Cost / câu đúng:** v1 tốn 0.0004 USD cho mỗi câu đúng (chỉ có 1 câu đúng), v2 sau khi sửa tốn 0.0000348 USD, rẻ hơn khoảng 11.5 lần. So "cost / câu" thì v2 đắt gấp 1.9 lần, nhưng người dùng cần câu trả lời **đúng**, nên "cost / câu đúng" mới là chỉ số công bằng để so hai phiên bản: một câu rẻ mà sai là tiền bỏ đi.
- Kết luận: v2 đáng đổi, vì chi phí và latency tăng nhẹ còn accuracy tăng hơn 20 lần (4.3 % lên 100 %).

### 3.1 Quality gate trong CI (Exercise 7.3)

`run_eval.py` thoát với **exit code 1** khi accuracy thấp hơn `--min-accuracy` hoặc có câu regression so với `--baseline`, và exit code 0 khi đạt. CI coi step có exit code khác 0 là fail nên PR không merge được (khi bật required status check cho job này).

Đã chạy thử: `python eval/run_eval.py --url http://localhost:8001 --baseline reports/eval_v2.json` (v1 so với baseline v2) trả **exit code 1**: accuracy 4.3 %, 20 câu regression, `Quality gate: ❌ FAIL`. Còn v2 sau khi sửa trả exit code 0.

Job GitHub Actions (đặt ở `.github/workflows/eval.yml`, chưa thêm vào repo để không kích hoạt CI ngoài yêu cầu):

```yaml
name: quality-gate
on: [pull_request]
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - name: Run agent + eval
        working-directory: 06-lab-complete/benchmark-observability/develop
        run: |
          pip install -r requirements.txt
          AGENT_VERSION=v2 MOCK_ERROR_RATE=0 PORT=8000 python app.py &
          sleep 3
          python eval/run_eval.py --url http://localhost:8000 --min-accuracy 0.85
```

`MOCK_ERROR_RATE=0` để lỗi ngẫu nhiên của mock không làm job fail bất thường (flaky).

---

## 4. Observability stack (production)

Chạy bằng `docker compose -p k5-day14-observability up -d --build ...` trong `06-lab-complete/benchmark-observability/production/`. Máy: Docker Desktop (WSL2), 2 agent mỗi container giới hạn 0.5 CPU / 256 MB. Locust headless tạo tải nền.

### 4.1 Screenshot

Ảnh nằm trong `screenshots/` (chụp trong lúc `AgentHighErrorRate` và `AgentHighLatencyP95` đang firing, có tải Locust 30 user; trên ảnh Grafana error rate 21.96%, p95 1.90 s, 2 instance up). Sau khi chụp, stack đã được dọn bằng `docker compose -p k5-day14-observability down -v`:

- [x] Dashboard Grafana khi đang có tải: `screenshots/grafana-dashboard.png`
- [x] Một trace chậm trong Jaeger: `screenshots/jaeger-slow-trace.png` (tìm theo `trace_id` ở mục 4.3: `aee6031fce34d4b513bbb97d70dcbad8`)
- [x] Một trace lỗi trong Jaeger: `screenshots/jaeger-error-trace.png` (`trace_id` `680c3468447f22be34939778fb892d88`, có event `exception`)
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**: `screenshots/prometheus-alert-firing.png` (thấy `AgentHighErrorRate` và `AgentHighLatencyP95` cùng firing)

Kiểm tra trước đó: unit test alert `promtool test rules prometheus/alert_rules_test.yml` → `SUCCESS`. Prometheus thấy đủ target `agent` (DNS service discovery) ở cả 1, 2 và 3 instance.

**Trả lời Exercise 7.4:**

1. **p95 và avg:** ở lần chạy 1 instance, 100 user (`benchmark-results/scale_1_stats.csv`), avg = 309 ms nhưng p95 = 900 ms và p99 = 1800 ms. Khi bật `MOCK_SLOW_RATE=0.3` (thí nghiệm B) avg = 0.58 s còn p95 = 1.90 s, p99 = 1.98 s. Khoảng cách giữa avg và p95/p99 chính là tail latency: một nhóm nhỏ request chậm kéo đuôi lên nhưng bị trung bình che đi.
2. **Chia traffic giữa các instance:** có chia đều. Trong lần chạy 3 instance, số request `/ask` của mỗi instance trong 2 phút là 2266, 2245 và 2258 (Prometheus `sum by (instance)(increase(http_requests_total{route="/ask"}[2m]))`), lệch dưới 1%, vì Nginx round-robin.
3. **Vì sao input token/s lớn hơn output:** trong 2 phút của lần chạy 3 instance, input = 495.050 token, output = 263.173 (gấp 1.88 lần). Prompt gửi lên LLM gồm system prompt, tài liệu retrieval (agent v2) và câu hỏi, còn output chỉ là một câu trả lời ngắn.
4. **`curl http://localhost:8080/metrics`:** trả `404`. `nginx.conf` có `location = /metrics { return 404; }`. `/metrics` lộ thông tin hệ thống (route, lưu lượng, model, chi phí) nên không public ra ngoài; Prometheus vẫn scrape được vì gọi thẳng từng agent trong mạng nội bộ Docker (`dns_sd_configs`).

### 4.2 Thí nghiệm "phá hệ thống"

Cách làm: đổi biến trong file `.env` rồi `docker compose -p k5-day14-observability up -d --scale agent=2`, Locust headless 30 user chạy suốt. "Thời gian" là số giây từ lúc lệnh `up -d` trả về đến lần đầu thấy alert ở trạng thái `firing` trên `/api/v1/alerts` (poll mỗi 5 giây). Mỗi alert đi qua `pending` trước, thời gian `for` của rule cộng thời gian cửa sổ `rate[1m]` quyết định độ trễ.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | pending sau 27 s, **firing sau 87 s** (lần chạy gộp A+B: 91 s). Error rate đo được 20.3% | Error rate (Golden Signals), req/s theo status |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | pending sau 27 s, **firing sau 146 s** (rule `for: 2m`). p95 = 1.90 s, p99 = 1.98 s, avg = 0.58 s | Latency p50/p95/p99/avg: p95/p99 vọt lên, avg tăng ít hơn |
| C | `LLM_MODEL=mock-llm-large` | Không đo được sạch | `LLMCostBurnRateHigh` **đã firing sẵn** từ trước khi đổi gì: với chỉ 30 user, ước tính chi phí là 2.29 USD/giờ, vượt ngưỡng 2 USD/giờ của rule, nên không phân biệt được tác động của model lớn | Cost USD/giờ. Gợi ý: nâng ngưỡng hoặc tính theo chi phí / request |
| D | `docker pause` agent-1 | `AgentInstanceDown` | pending sau 15 s, **firing sau 47 s** (`for: 30s` + chu kỳ scrape) | Instances up giảm từ 2 xuống 1. Error rate của agent vẫn ~0.6% (xanh) trong khi Nginx trả 29 lỗi 504 trong 90 giây |
| E | `AGENT_VERSION=v1` | **Không có** | Không alert nào (theo dõi 2 phút). Quan sát: tokens/s giảm 1883 → 973, metric retrieval biến mất, p95 0.199 s, error rate 0.5%, trong khi câu trả lời sai | Bảng version đổi sang v1, retrieval hit ratio mất, tokens/s giảm |

Ghi chú cho C: tôi không làm lại với tải thấp hơn, nên chỉ kết luận được rằng ngưỡng 2 USD/giờ quá thấp so với tải 30 user của lab (xem mục 6).

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Metric hạ tầng (latency, error rate, up) đều xanh vì agent vẫn trả 200 nhanh; sai về nội dung không làm metric nào đỏ. Phát hiện bằng chất lượng chứ không phải hạ tầng: (1) chạy eval trên golden dataset trước khi deploy và chặn bằng quality gate (đã thấy ở Exercise 7.3: v1 vs baseline v2 → 20 regression, exit code 1); (2) giám sát liên tục bằng một eval định kỳ (canary) hoặc LLM-as-judge trên mẫu traffic thật, đặt alert khi accuracy giảm; (3) thêm metric nghiệp vụ như retrieval hit ratio (trong thí nghiệm E nó biến mất) và tỉ lệ câu trả lời mặc định chung chung, rồi alert theo chúng; (4) kênh phản hồi từ người dùng (thumbs up/down), và theo dõi phiên bản đang chạy (`agent_info`) sau mỗi lần deploy.

### 4.3 Debug bằng trace

**Trace chậm** (lấy khi `MOCK_SLOW_RATE=0.3`, `trace_id` đã kiểm tra Jaeger và log khớp nhau):

- `trace_id`: `aee6031fce34d4b513bbb97d70dcbad8`
- Tổng thời gian: 1755.3 ms (`POST /ask`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` = 1676.7 ms, tức 95.5% tổng thời gian; `agent.retrieve_context` chỉ 24.1 ms (1.4%). Nút thắt là lời gọi LLM, không phải code của agent.
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T14:53:32.416928+00:00", "level": "INFO", "service": "observable-agent", "instance": "a643e191c85f", "event": "llm_call", "trace_id": "aee6031fce34d4b513bbb97d70dcbad8", "span_id": "bbcc35ed310f4622", "request_id": "46eb96fa39a8", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 95, "output_tokens": 55, "cost_usd": 4.7e-05, "llm_ms": 1676.5}
{"ts": "2026-11-26T14:53:32.417625+00:00", "level": "INFO", "service": "observable-agent", "instance": "a643e191c85f", "event": "http_request", "trace_id": "aee6031fce34d4b513bbb97d70dcbad8", "span_id": "bbcc35ed310f4622", "request_id": "46eb96fa39a8", "method": "POST", "route": "/ask", "status": 200, "ms": 1754.5}
```

**Trace lỗi** (tag `error=true`):

- `trace_id`: `680c3468447f22be34939778fb892d88`, tổng 144.1 ms, HTTP 503.
- Span `chat mock-llm-small` (87.6 ms) có `status=ERROR` và event `exception`: `utils.mock_llm.LLMError: Upstream LLM error: 503 Service Unavailable (mock)`; span cha `agent.run` và `POST /ask` cũng lỗi theo.
- Dòng log tương ứng:

```json
{"ts": "2026-11-26T14:24:53.505120+00:00", "level": "INFO", "service": "observable-agent", "instance": "74b8402bed23", "event": "llm_error", "trace_id": "680c3468447f22be34939778fb892d88", "span_id": "b101e2580ffdc204", "request_id": "9865e5047de3", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
{"ts": "2026-11-26T14:24:53.506709+00:00", "level": "INFO", "service": "observable-agent", "instance": "74b8402bed23", "event": "http_request", "trace_id": "680c3468447f22be34939778fb892d88", "span_id": "b101e2580ffdc204", "request_id": "9865e5047de3", "method": "POST", "route": "/ask", "status": 503, "ms": 142.1}
```

**Một lưu ý về độ tin cậy của số đo trong Jaeger:** khi sắp xếp "Longest First" trong lần chạy tải 100 user, trace đứng đầu là 4112 ms, nhưng log của chính request đó ghi 1700 ms. So sánh 1500 trace: 1476 trace khớp giữa Jaeger và log (chênh trung vị 1 ms); 24 trace lệch đúng ~1912 ms (nhiều trace khác nhau cùng một độ lệch). Nhiều khả năng đồng hồ hệ thống (wall-clock) của WSL bị chỉnh trong lúc các request đó đang chạy, nên span (đo bằng wall-clock) dài ra còn `perf_counter` trong log (đồng hồ monotonic) thì không. Vì thế tôi chỉ dùng trace mà hai nguồn khớp nhau (chênh dưới 5 ms), không dùng trace dài nhất. Đây là giả thuyết từ dữ liệu, tôi chưa kiểm chứng trực tiếp đồng hồ của WSL.

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Lệnh: `docker compose -p k5-day14-observability run --rm --no-deps locust -f /mnt/locust/locustfile.py --host http://nginx --headless -u 100 -r 10 -t 2m --csv /mnt/results/scale_<n>`. File: `benchmark-results/scale_1_stats.csv`, `benchmark-results/scale_3_stats.csv`. Số dưới đây là dòng `/ask` trong các file CSV.

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 52.64 | 210 | 900 | 1800 | 66 / 6802 (0.97%) |
| 3 | 55.07 | 200 | 270 | 1700 | 62 / 7131 (0.87%) |

Xác nhận số instance thật sự chạy trong mỗi lần: Prometheus `count(up{job="agent"}==1)` trong đúng khoảng thời gian chạy trả 1 và 3. Ở lần 3 instance, Nginx chia 2266 / 2245 / 2258 request cho 3 instance.

**Giải thích kết quả:**

- **RPS gần như không đổi (52.6 → 55.1)** vì Locust là tải vòng kín: 100 user, mỗi user nghỉ 0.5 – 2 s (trung bình 1.25 s) giữa các request nên tải được tạo ra tự giới hạn ở khoảng `100 / (1.25 + 0.25) ≈ 65` request/s (cả `/ask` lẫn `/health`). Số RPS bị chặn bởi thời gian nghỉ của người dùng, không phải bởi sức chứa của agent, nên thêm instance không thể làm RPS tăng.
- **p95 cải thiện rõ (900 → 270 ms, gấp 3.3 lần)** vì một instance bị giới hạn 0.5 CPU phải xếp hàng khi nhận ~53 request/s; chia ra 3 instance thì hàng đợi biến mất và p95 quay về gần mức p50 + chút jitter.
- **p50 và p99 gần như không đổi (210 → 200 ms, 1800 → 1700 ms)**: p50 ≈ độ trễ cơ bản của LLM (~200 ms), p99 ≈ 1.5 s request chậm bị chèn cộng độ trễ cơ bản. **Nút thắt của đuôi nằm ở LLM**, không phải ở số instance: panel LLM latency cho p95 = 0.198 s, và 3% request gọi LLM chậm 1.5 s thì thêm instance cũng không rút ngắn được lời gọi chậm đó. Muốn giảm p99 phải xử lý chính các lời gọi LLM chậm (timeout, retry, hedging, cache).
- Failures (~0.9 – 1.0%) là lỗi 503 do mock chủ động tạo (`MOCK_ERROR_RATE=0.01`), không đổi theo số instance.

**Lưu ý phương pháp (lần đo đầu bị loại):** lần đầu tôi chạy đúng lệnh trong tài liệu, `docker compose run locust ...` không có `--no-deps`. Locust `depends_on` nginx → agent nên `run` tự đưa service `agent` về số replica mặc định (`deploy.replicas: 2`): Prometheus cho thấy 2 agent chạy trong lần "scale 1", và agent thứ 3 bị xóa ngay khi lần "scale 3" bắt đầu. Hai lần đó cho 55.46 và 54.97 req/s, p95 350 và 370 ms, gần như giống nhau vì thực tế cả hai đều là 2 instance. Tôi đã bỏ cả hai và chạy lại với `--no-deps`; số trong bảng trên là lần chạy lại.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Số trung bình nói dối, percentile mới đúng:** avg ~240 ms trông ổn trong khi p99 là 1.7 s (`MOCK_SLOW_RATE=0.03`, mục 2.2); chỉ p95/p99 cho thấy nhóm người dùng bị chậm. Thêm instance không cứu được đuôi nếu nút thắt nằm ở lời gọi LLM, nên phải biết đuôi do đâu (trace) trước khi scale.
  2. **Mọi số đo đều cần kiểm tra độ tin cậy:** tôi đã gặp ba lần số đo sai nếu tin ngay: (a) RPS ở `load_test.py` dao động giữa các lần chạy; (b) benchmark "1 instance" thật ra chạy 2 instance vì `docker compose run` kéo lại replica, xác nhận bằng Prometheus `count(up)`; (c) trace "dài nhất" của Jaeger lệch ~2.4 s so với log do đồng hồ hệ thống bị chỉnh. Luôn đối chiếu hai nguồn độc lập.
  3. **Hạ tầng xanh không có nghĩa là agent đúng:** thí nghiệm E (v1) và D (pause một instance) cho thấy metric hạ tầng không bắt được lỗi chất lượng và lỗi ở tầng Nginx. Cần eval chất lượng (quality gate trong CI + canary trên traffic thật) và giám sát cả ở tầng load balancer.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - Alert trên **chất lượng**: accuracy của eval canary định kỳ và retrieval hit ratio (hôm nay chỉ có metric, chưa có alert).
  - Alert **ở tầng Nginx** cho 5xx/504 (thí nghiệm D cho thấy lỗi 504 không xuất hiện trong metric của agent), kèm một synthetic check từ bên ngoài.
  - Alert **p99** và alert theo **saturation** (`agent_in_flight_requests`, CPU) vì p95 < 1 s không bắt được đuôi 1.7 s.
  - **Chỉnh lại ngưỡng cost:** 2 USD/giờ firing ngay ở tải 30 user (2.29 USD/giờ); nên đặt theo chi phí/request hoặc theo ngân sách ngày và dùng `for` dài hơn.
  - Đặt **sampling** cho trace khi traffic lớn, và tăng cường log có `trace_id` đã có để nối với trace.
