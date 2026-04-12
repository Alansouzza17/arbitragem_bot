from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Iterable

from models import OddQuote


def to_serializable(obj: Any) -> Any:
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, list):
        return [to_serializable(item) for item in obj]
    if isinstance(obj, dict):
        return {key: to_serializable(value) for key, value in obj.items()}
    return obj


def save_json(filename: str, data: Any) -> None:
    Path(filename).write_text(
        json.dumps(to_serializable(data), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def print_opportunities(opportunities: list[dict]) -> None:
    if not opportunities:
        print("Nenhuma arbitragem encontrada.")
        return

    for index, opp in enumerate(opportunities, start=1):
        print(f"\nOportunidade #{index}")
        print(f"Jogo: {opp['match_name']}")
        print(f"Mercado: {opp['market_key']}")
        print(f"Margem: {opp['margin']:.4f}")
        print(f"Lucro teórico: {opp['profit_percent']:.2f}%")
        print("\nMelhores odds por resultado:")
        for outcome, data in opp["best_by_outcome"].items():
            print(f"  {outcome}: {data['odd']} | {data['bookmaker']}")
        print("\nDistribuição sugerida:")
        for outcome, stake in opp["stakes"].items():
            print(f"  {outcome}: R$ {stake:.2f}")


def summarize_quotes(quotes: Iterable[OddQuote]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for quote in quotes:
        summary[quote.bookmaker] = summary.get(quote.bookmaker, 0) + 1
    return summary