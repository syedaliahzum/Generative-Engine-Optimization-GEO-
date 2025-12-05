"""
Production-grade configuration management with validation.

This module handles all application configuration with:
- Environment variable validation (fail fast on missing required vars)
- Type safety with Pydantic
- Secure defaults for production
- Support for multiple environments
"""

import os
<<<<<<< HEAD
from typing import Optional, List, Union
=======
from typing import Optional, List
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
from pydantic import Field, field_validator, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application settings with validation and secure defaults.

    All sensitive values should be loaded from environment variables.
    Never commit secrets to version control.
    """

    # ============================================================================
    # Environment
    # ============================================================================
    ENVIRONMENT: str = Field(
        default="development",
        description="Runtime environment: development, staging, production"
    )
    DEBUG: bool = Field(
        default=False,
        description="Enable debug mode (never use in production)"
    )

    # ============================================================================
    # Application
    # ============================================================================
    APP_NAME: str = Field(default="MetricAI", description="Application name")
    API_VERSION: str = Field(default="v1", description="API version")
    API_PREFIX: str = Field(default="/api", description="API route prefix")

    # ============================================================================
    # Security
    # ============================================================================
    SECRET_KEY: SecretStr = Field(
        ...,  # Required field
        description="Secret key for JWT encoding (must be set via env)"
    )
    JWT_ALGORITHM: str = Field(default="HS256", description="JWT algorithm")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30,
        description="Access token expiration in minutes"
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=7,
        description="Refresh token expiration in days"
    )

    # CORS configuration
<<<<<<< HEAD
    ALLOWED_ORIGINS: Union[str, List[str]] = Field(
        default=["http://localhost:3000"],  # Default for development
        description="Allowed CORS origins (comma-separated in env)"
    )
    ALLOWED_HOSTS: Union[str, List[str]] = Field(
=======
    ALLOWED_ORIGINS: List[str] = Field(
        default=["http://localhost:3000"],  # Default for development
        description="Allowed CORS origins (comma-separated in env)"
    )
    ALLOWED_HOSTS: List[str] = Field(
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
        default=["localhost", "127.0.0.1"],
        description="Allowed hosts for API"
    )

    # ============================================================================
    # Database
    # ============================================================================
    DATABASE_URL: str = Field(
        ...,  # Required field
        description="PostgreSQL connection URL"
    )
    DB_POOL_SIZE: int = Field(
        default=20,
        description="Database connection pool size"
    )
    DB_MAX_OVERFLOW: int = Field(
        default=10,
        description="Max overflow connections"
    )
    DB_POOL_TIMEOUT: int = Field(
        default=30,
        description="Pool connection timeout in seconds"
    )
    DB_POOL_RECYCLE: int = Field(
        default=3600,
        description="Recycle connections after N seconds"
    )
    DB_ECHO: bool = Field(
        default=False,
        description="Log all SQL statements (dev only)"
    )

    # ============================================================================
    # Redis & Caching
    # ============================================================================
    REDIS_URL: str = Field(
        ...,  # Required field
        description="Redis connection URL"
    )
    REDIS_CACHE_TTL: int = Field(
        default=3600,
        description="Default cache TTL in seconds"
    )
    REDIS_MAX_CONNECTIONS: int = Field(
        default=50,
        description="Redis connection pool size"
    )

    # ============================================================================
    # Celery Configuration
    # ============================================================================
    CELERY_BROKER_URL: str = Field(
        ...,  # Required field
        description="Celery broker URL (Redis)"
    )
    CELERY_RESULT_BACKEND: str = Field(
        ...,  # Required field
        description="Celery result backend URL (Redis)"
    )
    CELERY_TASK_ALWAYS_EAGER: bool = Field(
        default=False,
        description="Execute tasks synchronously (testing only)"
    )
    CELERY_TASK_TRACK_STARTED: bool = Field(
        default=True,
        description="Track task start events"
    )
    CELERY_TASK_TIME_LIMIT: int = Field(
        default=600,
        description="Hard time limit for tasks in seconds"
    )
    CELERY_TASK_SOFT_TIME_LIMIT: int = Field(
        default=540,
        description="Soft time limit for tasks in seconds"
    )

    # ============================================================================
    # AI API Keys (All Required for Full Functionality)
    # ============================================================================
    OPENAI_API_KEY: SecretStr = Field(
        ...,  # Required field
        description="OpenAI API key for GPT models"
    )
    ANTHROPIC_API_KEY: SecretStr = Field(
        ...,  # Required field
        description="Anthropic API key for Claude models"
    )
    GOOGLE_API_KEY: SecretStr = Field(
        ...,  # Required field
        description="Google API key for Gemini models"
    )
    PERPLEXITY_API_KEY: SecretStr = Field(
        ...,  # Required field
        description="Perplexity API key for web-augmented search"
    )

    # AI Model Configuration
    OPENAI_MODEL: str = Field(
        default="gpt-4o",
        description="OpenAI model to use"
    )
    CLAUDE_MODEL: str = Field(
        default="claude-sonnet-4.5-20250929",
        description="Claude model to use"
    )
    GEMINI_MODEL: str = Field(
        default="gemini-2.5-flash",
        description="Gemini model to use"
    )

    # AI Request Configuration
    AI_REQUEST_TIMEOUT: int = Field(
        default=60,
        description="Timeout for AI API requests in seconds"
    )
    AI_MAX_RETRIES: int = Field(
        default=3,
        description="Max retries for failed AI requests"
    )
    AI_RETRY_DELAY: int = Field(
        default=2,
        description="Base delay between retries in seconds"
    )

    # ============================================================================
    # Web Search Configuration (CRITICAL FOR ACCURATE TRACKING)
    # ============================================================================
    # Without web search, LLM APIs are USELESS for tracking new/small brands
    # because they don't exist in the training data cutoff dates:
    # - ChatGPT: Oct 2023
    # - Claude: Apr 2024
    # - Gemini: ~2024

    ENABLE_WEB_SEARCH: bool = Field(
        default=True,
        description="Enable web search for all AI executions (MANDATORY for accurate tracking)"
    )
    REQUIRE_WEB_SEARCH_FOR_TRACKING: bool = Field(
        default=True,
        description="Fail tracking tasks if web search is unavailable"
    )
    WEB_SEARCH_PROVIDER: str = Field(
        default="perplexity",
        description="Primary web search provider (perplexity, brave, google)"
    )
    WEB_SEARCH_RECENCY: str = Field(
        default="month",
        description="Recency filter for web search: day, week, month, year"
    )
    WEB_SEARCH_MAX_RESULTS: int = Field(
        default=10,
        description="Maximum web search results to consider"
    )
    SCRAPING_CACHE_TTL: int = Field(
        default=3600,
        description="Website scraping cache TTL in seconds (1 hour)"
    )

    # ============================================================================
    # Rate Limiting
    # ============================================================================
    RATE_LIMIT_ENABLED: bool = Field(
        default=True,
        description="Enable rate limiting"
    )
    RATE_LIMIT_PER_MINUTE: int = Field(
        default=60,
        description="Max requests per minute per user"
    )
    RATE_LIMIT_PER_HOUR: int = Field(
        default=1000,
        description="Max requests per hour per user"
    )
    RATE_LIMIT_STORAGE_URL: Optional[str] = Field(
        default=None,
        description="Redis URL for rate limit storage (defaults to REDIS_URL)"
    )

    # ============================================================================
    # Anonymous/Public User Configuration
    # ============================================================================
    ANONYMOUS_MAX_CHECKS_PER_DAY: int = Field(
        default=20,
        description="Max free visibility checks per day for anonymous users (per IP)"
    )
    ANONYMOUS_PLATFORMS_LIMIT: int = Field(
        default=2,
        description="Max AI platforms to check for anonymous users (to save costs)"
    )
    ANONYMOUS_DATA_TTL_HOURS: int = Field(
        default=48,
        description="Hours to keep anonymous analysis data before cleanup"
    )

    # ============================================================================
    # Worker Configuration
    # ============================================================================
    MAX_CONCURRENT_WORKERS: int = Field(
        default=4,
        description="Max concurrent Celery workers per service"
    )
    WORKER_PREFETCH_MULTIPLIER: int = Field(
        default=1,
        description="Tasks to prefetch per worker"
    )
    WORKER_MAX_TASKS_PER_CHILD: int = Field(
        default=100,
        description="Restart worker after N tasks"
    )
    CHECK_TIMEOUT: int = Field(
        default=300,
        description="Timeout for check tasks in seconds (5 minutes)"
    )

    # ============================================================================
    # Scraping Configuration (Playwright)
    # ============================================================================
    PLAYWRIGHT_HEADLESS: bool = Field(
        default=True,
        description="Run Playwright in headless mode"
    )
    PLAYWRIGHT_TIMEOUT: int = Field(
        default=30000,
        description="Playwright timeout in milliseconds"
    )
    PLAYWRIGHT_USER_AGENT: str = Field(
        default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        description="User agent for Playwright"
    )

    # ============================================================================
    # Logging Configuration
    # ============================================================================
    LOG_LEVEL: str = Field(
        default="INFO",
        description="Logging level: DEBUG, INFO, WARNING, ERROR, CRITICAL"
    )
    LOG_FORMAT: str = Field(
        default="json",
        description="Log format: json or text"
    )
    LOG_FILE: Optional[str] = Field(
        default=None,
        description="Log file path (None for stdout only)"
    )

    # ============================================================================
    # Monitoring & Observability
    # ============================================================================
    SENTRY_DSN: Optional[str] = Field(
        default=None,
        description="Sentry DSN for error tracking"
    )
    SENTRY_ENVIRONMENT: Optional[str] = Field(
        default=None,
        description="Sentry environment name"
    )
    PROMETHEUS_ENABLED: bool = Field(
        default=True,
        description="Enable Prometheus metrics"
    )

    # ============================================================================
    # Email Configuration (Future)
    # ============================================================================
    SMTP_HOST: Optional[str] = Field(
        default=None,
        description="SMTP server host"
    )
    SMTP_PORT: int = Field(
        default=587,
        description="SMTP server port"
    )
    SMTP_USER: Optional[str] = Field(
        default=None,
        description="SMTP username"
    )
    SMTP_PASSWORD: Optional[SecretStr] = Field(
        default=None,
        description="SMTP password"
    )
    SMTP_FROM_EMAIL: Optional[str] = Field(
        default=None,
        description="From email address"
    )
<<<<<<< HEAD
    SMTP_FROM_NAME: Optional[str] = Field(
        default=None,
        description="From name for emails (defaults to APP_NAME)"
    )

    # ============================================================================
    # Google OAuth Configuration
    # ============================================================================
    GOOGLE_CLIENT_ID: str = Field(
        default="543568971939-5lc7oaat4omotpq357fcaranbpi0ap1b.apps.googleusercontent.com",
        description="Google OAuth client ID"
    )

    # ============================================================================
    # Frontend URL (for email links and OAuth redirects)
    # ============================================================================
    FRONTEND_URL: str = Field(
        default="http://localhost:3000",
        description="Frontend application URL for redirects and email links"
    )
=======
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2

    # ============================================================================
    # Feature Flags
    # ============================================================================
    ENABLE_WEBSOCKETS: bool = Field(
        default=False,
        description="Enable WebSocket support (future)"
    )
    ENABLE_BATCH_PROCESSING: bool = Field(
        default=True,
        description="Enable batch prompt processing"
    )

    # ============================================================================
    # Model Configuration
    # ============================================================================
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # Ignore extra env vars
        # Parse complex types from env
        env_parse_enums=True,
    )

    # ============================================================================
    # Validators
    # ============================================================================

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Validate environment value"""
        allowed = ["development", "staging", "production"]
        if v not in allowed:
            raise ValueError(f"ENVIRONMENT must be one of {allowed}")
        return v

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level"""
        allowed = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        v = v.upper()
        if v not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {allowed}")
        return v

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v) -> List[str]:
        """Parse comma-separated origins from env"""
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    @field_validator("ALLOWED_HOSTS", mode="before")
    @classmethod
    def parse_allowed_hosts(cls, v) -> List[str]:
        """Parse comma-separated hosts from env"""
        if isinstance(v, str):
            return [host.strip() for host in v.split(",")]
        return v

    # ============================================================================
    # Computed Properties
    # ============================================================================

    @property
    def is_production(self) -> bool:
        """Check if running in production"""
        return self.ENVIRONMENT == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development"""
        return self.ENVIRONMENT == "development"

    @property
    def rate_limit_storage(self) -> str:
        """Get rate limit storage URL"""
        return self.RATE_LIMIT_STORAGE_URL or self.REDIS_URL

    def get_openai_api_key(self) -> str:
        """Get OpenAI API key as string"""
        return self.OPENAI_API_KEY.get_secret_value()

    def get_anthropic_api_key(self) -> str:
        """Get Anthropic API key as string"""
        return self.ANTHROPIC_API_KEY.get_secret_value()

    def get_google_api_key(self) -> str:
        """Get Google API key as string"""
        return self.GOOGLE_API_KEY.get_secret_value()

    def get_perplexity_api_key(self) -> str:
        """Get Perplexity API key as string"""
        return self.PERPLEXITY_API_KEY.get_secret_value()


# ============================================================================
# Initialize Settings
# ============================================================================

try:
    settings = Settings()
except Exception as e:
    # Fail fast on startup if required config is missing
<<<<<<< HEAD
    import traceback
    traceback.print_exc()
    print(f"\n❌ Configuration Error: {str(e)}")
=======
    print(f"❌ Configuration Error: {str(e)}")
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
    print("\n💡 Please ensure all required environment variables are set.")
    print("📖 See .env.example for required variables.")
    raise SystemExit(1)

# Validate production security
if settings.is_production:
    if settings.DEBUG:
        raise ValueError("DEBUG must be False in production")

    if settings.SECRET_KEY.get_secret_value() == "your-secret-key-here":
        raise ValueError("SECRET_KEY must be changed in production")

    if "*" in settings.ALLOWED_ORIGINS:
        raise ValueError("ALLOWED_ORIGINS cannot contain '*' in production")

    print("✅ Production security checks passed")
