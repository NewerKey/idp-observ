# Telemetry Middleware

A FastAPI-based middleware for receiving Jira and GitLab webhook events,
applying deterministic trace correlation, and exporting unified observability signals.

## TO Update with Docker Setup: Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Useful Commands

```bash
# View middleware logs
docker logs -f telemetry-middleware

# View ngrok logs (shows public URL)
docker logs -f ngrok-tunnel

# Rebuild after code changes
docker-compose up --build

# Stop everything
docker-compose down

# Run with full observability stack (Jaeger + Prometheus + Grafana)
docker-compose -f docker-compose.full.yml up --build

```

### 3. Test the endpoints

```bash
# Health check
curl http://localhost:8000/health

# Jira webhook (simulated)
curl -X POST http://localhost:8000/webhooks/jira \
  -H "Content-Type: application/json" \
  -d '{"webhookEvent": "jira:issue_created", "issue": {"key": "TE-9"}}'

# GitLab webhook (simulated)
curl -X POST http://localhost:8000/webhooks/gitlab \
  -H "Content-Type: application/json" \
  -d '{"object_kind": "push", "ref": "refs/heads/TE-9-add-login"}'
```

### 4. Run tests

```bash
pytest tests/ -v
```

## Project Structure

```
telemetry-middleware/
├── app/
│   ├── main.py           # FastAPI entry point
│   ├── routers/
│   │   ├── health.py     # Health check endpoint
│   │   └── webhooks.py   # Webhook receivers
│   ├── schemas/          # Pydantic models
│   ├── services/         # Business logic
│   └── core/             # Configuration
├── tests/
│   └── test_endpoints.py
├── requirements.txt
└── README.md
```

## Endpoints

| Method | Path               | Description           |
| ------ | ------------------ | --------------------- |
| GET    | `/health`          | Health check          |
| POST   | `/webhooks/jira`   | Receive Jira events   |
| POST   | `/webhooks/gitlab` | Receive GitLab events |
