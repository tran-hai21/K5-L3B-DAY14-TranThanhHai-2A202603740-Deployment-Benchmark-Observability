# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây lấy từ file JSON/CSV thật trong `reports/` và `benchmark-results/`.

**Họ tên:** Trần Thanh Hải
**MSSV:** 2A202603740
**Môi trường:** CachyOS Linux, kernel 7.3.5, Intel Core i3-1005G1 (4 vCPU / 2 core), 7.5 GB RAM, Python 3.11.18, Docker 29.10.1

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Mock LLM có latency nền ~120 ms + jitter 60 ms; 500 ms cho phép dư địa cho retrieval và xử lý JSON, đồng thời vẫn bắt được tail latency do `MOCK_SLOW_RATE`. |
| Error rate `/ask` | < 2 % | Mock LLM cố tình lỗi ~1 % để mô phỏng upstream chập chờn; 2 % là ngưỡng cảnh báo sớm trước khi người dùng thấy lỗi hàng loạt. |
| Accuracy trên golden dataset | ≥ 100 % | Golden dataset chỉ có 23 câu và đã có đáp án keyword rõ ràng; quality gate đặt 100 % để chặn mọi regression trước khi deploy. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.64 | 192.0 | 218.0 | 1697.3 | 0.00 % | PASS |
| 10 | 37.48 | 199.3 | 232.0 | 1703.6 | 0.00 % | PASS |
| 50 | 95.69 | 212.9 | 667.7 | 1732.8 | 0.00 % | FAIL (p95 > 500 ms) |
| 100 | 57.20 | 669.1 | 3528.1 | 4047.6 | 0.00 % | FAIL (p95 > 500 ms) |

**Nhận xét:** RPS **không** tăng tuyến tính theo concurrency. Từ 1 → 10 → 50, RPS tăng 4.64 → 37.48 → 95.69 vì các request được xử lý song song và phần lớn thời gian là chờ mock LLM (`asyncio.sleep`). Từ 50 → 100, RPS **giảm** còn 57.20 và p95 tăng vọt lên 3.5 s: đây là lúc hàng đợi request vượt khả năng phục vụ của một process trên 4 vCPU, các request phải chờ nhau nên latency tăng phi tuyến. p99 ~1.7 s ở cả 4 mức là dấu hiệu của nhóm request bị `MOCK_SLOW_RATE` làm chậm, không phải do code xử lý.

### 2.2 Tail latency

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 199.7 | 232.4 | 254.6 |
| 0.03 (mặc định) | 229.9 | 243.5 | 1702.6 |
| 0.1 | 327.3 | 1692.4 | 1716.2 |

