import re


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def normalize_match_name(name: str) -> str:
    base = normalize_text(name)
    base = base.replace(" v ", " vs ")
    base = base.replace(" x ", " vs ")
    return base


def normalize_market_and_outcome(market_name: str, outcome_name: str) -> tuple[str | None, str | None]:
    m = normalize_text(market_name)
    o = normalize_text(outcome_name)

    # Resultado Final / 1X2
    if "resultado final" in m or "1x2" in m or "match result" in m:
        mapping = {
            "1": "1",
            "x": "X",
            "2": "2",
            "empate": "X",
            "draw": "X",
            "home": "1",
            "away": "2",
        }
        return "resultado_final_1x2", mapping.get(o, o.upper())

    # Dupla chance
    if "dupla chance" in m or "double chance" in m:
        mapping = {
            "1 ou empate": "1X",
            "empate ou 2": "X2",
            "1 ou 2": "12",
            "1x": "1X",
            "x2": "X2",
            "12": "12",
            "home or draw": "1X",
            "draw or away": "X2",
            "home or away": "12",
        }
        return "dupla_chance", mapping.get(o)

    # Ambas marcam
    if "ambas as equipes marcam" in m or "ambas marcam" in m or "both teams to score" in m:
        mapping = {
            "sim": "SIM",
            "não": "NAO",
            "nao": "NAO",
            "yes": "SIM",
            "no": "NAO",
        }
        return "ambas_marcam", mapping.get(o)

    # Over/Under 2.5
    if ("total de gols" in m or "over/under" in m or "total goals" in m) and ("2.5" in o or "2,5" in o):
        mapping = {
            "mais de 2.5": "OVER_2_5",
            "menos de 2.5": "UNDER_2_5",
            "over 2.5": "OVER_2_5",
            "under 2.5": "UNDER_2_5",
        }
        return "over_under_2_5", mapping.get(o)

    return None, None
