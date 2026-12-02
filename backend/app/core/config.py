"""Read environment-specific application settings."""
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    """Configure PostgreSQL, authentication and the development seed."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    DATABASE_URL: str = "postgresql+psycopg://northstar:northstar@localhost:5432/postgres"
    DB_NAME: str = "northstar"
    JWT_SECRET: str = ""
    TOKEN_MINUTES: int = 480
    CORS_ORIGINS: str = "http://localhost:5173"
    SEED_ON_STARTUP: bool = True
    COOKIE_SECURE: bool = False

    @property
    def database_url(self) -> str:
        """Compose the application database URL without exposing its password."""
        url = make_url(self.DATABASE_URL)
        if url.get_backend_name() != "postgresql":
            raise ValueError("DATABASE_URL must use PostgreSQL")
        return url.set(database=self.DB_NAME, drivername="postgresql+psycopg").render_as_string(hide_password=False)


settings = Settings()
