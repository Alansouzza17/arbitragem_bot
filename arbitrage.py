from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from models import OddQuote
from normalizer import matches_match


EXPECTED_OUTCOMES = {
    "resultado_final": {"1", "X", "2"},
    "dupla_chance": {"1X", "12", "X2"},
}


def _expected_outcomes_for_market(market_key: str) -> set[str]:
    if market_key in EXPECTED_OUTCOMES:
        return EXPECTED_OUTCOMES[market_key]
    if market_key.startswith("over_under_"):
        return {"over", "under"}
    if market_key == "ambas_marcam":
        return {"sim", "nao"}
    return set()


def _canonical_group_key(match_name: str, market_key: str, groups: list[tuple[str, str]]) -> tuple[str, str]:
    for existing_match, existing_market in groups:
        if market_key == existing_market and matches_match(match_name, existing_match):
            return existing_match, existing_market
    return match_name, market_key


def group_quotes(quotes: Iterable[OddQuote]) -> dict[tuple[str, str], list[OddQuote]]:
    grouped: dict[tuple[str, str], list[OddQuote]] = defaultdict(list)
    existing_groups: list[tuple[str, str]] = []

    for quote in quotes:
        key = _canonical_group_key(quote.match_name, quote.market_key, existing_groups)
        if key not in grouped:
            existing_groups.append(key)
        grouped[key].append(quote)

    return grouped


def best_odds_per_outcome(quotes: list[OddQuote]) -> dict[str, OddQuote]:
    best: dict[str, OddQuote] = {}
    for quote in quotes:
        current = best.get(quote.outcome_key)
        if current is None or quote.odd > current.odd:
            best[quote.outcome_key] = quote
    return best


def calculate_stakes(best_by_outcome: dict[str, OddQuote], bankroll: float) -> dict[str, float]:
    inverse_sum = sum(1 / quote.odd for quote in best_by_outcome.values())
    stakes: dict[str, float] = {}
    for outcome, quote in best_by_outcome.items():
        stakes[outcome] = bankroll * ((1 / quote.odd) / inverse_sum)
    return stakes


def find_arbitrage(quotes: list[OddQuote], bankroll: float, min_profit_percent: float = 0.0) -> list[dict]:
    opportunities: list[dict] = []

    for (match_name, market_key), grouped_quotes in group_quotes(quotes).items():
        bookmakers = {quote.bookmaker for quote in grouped_quotes}
        if len(bookmakers) < 2:
            continue

        expected = _expected_outcomes_for_market(market_key)
        if not expected:
            continue

        best = best_odds_per_outcome(grouped_quotes)

        # Resolve TEAM placeholders em 1X2, se necessário
        if market_key == "resultado_final" and "TEAM" in best:
            # não usamos placeholder para arbitragem real
            continue

        if not expected.issubset(best.keys()):
            continue

        inverse_sum = sum(1 / best[outcome].odd for outcome in expected)
        if inverse_sum >= 1:
            continue

        profit_percent = (1 - inverse_sum) * 100
        if profit_percent < min_profit_percent:
            continue

        stakes = calculate_stakes({outcome: best[outcome] for outcome in expected}, bankroll)

        best_by_outcome = {
            outcome: {
                "bookmaker": best[outcome].bookmaker,
                "odd": best[outcome].odd,
                "source_url": best[outcome].source_url,
            }
            for outcome in expected
        }

        opportunities.append(
            {
                "match_name": match_name,
                "market_key": market_key,
                "margin": inverse_sum,
                "profit_percent": profit_percent,
                "best_by_outcome": best_by_outcome,
                "stakes": stakes,
            }
        )

    opportunities.sort(key=lambda item: item["profit_percent"], reverse=True)
    return opportunities