import time
import json
from dataclasses import asdict
from typing import List
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from arbitrage import find_arbitrage_opportunities
from models import OddQuote
from targets import SUPERBET_TARGETS, SPORTINGBET_TARGETS

SCAN_INTERVAL = 30  # segundos

def collect_superbet_quotes(page) -> List[OddQuote]:
    """Coleta quotes da Superbet em uma página já aberta."""
    captured_jsons = []
    browser_closed = False

    def on_response(response):
        if browser_closed:
            return
        try:
            if response.request.resource_type != "xhr":
                return

            url = response.url.lower()
            if not any(k in url for k in ["event", "match", "market", "odds"]):
                return

            data = response.json()

            # Queremos payloads que tenham matchId + markets
            if isinstance(data, dict) and "matchId" in data and "markets" in data:
                captured_jsons.append(data)

        except Exception:
            pass

    page.on("response", on_response)

    # Scroll para carregar mais
    page.wait_for_timeout(3000)
    page.mouse.wheel(0, 2500)
    page.wait_for_timeout(1200)

    # Simular interação manual
    print("[Superbet] Interaja manualmente se necessário e pressione ENTER.")
    input()

    page.wait_for_timeout(5000)

    browser_closed = True

    quotes: List[OddQuote] = []

    for payload in captured_jsons:
        quotes.extend(_parse_match_payload(payload))

    return quotes

def _parse_match_payload(payload: dict) -> List[OddQuote]:
    from normalizer import normalize_market_and_outcome
    from utils import normalize_match_name

    match_id = str(payload.get("matchId", "")).strip()
    if not match_id:
        return []

    quotes: List[OddQuote] = []

    # Inferir nome do jogo
    match_name = _infer_match_name(payload)
    match_name = normalize_match_name(match_name or f"match_{match_id}")

    for market in payload.get("markets", []):
        market_name = market.get("name", "").strip()
        if not market_name:
            continue

        for odd in market.get("odds", []):
            status = odd.get("status")
            if status != "ACTIVE":
                continue

            odd_name = str(odd.get("name", "")).strip()
            price = odd.get("price")

            if not odd_name or price is None:
                continue

            market_key, outcome_key = normalize_market_and_outcome(market_name, odd_name)
            if not market_key or not outcome_key:
                continue

            if float(price) <= 1:
                continue

            quotes.append(
                OddQuote(
                    bookmaker="Superbet",
                    match_id=match_id,
                    match_name=match_name,
                    market_key=market_key,
                    outcome_key=outcome_key,
                    odd=float(price),
                    source_url="https://superbet.bet.br/",
                )
            )

    return quotes

def _infer_match_name(payload: dict) -> str | None:
    teams = []

    for market in payload.get("markets", []):
        for odd in market.get("odds", []):
            desc = str(odd.get("description", "")).strip()

            if " vence a partida" in desc:
                team = desc.replace(" vence a partida", "").strip()
                if team and team.lower() not in ["resulta em empate", "empate"]:
                    teams.append(team)

    unique = []
    for t in teams:
        if t not in unique:
            unique.append(t)

    if len(unique) >= 2:
        return f"{unique[0]} vs {unique[1]}"

    return None

def collect_sportingbet_quotes(page) -> List[OddQuote]:
    """Coleta quotes da Sportingbet em uma página já aberta, com fallback por texto."""
    captured_jsons = []
    browser_closed = False
    body_text = ""
    page_title = ""
    page_source_url = page.url

    def on_response(response):
        if browser_closed:
            return
        try:
            if response.request.resource_type != "xhr":
                return

            data = response.json()

            if isinstance(data, dict):
                text = str(data).lower()
                if "market" in text or "odds" in text or "fixture" in text or "selection" in text:
                    captured_jsons.append(data)

            elif isinstance(data, list) and len(data) > 0:
                text = str(data[:2]).lower()
                if "market" in text or "odds" in text or "fixture" in text or "selection" in text:
                    captured_jsons.append(data)

        except Exception:
            pass

    page.on("response", on_response)

    # Scroll automático
    page.wait_for_timeout(3000)
    page.mouse.wheel(0, 2500)
    page.wait_for_timeout(1500)
    page.mouse.wheel(0, 2500)
    page.wait_for_timeout(1500)
    page.mouse.wheel(0, -1500)
    page.wait_for_timeout(1000)

    try:
        page_title = page.title()
        print(f"[Sportingbet] Título: {page_title}")
    except Exception as e:
        print(f"[Sportingbet] Erro ao pegar título: {e}")

    page.wait_for_timeout(5000)

    try:
        body_text = page.locator("body").inner_text()
    except Exception as e:
        print(f"[Sportingbet] Erro ao ler body: {e}")

    try:
        page.wait_for_timeout(5000)
    except Exception:
        pass

    browser_closed = True

    quotes: List[OddQuote] = []

    for payload in captured_jsons:
        quotes.extend(_walk_payload(payload))

    if not quotes and body_text:
        parsed_match_id, parsed_match_name = _parse_match_from_url(page_source_url)
        match_id = parsed_match_id or "unknown_match"
        match_name = parsed_match_name or _parse_match_name_from_title(page_title) or "unknown match"
        fallback_quotes = _extract_1x2_from_text(body_text, match_id, match_name, page_source_url)
        if fallback_quotes:
            quotes.extend(fallback_quotes)
            print(f"[Sportingbet] Fallback 1X2 por texto aplicado, total quotes: {len(fallback_quotes)}")

    return quotes

