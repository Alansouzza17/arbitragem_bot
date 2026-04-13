from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from adapters.sportingbet import SportingbetAdapter
from adapters.superbet import SuperbetAdapter
from arbitrage import find_arbitrage
from normalizer import normalize_match_name
from targets import SPORTINGBET_TARGETS, SUPERBET_TARGETS
from utils import print_opportunities, save_json, summarize_quotes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
)

logger = logging.getLogger(__name__)


BANKROLL = float(os.getenv("BANKROLL", "100"))
SCAN_INTERVAL = int(os.getenv("SCAN_INTERVAL", "30"))
MIN_PROFIT_PERCENT = float(os.getenv("MIN_PROFIT_PERCENT", "0.5"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "4"))
RUN_ONCE = os.getenv("RUN_ONCE", "true").lower() == "true"


def build_adapters():
    adapters = []
    for url in SPORTINGBET_TARGETS:
        adapters.append(SportingbetAdapter(url=url))
    for url in SUPERBET_TARGETS:
        adapters.append(SuperbetAdapter(url=url))
    return adapters


def collect_all_quotes():
    adapters = build_adapters()
    all_quotes = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {executor.submit(adapter.fetch_quotes): adapter for adapter in adapters}

        for future in as_completed(future_map):
            adapter = future_map[future]
            try:
                quotes = future.result()
                all_quotes.extend(quotes)
                logger.info("[%s] %d quotes de %s", adapter.name, len(quotes), adapter.url)
            except Exception as exc:
                logger.exception("[%s] Falha na coleta: %s", adapter.name, exc)

    return all_quotes

def log_matchability(quotes):
    grouped: dict[tuple[str, str], list] = {}
    
    for q in quotes[:20]:
        logger.info("[DEBUG MATCH] %s | %s | %s | %s", q.bookmaker, q.match_name, q.outcome_key, q.odd)

    for quote in quotes:
        key = (normalize_match_name(quote.match_name), quote.market_key)
        grouped.setdefault(key, []).append(quote)

    comparable = []
    for (match_name, market_key), items in grouped.items():
        houses = sorted({item.bookmaker for item in items})
        outcomes = sorted({item.outcome_key for item in items})
        if len(houses) >= 2:
            comparable.append((match_name, market_key, houses, outcomes, len(items)))

    logger.info("=== GRUPOS COMPARÁVEIS ===")
    for match_name, market_key, houses, outcomes, total in comparable[:20]:
        logger.info("%s | casas=%s | outcomes=%s | total=%d", (match_name, market_key), houses, outcomes, total)


def run_cycle():
    logger.info(
        "Bot iniciado | Bankroll=R$%.2f | Intervalo=%ss | MinLucro=%.1f%% | Workers=%d",
        BANKROLL,
        SCAN_INTERVAL,
        MIN_PROFIT_PERCENT,
        MAX_WORKERS,
    )
    logger.info("════ Iniciando ciclo de coleta ════")

    quotes = collect_all_quotes()
    logger.info("Total de quotes coletadas: %d", len(quotes))
    logger.info("Resumo por casa: %s", summarize_quotes(quotes))

    sample_by_house = {}
    for q in quotes:
        sample_by_house.setdefault(q.bookmaker, [])
        if len(sample_by_house[q.bookmaker]) < 10:
            sample_by_house[q.bookmaker].append(q.match_name)

    for house, items in sample_by_house.items():
        logger.info("[MATCHES %s] %s", house, items)

    log_matchability(quotes)

    opportunities = find_arbitrage(
        quotes=quotes,
        bankroll=BANKROLL,
        min_profit_percent=MIN_PROFIT_PERCENT,
    )

    logger.info("Oportunidades encontradas: %d", len(opportunities))

    save_json("quotes.json", quotes)
    save_json("opportunities.json", opportunities)
    logger.info("Resultados salvos em quotes.json e opportunities.json")

    print_opportunities(opportunities)


def main():
    if RUN_ONCE:
        run_cycle()
        return

    while True:
        try:
            run_cycle()
        except Exception:
            logger.exception("Falha inesperada no ciclo principal")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
    
