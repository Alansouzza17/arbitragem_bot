from __future__ import annotations

import os
from typing import List, Any
from playwright.sync_api import sync_playwright

from models import OddQuote
from normalizer import normalize_market_and_outcome
from utils import normalize_match_name


class SuperbetAdapter:
    name = "Superbet"

    def __init__(self, url: str = "https://superbet.bet.br/"):
        self.url = url
        self.state_file = "state_superbet.json"

    def fetch_quotes(self) -> List[OddQuote]:
        """Coleta quotes automaticamente detectando jogos disponíveis."""
        all_quotes = []
        
        # Primeiro, tenta coletar da página principal
        quotes_from_main = self._fetch_from_main_page()
        all_quotes.extend(quotes_from_main)
        
        # Se não conseguiu da página principal, tenta detectar jogos individuais
        if not all_quotes:
            game_urls = self._detect_available_games()
            for game_url in game_urls[:5]:  # Limita a 5 jogos para não sobrecarregar
                try:
                    quotes = self._fetch_single_game(game_url)
                    all_quotes.extend(quotes)
                except Exception as e:
                    print(f"Erro ao coletar {game_url}: {e}")
        
        return all_quotes

    def _parse_match_payload(self, payload: dict) -> List[OddQuote]:
        match_id = str(payload.get("matchId", "")).strip()
        if not match_id:
            return []

        quotes: List[OddQuote] = []

        # O payload que você capturou não trouxe claramente o nome do jogo no topo.
        # Então vamos tentar inferir pelo texto dos descriptions.
        match_name = self._infer_match_name(payload)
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
                        bookmaker=self.name,
                        match_id=match_id,
                        match_name=match_name,
                        market_key=market_key,
                        outcome_key=outcome_key,
                        odd=float(price),
                        source_url=self.url,
                    )
                )

        return quotes

    def _infer_match_name(self, payload: dict) -> str | None:
        teams = []

        for market in payload.get("markets", []):
            for odd in market.get("odds", []):
                desc = str(odd.get("description", "")).strip()

                # exemplos do seu arquivo:
                # "Arsenal vence a partida"
                # "Sporting Lisboa vence a partida"
                # "Arsenal ganha ou empata"
                # "Empate ou Sporting Lisboa vence"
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

    def _fetch_from_main_page(self) -> List[OddQuote]:
        """Tenta extrair quotes diretamente da página principal."""
        captured_jsons: List[Any] = []
        browser_closed = False
        body_text = ""
        page_source_url = self.url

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

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()
            page.on("response", on_response)

            page.goto(self.url, wait_until="domcontentloaded", timeout=120000)

            # Scroll extensivo para carregar mais jogos
            for i in range(8):
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(1000)

            page_source_url = page.url
            print(f"[Superbet] Página principal carregada: {page_source_url}")

            page.wait_for_timeout(5000)

            try:
                body_text = page.locator("body").inner_text()
                print(f"[Superbet] Texto da página principal capturado ({len(body_text)} chars)")
            except Exception as e:
                print(f"[Superbet] Erro ao ler body: {e}")

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []

        for payload in captured_jsons:
            quotes.extend(self._parse_match_payload(payload))

        if not quotes and body_text:
            # Tenta extrair odds do texto da página principal
            fallback_quotes = self._extract_odds_from_main_page(body_text, page_source_url)
            if fallback_quotes:
                quotes.extend(fallback_quotes)
                print(f"[Superbet] Fallback da página principal: {len(fallback_quotes)} quotes")

        return quotes

    def _detect_available_games(self) -> List[str]:
        """Detecta URLs de jogos disponíveis na página principal."""
        game_urls = []
        
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()

            page.goto(self.url, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_timeout(5000)

            # Scroll para carregar jogos dinâmicos
            for i in range(8):
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(1000)

            page.wait_for_timeout(7000)

            # Procura por links de jogos de odds
            try:
                game_links = page.locator("a[href*='/odds/']").all()
                print(f"[Superbet] Encontrados {len(game_links)} links de odds")

                seen_hrefs = set()
                for link in game_links:
                    try:
                        href = link.get_attribute("href")
                        if not href or href in seen_hrefs:
                            continue
                        seen_hrefs.add(href)
                        full_url = f"https://superbet.bet.br{href}" if href.startswith("/") else href
                        if '/odds/' in full_url.lower() and full_url not in game_urls:
                            game_urls.append(full_url)
                    except Exception as e:
                        print(f"[Superbet] Erro ao processar link de jogo: {e}")

                print(f"[Superbet] Detectados {len(seen_hrefs)} links únicos de odds")
            except Exception as e:
                print(f"Erro ao detectar jogos: {e}")

            browser.close()

        print(f"[Superbet] Detectados {len(game_urls)} jogos disponíveis")
        return game_urls

    def _fetch_single_game(self, game_url: str) -> List[OddQuote]:
        """Coleta quotes de um jogo específico."""
        captured_jsons: List[Any] = []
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

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()
            page.on("response", on_response)

            page.goto(game_url, wait_until="domcontentloaded", timeout=120000)

            # Scroll para carregar mercados
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(2000)

            page.wait_for_timeout(3000)

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []

        for payload in captured_jsons:
            quotes.extend(self._parse_match_payload(payload))

        return quotes

    def _extract_odds_from_main_page(self, body_text: str, source_url: str) -> List[OddQuote]:
        """Extrai odds de jogos mencionados na página principal."""
        quotes = []
        # Procura por padrões de odds no texto da página principal
        
        lines = body_text.split('\n')
        current_match = None
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
                
            # Tenta identificar nomes de jogos
            if ' vs ' in line.lower() or ' x ' in line.lower() or ' - ' in line.lower():
                current_match = line[:100]  # Limita tamanho
                
            # Procura por odds numéricas
            import re
            odds_pattern = re.findall(r'\b(\d+\.\d+)\b', line)
            if len(odds_pattern) >= 3 and current_match:
                try:
                    # Assume padrão 1 X 2
                    home_odd = float(odds_pattern[0])
                    draw_odd = float(odds_pattern[1]) 
                    away_odd = float(odds_pattern[2])
                    
                    if all(1.01 <= odd <= 50.0 for odd in [home_odd, draw_odd, away_odd]):
                        quotes.append(
                            OddQuote(
                                bookmaker=self.name,
                                match_id=f"main_page_{hash(current_match)}",
                                match_name=current_match,
                                market_key="resultado_final_1x2",
                                outcome_key="1",
                                odd=home_odd,
                                source_url=source_url,
                            )
                        )
                        quotes.append(
                            OddQuote(
                                bookmaker=self.name,
                                match_id=f"main_page_{hash(current_match)}",
                                match_name=current_match,
                                market_key="resultado_final_1x2",
                                outcome_key="X",
                                odd=draw_odd,
                                source_url=source_url,
                            )
                        )
                        quotes.append(
                            OddQuote(
                                bookmaker=self.name,
                                match_id=f"main_page_{hash(current_match)}",
                                match_name=current_match,
                                market_key="resultado_final_1x2",
                                outcome_key="2",
                                odd=away_odd,
                                source_url=source_url,
                            )
                        )
                        print(f"[Superbet] Extraído da página principal: {current_match} {home_odd}/{draw_odd}/{away_odd}")
                        
                except (ValueError, IndexError):
                    pass
                    
        return quotes