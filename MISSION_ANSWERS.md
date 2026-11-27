# Day 14 Lab — Mission Answers

> **Họ tên:** Trần Thanh Hải  
> **MSSV:** 2A202603740  
> **Lớp:** K5-L3B

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns phát hiện trong `01-localhost-vs-production/develop/app.py`

Đọc `01-localhost-vs-production/develop/app.py` và đối chiếu với `01-localhost-vs-production/production/app.py` (`config.py`), có ít nhất **7 anti-pattern**:

1. **Hardcode secrets trong source code** (`develop/app.py` dòng 17–18): `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`. Nếu push lên GitHub, secret lộ ngay trong lịch sử commit. Bản `production/config.py` (dòng 27–35) đọc toàn bộ từ biến môi trường (`os.getenv`).
2. **In secret ra log** (`develop/app.py` dòng 34): `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` làm lộ API key vào stdout/log aggregator. Bản `production/app.py` (dòng 111–122) chỉ log độ dài câu hỏi, IP, độ dài phản hồi — tuyệt đối không log secret.
3. **Hardcode cấu hình theo môi trường** (`develop/app.py` dòng 21–22): `DEBUG = True`, `MAX_TOKENS = 500` viết cứng trong code; muốn đổi giữa dev/staging/prod phải sửa code. Bản `production/config.py` (dòng 15–46) gom vào `Settings` đọc từ env và có `validate()` fail-fast khi thiếu `AGENT_API_KEY` ở môi trường `production`.
4. **Dùng `print()` thay vì structured logging** (`develop/app.py` dòng 33–34, 38, 48): log dạng chuỗi tự do khó parse, không có timestamp/level chuẩn. Bản `production/app.py` (dòng 28–32, 49–55, 111–122) dùng `logging` + JSON format để Datadog/Loki/ELK lọc được.
5. **Không có endpoint `/health` và `/ready`** (`develop/app.py` dòng 42–43): platform/orchestrator không biết container còn sống hay sẵn sàng nhận traffic chưa. Bản `production/app.py` (dòng 135–161) có cả `/health` (liveness) và `/ready` (readiness, trả `503` khi chưa sẵn sàng).
6. **Bind `localhost`, cứng `port=8000`, bật `reload=True`** (`develop/app.py` dòng 51–53): `host="localhost"` khiến container không nhận kết nối từ bên ngoài; `port=8000` bỏ qua `PORT` do Railway/Render cấp; `reload=True` tốn CPU/RAM và nguy hiểm trên production. Bản `production/app.py` (dòng 196–198) dùng `0.0.0.0`, `PORT` env và `reload=settings.debug`.
7. **Không có lifecycle / graceful shutdown và không validate input** (`develop/app.py` dòng 31, 47–54): tắt tiến trình đột ngột có thể cắt ngang request đang xử lý; nhận `question` qua query param không kiểm tra rỗng. Bản `production/app.py` (dòng 39–67, 102–108, 180–189) dùng `lifespan` + bắt `SIGTERM`, thêm CORS middleware và trả HTTP `422` khi thiếu `question`.

### Exercise 1.2: Kết quả chạy bản `develop` và `production`

Chạy `01-localhost-vs-production/develop/app.py` và gọi qua query param:

```bash
curl -i -s -X POST "http://localhost:8000/ask?question=Hello"
```

Kết quả thực tế:

```http
HTTP/1.1 200 OK
date: Fri, 27 Nov 2026 11:01:51 GMT
server: uvicorn
content-length: 126
content-type: application/json

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Chạy `01-localhost-vs-production/production/app.py` và kiểm tra `/health`, `/ready`, `/ask`:

```json
// GET /health
{"status":"ok","uptime_seconds":0.3,"version":"1.0.0","environment":"development","timestamp":"2026-11-27T11:01:52.949343+00:00"}

// GET /ready
{"ready":true}

