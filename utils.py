"""Utilitários para exibição de resultados de arbitragem."""

import re
import logging
import unicodedata

from arbitrage import calculate_stakes, expected_return

logger = logging.getLogger(__name__)


def normalize_match_name(name: str) -> str:
    """Normaliza o nome de uma partida removendo acentos e padronizando conectores.

    Args:
        name: Nome bruto da partida

    Returns:
        Nome normalizado para comparação (ex: "arsenal sporting")
    """
    if not name:
        return ""
    name = name.lower()
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    name = name.replace(" vs ", " ")
    name = name.replace(" x ", " ")
    name = name.replace(" - ", " ")
    name = name.replace(" fc ", " ")
    name = name.replace(" club ", " ")
    name = name.replace(" ca ", " ")
    name = re.sub(r"\s+", " ", name).strip()
    return name


def print_opportunities(opportunities: list[dict], bankroll: float) -> None:
    """Exibe as oportunidades de arbitragem encontradas de forma formatada.

    Args:
        opportunities: Lista de oportunidades retornadas por find_arbitrage_opportunities
        bankroll: Valor total a ser apostado (usado para cálculos)

    Raises:
        ValueError: Se bankroll for negativo ou zero
    """
    if bankroll <= 0:
        raise ValueError(f"Bankroll deve ser positivo, recebido: {bankroll}")

    if not opportunities:
        logger.info("Nenhuma arbitragem encontrada.")
        print("Nenhuma arbitragem encontrada.")
        return

    print(f"\nTotal de oportunidades encontradas: {len(opportunities)}")
    print(f"Bankroll total: R$ {bankroll:.2f}\n")

    for i, opp in enumerate(opportunities, start=1):
        print("\n" + "=" * 60)
        print(f"Oportunidade #{i}")
        print(f"Jogo   : {opp['match']}")
        print(f"Mercado: {opp['market']}")
        print(f"Margem : {opp['margin']:.4f}")
        print(f"Lucro  : {opp['profit_percent']:.2f}%")

        stakes = calculate_stakes(opp["best_odds"], bankroll)
        retorno = expected_return(opp["best_odds"], bankroll)
        lucro = retorno - bankroll

        print("\nMelhores odds por resultado:")
        for outcome, item in opp["best_odds"].items():
            print(f"  {outcome}: {item.odd} | {item.bookmaker}")

        print("\nDistribuição sugerida:")
        for outcome, stake in stakes.items():
            print(f"  {outcome}: R$ {stake:.2f}")

        print(f"\nRetorno estimado : R$ {retorno:.2f}")
        print(f"Lucro estimado   : R$ {lucro:.2f}")

    logger.info(
        "%d oportunidade(s) exibida(s). Bankroll=R$%.2f",
        len(opportunities),
        bankroll,
    )