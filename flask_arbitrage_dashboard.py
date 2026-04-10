"""Dashboard web para monitoramento de oportunidades de arbitragem."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from flask import Flask, render_template_string, jsonify
from typing import Dict, List
import json
import os

from arbitrage import find_arbitrage_opportunities
from models import OutcomeOdd, OddQuote
from sample_data import load_sample_odds

app = Flask(__name__)

# Configurações
BANKROLL = 100.0
MIN_PROFIT_PERCENT = 1.0
REFRESH_SECONDS = 30


@dataclass
class ArbitrageOpportunity:
    """Representa uma oportunidade de arbitragem."""
    match: str
    market: str
    margin: float
    profit_percent: float
    best_odds: Dict[str, OutcomeOdd]
    stakes: Dict[str, float]
    scenario_profit: Dict[str, float]


def load_quotes_from_file() -> List[OddQuote]:
    """Carrega quotes do arquivo JSON salvo pelo scanner."""
    try:
        if os.path.exists("quotes.json"):
            with open("quotes.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                return [OddQuote(**q) for q in data]
    except Exception as e:
        print(f"Erro ao carregar quotes: {e}")
    return load_sample_odds()  # fallback para dados de exemplo


def load_opportunities_from_file() -> List[dict]:
    """Carrega oportunidades do arquivo JSON salvo pelo scanner."""
    try:
        if os.path.exists("opportunities.json"):
            with open("opportunities.json", "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print(f"Erro ao carregar oportunidades: {e}")
    return []  # fallback vazio


def convert_to_opportunity(opp_dict: dict, bankroll: float) -> ArbitrageOpportunity:
    """Converte o resultado do arbitrage.py para ArbitrageOpportunity."""
    from arbitrage import calculate_stakes, expected_return

    stakes = calculate_stakes(opp_dict["best_odds"], bankroll)
    retorno = expected_return(opp_dict["best_odds"], bankroll)
    total_stakes = sum(stakes.values())

    # Calcular lucro por cenário
    scenario_profit = {}
    for outcome, stake in stakes.items():
        gross = stake * opp_dict["best_odds"][outcome].odd
        scenario_profit[outcome] = round(gross - total_stakes, 2)

    return ArbitrageOpportunity(
        match=opp_dict["match"],
        market=opp_dict["market"],
        margin=opp_dict["margin"],
        profit_percent=opp_dict["profit_percent"],
        best_odds=opp_dict["best_odds"],
        stakes=stakes,
        scenario_profit=scenario_profit,
    )


def fetch_all_quotes() -> List[OddQuote]:
    """Carrega odds do arquivo JSON salvo pelo scanner."""
    return load_quotes_from_file()


def find_opportunities() -> List[ArbitrageOpportunity]:
    """Carrega oportunidades do arquivo JSON salvo pelo scanner."""
    raw_opportunities = load_opportunities_from_file()
    return [convert_to_opportunity(opp, BANKROLL) for opp in raw_opportunities]

    # Filtra por lucro mínimo e converte para o formato do dashboard
    opportunities = []
    for opp in raw_opportunities:
        if opp["profit_percent"] >= MIN_PROFIT_PERCENT:
            opportunities.append(convert_to_opportunity(opp, BANKROLL))

    return opportunities


PAGE_TEMPLATE = """
<!doctype html>
<html lang="pt-br">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Painel de Arbitragem</title>
  <meta http-equiv="refresh" content="{{ refresh_seconds }}">
  <style>
    body { font-family: Arial, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
    .wrap { max-width: 1100px; margin: 0 auto; }
    .top { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; }
    .title { font-size: 28px; font-weight: 700; }
    .meta { color: #94a3b8; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 18px; margin-top: 18px; box-shadow: 0 10px 30px rgba(0,0,0,0.25); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    .pill { display: inline-block; padding: 6px 10px; border-radius: 999px; background: #1d4ed8; font-size: 12px; }
    table { width: 100%; border-collapse: collapse; margin-top: 12px; }
    th, td { text-align: left; padding: 10px; border-bottom: 1px solid #1f2937; }
    th { color: #93c5fd; }
    .profit { color: #4ade80; font-weight: 700; }
    .muted { color: #94a3b8; }
    .empty { padding: 30px; text-align: center; color: #94a3b8; }
    .footer { margin-top: 18px; color: #94a3b8; font-size: 13px; }
    a { color: #93c5fd; text-decoration: none; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <div class="title">Painel de Arbitragem</div>
        <div class="meta">Atualização automática a cada {{ refresh_seconds }}s · Última atualização: {{ generated_at }}</div>
      </div>
      <div>
        <span class="pill">Banca base: R$ {{ bankroll }}</span>
      </div>
    </div>

    {% if opportunities %}
      {% for opp in opportunities %}
        <div class="card">
          <div class="top">
            <div>
              <h2 style="margin:0 0 8px 0;">{{ opp.match }}</h2>
              <div class="muted">Mercado: {{ opp.market }}</div>
            </div>
            <div style="text-align:right;">
              <div class="profit">Lucro teórico: {{ '%.2f'|format(opp.profit_percent) }}%</div>
              <div class="muted">Margem: {{ '%.6f'|format(opp.margin) }}</div>
            </div>
          </div>

          <div class="grid" style="margin-top:14px;">
            <div>
              <strong>Melhores odds</strong>
              <table>
                <thead>
                  <tr><th>Saída</th><th>Odd</th><th>Casa</th></tr>
                </thead>
                <tbody>
                  {% for outcome, quote in opp.best_odds.items() %}
                  <tr>
                    <td>{{ outcome }}</td>
                    <td>{{ quote.odd }}</td>
                    <td>{{ quote.bookmaker }}</td>
                  </tr>
                  {% endfor %}
                </tbody>
              </table>
            </div>

            <div>
              <strong>Distribuição sugerida</strong>
              <table>
                <thead>
                  <tr><th>Saída</th><th>Stake</th><th>Lucro líquido</th></tr>
                </thead>
                <tbody>
                  {% for outcome, stake in opp.stakes.items() %}
                  <tr>
                    <td>{{ outcome }}</td>
                    <td>R$ {{ '%.2f'|format(stake) }}</td>
                    <td class="profit">R$ {{ '%.2f'|format(opp.scenario_profit[outcome]) }}</td>
                  </tr>
                  {% endfor %}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      {% endfor %}
    {% else %}
      <div class="card empty">Nenhuma oportunidade acima do lucro mínimo configurado.</div>
    {% endif %}

    <div class="footer">
      Endpoint JSON: <a href="/api/opportunities">/api/opportunities</a>
    </div>
  </div>
</body>
</html>
"""


@app.route("/")
def index():
    """Página principal do dashboard."""
    opportunities = find_opportunities()
    return render_template_string(
        PAGE_TEMPLATE,
        opportunities=opportunities,
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        refresh_seconds=REFRESH_SECONDS,
        bankroll=f"{BANKROLL:.2f}",
    )


@app.route("/api/opportunities")
def api_opportunities():
    """API JSON com oportunidades de arbitragem."""
    opportunities = find_opportunities()
    return jsonify(
        {
            "generated_at": datetime.now().isoformat(),
            "count": len(opportunities),
            "opportunities": [
                {
                    "match": opp.match,
                    "market": opp.market,
                    "margin": opp.margin,
                    "profit_percent": opp.profit_percent,
                    "best_odds": {
                        outcome: {
                            "bookmaker": quote.bookmaker,
                            "odd": quote.odd,
                        }
                        for outcome, quote in opp.best_odds.items()
                    },
                    "stakes": opp.stakes,
                    "scenario_profit": opp.scenario_profit,
                }
                for opp in opportunities
            ],
        }
    )


if __name__ == "__main__":
    print("🚀 Iniciando dashboard de arbitragem...")
    print(f"📊 Banca configurada: R$ {BANKROLL}")
    print(f"💰 Lucro mínimo: {MIN_PROFIT_PERCENT}%")
    print(f"🔄 Atualização: {REFRESH_SECONDS}s")
    print("\n🌐 Acesse: http://localhost:5000")
    print("📡 API JSON: http://localhost:5000/api/opportunities")
    app.run(debug=True, port=5000)
