"""Motor de detecção de oportunidades de arbitragem (surebet)."""

from collections import defaultdict
from models import OutcomeOdd
from normalizer import matches_match


# ─── Outcomes esperados por mercado fixo ─────────────────────────────────────
REQUIRED_OUTCOMES_BY_MARKET: dict[str, set[str]] = {
    "resultado_final_1x2": {"1", "X", "2"},
    "resultado_intervalo":  {"1", "X", "2"},
    "dupla_chance":         {"1X", "X2", "12"},
    "ambas_marcam":         {"SIM", "NAO"},
    "chance_mista":         {"1_SIM", "1_NAO", "X_SIM", "X_NAO", "2_SIM", "2_NAO"},
}

_TWO_WAY_PREFIXES = (
    "over_under_",
    "gols_casa_over_under_",
    "gols_visitante_over_under_",
    "cantos_over_under_",
    "cartoes_over_under_",
    "handicap_asiatico_",
)

_THREE_WAY_PREFIXES = ("handicap_europeu_",)


def _expected_outcomes(market_key: str) -> set[str] | None:
    """Retorna outcomes esperados para o mercado, ou None para dinâmicos."""
    if market_key in REQUIRED_OUTCOMES_BY_MARKET:
        return REQUIRED_OUTCOMES_BY_MARKET[market_key]
    for prefix in _TWO_WAY_PREFIXES:
        if market_key.startswith(prefix):
            return {"OVER", "UNDER"} if "over_under" in market_key or "cantos" in market_key or "cartoes" in market_key else {"HOME", "AWAY"}
    for prefix in _THREE_WAY_PREFIXES:
        if market_key.startswith(prefix):
            return {"1", "X", "2"}
    return None


def group_odds_by_match_market(
    odds: list[OutcomeOdd],
    use_fuzzy: bool = True,
) -> dict[tuple[str, str], list[OutcomeOdd]]:
    """Agrupa odds por (jogo, mercado) com matching fuzzy opcional.

    Com use_fuzzy=True, "Atletico PR" e "Athletico Paranaense" são agrupados
    na mesma chave, permitindo que odds de casas diferentes sejam comparadas.

    Args:
        odds:      Lista de OutcomeOdd
        use_fuzzy: Se True, usa matches_match() para normalizar partidas

    Returns:
        Dicionário (match_canonical, market) → lista de odds
    """
    grouped: dict[tuple[str, str], list[OutcomeOdd]] = defaultdict(list)

    # índice de nomes canônicos já vistos: canonical → lista de OutcomeOdd
    canonical_map: dict[str, str] = {}  # match_name → canonical

    for item in odds:
        market = item.market
        name   = item.match

        # tenta reusar canonical existente via fuzzy
        canonical = None
        if use_fuzzy:
            for existing in canonical_map:
                if matches_match(name, existing):
                    canonical = canonical_map[existing]
                    break

        if canonical is None:
            canonical = name
            canonical_map[name] = canonical

        grouped[(canonical, market)].append(item)

    return grouped


def best_odds_per_outcome(items: list[OutcomeOdd]) -> dict[str, OutcomeOdd]:
    """Retorna a melhor odd de cada casa para cada outcome."""
    best: dict[str, OutcomeOdd] = {}
    for item in items:
        current = best.get(item.outcome)
        if current is None or item.odd > current.odd:
            best[item.outcome] = item
    return best


def calculate_arbitrage_margin(best: dict[str, OutcomeOdd]) -> float:
    """Calcula margem implícita. Valor < 1.0 = oportunidade de lucro."""
    return sum(1 / item.odd for item in best.values())


def calculate_stakes(best: dict[str, OutcomeOdd], bankroll: float) -> dict[str, float]:
    """Calcula apostas ótimas para distribuir o bankroll.

    Args:
        best:     Melhores odds por outcome
        bankroll: Capital total disponível

    Returns:
        Dicionário outcome → valor a apostar

    Raises:
        ValueError: Se bankroll ≤ 0
    """
    if bankroll <= 0:
        raise ValueError(f"Bankroll deve ser positivo, recebido: {bankroll}")
    inverse_sum = calculate_arbitrage_margin(best)
    if inverse_sum == 0:
        raise ValueError("Margem inválida (zero)")
    return {
        outcome: bankroll / (item.odd * inverse_sum)
        for outcome, item in best.items()
    }


def expected_return(best: dict[str, OutcomeOdd], bankroll: float) -> float:
    """Retorno total esperado (bankroll + lucro) para qualquer outcome."""
    stakes = calculate_stakes(best, bankroll)
    any_outcome = next(iter(best))
    return stakes[any_outcome] * best[any_outcome].odd


def find_arbitrage_opportunities(
    odds: list[OutcomeOdd],
    required_outcomes: set[str] | None = None,
    min_profit_percent: float = 0.0,
    use_fuzzy: bool = True,
) -> list[dict]:
    """Encontra todas as oportunidades de arbitragem.

    Args:
        odds:                Lista de OutcomeOdd coletadas
        required_outcomes:   Filtra por conjunto fixo (retrocompatibilidade)
        min_profit_percent:  Lucro mínimo para incluir resultado
        use_fuzzy:           Usa matching fuzzy de nomes de times

    Returns:
        Lista de oportunidades ordenadas por profit_percent decrescente
    """
    if not odds:
        return []

    grouped = group_odds_by_match_market(odds, use_fuzzy=use_fuzzy)
    results: list[dict] = []

    for (match, market), items in grouped.items():
        # filtra: exige pelo menos 2 casas diferentes
        bookmakers = {item.bookmaker for item in items}
        if len(bookmakers) < 2:
            continue

        best = best_odds_per_outcome(items)

        # valida outcomes esperados
        if required_outcomes:
            if set(best.keys()) != required_outcomes:
                continue
        else:
            expected = _expected_outcomes(market)
            if expected is not None and set(best.keys()) != expected:
                continue

        margin = calculate_arbitrage_margin(best)
        if margin >= 1.0:
            continue

        profit_percent = (1 / margin - 1) * 100
        if profit_percent < min_profit_percent:
            continue

        results.append({
            "match":          match,
            "market":         market,
            "best_odds":      best,
            "margin":         margin,
            "profit_percent": profit_percent,
            "bookmakers":     list(bookmakers),
        })

    results.sort(key=lambda x: x["profit_percent"], reverse=True)
    return results