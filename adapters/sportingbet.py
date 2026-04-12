"""Adapter Sportingbet — coleta odds via Playwright com scroll adaptativo."""
from __future__ import annotations

import os
import re
import time
import logging
from typing import List, Any
from playwright.sync_api import sync_playwright, Page

from models import OddQuote
from normalizer import normalize_market_and_outcome, normalize_match_name

logger = logging.getLogger(__name__)


# ─── helpers de parsing ──────────────────────────────────────────────────────

def _parse_match_from_url(url: str) -> tuple[str, str]:
    m = re.search(r"/([a-z0-9\-]+)[:\-](\d+)/?$", url, re.IGNORECASE)
    if not m:
        return "unknown", "unknown"
    slug = re.sub(r"-\d+$", "", m.group(1))
    name = " ".join(p for p in slug.split("-") if p).lower()
    return m.group(2), name or "unknown"


def _parse_match_from_title(title: str) -> str | None:
    m = re.search(r"Apostas\s+(.+?)\s+\|", title, re.IGNORECASE)
    if not m:
        return None
    text = m.group(1).strip()
    if " - " in text:
        left, right = text.split(" - ", 1)
        right = re.split(
            r"\s+CONMEBOL|\s+Am[ée]rica do Sul|\s+Brasil|\s+Argentina",
            right, flags=re.IGNORECASE,
        )[0].strip()
        return f"{left.strip()} vs {right.strip()}"
    return text


# ─── scroll adaptativo ───────────────────────────────────────────────────────

def _scroll_until_stable(page: Page, max_rounds: int = 20, pause_ms: int = 1500) -> None:
    """Scroll até a página parar de crescer (conteúdo lazy-loaded completo)."""
    prev_height = 0
    stable_rounds = 0
    for _ in range(max_rounds):
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(pause_ms)
        height = page.evaluate("() => document.body.scrollHeight")
        if height == prev_height:
            stable_rounds += 1
            if stable_rounds >= 2:   # estável por 2 rodadas consecutivas
                break
        else:
            stable_rounds = 0
        prev_height = height


# ─── leitura segura do DOM ───────────────────────────────────────────────────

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
            logger.debug("[%s] goto(%s) com %s falhou: %s", name, url, strategy, e)


# ─── Adapter ─────────────────────────────────────────────────────────────────

