"""Read and validate config.toml. Two environment variables can override it."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
DBT_DIR = PROJECT_DIR / "dbt"


class ConfigError(ValueError):
    """The configuration misses a value or holds an impossible one."""


@dataclass(frozen=True)
class SourceConfig:
    """Where the data comes from and how patiently we ask for it."""

    base_url: str
    consolidated: str
    realtime: str
    monthly_balance: str
    yearly_peak: str
    first_day: date
    timeout_seconds: float
    max_retries: int
    backoff_seconds: float


@dataclass(frozen=True)
class Config:
    """Every parameter used by the Python code."""

    source: SourceConfig
    chunk_days: int
    lookback_days: int
    warehouse: Path
    sample_dir: Path | None  # when set, files are read instead of the API

    def __post_init__(self) -> None:
        """Reject impossible values at start-up rather than in the middle of a run."""
        if self.chunk_days < 1:
            raise ConfigError("ingestion.chunk_days must be at least 1")
        if self.lookback_days < 0:
            raise ConfigError("ingestion.lookback_days cannot be negative")
        if self.source.max_retries < 0 or self.source.timeout_seconds <= 0:
            raise ConfigError("source.max_retries must be >= 0 and timeout_seconds > 0")
        if self.sample_dir is not None and not self.sample_dir.is_dir():
            raise ConfigError(f"ENERGY_SAMPLE_DIR is not a folder: {self.sample_dir}")


def load_config(path: Path = PROJECT_DIR / "config.toml") -> Config:
    """Read the file, then apply ENERGY_WAREHOUSE and ENERGY_SAMPLE_DIR if they are set."""
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    sample = os.environ.get("ENERGY_SAMPLE_DIR")
    try:
        warehouse = Path(os.environ.get("ENERGY_WAREHOUSE") or raw["warehouse"]["path"])
        return Config(
            source=SourceConfig(**raw["source"]),
            chunk_days=raw["ingestion"]["chunk_days"],
            lookback_days=raw["ingestion"]["lookback_days"],
            warehouse=PROJECT_DIR / warehouse,  # an absolute path stays as it is
            sample_dir=PROJECT_DIR / sample if sample else None,
        )
    except KeyError as error:
        raise ConfigError(f"{path.name}: missing value {error}") from error
    except TypeError as error:
        raise ConfigError(f"{path.name}, [source]: {error}") from error
