# Deployment Information

## Public URL
https://meticulous-victory-production-8cdea93f.up.railway.app

## Platform
Railway (Project: `Lab14_L3B`, Service: `meticulous-victory`, Database: `Redis`)

## Test Commands

### 1. Health Check (`/health` → 200)
```bash
curl -sS https://meticulous-victory-production-8cdea93f.up.railway.app/health
# {"status":"ok","environment":"production","uptime_seconds":123.6}
```

### 2. Readiness Check (`/ready` → 200)
```bash
curl -sS https://meticulous-victory-production-8cdea93f.up.railway.app/ready
# {"status":"ready","redis":"ok"}
```

### 3. API Test — Không có API key (`/ask` → 401)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST \
  https://meticulous-victory-production-8cdea93f.up.railway.app/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
# 401
```

### 4. API Test — Có API key (`/ask` → 200)
```bash
curl -sS -X POST https://meticulous-victory-production-8cdea93f.up.railway.app/ask \
  -H "X-API-Key: YOUR_AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# {"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"input_tokens":1,"output_tokens":24,"cost_usd":1.455e-05},"request_id":"2107a4a0779c"}
```

### 5. Self-check 4 lệnh CP6 (chỉ in HTTP status)
```bash
BASE="https://meticulous-victory-production-8cdea93f.up.railway.app"
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"   # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"    # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # 200
```

## Environment Variables Set (trên Railway Dashboard, không commit giá trị thật)
- `PORT` (Railway tự cấp)
- `REDIS_URL` (tham chiếu tới service `Redis` trên Railway)
- `AGENT_API_KEY` (secret đặt trên Railway)
- `ENVIRONMENT=production`
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `MONTHLY_BUDGET_USD=30.0`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
