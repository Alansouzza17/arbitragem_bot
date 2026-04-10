"""Dados de exemplo para testes e demonstração."""

from models import OutcomeOdd


def load_sample_odds() -> list[OutcomeOdd]:
    """Carrega um conjunto de dados de exemplo com odds de diferentes casas.
    
    Returns:
        Lista de OutcomeOdd com dados de exemplo para 3 jogos
    """
    return [
        OutcomeOdd("Casa A", "Arsenal vs Sporting", "Resultado Final", "1", 2.20),
        OutcomeOdd("Casa B", "Arsenal vs Sporting", "Resultado Final", "X", 3.60),
        OutcomeOdd("Casa C", "Arsenal vs Sporting", "Resultado Final", "2", 4.20),

        OutcomeOdd("Casa A", "Barcelona vs Atletico", "Resultado Final", "1", 2.05),
        OutcomeOdd("Casa B", "Barcelona vs Atletico", "Resultado Final", "X", 3.40),
        OutcomeOdd("Casa C", "Barcelona vs Atletico", "Resultado Final", "2", 3.80),

        OutcomeOdd("Casa A", "PSG vs Liverpool", "Resultado Final", "1", 2.55),
        OutcomeOdd("Casa B", "PSG vs Liverpool", "Resultado Final", "X", 3.80),
        OutcomeOdd("Casa C", "PSG vs Liverpool", "Resultado Final", "2", 3.10),
    ]