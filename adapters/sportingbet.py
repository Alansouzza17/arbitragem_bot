from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Iterable

from playwright.sync_api import Page, sync_playwright

from models import OddQuote
from normalizer import normalize_market_and_outcome, normalize_match_name

logger = logging.getLogger(__name__)

_GAME_URL_RE = re.compile(r"/sports/eventos/[^/]+/[^/]+", re.IGNORECASE)


def _safe_goto(page: Page, url: str, name: str = "") -> None:
    for wait_until in ("domcontentloaded", "load", "networkidle"):
        try:
            page.goto(url, wait_until=wait_until, timeout=60000)
            return
        except Exception as exc:
            logger.debug("[%s] goto %s falhou em %s: %s", name, url, wait_until, exc)


def _safe_body_text(page: Page) -> str:
    try:
        return page.locator("body").inner_text(timeout=10000)
    except Exception:
        try:
            return page.evaluate("() => document.body.innerText") or ""
        except Exception:
            return ""


def _scroll_until_stable(page: Page, max_rounds: int = 35, pause_ms: int = 1200, stable_rounds: int = 3) -> None:
    previous_height = -1
    same_count = 0

    for _ in range(max_rounds):
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(pause_ms)
        height = page.evaluate("() => document.body.scrollHeight")

        if height == previous_height:
            same_count += 1
            if same_count >= stable_rounds:
                break
        else:
            same_count = 0
            previous_height = height


