"""Teste das modificações para automação."""

from adapters.sportingbet import SportingbetAdapter
from adapters.superbet import SuperbetAdapter

def test_adapters():
    print("Testando detecção automática de jogos...")
    
    # Testar Sportingbet
    try:
        print("Testando Sportingbet...")
        adapter = SportingbetAdapter()
        game_urls = adapter._detect_available_games()
        print(f"Sportingbet: Detectados {len(game_urls)} jogos")
        if game_urls:
            print(f"Primeiro jogo: {game_urls[0]}")
    except Exception as e:
        print(f"Erro Sportingbet: {e}")

    # Testar Superbet
    try:
        print("Testando Superbet...")
        adapter = SuperbetAdapter()
        game_urls = adapter._detect_available_games()
        print(f"Superbet: Detectados {len(game_urls)} jogos")
        if game_urls:
            print(f"Primeiro jogo: {game_urls[0]}")
    except Exception as e:
        print(f"Erro Superbet: {e}")

if __name__ == "__main__":
    test_adapters()