def _walk_payload(obj, match_id=None, match_name=None) -> List[OddQuote]:
    from normalizer import normalize_market_and_outcome
    from utils import normalize_match_name

    quotes: List[OddQuote] = []

    if isinstance(obj, dict):
        local_match_id = match_id
        local_match_name = match_name

        possible_match_id = obj.get("matchId") or obj.get("fixtureId") or obj.get("eventId") or obj.get("id")
        possible_match_name = obj.get("matchName") or obj.get("fixtureName") or obj.get("eventName") or obj.get("name")

        if possible_match_id:
            local_match_id = str(possible_match_id)

        if possible_match_name and isinstance(possible_match_name, str):
            local_match_name = normalize_match_name(possible_match_name)

        market_name = obj.get("name") or obj.get("marketName")
        odds_list = obj.get("odds") or obj.get("selections") or obj.get("outcomes")

        if market_name and isinstance(odds_list, list):
            for item in odds_list:
                if not isinstance(item, dict):
                    continue

                odd_name = item.get("name") or item.get("label")
                price = item.get("price") or item.get("odd") or item.get("value") or item.get("decimalOdds")
                status = item.get("status")

                if status and str(status).upper() not in {"ACTIVE", "OPEN"}:
                    continue

                if not odd_name or price is None:
                    continue

                market_key, outcome_key = normalize_market_and_outcome(str(market_name), str(odd_name))
                if not market_key or not outcome_key:
                    continue

                try:
                    price = float(price)
                except Exception:
                    continue

                if price <= 1:
                    continue

                quotes.append(
                    OddQuote(
                        bookmaker="Sportingbet",
                        match_id=local_match_id or "unknown_match",
                        match_name=local_match_name or f"match_{local_match_id or 'unknown'}",
                        market_key=market_key,
                        outcome_key=outcome_key,
                        odd=price,
                        source_url="https://www.sportingbet.bet.br/",
                    )
                )

        for value in obj.values():
            quotes.extend(_walk_payload(value, local_match_id, local_match_name))

    elif isinstance(obj, list):
        for item in obj:
            quotes.extend(_walk_payload(item, match_id, match_name))

    return quotes

def _parse_match_from_url(url: str):
    import re
    m = re.search(r"/eventos/([a-z0-9\-]+):(\d+)", url, re.IGNORECASE)
    if not m:
        return None, None

    slug = m.group(1)
    match_id = m.group(2)

    slug = re.sub(r"-\d+$", "", slug)
    parts = [part for part in slug.split("-") if part]
    if not parts:
        return match_id, None

    match_name = " ".join(parts).lower()
    return match_id, match_name

def _parse_match_name_from_title(title: str):
    import re
    m = re.search(r"Apostas\s+(.+?)\s+\|", title, re.IGNORECASE)
    if not m:
        return None

    text = m.group(1).strip()
    if " - " in text:
        left, right = text.split(" - ", 1)
        right = re.split(r"\s+CONMEBOL|\s+Am[ée]rica do Sul|\s+Brasil|\s+Argentina", right, flags=re.IGNORECASE)[0].strip()
        return f"{left.strip().lower()} vs {right.strip().lower()}"

    return text.lower()

