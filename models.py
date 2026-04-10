"""Modelos de dados para o sistema de arbitragem."""

from dataclasses import dataclass


@dataclass
class OutcomeOdd:
    """Representa uma odd para um resultado específico de um jogo.
    
    Attributes:
        bookmaker: Nome da casa de apostas que oferece a odd
        match: Identificador do jogo/partida (ex: "Arsenal vs Sporting")
        market: Tipo de mercado (ex: "Resultado Final", "Ambos marcam")
        outcome: Resultado específico (ex: "1", "X", "2" para resultado final)
        odd: Valor da odd (ex: 2.50, 3.00)
    """
    bookmaker: str
    match: str
    market: str
    outcome: str
    odd: float


@dataclass
class OddQuote:
    """Representa uma odd coletada de uma casa de apostas.
    
    Attributes:
        bookmaker: Nome da casa de apostas
        match_id: ID único da partida
        match_name: Nome da partida (ex: "Arsenal vs Sporting")
        market_key: Chave do mercado normalizada
        outcome_key: Chave do resultado normalizada
        odd: Valor da odd
        source_url: URL de origem (opcional)
    """
    bookmaker: str
    match_id: str
    match_name: str
    market_key: str
    outcome_key: str
    odd: float
    source_url: str | None = None