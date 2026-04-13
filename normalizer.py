from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Optional, Tuple


_TEAM_NOISE = {
    "fc",
    "sc",
    "ac",
    "ec",
    "cf",
    "cd",
    "club",
    "clube",
    "de",
    "do",
    "da",
    "the",
}

_STATE_SUFFIXES = {
    "pr",
    "sp",
    "rj",
    "mg",
    "rs",
    "ba",
    "pe",
    "ce",
    "go",
    "sc",
    "mt",
    "ms",
    "df",
    "pb",
    "rn",
    "al",
    "se",
    "pi",
    "pa",
    "am",
    "ap",
    "ro",
    "rr",
    "to",
    "ma",
    "es",
    "ac",
}

_ALIAS_MAP = {
    "athletico pr": "athletico paranaense",
    "athletico-pr": "athletico paranaense",
    "atletico pr": "athletico paranaense",
    "coritiba pr": "coritiba",
    "bragantino": "rb bragantino",
    "man city": "manchester city",
    "man utd": "manchester united",
    "tottenham hotspur": "tottenham",
    "newcastle utd": "newcastle united",
}


def strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_text(text: str) -> str:
    text = strip_accents(text or "")
    text = text.lower().strip()
    text = text.replace("-", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_team_name(team: str) -> str:
    raw = normalize_text(team)
    if not raw:
        return ""

    if raw in _ALIAS_MAP:
        return _ALIAS_MAP[raw]

    tokens = []
    parts = raw.split()
    for i, token in enumerate(parts):
        if token in _TEAM_NOISE:
            continue
        if i == len(parts) - 1 and token in _STATE_SUFFIXES:
            continue
        tokens.append(token)

    normalized = " ".join(tokens).strip()
    if normalized in _ALIAS_MAP:
        return _ALIAS_MAP[normalized]
    return normalized


def split_match_name(match_name: str) -> tuple[str, str]:
    text = remove_time_prefix(match_name)
    text = normalize_text(text)

    separators = [" vs ", " v ", " x "]

    for sep in separators:
        if sep in text:
            left, right = text.split(sep, 1)

            left = remove_time_prefix(left)
            right = remove_time_prefix(right)

            return normalize_team_name(left), normalize_team_name(right)

    words = text.split()

    if len(words) >= 4:
        mid = len(words) // 2

        left = normalize_team_name(" ".join(words[:mid]))
        right = normalize_team_name(" ".join(words[mid:]))

        return left, right

    return normalize_team_name(text), ""


def normalize_match_name(match_name: str) -> str:
    match_name = remove_time_prefix(match_name)

    home, away = split_match_name(match_name)

    home = remove_time_prefix(home)
    away = remove_time_prefix(away)

    if home and away:
        return f"{home} vs {away}"

    return home or away

def remove_time_prefix(text: str) -> str:
    text = re.sub(r"^\s*\d{1,2}[:h]?\d{2}\s+", "", text)
    text = re.sub(r"^\s*\d{1,2}\s+", "", text)
    return text.strip()


def teams_match(a: str, b: str, threshold: float = 0.88) -> bool:
    a = normalize_team_name(a)
    b = normalize_team_name(b)
    if not a or not b:
        return False
    if a == b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= threshold


def matches_match(a: str, b: str, threshold: float = 0.88) -> bool:
    a_home, a_away = split_match_name(a)
    b_home, b_away = split_match_name(b)

    if not all([a_home, a_away, b_home, b_away]):
        return normalize_match_name(a) == normalize_match_name(b)

    direct = teams_match(a_home, b_home, threshold) and teams_match(a_away, b_away, threshold)
    swapped = teams_match(a_home, b_away, threshold) and teams_match(a_away, b_home, threshold)
    return direct or swapped


def normalize_market_and_outcome(market_name: str, outcome_name: str) -> Tuple[Optional[str], Optional[str]]:
    market = normalize_text(market_name)
    outcome = normalize_text(outcome_name)

    if not market or not outcome:
        return None, None

    # 1X2 / Resultado Final
    if any(key in market for key in ["resultado final", "1x2", "match result", "vencedor da partida"]):
        if outcome in {"1", "casa", "home"}:
            return "resultado_final", "1"
        if outcome in {"x", "empate", "draw"}:
            return "resultado_final", "X"
        if outcome in {"2", "fora", "away"}:
            return "resultado_final", "2"

    # odds com nomes de time no mercado 1x2
    if any(key in market for key in ["resultado final", "1x2", "match result", "vencedor da partida"]):
        if "empate" in outcome or outcome == "draw":
            return "resultado_final", "X"
        return "resultado_final", "TEAM"

    # ambas marcam
    if "ambas" in market and "marcam" in market:
        if outcome in {"sim", "yes"}:
            return "ambas_marcam", "sim"
        if outcome in {"nao", "não", "no"}:
            return "ambas_marcam", "nao"

    # over under
    if any(key in market for key in ["acima/abaixo", "mais/menos", "over/under", "total de gols"]):
        line_match = re.search(r"(\d+(?:[\.,]\d+)?)", market)
        line = line_match.group(1).replace(",", ".") if line_match else "0.5"

        if outcome.startswith("mais") or outcome.startswith("acima") or outcome.startswith("over"):
            return f"over_under_{line}", "over"
        if outcome.startswith("menos") or outcome.startswith("abaixo") or outcome.startswith("under"):
            return f"over_under_{line}", "under"

    # dupla chance
    if "dupla chance" in market:
        cleaned = outcome.replace(" ", "")
        if cleaned in {"1x", "x1"}:
            return "dupla_chance", "1X"
        if cleaned in {"12", "21"}:
            return "dupla_chance", "12"
        if cleaned in {"x2", "2x"}:
            return "dupla_chance", "X2"

    return None, None