// POST /ask (-d '{"question":"Hello"}')
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","model":"gpt-4o-mini"}
```

### Exercise 1.3: Bảng so sánh Develop vs Production

| Feature | Develop (`develop/app.py`) | Production (`production/app.py`) | Tại sao quan trọng? |
| --- | --- | --- | --- |
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG=True`, `port=8000` | Đọc qua `Settings` từ env vars (`config.py`), `validate()` fail-fast khi thiếu secret ở `production` | Tránh lộ secret lên Git; đổi cấu hình giữa dev/staging/prod không cần sửa code |
| **Network binding** | `host="localhost"`, `port=8000`, `reload=True` | `host="0.0.0.0"`, `PORT` từ env, `reload=settings.debug` | Trong Docker/cloud, bind `localhost` không nhận traffic ngoài; platform inject `PORT` động |
| **Health / Readiness** | Không có | `GET /health` (liveness) và `GET /ready` (`503` nếu chưa sẵn sàng) | Platform biết khi nào container chết để restart và khi nào sẵn sàng để route traffic |
| **Logging** | `print()` tự do, in cả API key ra stdout | `logging` định dạng JSON, không log secret | Log aggregators dễ index/tìm kiếm theo field và không làm rò rỉ thông tin nhạy cảm |
| **Shutdown** | Tắt đột ngột | `lifespan` shutdown + bắt `SIGTERM`, chờ request đang chạy | Không làm rớt request của người dùng khi deploy phiên bản mới hoặc scale down |
| **Input & CORS** | Query param `question: str`, không kiểm soát CORS | JSON body kiểm tra `question` rỗng (`422`), `CORSMiddleware` giới hạn origin/method | Giao diện API chuẩn REST, chặn request lỗi sớm và hạn chế truy cập cross-origin trái phép |

---

## Part 2: Docker

### Exercise 2.1: Đọc `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (dòng 8) — bản Debian + Python đầy đủ (~1 GB), chứa nhiều công cụ build không cần thiết lúc chạy thật.
2. **Working directory:** `/app` (`WORKDIR /app`, dòng 11) — mọi lệnh `COPY`, `RUN`, `CMD` sau đó đều lấy `/app` làm thư mục hiện hành.
3. **Vì sao `COPY 02-docker/develop/requirements.txt .` và `pip install` đứng trước `COPY ... app.py`:** Docker cache từng layer theo thứ tự; dependencies ít thay đổi hơn source code nên đặt bước cài thư viện trước giúp tái sử dụng layer cache mỗi lần sửa `app.py`, tránh phải tải và cài lại toàn bộ package.
4. **`CMD` vs `ENTRYPOINT`:** `CMD` định nghĩa lệnh/tham số mặc định và **có thể bị ghi đè** dễ dàng khi chạy `docker run <image> <lệnh-khác>`; còn `ENTRYPOINT` cố định file thực thi chính của container, mọi tham số truyền thêm lúc `docker run` (hoặc trong `CMD`) sẽ được nối vào sau `ENTRYPOINT`.

### Exercise 2.2: Build và chạy container bản `develop`

Build từ gốc repo bằng `docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .` và chạy `docker run -d -p 8000:8000 my-agent:develop`.

Kết quả gọi container:

```bash
curl -s http://localhost:8000/health
# {"status":"ok","uptime_seconds":0.1,"container":true}

curl -s -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
# {"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3: Multi-stage build & So sánh dung lượng image

Trong `02-docker/production/Dockerfile`:
- **Stage 1 (`builder`):** dùng `python:3.11-slim`, cài `gcc`, `libpq-dev` và `pip install --user` vào `/root/.local`.
- **Stage 2 (`runtime`):** khởi tạo mới hoàn toàn từ `python:3.11-slim`, chỉ `COPY --from=builder /root/.local` và code ứng dụng, tạo non-root user `appuser`, cấu hình `HEALTHCHECK` và chạy `uvicorn` với 2 workers.
- **Lý do nhỏ hơn nhiều:** toàn bộ compiler (`gcc`, header `libpq-dev`, cache build của apt/pip) nằm lại ở stage `builder` và bị loại bỏ khỏi image cuối cùng.

Số liệu đo thực tế bằng `docker images my-agent`:

| Image | Tag | Dung lượng đo được |
| --- | --- | ---: |
| `my-agent` | `develop` | **1.66 GB** |
| `my-agent` | `advanced` | **237 MB** |

- **Chênh lệch:** giảm `1.66 GB → 237 MB` (giảm **~85.7%**, tức nhỏ hơn gần 7 lần).

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)

Sơ đồ kiến trúc các service (giao tiếp qua network `internal`):

```text
Client ──(:80 / :443)──▶ Nginx (reverse proxy, rate limit 10r/s, security headers)
                            │
                            ▼ (:8000)
                          Agent (FastAPI runtime, depends_on redis & qdrant healthy)
                            ├──▶ Redis (:6379, redis:7-alpine, cache/rate limit)
                            └──▶ Qdrant (:6333, qdrant:v1.9.0, vector DB cho RAG)
