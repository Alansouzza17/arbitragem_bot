"""Adapter Superbet — coleta odds via Playwright com scroll adaptativo."""
from __future__ import annotations

import os
import re
import logging
from typing import List, Any
from playwright.sync_api import sync_playwright, Page

from models import OddQuote
from normalizer import normalize_market_and_outcome, normalize_match_name

logger = logging.getLogger(__name__)

# URL de partida individual: /apostas/futebol/liga/time-vs-time-12345678
_GAME_URL_RE = re.compile(
    r"/apostas/[^/]+/[^/]+/[^/]+/[^/]+-\d{5,}$",
    re.IGNORECASE,
)


def _scroll_until_stable(page: Page, max_rounds: int = 25, pause_ms: int = 1500) -> None:
    """Scroll até a altura do documento estabilizar."""
    prev_height = 0
    stable = 0
    for _ in range(max_rounds):
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(pause_ms)
        height = page.evaluate("() => document.body.scrollHeight")
        if height == prev_height:
            stable += 1
            if stable >= 2:
                break
        else:
            stable = 0
        prev_height = height


def _safe_body_text(page: Page, timeout: int = 30000) -> str:
    try:
        return page.locator("body").inner_text(timeout=timeout)
    except Exception:
        pass
    try:
        return page.evaluate("() => document.body.innerText") or ""
    except Exception:
        return ""


def _safe_goto(page: Page, url: str, name: str = "") -> None:
    for strategy in ("networkidle", "domcontentloaded"):
        try:
            page.goto(url, wait_until=strategy, timeout=60000)
            return
        except Exception as e:
            logger.debug("[%s] goto(%s) %s falhou: %s", name, url, strategy, e)


