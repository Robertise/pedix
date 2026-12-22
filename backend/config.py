"""
Central configuration for Pedix backend.

All settings are loaded from environment variables (or .env file).
Required fields have no default — the app will fail loudly on startup
if they are not set, which is intentional.
"""

from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── AWS core ──────────────────────────────────────────────────────────────
    aws_region: str = "ap-southeast-1"
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None

    # ── Bedrock ───────────────────────────────────────────────────────────────
    # MUST be the inference profile ID, NOT the bare model ID.
    # Obtain with: aws bedrock list-inference-profiles --region ap-southeast-1
    # Example: ap.anthropic.claude-3-5-sonnet-20241022-v2:0
    # Using bare model ID (e.g. "anthropic.claude-sonnet-4-5") causes:
    #   ValidationException: on-demand throughput isn't supported
    bedrock_model_id: str

    # Claude Haiku inference profile — used by the ingestion pipeline for
    # contextual retrieval (cheaper per-token; summarisation only).
    # Obtain with: aws bedrock list-inference-profiles --region ap-southeast-1
    bedrock_haiku_model_id: str

    # ── Cognito ───────────────────────────────────────────────────────────────
    cognito_user_pool_id: str
    cognito_client_id: str
    cognito_region: str = "ap-southeast-1"

    # ── DynamoDB ──────────────────────────────────────────────────────────────
    dynamodb_table_prefix: str = "pedix_"

    # ── Qdrant ────────────────────────────────────────────────────────────────
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "pedix_kb"

    # ── External Tools ────────────────────────────────────────────────────────
    openfda_api_key: Optional[str] = None

    # ── App ───────────────────────────────────────────────────────────────────
    frontend_url: str = "http://localhost:5173"

    # ── Pipeline (Pedix 2.0) ──────────────────────────────────────────────────
    pedix_pipeline: Optional[str] = None
    pedix_stage0: Optional[str] = None

    # ── Chat usage limits (api/middleware/usage_guard.py) ─────────────────────
    # Messages, not conversations. Emergency messages are never refused.
    # 0 pauses the chat for everything except emergencies.
    chat_limit_per_minute: int = 6      # per user
    chat_limit_user_day: int = 40       # per user, per UTC day
    chat_limit_session: int = 30        # per chat session (history is re-sent to the model every turn)
    chat_limit_global_day: int = 200    # all users together, per UTC day: the ceiling on Bedrock spend

    class Config:
        env_file = (".env", "../.env")
        env_file_encoding = "utf-8"


settings = Settings()