def _extract_1x2_from_text(body_text: str, match_id: str, match_name: str, source_url: str) -> List[OddQuote]:
    import re
    from utils import normalize_match_name

    quotes: List[OddQuote] = []
    pattern = re.compile(
        r"(Resultado da Partida|Resultado Final).*?"
        r"([A-Za-zÀ-ÿ0-9\-\.\' ]+)\s+(\d+\.\d+)\s+"
        r"X\s+(\d+\.\d+)\s+"
        r"([A-Za-zÀ-ÿ0-9\-\.\' ]+)\s+(\d+\.\d+)",
        re.DOTALL | re.IGNORECASE,
    )

    m = pattern.search(body_text)
    if not m:
        return quotes

    home_team = m.group(2).strip()
    home_odd = float(m.group(3))
    draw_odd = float(m.group(4))
    away_team = m.group(5).strip()
    away_odd = float(m.group(6))

    quotes.append(
        OddQuote(
            bookmaker="Sportingbet",
            match_id=match_id,
            match_name=normalize_match_name(match_name),
            market_key="resultado_final_1x2",
            outcome_key="1",
            odd=home_odd,
            source_url=source_url,
        )
    )

    quotes.append(
        OddQuote(
            bookmaker="Sportingbet",
            match_id=match_id,
            match_name=normalize_match_name(match_name),
            market_key="resultado_final_1x2",
            outcome_key="X",
            odd=draw_odd,
            source_url=source_url,
        )
    )

    quotes.append(
        OddQuote(
            bookmaker="Sportingbet",
            match_id=match_id,
            match_name=normalize_match_name(match_name),
            market_key="resultado_final_1x2",
            outcome_key="2",
            odd=away_odd,
            source_url=source_url,
        )
    )

    print(f"[Sportingbet] 1X2 extraído por texto: {home_team} {home_odd} / X {draw_odd} / {away_team} {away_odd}")
    return quotes

def run_superbet_scan(context, targets):
    all_quotes = []
    page = context.new_page()
    page.set_default_timeout(60000)

    for url in targets:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            quotes = collect_superbet_quotes(page)
            all_quotes.extend(quotes)
            print(f"[Superbet] {url} -> {len(quotes)} quotes")

        except PlaywrightTimeoutError:
            print(f"[Superbet] timeout em {url}")
        except Exception as e:
            print(f"[Superbet] erro em {url}: {e}")

    page.close()
    return all_quotes

def run_sportingbet_scan(context, targets):
    all_quotes = []
    page = context.new_page()
    page.set_default_timeout(60000)

    for url in targets:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            quotes = collect_sportingbet_quotes(page)
            all_quotes.extend(quotes)
            print(f"[Sportingbet] {url} -> {len(quotes)} quotes")

        except PlaywrightTimeoutError:
            print(f"[Sportingbet] timeout em {url}")
        except Exception as e:
            print(f"[Sportingbet] erro em {url}: {e}")

    page.close()
    return all_quotes

def save_quotes(quotes, path="quotes.json"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump([asdict(q) for q in quotes], f, ensure_ascii=False, indent=2)

def save_opportunities(opps, path="opportunities.json"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(opps, f, ensure_ascii=False, indent=2)

def scanner_loop():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        superbet_ctx = browser.new_context(storage_state="state_superbet.json")
        sportingbet_ctx = browser.new_context(storage_state="state_sportingbet.json")

        while True:
            try:
                print("\n=== NOVA VARREDURA ===")

                superbet_quotes = run_superbet_scan(superbet_ctx, SUPERBET_TARGETS)
                sportingbet_quotes = run_sportingbet_scan(sportingbet_ctx, SPORTINGBET_TARGETS)

                all_quotes = superbet_quotes + sportingbet_quotes

                # Remover duplicadas
                unique = {}
                for q in all_quotes:
                    key = (q.bookmaker, q.match_name, q.market_key, q.outcome_key)
                    if key not in unique or q.odd > unique[key].odd:
                        unique[key] = q

                all_quotes = list(unique.values())

                print(f"Total quotes consolidadas: {len(all_quotes)}")

                opportunities = find_arbitrage_opportunities(all_quotes)
                print(f"Oportunidades encontradas: {len(opportunities)}")

                # Salvar dados
                save_quotes(all_quotes)
                save_opportunities(opportunities)

            except Exception as e:
                print(f"[scanner_loop] erro geral: {e}")

            time.sleep(SCAN_INTERVAL)

if __name__ == "__main__":
    scanner_loop()