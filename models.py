from __future__ import annotations

from dataclasses import dataclass, field
import time


@dataclass(slots=True)
class OddQuote:
    bookmaker: str
    match_id: str
    match_name: str
    market_key: str
    outcome_key: str
    odd: float
    source_url: str
    confidence: float = 1.0
    timestamp: float = field(default_factory=time.time)


@dataclass(slots=True)
class OutcomeOdd:
    bookmaker: str
    odd: float
    source_url: str
    timestamp: float