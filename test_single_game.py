from adapters.sportingbet import SportingbetAdapter

adapter = SportingbetAdapter()
game_url = "https://www.sportingbet.bet.br/pt-br/sports/eventos/porto-nottingham-forest-2:7771751"

print(f"Testando extração de um jogo específico: {game_url}")
quotes = adapter._fetch_single_game(game_url)
print(f"Cotações extraídas: {len(quotes)}")
for quote in quotes[:5]:  # Mostrar primeiras 5
    print(f"  {quote.match_name}: {quote.market_key} {quote.outcome_key} = {quote.odd}")