**Nhận xét:** p99 là chỉ số nhạy nhất với request chậm. Khi slow rate = 0.03, chỉ 3 % request bị chậm nhưng p99 nhảy từ 254.6 ms lên 1702.6 ms, trong khi avg chỉ tăng 30 ms. Khi slow rate = 0.1, hơn 5 % request bị chậm nên p95 cũng nhảy lên 1692.4 ms, còn avg chỉ tăng thêm ~97 ms. Average bị "pha loãng" bởi đa số request nhanh nên che giấu nhóm người dùng bị chậm; SLO phải đặt theo p95/p99 để bảo vệ trải nghiệm của phần đuôi.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | 100 % (23/23) |
| Avg tokens / câu | 57.2 | 109.1 | 113.7 |
| Tổng cost (USD) | 0.000405 | 0.000762 | 0.000790 |
| Cost / câu đúng (USD) | 0.00040515 | 0.00003627 | 0.00003436 |
| Quality gate | FAIL | PASS | PASS |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry HPA vào `KNOWLEDGE_BASE`: "Kubernetes HPA scale số pod dựa trên CPU, memory hoặc custom metrics như RPS hay độ dài hàng đợi." |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry JWT vào `KNOWLEDGE_BASE`: "API key là chuỗi bí mật cố định, không tự hết hạn. JWT là token có chữ ký số, chứa thông tin user và thời điểm hết hạn; server xác minh chữ ký mà không cần tra database." |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
v2 dùng retrieval nên prompt dài hơn: trung bình 109.1 token/câu so với 57.2 của v1 (gần gấp đôi), latency p95 221.1 ms so với 192.0 ms. Tuy nhiên accuracy tăng từ 4.3 % lên 91.3 %, và **cost trên mỗi câu đúng giảm ~11 lần** (0.00040515 → 0.00003627 USD). Sau khi bổ sung 2 tài liệu còn thiếu, v2 đạt 23/23, cost/câu đúng còn 0.00003436 USD và không có regression so với baseline. Bài học: không nên so sánh "cost/câu" mà phải so "cost/câu đúng" — trả thêm token để có câu trả lời đúng rẻ hơn nhiều so với trả ít token nhưng sai.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals) — `screenshots/grafana-dashboard.png`
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian) — `screenshots/jaeger-slow-trace.png`
- [x] Một trace lỗi trong Jaeger (có event `exception`) — `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing** (thực tế đã kích hoạt ≥ 2 alert cùng firing) — `screenshots/prometheus-alert-firing.png`

### 4.1b Trả lời Exercise 7.4 (Observability stack)

1. **Khoảng cách giữa `avg` và `p95`:** Lúc tải ổn định với 3 instance, Prometheus ghi nhận `avg ≈ 238.7 ms` và `p95 ≈ 299.1 ms` (còn khi 1 instance bị bão hòa dưới 100 user, `avg = 361.0 ms` trong khi `p95 = 1400 ms`). Khoảng cách càng rộng chứng tỏ phần đuôi phân phối có các request chậm bất thường (`MOCK_SLOW_RATE`) hoặc đang có hàng đợi CPU làm 5% người dùng chậm nhất chịu latency gấp nhiều lần trung bình.
2. **Nginx có chia đều traffic cho các instance không?** Có. Khi chạy 3 instance và truy vấn `sum by (instance) (rate(http_requests_total{job="agent", route="/ask"}[2m]))` trên Prometheus, lưu lượng chia rất đều: `16.22 req/s`, `17.03 req/s` và `16.51 req/s` nhờ Nginx round-robin + `resolver 127.0.0.11 valid=10s` (`resolve`).
3. **Vì sao `input tokens/s` lớn hơn `output tokens/s`?** Khi bật tải với agent `v2` (RAG), Prometheus đo được `input ≈ 3815.3 tok/s` so với `output ≈ 1994.9 tok/s` (gần gấp đôi) vì mỗi lần gọi LLM, agent v2 ghép thêm `SYSTEM_PROMPT` và đoạn tài liệu truy xuất từ `KNOWLEDGE_BASE` vào prompt đầu vào.
4. **`curl http://localhost:8080/metrics` trả về gì và vì sao?** Trả về **`HTTP 404 Not Found`**. Trong `nginx/nginx.conf` có rule `location = /metrics { return 404; }` nhằm chặn truy cập công khai ra ngoài internet (tránh lộ thông tin route, RPS, version, chi phí); chỉ Prometheus trong mạng nội bộ Docker (`obs_net`) mới scrape trực tiếp `agent:8000/metrics`.

### 4.2 Thí nghiệm "phá hệ thống"

