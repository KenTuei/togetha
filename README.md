# Togetha

Togetha is a personal event-planning app for organizing plans and sharing private invitations with friends.

## Project layout

- `frontend/` - Next.js App Router application (TypeScript, Tailwind CSS, shadcn/ui setup)
- `backend/` - FastAPI REST API with SQLAlchemy and Alembic dependencies

## Local development

### Frontend

Requirements: Node.js 20.9 or later and npm.

```powershell
cd frontend
npm install
npm run dev
```

The app is available at <http://localhost:3000>.

The frontend proxies `/api` requests to `http://localhost:8000` by default. Set
`TOGETHA_API_ORIGIN` to the backend origin when running the frontend against a
different API host.

### Backend

Requirements: Python 3.11 or later and Docker Compose.

```powershell
Copy-Item backend\.env.example backend\.env
docker compose up -d db

cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The API health check is available at <http://localhost:8000/api/health>, with interactive documentation at <http://localhost:8000/docs>.

PostgreSQL is available locally on port `5435`. The example credentials in `backend\.env.example` are for local development only; change `POSTGRES_PASSWORD` in your local `backend\.env` before using it beyond a local setup. The same file configures the backend's SQLAlchemy connection.

Set `JWT_SECRET_KEY` in `backend\.env` to a random secret of at least 32 characters before using authentication outside local development.

Authentication endpoints return access and refresh tokens in JSON rather than setting cookies, matching the API's bearer-token interface. Send refresh tokens only over HTTPS outside local development, never log them, and avoid storing them in browser local storage. Access tokens expire after 15 minutes; refresh tokens rotate and expire after 30 days.

Stop PostgreSQL while preserving its data with:

```powershell
docker compose down
```

The database infrastructure is configured, but no application models, tables, or migrations have been created.
