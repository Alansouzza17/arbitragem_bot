"""Bot de detecção de oportunidades de arbitragem em apostas desportivas.

Este módulo executa a análise de arbitragem consultando sites automaticamente.
"""

import time
import json
from arbitrage import find_arbitrage_opportunities
from adapters.sportingbet import SportingbetAdapter
from adapters.superbet import SuperbetAdapter
from targets import SPORTINGBET_TARGETS, SUPERBET_TARGETS
from utils import print_opportunities
from models import OutcomeOdd


def convert_quotes_to_outcome_odds(quotes):
    """Converte OddQuote ou OutcomeOdd para OutcomeOdd para compatibilidade com arbitrage.py"""
    result = []
    for q in quotes:
        if hasattr(q, 'match_name'):  # OddQuote
            result.append(OutcomeOdd(
                bookmaker=q.bookmaker,
                match=q.match_name,
                market=q.market_key,
                outcome=q.outcome_key,
                odd=q.odd
            ))
        else:  # Já é OutcomeOdd
            result.append(q)
    return result


def main() -> None:
    """Função principal que executa a análise de arbitragem automaticamente."""
    bankroll = 100.0
    
    while True:
        try:
            print("Iniciando consulta automática...")
            all_quotes = []
            
            # Consultar Sportingbet
            for url in SPORTINGBET_TARGETS:
                print(f"Consultando Sportingbet: {url}")
                try:
                    adapter = SportingbetAdapter(url)
                    quotes = adapter.fetch_quotes()
                    all_quotes.extend(quotes)
                    print(f"[Sportingbet] Coletadas {len(quotes)} odds de {url}")
                except Exception as e:
                    print(f"Erro ao consultar Sportingbet {url}: {e}")
            
            # Consultar Superbet
            for url in SUPERBET_TARGETS:
                print(f"Consultando Superbet: {url}")
                try:
                    adapter = SuperbetAdapter(url)
                    quotes = adapter.fetch_quotes()
                    all_quotes.extend(quotes)
                    print(f"[Superbet] Coletadas {len(quotes)} odds de {url}")
                except Exception as e:
                    print(f"Erro ao consultar Superbet {url}: {e}")
            
            print(f"Total de quotes coletadas: {len(all_quotes)}")
            
            if not all_quotes:
                print("Nenhuma quote coletada. Usando dados de exemplo para teste.")
                from sample_data import load_sample_odds
                odds = load_sample_odds()  # Já são OutcomeOdd
                print(f"Usando {len(odds)} quotes de exemplo.")
            else:
                # Converter para formato esperado
                odds = convert_quotes_to_outcome_odds(all_quotes)
            
            # Encontrar oportunidades
            opportunities = find_arbitrage_opportunities(
                odds=odds,
                required_outcomes={"1", "X", "2"},
            )
            
            print(f"Oportunidades encontradas: {len(opportunities)}")
            
            # Salvar resultados
            with open("quotes.json", "w", encoding="utf-8") as f:
                json.dump([q.__dict__ if hasattr(q, '__dict__') else q for q in all_quotes] if all_quotes else [], f, indent=2, ensure_ascii=False)
            
            with open("opportunities.json", "w", encoding="utf-8") as f:
                # Converter objetos para dicionários se necessário
                opportunities_dict = []
                for opp in opportunities:
                    if hasattr(opp, '__dict__'):
                        opportunities_dict.append(opp.__dict__)
                    else:
                        opportunities_dict.append(opp)
                json.dump(opportunities_dict, f, indent=2, ensure_ascii=False)
            
            print("Resultados salvos em quotes.json e opportunities.json")
            
            print_opportunities(opportunities, bankroll)
            
            print("Próxima verificação em 30 segundos...")
            time.sleep(30)
            
        except KeyboardInterrupt:
            print("Interrompido pelo usuário.")
            break
        except Exception as e:
            print(f"Erro: {e}")
            import traceback
            traceback.print_exc()
            time.sleep(30)


if __name__ == "__main__":
    main()