class SportingbetAdapter:
    name = "Sportingbet"

    def __init__(self, url: str = "https://www.sportingbet.bet.br/pt-br/sports/futebol-4/hoje"):
        self.url = url
        self.state_file = "state_sportingbet.json"

    # ── public ───────────────────────────────────────────────────────────────

    def fetch_quotes(self) -> List[OddQuote]:
        """Coleta todas as quotes disponíveis."""
        # tenta extrair direto da página principal via XHR
        quotes, body_text, final_url = self._fetch_main_page()

        # fallback: itera pelos jogos detectados
        if not quotes:
            game_urls = self._detect_game_urls(body_text, final_url)
            logger.info("[Sportingbet] Detectados %d jogos", len(game_urls))
            for url in game_urls[:20]:
                try:
                    quotes.extend(self._fetch_single_game(url))
                except Exception as e:
                    logger.warning("[Sportingbet] Erro em %s: %s", url, e)

        # fallback de texto da página principal
        if not quotes and body_text:
            quotes = self._extract_text_fallback(body_text, final_url)
            logger.info("[Sportingbet] Fallback texto: %d quotes", len(quotes))

        logger.info("[Sportingbet] Total coletado: %d quotes", len(quotes))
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
                text = str(data).lower()
                if any(k in text for k in ("market", "odds", "fixture", "selection")):
                    captured.append(data)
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
            try:
                logger.info("[Sportingbet] Título: %s", page.title())
            except Exception:
                pass

            body_text = _safe_body_text(page)
            logger.info("[Sportingbet] Texto: %d chars | XHRs: %d", len(body_text), len(captured))

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []
        for payload in captured:
            quotes.extend(self._walk_payload(payload))

        return quotes, body_text, final_url

    def _detect_game_urls(self, body_text: str, base_url: str) -> List[str]:
        """Detecta URLs de jogos individuais na página já carregada."""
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
                        full = f"https://www.sportingbet.bet.br{href}" if href.startswith("/") else href
                        fl = full.lower()
                        # padrões reais de URL de jogo da Sportingbet
                        is_game = bool(
                            re.search(r"/sports/[^/]+/[^/]+/[^/]+/[^/]+-\d+", fl)
                            or re.search(r"/betting/[^/]+/[^/]+-\d+", fl)
                            or re.search(r"/eventos/[^/]+-\d+", fl)
                            or re.search(r"/sports/futebol-\d+/[^/]+/[^/]+-\d+", fl)
                        )
                        is_nav = any(b in fl for b in (
                            "/hoje", "/ao-vivo", "/promocoes", "/cassino",
                            "/login", "/registro", "/resultados",
                        ))
                        if is_game and not is_nav and full not in urls:
                            urls.append(full)
                    except Exception:
                        pass
                logger.info("[Sportingbet] Links: %d total | %d jogos", len(seen), len(urls))
            except Exception as e:
                logger.error("[Sportingbet] Erro ao detectar: %s", e)

            browser.close()

        return urls

    def _fetch_single_game(self, game_url: str) -> List[OddQuote]:
        captured: List[Any] = []
        browser_closed = False
        body_text = ""
        page_title = ""
        final_url = game_url

        def on_response(response):
            if browser_closed:
                return
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                data = response.json()
                text = str(data).lower()
                if any(k in text for k in ("market", "odds", "fixture", "selection")):
                    captured.append(data)
            except Exception:
                pass

        with sync_playwright() as p:
            browser, ctx = self._make_context(p)
            page = ctx.new_page()
            page.on("response", on_response)

            _safe_goto(page, game_url, self.name)
            page.mouse.wheel(0, 3000)
            page.wait_for_timeout(2000)
            final_url = page.url

            try:
                page_title = page.title()
            except Exception:
                pass

            body_text = _safe_body_text(page)
            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []
        for payload in captured:
            quotes.extend(self._walk_payload(payload))

        if not quotes and body_text:
            mid, mname = _parse_match_from_url(final_url)
            mname = mname or _parse_match_from_title(page_title) or "unknown"
            quotes.extend(self._extract_1x2_regex(body_text, mid, mname, final_url))

        return quotes

    # ── parsing de payload JSON ───────────────────────────────────────────────

    def _walk_payload(
        self, obj: Any,
        match_id: str | None = None,
        match_name: str | None = None,
    ) -> List[OddQuote]:
        quotes: List[OddQuote] = []

        if isinstance(obj, dict):
            lid = str(obj.get("matchId") or obj.get("fixtureId") or obj.get("eventId") or obj.get("id") or match_id or "")
            raw_name = (obj.get("matchName") or obj.get("fixtureName") or obj.get("eventName") or "")
            lname = normalize_match_name(raw_name) if raw_name else match_name

            market_name = obj.get("name") or obj.get("marketName") or ""
            odds_list   = obj.get("odds") or obj.get("selections") or obj.get("outcomes") or []

            if market_name and isinstance(odds_list, list):
                for item in odds_list:
                    if not isinstance(item, dict):
                        continue
                    status = item.get("status", "")
                    if status and str(status).upper() not in {"ACTIVE", "OPEN", ""}:
                        continue
                    odd_name = str(item.get("name") or item.get("label") or "")
                    price = item.get("price") or item.get("odd") or item.get("value") or item.get("decimalOdds")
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
                        match_id=lid or "unknown",
                        match_name=lname or f"match_{lid}",
                        market_key=mk,
                        outcome_key=ok,
                        odd=price,
                        source_url=self.url,
                    ))

            for v in obj.values():
                quotes.extend(self._walk_payload(v, lid or match_id, lname or match_name))

        elif isinstance(obj, list):
            for item in obj:
                quotes.extend(self._walk_payload(item, match_id, match_name))

        return quotes

    # ── fallbacks de texto ────────────────────────────────────────────────────

    def _extract_1x2_regex(
        self, body: str, match_id: str, match_name: str, url: str,
    ) -> List[OddQuote]:
        pattern = re.compile(
            r"(Resultado da Partida|Resultado Final).*?"
            r"([A-Za-zÀ-ÿ0-9\-\.\' ]+)\s+(\d+\.\d+)\s+"
            r"X\s+(\d+\.\d+)\s+"
            r"([A-Za-zÀ-ÿ0-9\-\.\' ]+)\s+(\d+\.\d+)",
            re.DOTALL | re.IGNORECASE,
        )
        quotes: List[OddQuote] = []
        m = pattern.search(body)
        if not m:
            return quotes
        home_team, h, d, away_team, a = m.group(2).strip(), float(m.group(3)), float(m.group(4)), m.group(5).strip(), float(m.group(6))
        nm = normalize_match_name(match_name)
        for outcome, odd in [("1", h), ("X", d), ("2", a)]:
            mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
            if mk and ok:
                quotes.append(OddQuote(self.name, match_id, nm, mk, ok, odd, url))
        logger.info("[Sportingbet] Regex 1X2: %s %.2f/%.2f/%.2f", match_name, h, d, a)
        return quotes

    def _extract_text_fallback(self, body: str, url: str) -> List[OddQuote]:
        """Extrai múltiplos jogos 1X2 do texto da página principal."""
        quotes: List[OddQuote] = []
        current_match: str | None = None
        seen: set[str] = set()

        for line in body.split("\n"):
            line = line.strip()
            if not line:
                continue
            if re.search(r"\bvs\b|\bx\b| - ", line, re.IGNORECASE) and len(line) < 80:
                current_match = line
            nums = re.findall(r"\b(\d+\.\d+)\b", line)
            if len(nums) >= 3 and current_match and current_match not in seen:
                try:
                    h, d, a = float(nums[0]), float(nums[1]), float(nums[2])
                    if not all(1.01 <= x <= 50.0 for x in (h, d, a)):
                        continue
                    seen.add(current_match)
                    nm = normalize_match_name(current_match)
                    mid = f"txt_{abs(hash(current_match))}"
                    for outcome, odd in [("1", h), ("X", d), ("2", a)]:
                        mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
                        if mk and ok:
                            quotes.append(OddQuote(self.name, mid, nm, mk, ok, odd, url))
                    logger.info("[Sportingbet] Texto: %s %.2f/%.2f/%.2f", current_match, h, d, a)
                except (ValueError, IndexError):
                    pass
        return quotes

    # ── context helper ────────────────────────────────────────────────────────

    def _make_context(self, p):
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            storage_state=self.state_file if os.path.exists(self.state_file) else None,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
        )
        return browser, ctx