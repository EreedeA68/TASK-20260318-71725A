from pydantic import model_validator
from pydantic_settings import BaseSettings

_INSECURE_SECRETS = {
    "change-me-in-production-use-openssl-rand-hex-32",
    "changeme",
    "secret",
    "",
}


class Settings(BaseSettings):
    PROJECT_NAME: str = "Medical Operations Governance Platform"
    API_V1_PREFIX: str = "/api/v1"

    # Database — no safe default; must be provided via environment
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/medical_ops"

    # JWT — no safe default; must be provided via environment
    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    @model_validator(mode="after")
    def _reject_insecure_defaults(self):
        """Fail fast when running in production with placeholder secrets."""
        if self.ALLOW_HTTP:
            # Dev/test mode — allow placeholder values
            return self
        if self.SECRET_KEY in _INSECURE_SECRETS or len(self.SECRET_KEY) < 16:
            raise ValueError(
                "SECRET_KEY is insecure or missing. "
                "Set a strong random value (>= 32 hex chars) in your environment."
            )
        return self

    # Login protection
    MAX_LOGIN_ATTEMPTS: int = 5
    LOGIN_ATTEMPT_WINDOW_MINUTES: int = 10
    ACCOUNT_LOCKOUT_MINUTES: int = 30

    # Workflow SLA
    DEFAULT_SLA_HOURS: int = 48
    SLA_REMINDER_THRESHOLD: float = 0.8  # Send reminder at 80% elapsed
    SLA_CHECK_INTERVAL_SECONDS: int = 300  # Background check every 5 minutes
    SLA_MAX_ESCALATION_LEVEL: int = 5  # Cap escalation to prevent unbounded increments
    SLA_ESCALATION_COOLDOWN_SECONDS: int = 3600  # Min 1 hour between escalation increments
    IDEMPOTENCY_WINDOW_HOURS: int = 24

    # Phase 3 — Governance
    METRICS_SNAPSHOT_INTERVAL_SECONDS: int = 3600  # Hourly snapshot generation
    EXPORT_MAX_ROWS: int = 50000
    MAX_UPLOAD_SIZE_BYTES: int = 20 * 1024 * 1024  # 20 MB
    BACKGROUND_JOB_MAX_RETRIES: int = 3
    BACKGROUND_JOB_INTERVAL_SECONDS: int = 60
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # Security — HTTPS-only by default; set ALLOW_HTTP=true in .env for local dev
    ALLOW_HTTP: bool = False
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:8000"

    # Password reset — set to true ONLY in dev/test to make the flow completable
    # without an email service. In production this MUST remain false.
    PASSWORD_RESET_DELIVER_INLINE: bool = False

    # Backup / Archive
    BACKUP_RETENTION_DAYS: int = 30
    BACKUP_INTERVAL_SECONDS: int = 86400  # 24 hours

    model_config = {"env_file": ".env", "case_sensitive": True}


settings = Settings()
