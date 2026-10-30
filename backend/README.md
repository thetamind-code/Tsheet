# Tsheet API

FastAPI backend for the TimeFlow timesheet app. Raw parameterized SQL
(no ORM), SQLite or MySQL chosen at runtime via `.env`, JWT auth with
Google/Microsoft OAuth, and a small API-gateway layer in front of every
route.

## Quick start (SQLite — zero setup)

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # defaults to DB_ENGINE=sqlite

python -m scripts.init_db        # creates ./data/timeflow.db + seed data
uvicorn app.main:app --reload    # http://localhost:8000
```

Open `http://localhost:8000/docs` for interactive Swagger docs.

**Seeded demo logins** (password for both: `Password123!`):
| Email | Role |
|---|---|
| `sarah.wilson@company.com` | manager |
| `john.smith@company.com` | employee |

## Switching to MySQL

1. Create a database and user:
   ```sql
   CREATE DATABASE timeflow CHARACTER SET utf8mb4;
   CREATE USER 'timeflow'@'%' IDENTIFIED BY 'change-me';
   GRANT ALL PRIVILEGES ON timeflow.* TO 'timeflow'@'%';
   ```
2. In `.env`, set `DB_ENGINE=mysql` and fill in `MYSQL_HOST` /
   `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DATABASE`.
3. Run `python -m scripts.init_db` again — it applies
   `app/db/schema_mysql.sql` instead of the SQLite schema and reseeds.

No application code changes needed either way — every repository query is
written once, with `?` placeholders, and the `Database` wrapper in
`app/db/database.py` translates them to MySQL's `%s` style automatically
at the driver layer. Both engines were tested end to end for this build
(register/login, save draft, submit, approve/reject, reports, refresh
token rotation).

## Architecture

```
app/
  core/         settings (.env), password hashing, JWT
  gateway/      request-id + timing + rate-limit middleware, error envelope
  db/           raw SQL connection wrapper + schema_sqlite.sql / schema_mysql.sql
  models/       Pydantic request/response schemas
  repositories/ one file per table — every query lives here, nowhere else
  services/     business logic (validation, auth/OAuth orchestration)
  routers/      HTTP endpoints, one module per resource
  main.py       app assembly — middleware stack + router mounting
scripts/
  init_db.py    creates schema, seeds demo data
```

**Why "API Gateway"**: every request passes through `app/gateway/` before
reaching a router — request-ID tagging (`X-Request-ID`), timing
(`X-Process-Time-Ms`), an in-memory rate limiter, and a single JSON error
shape (`{"error": {"code", "message", "request_id"}}`) used by every
endpoint regardless of what failed. Each router is self-contained, so it
maps 1:1 onto what would be an independent service if this were ever
split up, and a real edge gateway (Kong, AWS API Gateway, NGINX) can sit
in front of this app later with routing config only — no code changes.
The rate limiter is in-memory and per-instance; swap it for a
Redis-backed one (or move the concern to a managed gateway) before
running more than one instance.

**UUID primary keys**: every table's `id` is a UUID v4 string, generated
in Python (`app.core.security.new_uuid()`) before insert — never by the
database. Stored as `TEXT` in SQLite and `CHAR(36)` in MySQL.

**Raw parameterized SQL**: no ORM anywhere. Repository functions are
plain SQL strings with `?` placeholders and a params tuple — values are
always bound, never string-formatted into the query, so this is immune to
SQL injection while staying fully transparent about what's actually
running against the database.

## Auth

- **Local**: `POST /api/v1/auth/register`, `/login` — bcrypt-hashed
  passwords, returns a short-lived JWT access token (default 30 min) plus
  an opaque refresh token (default 7 days, stored server-side only as a
  SHA-256 hash). `POST /auth/refresh` rotates it; `POST /auth/logout`
  revokes it.
- **Google / Microsoft**: `GET /api/v1/auth/google/login` and
  `/microsoft/login` redirect to the provider's consent screen;
  `/google/callback` and `/microsoft/callback` exchange the returned code
  for a profile and issue the same JWT/refresh pair as local login,
  creating the user on first sign-in. **Client IDs/secrets in
  `.env.example` are placeholders** — register an app with each provider
  and drop the real values into `.env`:
  - Google: https://console.cloud.google.com/apis/credentials
  - Microsoft: https://portal.azure.com → App registrations
- Every protected endpoint takes `Authorization: Bearer <access_token>`.
  Role checks (`employee` / `manager` / `admin`) are enforced via the
  `require_roles(...)` dependency in `app/dependencies.py`.

## API overview

All routes are under `/api/v1`.

| Resource | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `/login`, `/refresh`, `/logout`; `GET /auth/me`; `GET/GET /auth/{google,microsoft}/login`, `/{provider}/callback` |
| Users | `GET /users` (manager+), `GET /users/{id}`, `PATCH /users/me`, `POST /users/me/change-password` |
| Projects | `GET/POST /projects`, `GET/PATCH /projects/{id}`, `GET/POST/DELETE /projects/{id}/members/...` |
| Timesheets | `GET /timesheets/me`, `PUT /timesheets/me/draft`, `POST /timesheets/{id}/submit`, `GET /timesheets/team` (manager+), `POST /timesheets/{id}/{approve,reject}` (manager+) |
| Reports | `GET /reports/me/hours-by-project`, `/hours-by-week`, `GET /reports/team/summary` (manager+) |
| Notifications | `GET /notifications`, `POST /notifications/{id}/read`, `/read-all` |

Full request/response schemas are in `/docs` (Swagger) once the server is
running.

## What's next

This backend is ready to be wired to the frontend in place of its current
mock data — see the frontend's `README.md`. The ERD, DFD, and sequence
diagrams for these flows are the next deliverable.

## Document search (Documents menu + chat widget)

Admins upload PDF / TXT / DOCX / XLSX files under **Documents**; managers and admins search and ask about them from the
floating assistant. Pipeline: parse -> sentence-aware chunks (with page / sheet / section locations) -> embeddings ->
Milvus (filtered per organization) -> semantic search + keyword re-rank -> answer from the excerpts with `[n]` citations.

```
pip install -r requirements.txt
python -m scripts.migrate_rag_documents          # existing databases only (new ones get the table from the schema)
```

`.env` (see `app/core/config.py` for every option):

```
# Embeddings: any OpenAI-compatible /embeddings endpoint (OpenAI, Azure, Ollama, vLLM ...)
RAG_EMBED_PROVIDER=openai
RAG_EMBED_BASE_URL=http://localhost:11434/v1     # Ollama; leave blank for api.openai.com
RAG_EMBED_MODEL=nomic-embed-text
RAG_EMBED_API_KEY=
# Answers: any OpenAI-compatible chat endpoint (falls back to the INSIGHTS_LLM_* model; none = closest passages only)
RAG_LLM_BASE_URL=http://localhost:11434/v1
RAG_LLM_MODEL=qwen2.5:3b-instruct
# Milvus: file path = Milvus Lite (dev, Linux/macOS, one backend process); URL = Milvus server
RAG_MILVUS_URI=./data/milvus.db
#RAG_MILVUS_URI=http://localhost:19530           # docker compose -f docker-compose.milvus.yml up -d
```

Changing the embedding model starts a fresh Milvus collection: existing documents show "Needs re-index" until an admin
clicks **Re-index**. `RAG_EMBED_PROVIDER=hash` is a keyword-only stand-in for development and tests.
