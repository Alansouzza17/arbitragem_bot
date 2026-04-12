"""Modelos de dados para o sistema de arbitragem."""

import time
from dataclasses import dataclass, field


@dataclass
class OddQuote:
    """Odd coletada de uma casa de aposta.

    Attributes:
        bookmaker:   Nome da casa de apostas
        match_id:    ID único da partida (interno da casa)
        match_name:  Nome normalizado da partida
        market_key:  Chave do mercado normalizada
        outcome_key: Chave do resultado normalizada
        odd:         Valor decimal da odd
        source_url:  URL de origem
        timestamp:   Momento da coleta (unix time)
    """
    bookmaker:   str
    match_id:    str
    match_name:  str
    market_key:  str
    outcome_key: str
    odd:         float
    source_url:  str | None = None
    timestamp:   float = field(default_factory=time.time)


@dataclass
class OutcomeOdd:
    """Odd no formato usado pelo motor de arbitragem.

    Attributes:
        bookmaker: Nome da casa de apostas
        match:     Nome normalizado da partida
        market:    Chave do mercado
        outcome:   Resultado (ex: '1', 'X', '2', 'OVER')
        odd:       Valor decimal da odd
    """
    bookmaker: str
    match:     str
    market:    str
    outcome:   str
    odd:       float