```

Chạy `docker compose -p k5-day14-docker up -d --build` (sau khi `touch .env.local`):

```text
NAME                       SERVICE   STATUS                            PORTS
k5-day14-docker-agent-1    agent     Up 2 seconds (health: starting)   8000/tcp
k5-day14-docker-nginx-1    nginx     Up 2 seconds                      0.0.0.0:80->80/tcp, [::]:80->80/tcp, 0.0.0.0:443->443/tcp, [::]:443->443/tcp
k5-day14-docker-qdrant-1   qdrant    Up 13 seconds (healthy)           6333-6334/tcp
k5-day14-docker-redis-1    redis     Up 13 seconds (healthy)           6379/tcp
```

Test qua Nginx (cổng 80):

```bash
curl -s http://localhost/health
# {"status":"ok","uptime_seconds":0.7,"version":"2.0.0","timestamp":"2026-11-27T11:07:00.452978"}

curl -s -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question":"Explain microservices"}'
# {"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 (`06-lab-complete/`) lên Railway

- **Nền tảng:** Railway (Project `Lab14_L3B`, service `meticulous-victory` + managed `Redis`)
- **Public URL:** `https://meticulous-victory-production-8cdea93f.up.railway.app`
- **Screenshot:** `screenshots/dashboard.png`, `screenshots/running.png`, `screenshots/test.png` (chi tiết lệnh test & biến môi trường xem tại `DEPLOYMENT.md`).
- **Kết quả kiểm tra 4 lệnh CP6 trên URL public:**
  ```text
  GET  /health               -> 200  ({"status":"ok","environment":"production",...})
  GET  /ready                -> 200  ({"status":"ready","redis":"ok"})
  POST /ask (không key)      -> 401  ({"detail":"Invalid or missing API key"})
  POST /ask (có X-API-Key)   -> 200  ({"question":"Hello","answer":...,"usage":{...}})
  ```

### So sánh `06-lab-complete/railway.toml` và `06-lab-complete/render.yaml`

| Tiêu chí | `railway.toml` | `render.yaml` |
| --- | --- | --- |
| **Định dạng & vai trò** | TOML (`[build]`, `[deploy]`) cấu hình build & runtime cho 1 service trên Railway | YAML (`services:`) — Infrastructure-as-Code (Blueprint) khai báo toàn bộ service (và có thể thêm DB/Redis) trên Render |
| **Build config** | `builder = "DOCKERFILE"`, `dockerfilePath = "Dockerfile"` | `type: web`, `runtime: docker`, `plan: free` |
| **Health check & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout = 100`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries = 3` | `healthCheckPath: /health` (Render tự quản lý restart/zero-downtime deploy dựa trên health check) |
| **Biến môi trường & Secret** | Không khai báo trong `railway.toml`; biến & secret được đặt riêng trên Railway Dashboard hoặc `railway variables set` | Khai báo ngay trong `envVars:` — biến thường đặt `value: ...`, còn secret (`AGENT_API_KEY`, `REDIS_URL`) dùng `sync: false` (hoặc `generateValue: true`) để nhập trên dashboard mà không commit giá trị thật |

**Vì sao khác nhau:** Railway thiên về workflow nhanh theo từng service (CLI/Dashboard quản lý env và plugin Redis tách riêng khỏi `railway.toml`), còn Render Blueprint dùng `render.yaml` để đồng bộ cả cấu trúc dịch vụ, gói tài nguyên và danh sách biến môi trường trực tiếp từ Git repo.

### Exercise 3.3: GCP Cloud Run CI/CD (`03-cloud-deployment/production-cloud-run/`)

