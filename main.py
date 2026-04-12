"""Bot de arbitragem esportiva — coleta paralela + motor de surebet."""

import os
import time
import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

from arbitrage import find_arbitrage_opportunities
from adapters.sportingbet import SportingbetAdapter
from adapters.superbet import SuperbetAdapter
from targets import SPORTINGBET_TARGETS, SUPERBET_TARGETS
from utils import print_opportunities
from models import OutcomeOdd, OddQuote
from sample_data import load_sample_odds

# ─── logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ─── configurações via env ────────────────────────────────────────────────────
BANKROLL          = float(os.getenv("BANKROLL", "100.0"))
SCAN_INTERVAL     = int(os.getenv("SCAN_INTERVAL", "30"))
MIN_PROFIT        = float(os.getenv("MIN_PROFIT_PERCENT", "0.5"))
MAX_WORKERS       = int(os.getenv("MAX_WORKERS", "4"))


# ─── conversão ───────────────────────────────────────────────────────────────

def quote_to_outcome_odd(q: OddQuote) -> OutcomeOdd:
    """Converte OddQuote → OutcomeOdd (formato do motor de arbitragem)."""
    return OutcomeOdd(
        bookmaker=q.bookmaker,
        match=q.match_name,
        market=q.market_key,
        outcome=q.outcome_key,
        odd=q.odd,
    )


def serialize_opportunities(opportunities: list[dict]) -> list[dict]:
    """Serializa oportunidades para JSON (converte dataclasses aninhados)."""
    result = []
    for opp in opportunities:
        copy = dict(opp)
        copy["best_odds"] = {k: asdict(v) for k, v in opp["best_odds"].items()}
        result.append(copy)
    return result


# ─── coleta paralela ──────────────────────────────────────────────────────────

def _fetch_adapter(adapter_cls, url: str) -> tuple[str, list[OddQuote]]:
    """Executa um adapter e retorna (nome, quotes). Captura exceções."""
    adapter = adapter_cls(url)
    try:
        quotes = adapter.fetch_quotes()
        return adapter.name, quotes
    except Exception as e:
        logger.error("[%s] Falha em %s: %s", adapter_cls.__name__, url, e)
        return adapter_cls.name, []


def collect_all_quotes() -> list[OddQuote]:
    """Coleta quotes de todas as casas em paralelo com ThreadPoolExecutor."""
    tasks = []
    for url in SPORTINGBET_TARGETS:
        tasks.append((SportingbetAdapter, url))
    for url in SUPERBET_TARGETS:
        tasks.append((SuperbetAdapter, url))

    all_quotes: list[OddQuote] = []
    stats: dict[str, int] = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(_fetch_adapter, cls, url): (cls, url)
            for cls, url in tasks
        }
        for future in as_completed(futures):
            cls, url = futures[future]
            try:
                name, quotes = future.result()
                all_quotes.extend(quotes)
                stats[name] = stats.get(name, 0) + len(quotes)
                logger.info("[%s] %d quotes de %s", name, len(quotes), url)
            except Exception as e:
                logger.error("[%s] Erro inesperado em %s: %s", cls.__name__, url, e)

    # log resumo por casa
    logger.info("─── Resumo de coleta ───────────────────────────────")
    for casa, total in stats.items():
        logger.info("  %-15s → %3d quotes", casa, total)
    logger.info("  %-15s → %3d quotes (total)", "TOTAL", len(all_quotes))
    logger.info("────────────────────────────────────────────────────")

    return all_quotes


# ─── diagnóstico de matching ──────────────────────────────────────────────────

def log_matchability(quotes: list[OddQuote]) -> None:
    """Loga jogos que aparecem em mais de uma casa (candidatos a arbitragem)."""
    from collections import defaultdict
    from normalizer import normalize_match_name

    by_match: dict[str, set[str]] = defaultdict(set)
    for q in quotes:
        by_match[q.match_name].add(q.bookmaker)

    multi = {m: b for m, b in by_match.items() if len(b) >= 2}
    logger.info("Jogos comparáveis entre casas: %d", len(multi))
    for match, bookmakers in list(multi.items())[:10]:
        logger.info("  ✓ %s → %s", match, ", ".join(sorted(bookmakers)))


# ─── main loop ────────────────────────────────────────────────────────────────

def main() -> None:
    logger.info(
        "Bot iniciado | Bankroll=R$%.2f | Intervalo=%ds | MinLucro=%.1f%% | Workers=%d",
        BANKROLL, SCAN_INTERVAL, MIN_PROFIT, MAX_WORKERS,
    )

    while True:
        try:
            logger.info("════ Iniciando ciclo de coleta ════")
            t0 = time.time()

            # ── 1. coleta paralela ───────────────────────────────────────────
            raw_quotes = collect_all_quotes()

            if not raw_quotes:
                logger.warning("Nenhuma quote coletada. Usando dados de exemplo.")
                sample = load_sample_odds()
                odds = sample
            else:
                odds = [quote_to_outcome_odd(q) for q in raw_quotes]

            # ── 2. diagnóstico de matching ───────────────────────────────────
            log_matchability(raw_quotes)

            # ── 3. encontrar arbitragens ─────────────────────────────────────
            opportunities = find_arbitrage_opportunities(
                odds=odds,
                min_profit_percent=MIN_PROFIT,
                use_fuzzy=True,
            )
            logger.info("Oportunidades encontradas: %d", len(opportunities))

            # ── 4. exibir ────────────────────────────────────────────────────
            print_opportunities(opportunities, BANKROLL)

            # ── 5. salvar JSON ───────────────────────────────────────────────
            ts = datetime.now(timezone.utc).isoformat()
            elapsed = round(time.time() - t0, 1)

            with open("quotes.json", "w", encoding="utf-8") as f:
                json.dump({
                    "captured_at": ts,
                    "elapsed_s": elapsed,
                    "total": len(raw_quotes),
                    "quotes": [asdict(q) for q in raw_quotes] if raw_quotes else [],
                }, f, indent=2, ensure_ascii=False)

            with open("opportunities.json", "w", encoding="utf-8") as f:
                json.dump({
                    "captured_at": ts,
                    "total": len(opportunities),
                    "opportunities": serialize_opportunities(opportunities),
                }, f, indent=2, ensure_ascii=False)

            logger.info("Ciclo concluído em %.1fs. Próximo em %ds.", elapsed, SCAN_INTERVAL)
            time.sleep(SCAN_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Interrompido pelo usuário.")
            break
        except Exception as e:
            logger.exception("Erro inesperado: %s", e)
            time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()