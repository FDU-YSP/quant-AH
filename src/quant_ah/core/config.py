from __future__ import annotations

from pathlib import Path
from typing import Any
import yaml
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "configs"
DATA_DIR = PROJECT_ROOT / "data"
REPORTS_DIR = PROJECT_ROOT / "reports" / "daily"
WEB_DIR = PROJECT_ROOT / "web"


class ScoringWeights(BaseModel):
    technical: float = 0.35
    smart_flow: float = 0.20
    cross_market_ah: float = 0.20
    news_catalyst: float = 0.25


class ScoringThresholds(BaseModel):
    strong_buy: float = 82.0
    buy: float = 70.0
    watch: float = 58.0
    sell: float = 35.0


class ScoringConfig(BaseModel):
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    thresholds: ScoringThresholds = Field(default_factory=ScoringThresholds)
    hk_min_expected_return_pct: float = 1.5


class UniverseConfig(BaseModel):
    min_a_avg_turnover_cny: float = 50_000_000.0
    min_hk_avg_turnover_hkd: float = 30_000_000.0
    min_hk_price_hkd: float = 1.00
    exclude_st: bool = True
    watchlist_max_size: int = 40


class RiskConfig(BaseModel):
    signal_cooldown_minutes: int = 180
    atr_stop_multiplier: float = 2.0
    atr_target_multiplier: float = 4.2
    near_stop_warning_pct: float = 1.5
    strategy_decay_winrate_floor: float = 0.40


class SchedulerConfig(BaseModel):
    pre_market_time: str = "08:45"
    intraday_scan_interval_seconds: int = 60
    post_market_delay_minutes: int = 30
    push_separate_a_stage1_report: bool = False
    data_readiness_retries: int = 3
    data_readiness_retry_interval_sec: int = 180


class WebConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8688


class AppSettings(BaseModel):
    universe: UniverseConfig = Field(default_factory=UniverseConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    web: WebConfig = Field(default_factory=WebConfig)
    market_rules: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, Any] = Field(default_factory=dict)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_settings() -> AppSettings:
    raw_settings = _read_yaml(CONFIG_DIR / "settings.yaml")
    raw_rules = _read_yaml(CONFIG_DIR / "market_rules.yaml")
    secrets_path = CONFIG_DIR / "secrets.yaml"
    if not secrets_path.exists():
        secrets_path = CONFIG_DIR / "secrets.example.yaml"
    raw_secrets = _read_yaml(secrets_path)

    return AppSettings(
        universe=UniverseConfig(**raw_settings.get("universe", {})),
        scoring=ScoringConfig(**raw_settings.get("scoring", {})),
        risk=RiskConfig(**raw_settings.get("risk", {})),
        scheduler=SchedulerConfig(**raw_settings.get("scheduler", {})),
        web=WebConfig(**raw_settings.get("web", {})),
        market_rules=raw_rules.get("markets", {}),
        secrets=raw_secrets,
    )