Đọc `cloudbuild.yaml` và `service.yaml`, pipeline CI/CD trên GCP đi qua 4 bước tuần tự (`waitFor`):
1. **`test` (`python:3.11-slim`):** cài dependencies từ `requirements.txt` + `pytest` và chạy `pytest tests/ -v --tb=short` — fail là dừng pipeline.
2. **`build` (`gcr.io/cloud-builders/docker`):** build Docker image với layer cache (`--cache-from`), gắn 2 tag `$COMMIT_SHA` và `latest`.
3. **`push` (`gcr.io/cloud-builders/docker`):** đẩy các tag của image lên Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy` (`gcr.io/cloud-builders/gcloud`):** deploy lên Cloud Run (`asia-southeast1`) với `min-instances=1`, `max-instances=10`, `512Mi` RAM, `1` CPU và nạp secret từ Secret Manager (`--set-secrets`); kết hợp `service.yaml` (Knative Service IaC) quy định `containerConcurrency: 80`, `livenessProbe` (`/health`), `startupProbe` (`/ready`) và `secretKeyRef`.

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **Kiểm tra ở đâu:** hàm `verify_api_key` đọc header `X-API-Key` thông qua `APIKeyHeader(name="X-API-Key", auto_error=False)` và được gắn làm FastAPI dependency (`Depends(verify_api_key)`) vào route `POST /ask` (dòng 39–54, 70).
- **Khi thiếu hoặc sai key:** thiếu key trả HTTP `401` (`Missing API key`), sai key trả HTTP `403` (`Invalid API key`) — lưu ý ở bài Part 6 chuẩn hóa cả thiếu và sai về `401`.
- **Cách rotate key:** thay đổi biến môi trường `AGENT_API_KEY` trên platform và restart/rollout; trong thực tế có thể hỗ trợ danh sách key hợp lệ (key cũ + key mới song song trong giai đoạn chuyển tiếp) rồi gỡ key cũ khi client đã cập nhật xong.

Chạy với `AGENT_API_KEY=secret-key-123`:

```http
# Không có key:
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

# Sai key:
HTTP/1.1 403 Forbidden
content-type: application/json

{"detail":"Invalid API key."}

# Có key (X-API-Key: secret-key-123):
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

1. **Lấy JWT từ `POST /auth/token` với tài khoản `student` / `demo123` (đã che token):**
   ```json
   {"access_token": "<REDACTED_JWT>", "token_type": "bearer", "expires_in_minutes": 60, "hint": "Include in header: Authorization: Bearer <REDACTED>"}
   ```
   - `auth.py` ký JWT bằng thuật toán `HS256` chứa `sub` (username), `role`, `iat`, `exp` (60 phút). Khi gọi `/ask`, server verify chữ ký token mà không cần truy vấn DB mỗi request.
2. **Đọc `rate_limiter.py`:**
   - **Thuật toán:** **Sliding Window Counter** (trong bản demo dùng `collections.deque` lưu timestamps trong cửa sổ 60 giây và loại bỏ timestamp cũ hơn `now - 60`; trong Part 6 dùng Redis Sorted Set `ZSET` để chia sẻ state giữa nhiều worker/instance).
   - **Giới hạn:** tài khoản role `user` (`student`) tối đa **10 requests/phút** (`rate_limiter_user`); role `admin` (`teacher`) là **100 requests/phút** (`rate_limiter_admin`).
   - **Bypass/nâng hạn mức cho admin:** `app.py` (dòng 141) chọn limiter theo `role` (`rate_limiter_admin if role == "admin" else rate_limiter_user`); có thể bỏ qua check `limiter.check()` hoàn toàn với `role == "admin"` nếu muốn bypass.
3. **Kết quả vòng lặp 12 request liên tiếp bằng Bearer token của `student` (đã che token):**
   ```text
   Req 1  -> HTTP 200 | ... "requests_remaining":9
   Req 2  -> HTTP 200 | ... "requests_remaining":8
   ...
   Req 10 -> HTTP 200 | ... "requests_remaining":0
   Req 11 -> HTTP 429 | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
   Req 12 -> HTTP 429 | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
   ```
   Output `curl -i` khi chạm ngưỡng `429`:
   ```http
   HTTP/1.1 429 Too Many Requests
   date: Fri, 27 Nov 2026 11:02:18 GMT
   server: uvicorn
   x-ratelimit-limit: 10
   x-ratelimit-remaining: 0
   x-ratelimit-reset: 1795777399
   retry-after: 59
   content-length: 98
   content-type: application/json
   x-content-type-options: nosniff
   x-frame-options: DENY
   x-xss-protection: 1; mode=block
   referrer-policy: strict-origin-when-cross-origin

   {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
   ```

### Exercise 4.4: Cost Guard (`cost_guard.py`)

