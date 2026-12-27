# KRIKBUZZ LIVE

KRIKBUZZ LIVE is a responsive cricket fan application with a live independent demo simulator. The simulator is clearly labelled and must not be confused with official professional cricket data.

## Implemented in this build
- React + TypeScript responsive home page and match centre.
- FastAPI backend with OpenAPI docs.
- Persistent SQLite storage for users, balls, predictions and chat.
- Password hashing and signed expiring bearer tokens.
- Independent demo ball simulator with legal-ball tracking and WebSocket broadcast/replay.
- Live commentary, scorecard summary, statistics and Ask Krikbuzz deterministic answers.
- Fan signup/login, chat with a per-user rate limit, predictions, prediction scoring and leaderboard.
- Admin simulation control using `X-Admin-Key`.
- Docker Compose, environment template and backend tests.

## Run locally
Requirements: Python 3.11+, Node.js 20+.

Backend (Windows PowerShell):
```powershell
cd backend
py -m venv .venv
.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
$env:ADMIN_KEY="replace-this-admin-key"
uvicorn app.main:app --reload
```
Backend API: http://localhost:8000/docs

Frontend (second terminal):
```powershell
cd frontend
npm install
npm run dev
```
Frontend: http://localhost:5173

The frontend expects the backend at `http://localhost:8000`. Set `VITE_API_URL` and `VITE_WS_URL` in a frontend `.env` file when hosting separately.

## Demo features
Open Match Centre and watch the simulated ball feed. The match is always labelled as demo/simulated. Register a fan account to use chat and predictions. Predictions are accepted only before an over starts and score after the over finishes. Chat is limited to five messages per user per ten seconds.

## Admin controls
Set `ADMIN_KEY` in the backend environment. Send `X-Admin-Key: <your key>` with a POST to `/api/matches/demo/simulate` and body `{"action":"stop"}`, `{"action":"start"}` or `{"action":"reset"}`. Never commit the key.

## External integrations and limitations
- Official live cricket fixtures, player data and ball-by-ball feeds require a paid/licensed cricket data provider. The provider adapter folder is supplied, but provider-specific response mapping and credentials must be configured before official data appears.
- Broader Gemini AI analysis requires `GEMINI_API_KEY` and an implemented provider call. Current Ask Krikbuzz uses deterministic answers grounded in the local demo state.
- The local backend uses SQLite for a zero-setup working demo. PostgreSQL/Redis production adapters, distributed Pub/Sub, migrations, multi-instance WebSocket fan-out, full admin dashboard, push notifications, voice features and 100,000-user load certification are not complete.
- Do not claim production readiness or 100,000 concurrent users without deployment-specific testing and security review.

## Tests
```bash
cd backend
pytest
```

## Docker
The supplied compose file is a development scaffold. For local use, the direct Python + npm commands above are the validated path. Configure persistent storage and secrets before deploying.

## GitHub
```bash
git init
git add .
git commit -m "Build KRIKBUZZ LIVE"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/Krikbuzz_Live.git
git push -u origin main
```
