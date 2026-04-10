# Bot de Arbitragem de Apostas

Sistema automatizado para detectar oportunidades de arbitragem em apostas esportivas.

## Estrutura

- `main.py`: Programa principal que executa consultas automáticas e análise.
- `login_once.py`: Salva sessões de login manualmente para reuso.
- `run_dashboard.py`: Executa o dashboard web.
- `targets.py`: Lista de URLs para consultar.
- `flask_arbitrage_dashboard.py`: Dashboard web para visualizar oportunidades.
- `adapters/`: Adaptadores para cada casa de apostas.
- `utils.py`: Utilitários, incluindo normalização de nomes.

## Como Usar

### 1. Configurar Sessões de Login (Uma Vez)

Execute para salvar as sessões de login:

```bash
python login_once.py
```

Isso criará `state_superbet.json` e `state_sportingbet.json` com as sessões autenticadas.

### 2. Executar Consulta Automática

```bash
python main.py
```

O programa irá:
- Consultar automaticamente as URLs em `targets.py`
- Coletar odds dos sites usando sessões salvas
- Analisar oportunidades de arbitragem
- Salvar resultados em `quotes.json` e `opportunities.json`
- Repetir a cada 30 segundos

### 3. Visualizar Dashboard (Opcional)

Em outro terminal:

```bash
python run_dashboard.py
```

Acesse http://localhost:5000 para ver as oportunidades em tempo real.

## Funcionalidades

- **Automação Completa**: Consultas automáticas sem intervenção manual.
- **Sessões Persistentes**: Reutiliza logins salvos.
- **Análise em Tempo Real**: Loop contínuo de verificação.
- **Normalização de Dados**: Padroniza nomes e mercados.
- **Fallback por Texto**: Extração alternativa para Sportingbet.
- **Dashboard Web**: Interface para monitoramento.
- **Salvamento Automático**: Resultados salvos em JSON.

## Configurações

- **Intervalo de Verificação**: 30 segundos (configurável em `main.py`)
- **URLs Alvo**: Definidas em `targets.py`
- **Bankroll**: 100.0 (configurável em `main.py`)
- **Mercados**: Focado em 1X2 por padrão

## Dependências

- Python 3.8+
- Playwright
- Flask
- Outras dependências em `requirements.txt`

Instale com:

```bash
pip install -r requirements.txt
playwright install
```

- `SCAN_INTERVAL`: Segundos entre varreduras (padrão: 30).
- `BANKROLL`: Valor para cálculos de stakes (padrão: 100.0).
- `MIN_PROFIT_PERCENT`: Margem mínima para oportunidades (padrão: 1.0).

## Adaptadores

- **Superbet**: Coleta via API JSON.
- **Sportingbet**: Coleta via API JSON com fallback por texto.

## Dados Salvos

- `quotes.json`: Todas as odds coletadas.
- `opportunities.json`: Oportunidades de arbitragem encontradas.
- `debug_sportingbet.html`: HTML da página Sportingbet para debug.