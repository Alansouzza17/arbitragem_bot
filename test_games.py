from adapters.sportingbet import SportingbetAdapter
adapter = SportingbetAdapter()
print('Testando detecção de jogos...')
games = adapter._detect_available_games()
print(f'Jogos detectados: {len(games)}')
for i, game in enumerate(games[:3]):
    print(f'{i+1}: {game}')