class SportingbetAdapter:
    name = "Sportingbet"

    def __init__(self, url: str = "https://www.sportingbet.bet.br/pt-br/sports/futebol-4/hoje") -> None:
        self.url = url
        self.state_file = "state_sportingbet.json"

    def fetch_quotes(self) -> list[OddQuote]:
        started = time.perf_counter()
        payload_quotes, dom_quotes, body_text, final_url, card_count = self._fetch_main_page()

        logger.info(
            "[Sportingbet] cards DOM=%d | quotes DOM=%d | quotes XHR=%d | texto=%d chars",
            card_count,
            len(dom_quotes),
            len(payload_quotes),
            len(body_text),
        )

        quotes = self._merge_quotes(payload_quotes, dom_quotes)

        if len(quotes) < 15:
            game_urls = self._detect_game_urls()
            logger.info("[Sportingbet] Detectados %d jogos por link", len(game_urls))

            extra_quotes: list[OddQuote] = []
            for url in game_urls[:50]:
                try:
                    extra_quotes.extend(self._fetch_single_game(url))
                except Exception as exc:
                    logger.warning("[Sportingbet] Erro em jogo %s: %s", url, exc)

            quotes = self._merge_quotes(quotes, extra_quotes)

        if not quotes and body_text:
            fallback_quotes = self._extract_text_fallback(body_text, final_url)
            quotes = self._merge_quotes(quotes, fallback_quotes)
            logger.info("[Sportingbet] Fallback texto: %d quotes", len(fallback_quotes))

        elapsed = time.perf_counter() - started
        logger.info("[Sportingbet] Total coletado: %d quotes em %.2fs", len(quotes), elapsed)
        return quotes

    def _fetch_main_page(self) -> tuple[list[OddQuote], list[OddQuote], str, str, int]:
        captured_payloads: list[Any] = []
        final_url = self.url
        body_text = ""
        dom_quotes: list[OddQuote] = []
        card_count = 0

        def on_response(response) -> None:
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                captured_payloads.append(response.json())
            except Exception:
                return

        with sync_playwright() as playwright:
            browser, context = self._make_context(playwright)
            page = context.new_page()
            page.on("response", on_response)

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)
            page.wait_for_timeout(2000)

            final_url = page.url
            body_text = _safe_body_text(page)
            dom_quotes, card_count = self._extract_from_dom(page, final_url)

            browser.close()

        payload_quotes = self._parse_payloads(captured_payloads)
        return payload_quotes, dom_quotes, body_text, final_url, card_count

    def _extract_from_dom(self, page: Page, source_url: str):
        quotes = []

        try:
            rows = page.locator("div").filter(has_text="X")
            total = rows.count()

            logger.info("[Sportingbet] Tentando extrair odds por botões (%d blocos)", total)

            for i in range(total):
                try:
                    row = rows.nth(i)

                    text = row.inner_text(timeout=1000)
                    text = re.sub(r"\s+", " ", text)

                    match = re.search(
                        r"([A-Za-zÀ-ÿ0-9\-' ]{3,40})\s+([A-Za-zÀ-ÿ0-9\-' ]{3,40}).*?(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)",
                        text,
                    )

                    if not match:
                        continue

                    home, away, o1, ox, o2 = match.groups()

                    match_name = normalize_match_name(f"{home} vs {away}")

                    match_id = f"dom_{abs(hash(match_name))}"

                    for outcome, odd in [
                        ("1", o1),
                        ("X", ox),
                        ("2", o2),
                    ]:
                        mk, ok = normalize_market_and_outcome("Resultado Final", outcome)

                        if mk and ok:
                            quotes.append(
                                OddQuote(
                                    bookmaker=self.name,
                                    match_id=match_id,
                                    match_name=match_name,
                                    market_key=mk,
                                    outcome_key=ok,
                                    odd=float(odd),
                                    source_url=source_url,
                                    confidence=0.9,
                                )
                            )

                except Exception:
                    continue

        except Exception as e:
            logger.warning("[Sportingbet] DOM extraction error: %s", e)

        logger.info("[Sportingbet] Quotes DOM extraídas: %d", len(quotes))

        return quotes, len(quotes)

    def _extract_quotes_from_card_text(self, text: str, source_url: str, confidence: float) -> list[OddQuote]:
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text:
            return []

        patterns = [
            re.compile(
                r"([A-Za-zÀ-ÿ0-9\-'&\. ]{2,40})\s+vs\s+([A-Za-zÀ-ÿ0-9\-'&\. ]{2,40}).*?\b1\b\s*(\d+\.\d+)\s+\bX\b\s*(\d+\.\d+)\s+\b2\b\s*(\d+\.\d+)",
                re.IGNORECASE,
            ),
            re.compile(
                r"([A-Za-zÀ-ÿ0-9\-'&\. ]{2,40})\s+([A-Za-zÀ-ÿ0-9\-'&\. ]{2,40})\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)",
                re.IGNORECASE,
            ),
        ]

        for pattern in patterns:
            match = pattern.search(text)
            if not match:
                continue

            groups = match.groups()
            if len(groups) != 5:
                continue

            home, away, odd1, oddx, odd2 = groups
            match_name = normalize_match_name(f"{home.strip()} vs {away.strip()}")
            match_id = f"dom_{abs(hash((self.name, match_name, source_url)))}"

            result: list[OddQuote] = []
            for outcome, odd_str in [("1", odd1), ("X", oddx), ("2", odd2)]:
                mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
                if mk and ok:
                    try:
                        odd_value = float(odd_str)
                    except ValueError:
                        continue

                    result.append(
                        OddQuote(
                            bookmaker=self.name,
                            match_id=match_id,
                            match_name=match_name,
                            market_key=mk,
                            outcome_key=ok,
                            odd=odd_value,
                            source_url=source_url,
                            confidence=confidence,
                        )
                    )

            if len(result) == 3:
                return result

        return []
    def _detect_game_urls(self) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()

        with sync_playwright() as playwright:
            browser, context = self._make_context(playwright)
            page = context.new_page()

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)
            page.wait_for_selector("button", timeout=10000)

            try:
                anchors = page.locator("a")
                total = anchors.count()

                for i in range(total):
                    try:
                        href = (anchors.nth(i).get_attribute("href") or "").strip()
                    except Exception:
                        continue

                    if not href:
                        continue

                    full = f"https://www.sportingbet.bet.br{href}" if href.startswith("/") else href
                    if full in seen:
                        continue
                    seen.add(full)

                    if "/sports/eventos/" in full:
                        urls.append(full)
            except Exception as exc:
                logger.warning("[Sportingbet] Erro ao detectar links: %s", exc)

            browser.close()

        logger.info("[Sportingbet] Links=%d | Jogos=%d", len(seen), len(urls))
        return urls

    def _fetch_single_game(self, game_url: str) -> list[OddQuote]:
        captured_payloads: list[Any] = []
        body_text = ""

        def on_response(response) -> None:
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                captured_payloads.append(response.json())
            except Exception:
                return

        with sync_playwright() as playwright:
            browser, context = self._make_context(playwright)
            page = context.new_page()
            page.on("response", on_response)

            _safe_goto(page, game_url, self.name)
            _scroll_until_stable(page, max_rounds=10, pause_ms=900, stable_rounds=2)
            body_text = _safe_body_text(page)
            dom_quotes, _ = self._extract_from_dom(page, game_url)
            browser.close()

        payload_quotes = self._parse_payloads(captured_payloads)
        quotes = self._merge_quotes(payload_quotes, dom_quotes)

        if not quotes and body_text:
            quotes = self._extract_text_fallback(body_text, game_url)

        return quotes

    def _parse_payloads(self, payloads: Iterable[Any]) -> list[OddQuote]:
        quotes: list[OddQuote] = []

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                parsed = self._parse_payload(node)
                if parsed:
                    quotes.extend(parsed)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for payload in payloads:
            walk(payload)

        deduped = self._merge_quotes(quotes, [])
        logger.info("[Sportingbet] XHR -> %d quotes úteis", len(deduped))
        return deduped

    def _parse_payload(self, payload: dict[str, Any]) -> list[OddQuote]:
        market_list = payload.get("markets") or payload.get("fixtures") or payload.get("events")
        if not market_list and not isinstance(payload.get("markets"), list):
            return []

        # caso seja um wrapper de evento com markets
        if isinstance(payload.get("markets"), list):
            return self._parse_event_payload(payload)

        quotes: list[OddQuote] = []
        if isinstance(market_list, list):
            for item in market_list:
                if isinstance(item, dict):
                    quotes.extend(self._parse_event_payload(item))
        return quotes

    def _parse_event_payload(self, payload: dict[str, Any]) -> list[OddQuote]:
        market_list = payload.get("markets")
        if not isinstance(market_list, list):
            return []

        match_id = str(
            payload.get("matchId")
            or payload.get("fixtureId")
            or payload.get("eventId")
            or ""
        ).strip()

        match_name = self._infer_match_name(payload)
        if not match_name:
            return []

        match_name = normalize_match_name(match_name)
        if not match_id:
            match_id = f"xhr_{abs(hash((self.name, match_name)))}"

        quotes: list[OddQuote] = []
        for market in market_list:
            market_name = str(market.get("name") or market.get("marketName") or "").strip()
            if not market_name:
                continue

            odds = market.get("odds") or market.get("outcomes") or market.get("selections") or []
            if not isinstance(odds, list):
                continue

            for odd in odds:
                odd_name = str(
                    odd.get("name")
                    or odd.get("label")
                    or odd.get("description")
                    or ""
                ).strip()

                price = odd.get("price") or odd.get("odd") or odd.get("value")
                if not odd_name or price is None:
                    continue

                mk, ok = normalize_market_and_outcome(market_name, odd_name)
                if not mk:
                    continue

                if ok == "TEAM":
                    continue

                try:
                    price = float(price)
                except Exception:
                    continue

                if price <= 1.01:
                    continue

                quotes.append(
                    OddQuote(
                        bookmaker=self.name,
                        match_id=match_id,
                        match_name=match_name,
                        market_key=mk,
                        outcome_key=ok,
                        odd=price,
                        source_url=self.url,
                        confidence=0.98,
                    )
                )

        return quotes

    def _infer_match_name(self, payload: dict[str, Any]) -> str | None:
        for field in ("matchName", "fixtureName", "eventName", "name"):
            value = payload.get(field)
            if isinstance(value, str) and len(value.split()) >= 2:
                return value

        home = payload.get("homeTeam") or payload.get("home") or payload.get("participant1")
        away = payload.get("awayTeam") or payload.get("away") or payload.get("participant2")
        if home and away:
            return f"{home} vs {away}"

        return None

    def _extract_text_fallback(self, body: str, url: str) -> list[OddQuote]:
        quotes: list[OddQuote] = []
        seen: set[str] = set()

        pattern = re.compile(
            r"([A-Za-zÀ-ÿ0-9\-'\. ]{2,40})\s+([A-Za-zÀ-ÿ0-9\-'\. ]{2,40})\s+1\s+(\d+\.\d+)\s+X\s+(\d+\.\d+)\s+2\s+(\d+\.\d+)",
            re.IGNORECASE,
        )

        for home, away, odd1, oddx, odd2 in pattern.findall(body):
            match_name = normalize_match_name(f"{home.strip()} vs {away.strip()}")
            if match_name in seen:
                continue
            seen.add(match_name)

            match_id = f"txt_{abs(hash((self.name, match_name, url)))}"
            for outcome, value in [("1", odd1), ("X", oddx), ("2", odd2)]:
                mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
                if mk and ok:
                    quotes.append(
                        OddQuote(
                            bookmaker=self.name,
                            match_id=match_id,
                            match_name=match_name,
                            market_key=mk,
                            outcome_key=ok,
                            odd=float(value),
                            source_url=url,
                            confidence=0.65,
                        )
                    )

        return quotes

    def _merge_quotes(self, primary: list[OddQuote], secondary: list[OddQuote]) -> list[OddQuote]:
        merged: list[OddQuote] = []
        seen: set[tuple[str, str, str, str, float]] = set()

        for quote in [*primary, *secondary]:
            key = (
                quote.bookmaker,
                quote.match_name,
                quote.market_key,
                quote.outcome_key,
                round(quote.odd, 4),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(quote)

        return merged

    def _make_context(self, playwright):
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            storage_state=self.state_file if os.path.exists(self.state_file) else None,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            viewport={"width": 1440, "height": 2200},
            locale="pt-BR",
        )
        return browser, context