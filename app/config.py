"""
Centralized configuration.

Why this file exists (interview-relevant):
- 12-factor apps read config from the environment, never hardcode secrets/URLs.
- Having ONE Settings object means every module imports the same source of
  truth instead of scattering os.environ.get() calls everywhere.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "OpsGuardian"
    environment: str = "development"  # development | staging | production

    # Falls back to a local SQLite file so you can run/test without Docker
    # while building. Docker Compose will override this with the real
    # Postgres URL (see Phase 3 / docker-compose.yml).
    database_url: str = "sqlite:///./opsguardian_dev.db"

    log_level: str = "INFO"

    # Feature flag used later for chaos/failure simulation (Phase 6)
    payment_failure_rate: float = 0.0  # 0.0 = never fail, 1.0 = always fail

    # Enables the /chaos control endpoints used for failure simulation
    # (Phase 6). This MUST be False in any real deployment -- a runtime
    # endpoint that can inject errors or kill the process is a serious
    # liability outside of a deliberate training/demo sandbox like this
    # one. We default it True here only because this whole project's
    # purpose is to practice incident response against simulated failures.
    enable_chaos: bool = True

    class Config:
        env_file = ".env"


settings = Settings()
