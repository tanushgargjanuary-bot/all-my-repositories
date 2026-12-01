import os
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str = "development"
    log_level: str = "INFO"
    data_dir: Path = Path("./data")
    max_task_seconds: int = 300
    max_task_cost_units: int = 100

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "Settings":
        env = os.environ if environ is None else environ
        environment = env.get("ODP_ENV", "development").strip().lower()
        log_level = env.get("ODP_LOG_LEVEL", "INFO").strip().upper()
        if environment not in {"development", "test", "production"}:
            raise ConfigurationError("ODP_ENV must be development, test or production")
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigurationError("ODP_LOG_LEVEL is invalid")
        try:
            seconds = int(env.get("ODP_MAX_TASK_SECONDS", "300"))
            cost = int(env.get("ODP_MAX_TASK_COST_UNITS", "100"))
        except ValueError as exc:
            raise ConfigurationError("Task limits must be integers") from exc
        if not 1 <= seconds <= 86400:
            raise ConfigurationError("ODP_MAX_TASK_SECONDS must be between 1 and 86400")
        if not 1 <= cost <= 1_000_000:
            raise ConfigurationError("ODP_MAX_TASK_COST_UNITS must be between 1 and 1000000")
        # A blank value means "unset" so an empty line in a .env file falls back to the
        # default directory instead of failing the whole CLI.
        raw_dir = env.get("ODP_DATA_DIR", "").strip() or "./data"
        return cls(environment, log_level, Path(raw_dir), seconds, cost)
