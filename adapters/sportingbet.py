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


_INVALID_TEAM_TERMS = {
    "resultado final",
    "resultado",
    "partida",
    "hoje",
    "amanha",
    "amanhã",
    "ao vivo",
    "criar aposta",
    "futebol",
    "liga portugal",
    "premier league",
    "serie a",
    "série a",
    "brasileirao",
    "brasileirão",
    "mais",
    "menos",
    "gols",
    "dupla chance",
    "chance dupla",
    "regulamentar",
    "tempo",
    "vp",
    "1x2",
}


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


def _scroll_until_stable(page: Page, max_rounds: int = 25, pause_ms: int = 800, stable_rounds: int = 2) -> None:
    previous_height = -1
    same_count = 0

    for _ in range(max_rounds):
        page.mouse.wheel(0, 5000)
        page.wait_for_timeout(pause_ms)
        height = page.evaluate("() => document.body.scrollHeight")

        if height == previous_height:
            same_count += 1
            if same_count >= stable_rounds:
                break
        else:
            same_count = 0
            previous_height = height


def _is_valid_team_line(line: str) -> bool:
    line = re.sub(r"\s+", " ", line.strip())
    if not line:
        return False

    lowered = line.lower()

    if lowered in _INVALID_TEAM_TERMS:
        return False

    if any(term in lowered for term in _INVALID_TEAM_TERMS):
        return False

    if re.fullmatch(r"\d+[:h]\d+", lowered):
        return False

    if re.fullmatch(r"\d+\.\d+", lowered):
        return False

    if lowered in {"1", "x", "2"}:
        return False

    if len(line.split()) > 5:
        return False

    return bool(re.fullmatch(r"[A-Za-zÀ-ÿ0-9\-\.'& ]{3,40}", line))


def _extract_match_from_block_text(text: str) -> tuple[str, str, str, str, str] | None:
    """
    Extrai home, away, odd1, oddx, odd2 de um bloco.
    Estratégia:
    - quebra por linhas
    - pega linhas candidatas a times
    - usa as duas últimas linhas válidas como times
    - usa as três primeiras odds decimais como 1/X/2
    """
    if not text:
        return None

    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        return None

    candidate_teams: list[str] = []
    for line in raw_lines:
        cleaned = re.sub(r"\s+", " ", line)
        if _is_valid_team_line(cleaned):
            candidate_teams.append(cleaned)

    if len(candidate_teams) < 2:
        return None

    home = candidate_teams[-2]
    away = candidate_teams[-1]

    all_text = "\n".join(raw_lines)
    odds = re.findall(r"\b\d+\.\d+\b", all_text)
    if len(odds) < 3:
        return None

    o1, ox, o2 = odds[:3]
    return home, away, o1, ox, o2


