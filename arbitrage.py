from collections import defaultdict
from models import OutcomeOdd


def group_odds_by_match_market(odds: list[OutcomeOdd]) -> dict[tuple[str, str], list[OutcomeOdd]]:
    """Agrupa odds por jogo e mercado para análise.
    
    Args:
        odds: Lista de odds para agrupar
        
    Returns:
        Dicionário com chave (jogo, mercado) e lista de odds como valor
    """
    grouped: dict[tuple[str, str], list[OutcomeOdd]] = defaultdict(list)

    for item in odds:
        key = (item.match, item.market)
        grouped[key].append(item)

    return grouped


def best_odds_per_outcome(items: list[OutcomeOdd]) -> dict[str, OutcomeOdd]:
    """Encontra as melhores odds para cada resultado possível.
    
    Args:
        items: Lista de odds para o mesmo jogo e mercado
        
    Returns:
        Dicionário com melhor odd para cada resultado
    """
    best: dict[str, OutcomeOdd] = {}

    for item in items:
        current = best.get(item.outcome)
        if current is None or item.odd > current.odd:
            best[item.outcome] = item

    return best


def calculate_arbitrage_margin(best: dict[str, OutcomeOdd]) -> float:
    """Calcula a margem de arbitragem (soma das probabilidades implícitas).
    
    Margem < 1.0 indica oportunidade de arbitragem (lucro garantido)
    
    Args:
        best: Dicionário das melhores odds por resultado
        
    Returns:
        Margem de arbitragem (valor < 1.0 = oportunidade)
    """
    return sum(1 / item.odd for item in best.values())


def calculate_stakes(best: dict[str, OutcomeOdd], bankroll: float) -> dict[str, float]:
    """Calcula as apostas ideais para cada resultado em uma arbitragem.
    
    Args:
        best: Dicionário das melhores odds por resultado
        bankroll: Valor total a ser apostado
        
    Returns:
        Dicionário com valor a apostar em cada resultado
        
    Raises:
        ValueError: Se bankroll for negativo ou zero
    """
    if bankroll <= 0:
        raise ValueError(f"Bankroll deve ser positivo, recebido: {bankroll}")
    
    inverse_sum = calculate_arbitrage_margin(best)
    if inverse_sum == 0:
        raise ValueError("Margem de arbitragem inválida (zero)")

    stakes: dict[str, float] = {}
    for outcome, item in best.items():
        stakes[outcome] = bankroll / (item.odd * inverse_sum)

    return stakes


def expected_return(best: dict[str, OutcomeOdd], bankroll: float) -> float:
    """Calcula o retorno esperado em uma arbitragem (é o mesmo para todos os resultados).
    
    Args:
        best: Dicionário das melhores odds por resultado
        bankroll: Valor total apostado
        
    Returns:
        Retorno total esperado (lucro + bankroll original)
    """
    stakes = calculate_stakes(best, bankroll)
    # Em uma arbitragem, o retorno é o mesmo independente do resultado
    # Por isso podemos usar qualquer outcome
    any_outcome = next(iter(best))
    return stakes[any_outcome] * best[any_outcome].odd


def find_arbitrage_opportunities(
    odds: list[OutcomeOdd],
    required_outcomes: set[str] | None = None,
) -> list[dict]:
    """Encontra todas as oportunidades de arbitragem nos odds fornecidos.
    
    Args:
        odds: Lista de odds para análise
        required_outcomes: Conjunto de resultados esperados (ex: {'1', 'X', '2'})
                          Se None, aceita qualquer número de resultados
        
    Returns:
        Lista de oportunidades de arbitragem, ordenadas por lucro percentual
        
    Raises:
        ValueError: Se a lista de odds estiver vazia
    """
    if not odds:
        raise ValueError("Lista de odds não pode estar vazia")
    
    grouped = group_odds_by_match_market(odds)
    results: list[dict] = []

    for (match, market), items in grouped.items():
        best = best_odds_per_outcome(items)

        if required_outcomes and set(best.keys()) != required_outcomes:
            continue

        margin = calculate_arbitrage_margin(best)

        # Oportunidade de arbitragem existe quando margin < 1.0
        # Isso significa que a soma das probabilidades implícitas é < 100%
        if margin < 1.0:
            profit_percent = (1 / margin - 1) * 100 if margin > 0 else 0
            results.append(
                {
                    "match": match,
                    "market": market,
                    "best_odds": best,
                    "margin": margin,
                    "profit_percent": profit_percent,
                }
            )

    results.sort(key=lambda x: x["profit_percent"], reverse=True)
    return results