- **Cách hoạt động:**
  - **Trước khi gọi LLM (`check_budget`):** đọc tổng chi phí tích lũy từ kho lưu trữ (`Redis` trong production hoặc `_records` trong demo). Nếu vượt ngưỡng ngày (`DAILY_BUDGET_USD`) hoặc ngưỡng tháng (`MONTHLY_BUDGET_USD`), từ chối ngay bằng **HTTP `402 Payment Required`** (không gọi LLM, không tốn thêm tiền). Ở ngưỡng cảnh báo (`80%`), ghi log cảnh báo.
  - **Sau khi gọi LLM (`record_cost` / `record_usage`):** tính tiền theo công thức `(input_tokens / 1000) * PRICE_INPUT_PER_1K + (output_tokens / 1000) * PRICE_OUTPUT_PER_1K`, cộng dồn vào key theo ngày (`cost:daily:YYYY-MM-DD`, TTL 2 ngày) và theo tháng (`cost:monthly:YYYY-MM`, TTL 32 ngày) bằng `INCRBYFLOAT`.
- **Vì sao cần cả Rate Limit lẫn Cost Guard:** Rate Limit kiểm soát **tốc độ** (request/phút, chống spam/DDoS, bảo vệ CPU/I/O), còn Cost Guard kiểm soát **tiền** (chi phí token tích lũy theo ngày/tháng). Một người dùng vẫn có thể gửi dưới 10 req/phút nhưng gửi prompt cực dài với model đắt liên tục cả ngày làm cạn ngân sách nếu thiếu Cost Guard.

---

## Part 5: Scaling & Reliability

### Exercise 5.1 & 5.2: Health Check, Readiness & Graceful Shutdown (`05-scaling-reliability/develop/app.py`)

- **Phân biệt `/health` (Liveness) vs `/ready` (Readiness):**
  - `/health`: trả lời câu hỏi *"process/container còn sống không?"* — luôn trả `200` khi tiến trình còn hoạt động bình thường (kể cả khi Redis/DB tạm gián đoạn). Nếu fail, orchestrator sẽ restart container.
  - `/ready`: trả lời câu hỏi *"instance đã sẵn sàng nhận traffic chưa?"* — kiểm tra điều kiện khởi tạo và các dependency bắt buộc (Redis, DB) và trạng thái không đang shutdown. Trả `503` khi đang khởi động, đang shutdown hoặc mất kết nối dependency để Load Balancer ngừng đẩy request mới vào instance đó mà không kill oan process.
- **Test thực tế `/health`, `/ready` và `SIGTERM` khi đang có request `/ask`:**
  ```json
  // GET /health
  {"status":"ok","uptime_seconds":0.5,"version":"1.0.0","environment":"development","timestamp":"2026-11-27T11:07:45.555690+00:00","checks":{"memory":{"status":"ok","used_percent":65.7}}}

  // GET /ready
  {"ready":true,"in_flight_requests":1}

  // POST /ask?question=Long%20task (bắn kill -TERM ngay sau khi gửi)
  {"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
  ```
  Log server cho thấy request đang chạy vẫn trả **`200 OK`** trước khi quá trình shutdown hoàn tất:
  ```text
  INFO:     Shutting down
  INFO:     127.0.0.1:32840 - "POST /ask?question=Long%20task HTTP/1.1" 200 OK
  INFO:     Waiting for application shutdown.
  2026-11-27 18:07:48,675 INFO 🔄 Graceful shutdown initiated...
  2026-11-27 18:07:48,675 INFO ✅ Shutdown complete
  INFO:     Application shutdown complete.
  INFO:     Finished server process [7542]
  ```

### Exercise 5.3 – 5.5: Stateless Design & Load Balancing (`05-scaling-reliability/production/`)

