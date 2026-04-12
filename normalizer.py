# normalizer.py — UTF-8 sem BOM
"""Normalização de nomes de times e mercados para matching entre casas de aposta."""

import re
import unicodedata


# ─── Estados brasileiros e sufixos comuns a remover ──────────────────────────
_BR_STATES = {
    "ac", "al", "am", "ap", "ba", "ce", "df", "es", "go",
    "ma", "mg", "ms", "mt", "pa", "pb", "pe", "pi", "pr",
    "rj", "rn", "ro", "rr", "rs", "sc", "se", "sp", "to",
}

_TEAM_SUFFIXES = {
    "fc", "sc", "ec", "ac", "ca", "club", "clube", "esporte",
    "esportes", "sport", "sports", "futebol", "atletico",
    "atletica", "associacao", "sociedad", "united", "city",
    "real", "racing",
}


def _strip_accents(text: str) -> str:
    """Remove acentos e diacríticos."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def normalize_text(value: str) -> str:
    """Normaliza texto: strip, lowercase, sem acentos, espaços limpos.

    Args:
        value: Texto a ser normalizado

    Returns:
        Texto normalizado ou string vazia se None/vazio
    """
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def normalize_team_name(name: str) -> str:
    """Normalização profunda de nome de time para matching entre casas.

    Remove acentos, estados (PR, SP...), sufixos (FC, SC...),
    hífens, parênteses e palavras irrelevantes.

    Exemplos:
        "Athletico-PR"          → "athletico"
        "Athletico Paranaense"  → "athletico paranaense"
        "Coritiba FC"           → "coritiba"
        "São Paulo FC"          → "sao paulo"
        "Al-Hilal"              → "al hilal"
        "Manchester City"       → "manchester"  (city removido)

    Args:
        name: Nome bruto do time

    Returns:
        Nome normalizado para comparação fuzzy
    """
    if not name:
        return ""

    s = name.lower().strip()

    # remove conteúdo entre parênteses ex: "Flamengo (RJ)"
    s = re.sub(r"\(.*?\)", "", s)

    # remove acentos
    s = _strip_accents(s)

    # normaliza hífens e underscores → espaço
    s = re.sub(r"[-_]", " ", s)

    # tokeniza
    tokens = s.split()

    # remove estados brasileiros (token único de 2 letras)
    tokens = [t for t in tokens if t not in _BR_STATES]

    # remove sufixos de clube
    tokens = [t for t in tokens if t not in _TEAM_SUFFIXES]

    # remove tokens puramente numéricos (ex: "1908")
    tokens = [t for t in tokens if not t.isdigit()]

    result = " ".join(tokens).strip()

    # limpa espaços duplos
    return re.sub(r"\s+", " ", result)


def normalize_match_name(name: str) -> str:
    """Normaliza o nome de uma partida para comparação entre casas de aposta.

    Usa normalize_team_name em cada lado do "vs".

    Args:
        name: Nome bruto da partida (ex: "Flamengo vs Palmeiras")

    Returns:
        Nome normalizado (ex: "flamengo vs palmeiras")
    """
    if not name:
        return ""

    base = normalize_text(name)

    # padroniza separador
    base = re.sub(r"\s+vs\.?\s+|\s+x\s+|\s+v\s+|\s+-\s+", " vs ", base)

    if " vs " in base:
        parts = base.split(" vs ", 1)
        home = normalize_team_name(parts[0])
        away = normalize_team_name(parts[1])
        return f"{home} vs {away}"

    return normalize_team_name(base)


def teams_match(name_a: str, name_b: str) -> bool:
    """Verifica se dois nomes de time se referem ao mesmo time.

    Usa correspondência fuzzy: um nome contém o outro após normalização.

    Args:
        name_a: Nome do time A (já normalizado ou não)
        name_b: Nome do time B (já normalizado ou não)

    Returns:
        True se os times são provavelmente o mesmo
    """
    a = normalize_team_name(name_a)
    b = normalize_team_name(name_b)
    if not a or not b:
        return False
    # exact match
    if a == b:
        return True
    # substring: "atletico" ∈ "atletico paranaense"
    if a in b or b in a:
        return True
    # token overlap: pelo menos 1 token em comum com 3+ chars
    tokens_a = {t for t in a.split() if len(t) >= 3}
    tokens_b = {t for t in b.split() if len(t) >= 3}
    return bool(tokens_a & tokens_b)


def matches_match(match_a: str, match_b: str) -> bool:
    """Verifica se dois nomes de partida são a mesma partida.

    Args:
        match_a: Nome da partida A normalizado
        match_b: Nome da partida B normalizado

    Returns:
        True se as partidas são provavelmente a mesma
    """
    if " vs " not in match_a or " vs " not in match_b:
        return match_a == match_b

    home_a, away_a = match_a.split(" vs ", 1)
    home_b, away_b = match_b.split(" vs ", 1)

    return teams_match(home_a, home_b) and teams_match(away_a, away_b)


def _norm_decimal(text: str) -> str:
    return text.replace(",", ".")


def _extract_line(text: str) -> str | None:
    m = re.search(r"(\d+[.,]\d+|\d+)", text)
    if not m:
        return None
    return _norm_decimal(m.group(1))


def normalize_market_and_outcome(
    market_name: str, outcome_name: str
) -> tuple[str | None, str | None]:
    """Normaliza nome de mercado e resultado para chaves padronizadas.

    Args:
        market_name: Nome do mercado como retornado pela casa de aposta
        outcome_name: Nome do resultado como retornado pela casa de aposta

    Returns:
        Tupla (market_key, outcome_key) padronizados,
        ou (None, None) se não reconhecido
    """
    m  = normalize_text(market_name)
    o  = normalize_text(outcome_name)
    on = _norm_decimal(o)

    # ── 1. RESULTADO FINAL 1X2 ───────────────────────────────────────────────
    if any(k in m for k in (
        "resultado final", "1x2", "match result", "vencedor da partida",
        "moneyline", "resultado da partida",
    )):
        mapping = {
            "1": "1", "x": "X", "2": "2",
            "empate": "X", "draw": "X",
            "home": "1", "away": "2",
            "casa": "1", "visitante": "2",
        }
        return "resultado_final_1x2", mapping.get(o, o.upper() or None)

    # ── 2. DUPLA CHANCE ──────────────────────────────────────────────────────
    if any(k in m for k in ("dupla chance", "double chance")):
        mapping = {
            "1 ou empate": "1X", "empate ou 2": "X2", "1 ou 2": "12",
            "1x": "1X", "x2": "X2", "12": "12",
            "home or draw": "1X", "draw or away": "X2", "home or away": "12",
            "1 or draw": "1X", "draw or 2": "X2", "1 or 2": "12",
        }
        return "dupla_chance", mapping.get(o)

    # ── 3. AMBAS MARCAM (BTTS) ───────────────────────────────────────────────
    if any(k in m for k in (
        "ambas as equipes marcam", "ambas marcam",
        "both teams to score", "btts", "ambos marcam",
    )):
        mapping = {
            "sim": "SIM", "não": "NAO", "nao": "NAO",
            "yes": "SIM", "no": "NAO",
            "s": "SIM", "n": "NAO",
        }
        return "ambas_marcam", mapping.get(o)

    # ── 4. OVER/UNDER — TOTAL DE GOLS ───────────────────────────────────────
    if any(k in m for k in (
        "total de gols", "total goals", "over/under",
        "mais/menos", "gols na partida",
    )):
        line = _extract_line(on)
        if line:
            key = f"over_under_{line.replace('.', '_')}"
            if any(k in on for k in ("over", "mais de", "acima de", "+")):
                return key, "OVER"
            if any(k in on for k in ("under", "menos de", "abaixo de")):
                return key, "UNDER"
            if "ou mais" in on:
                return key, "OVER"
            if "ou menos" in on:
                return key, "UNDER"

    # ── 5. CHANCE MISTA ──────────────────────────────────────────────────────
    if any(k in m for k in ("chance mista", "mixed zone", "result/btts")):
        mapping = {
            "1/sim": "1_SIM", "1/não": "1_NAO", "1/nao": "1_NAO",
            "x/sim": "X_SIM", "x/não": "X_NAO", "x/nao": "X_NAO",
            "2/sim": "2_SIM", "2/não": "2_NAO", "2/nao": "2_NAO",
            "home/yes": "1_SIM", "home/no": "1_NAO",
            "draw/yes": "X_SIM", "draw/no": "X_NAO",
            "away/yes": "2_SIM", "away/no": "2_NAO",
        }
        return "chance_mista", mapping.get(o)

    # ── 6. GOLS CASA ─────────────────────────────────────────────────────────
    if any(k in m for k in (
        "gols do time da casa", "home team goals", "gols casa",
        "total gols casa", "home goals",
    )):
        line = _extract_line(on)
        if line:
            key = f"gols_casa_over_under_{line.replace('.', '_')}"
            if any(k in on for k in ("over", "mais", "acima", "+")):
                return key, "OVER"
            if any(k in on for k in ("under", "menos", "abaixo")):
                return key, "UNDER"

    # ── 7. GOLS VISITANTE ────────────────────────────────────────────────────
    if any(k in m for k in (
        "gols do time visitante", "away team goals", "gols visitante",
        "total gols visitante", "away goals",
    )):
        line = _extract_line(on)
        if line:
            key = f"gols_visitante_over_under_{line.replace('.', '_')}"
            if any(k in on for k in ("over", "mais", "acima", "+")):
                return key, "OVER"
            if any(k in on for k in ("under", "menos", "abaixo")):
                return key, "UNDER"

    # ── 8. RESULTADO INTERVALO ───────────────────────────────────────────────
    if any(k in m for k in (
        "resultado intervalo", "half time", "intervalo",
        "resultado no intervalo", "ht result", "1º tempo",
        "primeiro tempo resultado",
    )):
        mapping = {
            "1": "1", "x": "X", "2": "2",
            "empate": "X", "draw": "X",
            "home": "1", "away": "2",
            "casa": "1", "visitante": "2",
        }
        return "resultado_intervalo", mapping.get(o, o.upper() or None)

    # ── 9. HANDICAP EUROPEU ──────────────────────────────────────────────────
    if any(k in m for k in (
        "handicap europeu", "european handicap", "handicap (3 vias)",
    )):
        line_m = re.search(r"([+-]?\d+)", m)
        line = line_m.group(1) if line_m else "0"
        key = f"handicap_europeu_{line.replace('-', 'neg').replace('+', 'pos')}"
        mapping = {
            "1": "1", "x": "X", "2": "2",
            "empate": "X", "draw": "X",
            "home": "1", "away": "2",
        }
        return key, mapping.get(o, o.upper() or None)

    # ── 10. HANDICAP ASIÁTICO ────────────────────────────────────────────────
    if any(k in m for k in (
        "handicap asiático", "asian handicap", "handicap asiatico",
    )):
        line_m = re.search(r"([+-]?\d+[.,]?\d*)", on)
        line = _norm_decimal(line_m.group(1)) if line_m else "0"
        key = f"handicap_asiatico_{line.replace('-','neg').replace('+','pos').replace('.','_')}"
        if any(k in on for k in ("home", "casa", "1")):
            return key, "HOME"
        if any(k in on for k in ("away", "visitante", "2")):
            return key, "AWAY"
        return key, o.upper() or None

    # ── 11. PLACAR EXATO ─────────────────────────────────────────────────────
    if any(k in m for k in (
        "placar exato", "correct score", "placar correto", "score exato",
    )):
        score = re.sub(r"[\s:\-]", "_", o.strip())
        score = re.sub(r"[^0-9_]", "", score)
        if re.match(r"^\d+_\d+$", score):
            return "placar_exato", score
        if any(k in o for k in ("outro", "other", "qualquer")):
            return "placar_exato", "OUTROS"

    # ── 12. CANTOS ───────────────────────────────────────────────────────────
    if any(k in m for k in (
        "total de cantos", "total corners", "escanteios",
        "cantos", "corner kicks",
    )):
        line = _extract_line(on)
        if line:
            key = f"cantos_over_under_{line.replace('.', '_')}"
            if any(k in on for k in ("over", "mais", "acima", "+")):
                return key, "OVER"
            if any(k in on for k in ("under", "menos", "abaixo")):
                return key, "UNDER"

    # ── 13. CARTÕES ──────────────────────────────────────────────────────────
    if any(k in m for k in (
        "total de cartões", "total cards", "cartões",
        "yellow cards", "cartões amarelos",
    )):
        line = _extract_line(on)
        if line:
            key = f"cartoes_over_under_{line.replace('.', '_')}"
            if any(k in on for k in ("over", "mais", "acima", "+")):
                return key, "OVER"
            if any(k in on for k in ("under", "menos", "abaixo")):
                return key, "UNDER"

    return None, None