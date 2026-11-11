"""Configuration management for ORION services using Pydantic Settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application runtime settings matching CONFIGURATION.md."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    api_base_url: str = Field(default="http://localhost:8000", alias="API_BASE_URL")
    web_base_url: str = Field(default="http://localhost:3000", alias="WEB_BASE_URL")

    # Security & Auth
    session_secret: str = Field(default="dev-session-secret-change-in-prod", alias="SESSION_SECRET")
    csrf_secret: str = Field(default="dev-csrf-secret-change-in-prod", alias="CSRF_SECRET")
    session_cookie_secure: bool = Field(default=False, alias="SESSION_COOKIE_SECURE")

    # Database & Cache
    database_url: str = Field(
        default="sqlite+aiosqlite:///./orion.db",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    # GitHub App
    github_app_id: str = Field(default="123456", alias="GITHUB_APP_ID")
    github_app_private_key_secret_ref: str = Field(
        default="secret://local/orion-github-app-private-key",
        alias="GITHUB_APP_PRIVATE_KEY_SECRET_REF",
    )
    github_webhook_secret: str = Field(
        default="test-webhook-secret-do-not-use-in-prod",
        alias="GITHUB_WEBHOOK_SECRET",
    )
    github_oauth_client_id: str = Field(default="dummy-client-id", alias="GITHUB_OAUTH_CLIENT_ID")
    github_oauth_client_secret_ref: str = Field(
        default="secret://local/orion-oauth-secret",
        alias="GITHUB_OAUTH_CLIENT_SECRET_REF",
    )

    # Model Gateway
    model_provider: str = Field(default="mock", alias="MODEL_PROVIDER")
    model_name: str = Field(default="mock-model-v1", alias="MODEL_NAME")
    model_api_key_secret_ref: str = Field(
        default="secret://local/orion-model-api-key",
        alias="MODEL_API_KEY_SECRET_REF",
    )

    # Sandbox
    sandbox_adapter: str = Field(default="local_isolated", alias="SANDBOX_ADAPTER")
    sandbox_image_digest: str = Field(default="sha256:dummy", alias="SANDBOX_IMAGE_DIGEST")
    sandbox_egress_mode: str = Field(default="deny_by_default", alias="SANDBOX_EGRESS_MODE")

    # Execution Caps
    max_tool_calls_per_run: int = Field(default=80, alias="MAX_TOOL_CALLS_PER_RUN")
    max_repair_cycles: int = Field(default=3, alias="MAX_REPAIR_CYCLES")
    max_runtime_minutes: int = Field(default=45, alias="MAX_RUNTIME_MINUTES")
    max_model_cost_usd: float = Field(default=5.0, alias="MAX_MODEL_COST_USD")
    max_changed_files: int = Field(default=20, alias="MAX_CHANGED_FILES")

    # Feature Toggles (Off by default in V1)
    enable_github_write_actions: bool = Field(default=False, alias="ENABLE_GITHUB_WRITE_ACTIONS")
    max_concurrent_write_tasks_per_repo: int = Field(default=1, alias="MAX_CONCURRENT_WRITE_TASKS_PER_REPO")
    enable_dependency_scans: bool = Field(default=False, alias="ENABLE_DEPENDENCY_SCANS")
    enable_incident_triage: bool = Field(default=False, alias="ENABLE_INCIDENT_TRIAGE")
    enable_repo_sync: bool = Field(default=False, alias="ENABLE_REPO_SYNC")
    enable_issue_triage: bool = Field(default=False, alias="ENABLE_ISSUE_TRIAGE")
    enable_pr_health: bool = Field(default=False, alias="ENABLE_PR_HEALTH")
    enable_merge_readiness: bool = Field(default=False, alias="ENABLE_MERGE_READINESS")
    enable_comment_commands: bool = Field(default=False, alias="ENABLE_COMMENT_COMMANDS")
    enable_skills_and_routines: bool = Field(default=False, alias="ENABLE_SKILLS_AND_ROUTINES")
    enable_whole_repo_audit: bool = Field(default=False, alias="ENABLE_WHOLE_REPO_AUDIT")
    enable_outbound_notifications: bool = Field(default=False, alias="ENABLE_OUTBOUND_NOTIFICATIONS")
    enable_backups: bool = Field(default=False, alias="ENABLE_BACKUPS")
    enable_model_fallback: bool = Field(default=False, alias="ENABLE_MODEL_FALLBACK")
    enable_auto_merge: bool = Field(default=False, alias="ENABLE_AUTO_MERGE")


@lru_cache
def get_settings() -> Settings:
    """Returns cached application settings."""
    return Settings()
