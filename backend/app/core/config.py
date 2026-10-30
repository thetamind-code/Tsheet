"""
Centralized application configuration.

All environment-specific values (database engine, secrets, OAuth client
IDs, etc.) are read from `.env` in one place. Nothing else in the codebase
should read `os.environ` directly — import `settings` from here instead.
"""
from functools import lru_cache
from typing import List, Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    APP_NAME: str = "Tsheet"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ORIGINS: str = "http://localhost:5173"

    # --- Database ---
    DB_ENGINE: Literal["sqlite", "mysql"] = "sqlite"

    SQLITE_PATH: str = "./data/timeflow.db"

    # --- Uploads (currently just the app logo — see app/services/branding_service.py) ---
    # Lives under the same "./data" prefix as SQLITE_PATH, on the assumption
    # that whatever volume/mount already persists the sqlite file across
    # container restarts also covers this directory — no extra volume to
    # wire up for a deployment that already persists ./data.
    UPLOAD_DIR: str = "./data/uploads"
    MAX_LOGO_UPLOAD_MB: int = 2

    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "timeflow"
    MYSQL_PASSWORD: str = ""
    MYSQL_DATABASE: str = "timeflow"
    MYSQL_POOL_SIZE: int = 5

    # --- Auth / JWT ---
    JWT_SECRET_KEY: str = "change-this-to-a-long-random-string"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # --- Connectors (import projects from a file / API; see app/services/connector_*.py) ---
    # Server-side requests to private / loopback / link-local addresses are blocked by default (SSRF
    # protection). Set to true only if your connectors must call internal APIs on your own network.
    CONNECTOR_ALLOW_PRIVATE_HOSTS: bool = False
    CONNECTOR_TIMEOUT_SECONDS: int = 20
    CONNECTOR_MAX_FETCH_MB: int = 10
    # Encrypts connector credentials at rest. Falls back to JWT_SECRET_KEY when empty.
    CONNECTOR_SECRET_KEY: str = ""
    # Runs connectors whose schedule is due (URL / API sources). The check happens every
    # SCHEDULER_INTERVAL_SECONDS; set SCHEDULER_ENABLED=false on all but one instance if you run several
    # copies and want a single runner (two runners are safe too: a run is claimed before it starts).
    SCHEDULER_ENABLED: bool = True
    SCHEDULER_INTERVAL_SECONDS: int = 60
    # Overdue reminders (timesheets, approvals, tasks): checked every NOTIFICATION_CHECK_INTERVAL_SECONDS.
    # Each reminder is rate-limited per item, so running on several instances is safe but only one is needed.
    NOTIFICATION_CHECKS_ENABLED: bool = True
    NOTIFICATION_CHECK_INTERVAL_SECONDS: int = 900

    # --- Conversational insights (Advanced Insights tab; see app/services/insights_*.py) ---
    # The AI model sits behind ANY OpenAI-compatible chat endpoint, so the same code runs on a CPU box and a GPU server:
    #   local CPU test (Ollama):  INSIGHTS_LLM_BASE_URL=http://localhost:11434/v1   INSIGHTS_LLM_MODEL=qwen2.5:3b-instruct
    #   GPU server (vLLM/RunPod): INSIGHTS_LLM_BASE_URL=https://<pod-id>-8000.proxy.runpod.net/v1  INSIGHTS_LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
    # Leave the base URL blank to use only the built-in keyword parser (no AI model needed).
    INSIGHTS_LLM_BASE_URL: str = ""
    INSIGHTS_LLM_MODEL: str = "qwen2.5:3b-instruct"
    INSIGHTS_LLM_API_KEY: str = ""
    INSIGHTS_LLM_TIMEOUT_SECONDS: int = 120  # a small model on CPU can take a while
    # If the model can't be reached (or answers nonsense twice), fall back to the keyword parser instead of failing.
    INSIGHTS_LLM_FALLBACK_TO_RULES: bool = True

    # --- Document knowledge base / RAG (Documents menu + floating chat; see app/services/rag/) ---
    # Vectors live in Milvus. RAG_MILVUS_URI is either
    #   a file path (Milvus Lite, embedded; Linux/macOS only, single backend process): ./data/milvus.db
    #   or a server (Milvus Standalone/Cluster, e.g. docker-compose.milvus.yml):       http://localhost:19530
    RAG_ENABLED: bool = True
    RAG_MILVUS_URI: str = "./data/milvus.db"
    RAG_MILVUS_TOKEN: str = ""  # "user:password" or API key for a secured server
    RAG_MILVUS_COLLECTION: str = "tsheet_docs"
    # Embedding model: any OpenAI-compatible /embeddings endpoint (OpenAI, Azure, Ollama, vLLM, TEI ...).
    #   RAG_EMBED_PROVIDER=openai  RAG_EMBED_BASE_URL=http://localhost:11434/v1  RAG_EMBED_MODEL=nomic-embed-text
    # "fastembed" runs a local ONNX model (pip install fastembed). "hash" is a keyword-only stand-in for
    # development and tests: it needs no model but its search quality is poor. Blank = not configured.
    RAG_EMBED_PROVIDER: str = ""
    RAG_EMBED_BASE_URL: str = ""
    RAG_EMBED_MODEL: str = "text-embedding-3-small"
    RAG_EMBED_API_KEY: str = ""
    RAG_EMBED_DIM: int = 0  # 0 = detect from the model
    RAG_EMBED_BATCH: int = 32
    RAG_EMBED_TIMEOUT_SECONDS: int = 60
    # Answering model: any OpenAI-compatible chat endpoint. Blank = reuse INSIGHTS_LLM_*; if that is blank too,
    # questions return the best matching passages instead of a written answer.
    RAG_LLM_BASE_URL: str = ""
    RAG_LLM_MODEL: str = ""
    RAG_LLM_API_KEY: str = ""
    RAG_LLM_TIMEOUT_SECONDS: int = 120
    RAG_LLM_MAX_TOKENS: int = 900
    # Ingestion
    RAG_MAX_UPLOAD_MB: int = 25
    RAG_MAX_PAGES: int = 2000
    RAG_MAX_XLSX_ROWS: int = 50000
    RAG_INGEST_WORKERS: int = 2
    RAG_STALE_PROCESSING_MINUTES: int = 15
    RAG_CHUNK_CHARS: int = 1200
    RAG_CHUNK_OVERLAP: int = 150
    # Retrieval
    RAG_TOP_K: int = 6
    RAG_MIN_SCORE: float = 0.0  # cosine similarity floor; raise it if answers cite irrelevant passages
    RAG_CONTEXT_CHARS: int = 9000
    RAG_MAX_QUESTION_CHARS: int = 1000

    # --- Google OAuth ---
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # --- Microsoft OAuth ---
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    MICROSOFT_TENANT_ID: str = "common"
    MICROSOFT_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/microsoft/callback"

    # --- Razorpay (licensing checkout) ---
    # Placeholders until real values are supplied — same story as the OAuth
    # settings above: drop in test keys to start, live keys to go live. See
    # app/services/razorpay_client.py.
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""

    # --- Activation codes ---
    # Shared with the separate codegen/ app, which is the only thing that
    # ever *generates* a code. This value must be identical in both apps'
    # .env files — Tsheet uses it only to verify a code's signature, never
    # to create one. See app/services/activation_code.py.
    ACTIVATION_CODE_SECRET: str = "change-this-shared-activation-code-secret"

    # --- Speech to text (weekly summary dictation) ---
    # STT_PROVIDER: "gemini", "elevenlabs", or blank to switch dictation off.
    # Only the key for the chosen provider is needed. See app/services/speech_service.py.
    STT_PROVIDER: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    # Live (streaming) dictation over Gemini's Live API WebSocket - used when STT_PROVIDER=gemini.
    GEMINI_LIVE_MODEL: str = "gemini-3.5-transcribe-live"
    GEMINI_LIVE_MODE: str = "VERBATIM"  # or "SMART"
    GEMINI_API_BASE: str = ""  # optional override (proxy / tests); blank = Google
    ELEVENLABS_API_KEY: str = ""
    ELEVENLABS_STT_MODEL: str = "scribe_v1"
    STT_MAX_UPLOAD_MB: int = 10

    # --- Gateway ---
    RATE_LIMIT_PER_MINUTE: int = 120

    # --- Password reset ---
    # How long a "forgot password" link stays valid after it's requested.
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # --- Outbound email (used for password-reset links) ---
    # If SMTP_HOST is left blank, app/services/mailer.py falls back to
    # logging the email (including the reset link) to the backend's console
    # instead of failing — so "forgot password" still works out of the box
    # in dev/local without any mail server configured. Set these to a real
    # SMTP provider (SES, SendGrid, Postmark, your own mail server, ...) to
    # actually deliver mail.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_FROM_EMAIL: str = "no-reply@tsheet.local"
    SMTP_FROM_NAME: str = "Tsheet"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
