# Deployment

SkillFinder consists of a FastAPI backend and a Vite-built React frontend. Searches call GitHub's REST API directly. The application has no persistent storage; its 10-minute search cache lives in backend process memory.

## Backend

1. Install Python 3.11 or newer.
2. Install the packages from `backend/requirements.txt`.
3. Set `GITHUB_TOKEN` in the backend environment (for example, `backend/.env`). GitHub code search requires a token.
4. Start the API from the `backend` directory:

   ```sh
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

Expose the API over HTTPS through your deployment platform or reverse proxy. Keep the token in the backend environment and do not expose it to the frontend.

## Frontend

Build the app from `frontend` with `npm ci && npm run build`, then serve the generated `frontend/dist` directory using a static web host. Configure the host or reverse proxy to forward `/api` requests to the backend. For local development, Vite already proxies `/api` to `http://127.0.0.1:8000`.

## API endpoints

- `GET /health`
- `GET /api/agents`
- `GET /api/search`
- `GET /api/suggest`

GitHub rate-limit responses are returned as HTTP 429 and include `Retry-After` when available. The in-memory cache is per process and resets on restart.