*(Đã chạy `promtool test rules /p/alert_rules_test.yml` → `SUCCESS` trước khi thực nghiệm.)*

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | **78.1 s** (`pending` ở 18.0 s, `for: 1m`) | Error rate / Golden Signals & LLM calls ok/error |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | **141.2 s** (`pending` ở 24.0 s, `for: 2m`) | Latency & Traffic (p95 / p99) |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` | **138.2 s** (`pending` ở 18.0 s, `for: 2m`) | Cost USD/giờ & LLM p95 |
| D | `docker pause` 1 instance (`agent-2`) | `AgentInstanceDown` | **39.1 s** (`pending` ở 9.0 s, `for: 30s`) | Instances up & Requests/s theo instance |
| E | `AGENT_VERSION=v1` | Không có alert mới | — | Version (`agent_info`) & retrieval hit ratio |

*(Ghi chú thí nghiệm D: dùng `docker pause` vì container vẫn còn trong Docker DNS nhưng không phản hồi scrape → Prometheus đánh dấu `up == 0`; nếu dùng `docker stop` container biến mất khỏi DNS nên Prometheus không báo down. Ngoài ra, các lỗi `504` do Nginx timeout không tăng bộ đếm lỗi trên metric của chính agent nên production cần giám sát thêm ở tầng load balancer / synthetic check.)*

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**
Sự cố chất lượng (đổi model/phiên bản làm câu trả lời kém đi) không làm các metric hạ tầng như latency, error rate, CPU hay cost đỏ, nên alert hạ tầng không bắt được. Phải phát hiện bằng **eval định kỳ trên golden dataset** (quality gate trong CI/CD) và **giám sát chất lượng online**: chấm điểm mẫu câu trả lời, theo dõi tỉ lệ người dùng bấm "không hữu ích"/fallback, hoặc dùng LLM-as-judge trên một phần traffic. Khi accuracy giảm quá ngưỡng, pipeline eval fail và chặn deploy; trong production thì bắn alert riêng cho quality SLI.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất tìm được trong Jaeger (`service=observable-agent`):

- `trace_id`: `e5f2ff0c49f39eae556594d709b3de4f`
- Tổng thời gian (`POST /ask`): **1729.2 ms** (`agent.run`: `1726.0 ms`, `agent.retrieve_context`: `25.4 ms`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (**1700.2 ms**, **~98.3%**)
- Dòng log tương ứng (grep từ `docker compose -p k5-day14-observability logs agent` theo `trace_id`):

```json
{"ts": "2026-11-27T12:37:50.583077+00:00", "level": "INFO", "service": "observable-agent", "instance": "cda6f24c755a", "event": "llm_call", "trace_id": "e5f2ff0c49f39eae556594d709b3de4f", "span_id": "0a9c234bf6ee07b6", "request_id": "bc7250c7f042", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 95, "output_tokens": 55, "cost_usd": 4.7e-05, "llm_ms": 1699.0}
```

*(Trace lỗi tham khảo trong Jaeger có event `exception`: `trace_id = 71c7fc13759d72cfa39b9f10d14ed623`, `event = "llm_error"`, `"Upstream LLM error: 503 Service Unavailable (mock)"`.)*

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu `Aggregated` lấy trực tiếp từ `benchmark-results/scale_1_stats.csv` và `benchmark-results/scale_3_stats.csv`:

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 61.13 | 210 | 1300 | 1900 | 57 / 7289 (0.78 %) |
| 3 | 65.38 | 200 | 290 | 1700 | 80 / 7796 (1.03 %) |

*(Nếu xét riêng endpoint `POST /ask` trong cùng hai file CSV: 1 instance đạt `55.32 RPS`, `p50=210 ms`, `p95=1400 ms`, `p99=1900 ms`, `57/6597` fails (`0.86 %`); 3 instances đạt `59.25 RPS`, `p50=200 ms`, `p95=300 ms`, `p99=1700 ms`, `80/7065` fails (`1.13 %`).)*

**Giải thích kết quả:** Scale từ 1 lên 3 instance **cải thiện rất mạnh p95** (giảm từ `1300 ms` xuống `290 ms` trên Aggregated, và `1400 ms → 300 ms` trên `POST /ask`), vì mỗi container bị giới hạn `0.5 CPU`: với 100 users đồng thời, 1 container bị bão hòa CPU/hàng đợi (ngay cả `/health` cũng bị đẩy lên p95 `470 ms`), còn khi chia sang 3 container thì hàng đợi biến mất hoàn toàn. Trong khi đó, **p99 vẫn ở mức ~1700 ms** và **RPS chỉ tăng nhẹ (~61 → ~65)** vì: (1) user Locust có think-time `0.5–2 s` giữa các request nên tổng lượng tải từ 100 user có giới hạn trên, và (2) nút thắt của phần đuôi (`p99`) nằm ở **độ trễ mock LLM (`MOCK_SLOW_RATE=0.03`, ~1.7 s)** và tỉ lệ lỗi upstream cố định ~1 % — scale thêm instance không làm từng lời gọi LLM chạy nhanh hơn.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. **Percentile quan trọng hơn average.** Với cùng một hệ thống, avg có thể chỉ tăng vài chục ms trong khi p99 tăng gần 1.5 s; nếu chỉ nhìn average sẽ bỏ qua nhóm người dùng bị chậm.
  2. **Phải đo chất lượng, không chỉ đo hạ tầng.** v1 và v2 có latency/error rate gần như nhau nhưng accuracy khác nhau 4.3 % so với 91.3 %; alert hạ tầng không phát hiện được regression chất lượng.
  3. **Cost/câu đúng mới là chỉ số kinh tế.** v2 tốn gần gấp đôi token mỗi câu nhưng rẻ hơn ~11 lần trên mỗi câu trả lời đúng.