class SportingbetAdapter:
    name = "Sportingbet"

    def __init__(self, url: str):
        self.url = url
        self.state_file = "state_sportingbet.json"
        self.manual_mode = os.getenv("SPORTINGBET_MANUAL", "true").lower() == "true"

    def fetch_quotes(self) -> list[OddQuote]:
        started = time.perf_counter()

        if self.manual_mode:
            quotes = self._fetch_quotes_manual()
        else:
            payload_quotes, dom_quotes, body_text, final_url, card_count = self._fetch_main_page()

            logger.info(
                "[Sportingbet] cards DOM=%d | quotes DOM=%d | quotes XHR=%d | texto=%d chars",
                card_count,
                len(dom_quotes),
                len(payload_quotes),
                len(body_text),
            )

            quotes = self._merge_quotes(payload_quotes, dom_quotes)

            game_urls = self._detect_game_urls()
            logger.info("[Sportingbet] Detectados %d jogos por link", len(game_urls))

            extra_quotes: list[OddQuote] = []
            for url in game_urls[:30]:
                try:
                    extra_quotes.extend(self._fetch_single_game(url))
                except Exception as exc:
                    logger.warning("[Sportingbet] erro jogo %s: %s", url, exc)

            quotes = self._merge_quotes(quotes, extra_quotes)

        elapsed = time.perf_counter() - started
        logger.info("[Sportingbet] Total coletado: %d quotes em %.2fs", len(quotes), elapsed)
        return quotes

    def _fetch_quotes_manual(self) -> list[OddQuote]:
        logger.info("[Sportingbet] Modo manual ativado")

        captured_payloads: list[Any] = []

        def on_response(response) -> None:
            try:
                if response.request.resource_type in ("xhr", "fetch"):
                    captured_payloads.append(response.json())
            except Exception:
                pass

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context(
                storage_state=self.state_file if os.path.exists(self.state_file) else None,
                viewport={"width": 1400, "height": 2000},
                locale="pt-BR",
            )

            page = context.new_page()
            page.on("response", on_response)

            _safe_goto(page, self.url, self.name)

            print("\n==============================")
            print("SPORTINGBET - MODO MANUAL")
            print("==============================")
            print("Entre manualmente nos jogos")
            print("Depois volte aqui e pressione ENTER")
            print("==============================\n")

            input()

            page.wait_for_timeout(2000)
            _scroll_until_stable(page)

            final_url = page.url
            body_text = _safe_body_text(page)

            dom_quotes, card_count = self._extract_from_dom(page, final_url)
            payload_quotes = self._parse_payloads(captured_payloads)

            logger.info(
                "[Sportingbet] cards DOM=%d | quotes DOM=%d | quotes XHR=%d | texto=%d chars",
                card_count,
                len(dom_quotes),
                len(payload_quotes),
                len(body_text),
            )

            quotes = self._merge_quotes(payload_quotes, dom_quotes)

            try:
                context.storage_state(path=self.state_file)
            except Exception:
                pass

            browser.close()

        return quotes

    def _fetch_main_page(self) -> tuple[list[OddQuote], list[OddQuote], str, str, int]:
        captured_payloads: list[Any] = []

        def on_response(response) -> None:
            try:
                if response.request.resource_type in ("xhr", "fetch"):
                    captured_payloads.append(response.json())
            except Exception:
                pass

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                storage_state=self.state_file if os.path.exists(self.state_file) else None,
                viewport={"width": 1400, "height": 2000},
                locale="pt-BR",
            )
            page = context.new_page()
            page.on("response", on_response)

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)

            final_url = page.url
            body_text = _safe_body_text(page)
            dom_quotes, card_count = self._extract_from_dom(page, final_url)

            browser.close()

        payload_quotes = self._parse_payloads(captured_payloads)
        return payload_quotes, dom_quotes, body_text, final_url, card_count

    def _extract_from_dom(self, page: Page, source_url: str) -> tuple[list[OddQuote], int]:
        quotes: list[OddQuote] = []
        seen_matches: set[str] = set()

        selectors = [
            "ds-accordion",
            "div[class*='accordion']",
            "div[class*='event']",
        ]

        blocks = None
        total = 0

        for sel in selectors:
            try:
                loc = page.locator(sel)
                count = loc.count()
                if count >= 3:
                    blocks = loc
                    total = count
                    logger.info("[Sportingbet] Seletor DOM funcionando: %s (%d blocos)", sel, count)
                    break
            except Exception:
                continue

        if not blocks:
            return [], 0

        valid_examples = 0

        for i in range(total):
            try:
                text = blocks.nth(i).inner_text(timeout=1000)
                parsed = _extract_match_from_block_text(text)
                if not parsed:
                    continue

                home, away, o1, ox, o2 = parsed
                match_name = normalize_match_name(f"{home} vs {away}")

                if not match_name or not match_name.strip():
                    continue

                if match_name in seen_matches:
                    continue
                seen_matches.add(match_name)

                match_id = f"dom_{abs(hash(match_name))}"

                added = 0
                for outcome, odd in [("1", o1), ("X", ox), ("2", o2)]:
                    mk, ok = normalize_market_and_outcome("Resultado Final", outcome)
                    if not (mk and ok):
                        continue

                    try:
                        odd_value = float(odd)
                    except ValueError:
                        continue

                    if odd_value <= 1.01:
                        continue

                    quotes.append(
                        OddQuote(
                            bookmaker=self.name,
                            match_id=match_id,
                            match_name=match_name,
                            market_key=mk,
                            outcome_key=ok,
                            odd=odd_value,
                            source_url=source_url,
                            confidence=0.90,
                        )
                    )
                    added += 1

                if added == 3 and valid_examples < 3:
                    logger.info(
                        "[Sportingbet] Match válido %d: %s | %s/%s/%s",
                        valid_examples + 1,
                        match_name,
                        o1,
                        ox,
                        o2,
                    )
                    valid_examples += 1

            except Exception:
                continue

        logger.info("[Sportingbet] Quotes DOM extraídas: %d", len(quotes))
        return quotes, total

    def _detect_game_urls(self) -> list[str]:
        urls: set[str] = set()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                storage_state=self.state_file if os.path.exists(self.state_file) else None,
                viewport={"width": 1400, "height": 2000},
                locale="pt-BR",
            )
            page = context.new_page()

            _safe_goto(page, self.url, self.name)
            _scroll_until_stable(page)

            anchors = page.locator("a")
            total = anchors.count()

            for i in range(total):
                try:
                    href = anchors.nth(i).get_attribute("href")
                except Exception:
                    continue

                if not href:
                    continue

                if "/sports/eventos/" in href:
                    if href.startswith("/"):
                        href = "https://www.sportingbet.bet.br" + href
                    urls.add(href)

            browser.close()

        logger.info("[Sportingbet] Links=%d | Jogos=%d", total, len(urls))
        return list(urls)

    def _fetch_single_game(self, url: str) -> list[OddQuote]:
        captured_payloads: list[Any] = []

        def on_response(response) -> None:
            try:
                if response.request.resource_type in ("xhr", "fetch"):
                    captured_payloads.append(response.json())
            except Exception:
                pass

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                storage_state=self.state_file if os.path.exists(self.state_file) else None,
                viewport={"width": 1400, "height": 2000},
                locale="pt-BR",
            )
            page = context.new_page()
            page.on("response", on_response)

            _safe_goto(page, url, self.name)
            _scroll_until_stable(page)
            page.wait_for_timeout(1200)

            dom_quotes, _ = self._extract_from_dom(page, url)
            browser.close()

        payload_quotes = self._parse_payloads(captured_payloads)
        return self._merge_quotes(payload_quotes, dom_quotes)

    def _parse_payloads(self, payloads: Iterable[Any]) -> list[OddQuote]:
        quotes: list[OddQuote] = []

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                markets = node.get("markets")

                if isinstance(markets, list):
                    match_name = node.get("name")
                    if match_name:
                        normalized_match = normalize_match_name(match_name)

                        if normalized_match and normalized_match.strip():
                            for market in markets:
                                odds = market.get("selections") or []
                                if not isinstance(odds, list):
                                    continue

                                for odd in odds:
                                    if not isinstance(odd, dict):
                                        continue

                                    try:
                                        outcome = odd["name"]
                                        price = float(odd["price"])
                                    except Exception:
                                        continue

                                    mk, ok = normalize_market_and_outcome(market.get("name"), outcome)
                                    if mk and ok and price > 1.01:
                                        quotes.append(
                                            OddQuote(
                                                bookmaker=self.name,
                                                match_id=normalized_match,
                                                match_name=normalized_match,
                                                market_key=mk,
                                                outcome_key=ok,
                                                odd=price,
                                                source_url=self.url,
                                                confidence=0.95,
                                            )
                                        )

                for value in node.values():
                    walk(value)

            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for payload in payloads:
            walk(payload)

        logger.info("[Sportingbet] XHR -> %d quotes úteis", len(quotes))
        return quotes

    def _merge_quotes(self, a: list[OddQuote], b: list[OddQuote]) -> list[OddQuote]:
        seen = set()
        merged: list[OddQuote] = []

        for q in a + b:
            if not q.match_name or not q.match_name.strip():
                continue

            key = (
                q.bookmaker,
                q.match_name,
                q.market_key,
                q.outcome_key,
                round(q.odd, 4),
            )

            if key in seen:
                continue

            seen.add(key)
            merged.append(q)

        return merged