class SuperbetAdapter:
    name = "Superbet"

    def __init__(self, url: str = "https://superbet.bet.br/apostas/futebol/hoje"):
        self.url = url
        self.state_file = "state_superbet.json"

    # ── public ───────────────────────────────────────────────────────────────

    def fetch_quotes(self) -> List[OddQuote]:
        """Coleta todas as quotes disponíveis."""
        quotes, body_text, final_url = self._fetch_main_page()

        if not quotes:
            game_urls = self._detect_game_urls()
            logger.info("[Superbet] Detectados %d jogos", len(game_urls))
            for url in game_urls[:20]:
                try:
                    quotes.extend(self._fetch_single_game(url))
                except Exception as e:
                    logger.warning("[Superbet] Erro em %s: %s", url, e)

        if not quotes and body_text:
            quotes = self._extract_text_fallback(body_text, final_url)
            logger.info("[Superbet] Fallback texto: %d quotes", len(quotes))

        logger.info("[Superbet] Total coletado: %d quotes", len(quotes))
        return quotes

    # ── coleta principal ──────────────────────────────────────────────────────

    def _fetch_main_page(self) -> tuple[List[OddQuote], str, str]:
        captured: List[Any] = []
        browser_closed = False
        body_text = ""
        final_url = self.url

        def on_response(response):
            if browser_closed:
                return
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                data = response.json()
                # payload único
                if isinstance(data, dict) and "matchId" in data and "markets" in data:
                    captured.append(data)
                # lista de partidas
                elif isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and "matchId" in item and "markets" in item:
                            captured.append(item)
                # wrapper com lista interna
                elif isinstance(data, dict):
                    for v in data.values():
                        if isinstance(v, list):
                            for item in v:
                                if isinstance(item, dict) and "matchId" in item and "markets" in item:
                                    captured.append(item)
            except Exception:
                pass

        with sync_playwright() as p:
            browser, ctx = self._make_context(p)
            page = ctx.new_page()
            page.on("response", on_response)

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)
            page.wait_for_timeout(2000)

            final_url = page.url
            body_text = _safe_body_text(page)
            logger.info("[Superbet] Texto: %d chars | payloads XHR: %d", len(body_text), len(captured))

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []
        for payload in captured:
            quotes.extend(self._parse_payload(payload))

        logger.info("[Superbet] XHR → %d quotes", len(quotes))
        return quotes, body_text, final_url

    def _detect_game_urls(self) -> List[str]:
        urls: List[str] = []

        with sync_playwright() as p:
            browser, ctx = self._make_context(p)
            page = ctx.new_page()

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)
            page.wait_for_timeout(2000)

            try:
                seen: set[str] = set()
                for link in page.locator("a").all():
                    try:
                        href = (link.get_attribute("href") or "").strip()
                        if not href or href in seen:
                            continue
                        seen.add(href)
                        full = f"https://superbet.bet.br{href}" if href.startswith("/") else href
                        if _GAME_URL_RE.search(full) and full not in urls:
                            urls.append(full)
                    except Exception:
                        pass
                logger.info("[Superbet] Links: %d | Jogos: %d", len(seen), len(urls))
                if urls:
                    logger.debug("[Superbet] Exemplos: %s", urls[:3])
            except Exception as e:
                logger.error("[Superbet] Erro ao detectar jogos: %s", e)

            browser.close()

        return urls

    def _fetch_single_game(self, game_url: str) -> List[OddQuote]:
        captured: List[Any] = []
        browser_closed = False

        def on_response(response):
            if browser_closed:
                return
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                data = response.json()
                if isinstance(data, dict) and "matchId" in data and "markets" in data:
                    captured.append(data)
                elif isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and "matchId" in item and "markets" in item:
                            captured.append(item)
            except Exception:
                pass

        with sync_playwright() as p:
            browser, ctx = self._make_context(p)
            page = ctx.new_page()
            page.on("response", on_response)

            _safe_goto(page, game_url, self.name)
            page.mouse.wheel(0, 3000)
            page.wait_for_timeout(2000)
            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []
        for payload in captured:
            quotes.extend(self._parse_payload(payload))
        return quotes

    # ── parsing de payload JSON ───────────────────────────────────────────────

    def _parse_payload(self, payload: dict) -> List[OddQuote]:
        match_id = str(payload.get("matchId", "")).strip()
        if not match_id:
            return []

        match_name = normalize_match_name(
            self._infer_match_name(payload) or f"match_{match_id}"
        )
        quotes: List[OddQuote] = []

        for market in payload.get("markets", []):
            market_name = str(market.get("name", "") or market.get("marketName", "")).strip()
            if not market_name:
                continue
            for odd in market.get("odds", []):
                if str(odd.get("status", "")).upper() not in {"ACTIVE", "OPEN", ""}:
                    continue
                odd_name = str(odd.get("name", "") or odd.get("label", "")).strip()
                price    = odd.get("price") or odd.get("odd") or odd.get("value")
                if not odd_name or price is None:
                    continue
                mk, ok = normalize_market_and_outcome(market_name, odd_name)
                if not mk or not ok:
                    continue
                try:
                    price = float(price)
                except Exception:
                    continue
                if price <= 1.01:
                    continue
                quotes.append(OddQuote(
                    bookmaker=self.name,
                    match_id=match_id,
                    match_name=match_name,
                    market_key=mk,
                    outcome_key=ok,
                    odd=price,
                    source_url=self.url,
                ))

        return quotes

    def _infer_match_name(self, payload: dict) -> str | None:
        # tenta campos diretos
        for field in ("matchName", "fixtureName", "eventName", "name"):
            v = payload.get(field)
            if v and isinstance(v, str) and " " in v:
                return v

        # extrai dos times via "vence a partida"
        teams: List[str] = []
        for market in payload.get("markets", []):
            for odd in market.get("odds", []):
                desc = str(odd.get("description", "")).strip()
                if " vence a partida" in desc:
                    team = desc.replace(" vence a partida", "").strip()
                    if team and team.lower() not in ("resulta em empate", "empate"):
                        teams.append(team)
        unique = list(dict.fromkeys(teams))
        if len(unique) >= 2:
            return f"{unique[0]} vs {unique[1]}"

        # tenta home/away diretos
        home = payload.get("homeTeam") or payload.get("home")
        away = payload.get("awayTeam") or payload.get("away")
        if home and away:
            return f"{home} vs {away}"

        return None

    # ── fallback de texto ─────────────────────────────────────────────────────

    def _extract_text_fallback(self, body: str, url: str) -> List[OddQuote]:
        """Extrai odds 1X2 da página via regex quando XHR não funciona."""
        quotes: List[OddQuote] = []
        pattern = re.compile(
            r"(?:hoje|amanhã|tomorrow),?\s*\d{1,2}[h:]\d{2}\s+"
            r"([A-Za-zÀ-ÿ0-9\-\.' ]{3,40}?)\s+"
            r"([A-Za-zÀ-ÿ0-9\-\.' ]{3,40}?)\s+"
            r"1\s+(\d+\.\d+)\s+X\s+(\d+\.\d+)\s+2\s+(\d+\.\d+)",
            re.IGNORECASE,
        )
        seen: set[str] = set()

        for home, away, ho, dr, ao in pattern.findall(body):
            try:
                nm = normalize_match_name(f"{home.strip()} vs {away.strip()}")
                if nm in seen:
                    continue
                seen.add(nm)
                mid = f"txt_{abs(hash(nm))}"
                for outcome, odd in [("1", float(ho)), ("X", float(dr)), ("2", float(ao))]:
                    mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
                    if mk and ok:
                        quotes.append(OddQuote(self.name, mid, nm, mk, ok, odd, url))
                logger.info("[Superbet] Texto: %s vs %s %s/%s/%s", home.strip(), away.strip(), ho, dr, ao)
            except Exception:
                continue

        return quotes

    # ── context helper ────────────────────────────────────────────────────────

    def _make_context(self, p):
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            storage_state=self.state_file if os.path.exists(self.state_file) else None,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
        )
        return browser, ctx