- **Vì sao state trong RAM hỏng khi scale nhiều instance:** mỗi container/worker có vùng nhớ riêng (`_memory_store`). Nếu Nginx chia request 1 vào `agent-1` (lưu lịch sử hội thoại trong RAM của `agent-1`) rồi request 2 của cùng session bị định tuyến sang `agent-2`, `agent-2` sẽ không thấy lịch sử cũ.
- **Cách sửa trong `production/app.py`:** lưu toàn bộ session vào Redis (`_redis.setex(f"session:{session_id}", 3600, json.dumps(data))` và đọc lại qua `_redis.get(...)`). Mọi instance đều đọc/ghi chung một Redis nên hoàn toàn stateless.
- **Kết quả chạy `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py` (cổng `8080`, endpoint `POST /chat`):**
  ```text
  Session ID: 0ec9be90-637b-480c-9bed-74f76776e054

  Request 1: [instance-f01a3c] -> Q: What is Docker?
  Request 2: [instance-13edac] -> Q: Why do we need containers?
  Request 3: [instance-f01a3c] -> Q: What is Kubernetes?
  Request 4: [instance-b4c10b] -> Q: How does load balancing work?
  Request 5: [instance-13edac] -> Q: What is Redis used for?
  ------------------------------------------------------------
  Total requests: 5
  Instances used: {'instance-f01a3c', 'instance-b4c10b', 'instance-13edac'}
  ✅ All requests served despite different instances!

  --- Conversation History ---
  Total messages: 10
  ✅ Session history preserved across all instances via Redis!
  ```
  **Giải thích:** Nginx phân tải đều qua cả 3 instance (`instance-f01a3c`, `instance-13edac`, `instance-b4c10b`), nhưng khi truy vấn `/chat/{session_id}/history`, toàn bộ 10 messages (5 câu hỏi + 5 câu trả lời) vẫn nguyên vẹn nhờ session lưu tập trung trên Redis.

---

## Part 6: Final Project (`06-lab-complete/`)

Chạy `python check_production_ready.py` (chế độ đầy đủ có Docker) trong `06-lab-complete/`:

- Thời gian build image: **40s**, dung lượng image: **235 MB** (< 500 MB), `docker stop` thoát với `exit code 0` trong **0.4s**.

```text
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
```

---

## AI log

* **Giai đoạn chuẩn bị & Part 6 (`06-lab-complete/`):**
  * **Hỏi/Nhờ AI:** Rà soát các file TODO trong `06-lab-complete/` (`app/main.py`, `app/config.py`, `app/auth.py`, `app/rate_limiter.py`, `app/cost_guard.py`, `app/redis_client.py`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`) theo bảng hợp đồng và quy ước trong `06-lab-complete/README.md`.
  * **Kiểm tra & tự xác minh:** Chạy `python check_production_ready.py` bản đầy đủ với Docker tại `06-lab-complete/`, xác minh toàn bộ 43/43 checks và 12/12 tiêu chí đều `✅` (image 235 MB, Redis stateless sau restart, `401`/`429`/`402`, SIGTERM exit code 0).
* **Giai đoạn Part 1, 2, 4, 5 & biên soạn `MISSION_ANSWERS.md`:**
  * **Hỏi/Nhờ AI:** Đọc code mẫu các Part 1–5, chạy thực nghiệm các script/container kiểm chứng và tổng hợp bảng đối chiếu, giải thích kiến trúc.
  * **Kiểm tra & tự xác minh:** Trực tiếp chạy tất cả lệnh test (`curl`, `docker build`, `docker images`, `docker compose -p ...`, `kill -TERM`, `test_stateless.py`), đối chiếu từng con số dung lượng (1.66 GB vs 237 MB), HTTP status (`401`/`403`/`200`/`429`) và danh sách instance trước khi ghi vào báo cáo; che toàn bộ JWT trước khi lưu vào file.
* **Giai đoạn Part 3/6 Cloud Deployment & Part 7 Observability:**
  * **Hỏi/Nhờ AI:** Hỗ trợ cấu hình deploy service `06-lab-complete/` lên Railway (`meticulous-victory`), chạy benchmark Locust headless (`scale=1`, `scale=3`), đo thời gian các thí nghiệm alert, truy vấn Jaeger API & log JSON, và sửa lỗi `PYTHONUSERBASE` trong `06-lab-complete/benchmark-observability/production/Dockerfile` để non-root user `agent` nạp được `uvicorn`.
  * **Kiểm tra & tự xác minh:** Tự kiểm tra 4 endpoint public trên Railway (`200 / 200 / 401 / 200`) và `check_production_ready.py --public-url` (`PASS 12/12`, `44/44 checks`), tự kiểm tra unit test `promtool`, trực tiếp mở Grafana/Jaeger/Prometheus chụp ảnh kiểm chứng và đối chiếu toàn bộ số liệu `BENCHMARK_REPORT.md` khớp với `reports/*.json` và `benchmark-results/*.csv`.
