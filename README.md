# rater-agent

FastAPI backend for motor-policy extraction and rating. The API authenticates users, stores original
PDFs in S3-compatible object storage, extracts policy facts with `rater/extractor.py`, and passes
those facts to the existing `raterkit.resolve(facts, root)` package. The resolver is not modified.

## Local setup

Requirements: Python 3.12+, `uv`, PostgreSQL, and MinIO (or another S3-compatible service).

1. Copy `.env.example` to `.env` and set `DATABASE_URL`, a random `AUTH_SECRET` (at least 32
   characters), storage credentials, `GEMINI_API_KEY`, `GEMINI_MODEL`, and `FRONTEND_ORIGIN`.
2. Start PostgreSQL and MinIO. For local MinIO, the example config uses
   `http://localhost:9000`, access key `minioadmin`, secret key `minioadmin`, and bucket `policies`.
   The application creates the bucket on startup if it does not exist.
3. Install dependencies and apply the database migration:

   ```bash
   uv sync
   uv run alembic upgrade head
   ```

4. Start the API:

   ```bash
   uv run uvicorn app.main:app --reload
   ```

The API is available at `http://localhost:8000`; its public health check is `GET /health`.
Run tests with `uv run pytest`.

## Storage and persistence

Uploaded PDFs are stored in the configured S3-compatible bucket under
`users/{user_id}/{analysis_id}.pdf`; the API does not keep a persistent local PDF copy. Analysis
records, extracted facts, page evidence, flags, and resolver results live in PostgreSQL. User IDs
own their analysis rows and object keys, and every read is scoped to the logged-in user.

The database and object store are external to the API process, so restarting or redeploying the API
does not erase history or PDFs. Logging out only clears the browser session cookie; logging back in
as the same account restores that account's history from PostgreSQL. Set `STORAGE_ENDPOINT`,
`STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`, and `STORAGE_BUCKET` to switch from
local MinIO to a production S3-compatible provider such as Supabase Storage.

## Deployment image

The `Dockerfile` is for deployment, not local development. It includes the complete `rater/`
directory (including the insurer grids) and sets `RATERS_ROOT=/app/rater`. The laptop workflow above
uses `uv run uvicorn`; no Docker Compose setup is required.

## Frontend

The React/Vite client is in `frontend/`. Copy `frontend/.env.example` to `frontend/.env` and set
`VITE_API_BASE_URL` to the backend origin. Then run:

```bash
cd frontend
npm install
npm run dev
```

The development client runs at `http://localhost:5173`. Its API requests include the session cookie;
set the backend `FRONTEND_ORIGIN` to this origin for credentialed CORS.

## API outline

- `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`
- `POST /analyses` accepts a PDF multipart upload; processing runs in a FastAPI background task.
- `GET /analyses`, `GET /analyses/{id}`, and `GET /analyses/{id}/pdf` expose only the current
  user's records and original PDFs.
- `POST /analyses/{id}/retry` restarts the full extraction and rating pipeline for an owned failed
  analysis using its stored PDF.
- `POST /analyses/{id}/rerun` accepts fact overrides and reruns the resolver without calling the LLM.

Sessions are signed JWTs in HttpOnly, SameSite=None, Secure cookies with a seven-day expiry.
Configure `AUTH_SECRET` consistently across restarts. Secure cookies require the backend to be
served over HTTPS; browsers will not send the session cookie over ordinary HTTP connections.
