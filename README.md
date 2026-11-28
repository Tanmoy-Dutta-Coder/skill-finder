# SkillFinder

SkillFinder searches GitHub live for AI agent skills and instruction files. Each uncached search calls GitHub's repository and code search APIs in parallel, merges results by repository, and ranks them in memory. Search results are cached in process memory for 10 minutes; there is no stored catalog.

## Features

- Live GitHub repository and code search for Claude, Codex, and Antigravity.
- Query cleanup, typo correction, stopword removal, and editable synonyms.
- In-memory ranking by keyword match, log-scaled stars, recency, and agent match, with an archived repository penalty.
- Ten-minute in-memory TTL cache keyed by agent and normalized keywords.
- FastAPI endpoints for search, suggestions, and supported agents.
- React search interface with autocomplete, filters, sorting, and pagination.

## Requirements

- Python 3.11 or newer.
- Node.js and npm.
- A GitHub personal access token in `backend/.env`. GitHub code search requires authentication.

## Run locally

Create `backend/.env` from `backend/.env.example` and set `GITHUB_TOKEN`. Keep the token private.

Start the backend in one terminal:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend in another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite forwards `/api` requests to `http://127.0.0.1:8000`. API documentation is available at `http://127.0.0.1:8000/docs`.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/api/agents` | Supported agents and install hints |
| `GET` | `/api/search?q=pdf&agent=all` | Search GitHub live |
| `GET` | `/api/suggest?q=rea` | Suggestions from `synonyms.json` |

Search accepts `agent`, `q`, `min_stars`, `updated`, `sort`, `page`, and `per_page`. `agent` can be `all`, `claude`, `codex`, or `antigravity`. Sort values are `relevance`, `stars`, and `recent`.

## Configuration

- `backend/agents_config.json` defines agent names, repository topics, code filenames, and install hints.
- `backend/app/config/synonyms.json` defines query expansions and suggestions.
- `backend/app/config/ranking_config.json` defines ranking weights, normalization, and the archived repository penalty.

GitHub rate limits are returned as HTTP 429 with a `Retry-After` header when GitHub provides that information. Other GitHub failures and network errors return a clear API error. The cache is process-local and clears when the backend restarts.
