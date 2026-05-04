# Enterprise Supervisor Agent System

Multi-agent pipeline: Supervisor → Data Analyst → Writer → Reviewer
- Gemini 2.5 Flash for all LLM calls
- MongoDB Atlas for persistence
- Redis (Docker) for caching
- FastAPI backend API
- Streamlit UI
- Locust load testing

## Project Structure

```
enterprise_supervisor/
├── supervisor/         # FastAPI app + supervisor agent + pipeline
├── agents/             # Data Analyst, Writer, Reviewer
├── code_executor/      # Sandboxed Python execution service
├── store/              # MongoDB + Redis clients
├── streamlit/          # Streamlit Dockerfile
├── tests/              # Load tests
├── mini_project/       # Standalone CLI report generator
├── streamlit_app.py    # Streamlit UI (single file)
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Setup

### 1. Fill in environment variables

```cmd
copy .env.example .env
```

Open `.env` and set:
- `GOOGLE_API_KEY` — from https://aistudio.google.com/apikey
- `MONGO_URI` — MongoDB Atlas connection string

### 2. Build and start all services

```cmd
docker compose build
docker compose up -d
```

### 3. Verify

```cmd
curl http://localhost:8000/health
```

### 4. Open the UI

http://localhost:8501

### 5. Or use the API directly

```cmd
curl -X POST http://localhost:8000/report ^
  -H "Content-Type: application/json" ^
  -d "{\"query\": \"Analyze Q3 sales performance\", \"user_id\": \"demo\"}"
```

## Services

| Service | URL | Description |
|---|---|---|
| Streamlit UI | http://localhost:8501 | Main interface |
| FastAPI | http://localhost:8000 | Backend API |
| API Docs | http://localhost:8000/docs | Swagger |
| Code Executor | http://localhost:8001 | Internal only |
| Redis | localhost:6379 | Cache |

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/report` | POST | Generate a report |
| `/report/{session_id}` | GET | Retrieve saved report |
| `/history/{session_id}` | GET | Get conversation history |
| `/health` | GET | Service health + cache stats |
| `/cache/stats` | GET | Redis statistics |

## Load Testing

```cmd
pip install locust
locust -f tests/load_test.py --host http://localhost:8000
```

Open http://localhost:8089 — set users and spawn rate, then start.

## Stop

```cmd
docker compose down
```

Full reset (deletes Redis data):
```cmd
docker compose down -v
```

## MongoDB Atlas Setup

1. Create a free cluster at https://cloud.mongodb.com
2. Create a database user (Database Access)
3. Allow your IP (Network Access → Add IP Address)
4. Get connection string: Connect → Drivers → copy the URI
5. Replace `<password>` in the URI and paste into `.env` as `MONGO_URI`

Collections and indexes are created automatically on first start.
