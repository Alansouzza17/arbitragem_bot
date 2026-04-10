from __future__ import annotations

import os
import re
import unicodedata
from typing import List, Any
from playwright.sync_api import sync_playwright

from models import OddQuote
from normalizer import normalize_market_and_outcome
from utils import normalize_match_name


def parse_match_from_url(url: str) -> tuple[str | None, str | None]:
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


def parse_match_name_from_title(title: str) -> str | None:
    m = re.search(r"Apostas\s+(.+?)\s+\|", title, re.IGNORECASE)
    if not m:
        return None

    text = m.group(1).strip()
    if " - " in text:
        left, right = text.split(" - ", 1)
        right = re.split(r"\s+CONMEBOL|\s+Am[ée]rica do Sul|\s+Brasil|\s+Argentina", right, flags=re.IGNORECASE)[0].strip()
        return f"{left.strip().lower()} vs {right.strip().lower()}"

    return text.lower()


def extract_1x2_from_text(body_text: str, match_id: str, match_name: str, source_url: str) -> List[OddQuote]:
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


class SportingbetAdapter:
    name = "Sportingbet"

    def __init__(self, url: str = "https://www.sportingbet.com/pt-br/sports"):
        self.url = url
        self.state_file = "state_sportingbet.json"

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

    def _walk_payload(self, obj: Any, match_id: str | None = None, match_name: str | None = None) -> List[OddQuote]:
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
                            bookmaker=self.name,
                            match_id=local_match_id or "unknown_match",
                            match_name=local_match_name or f"match_{local_match_id or 'unknown'}",
                            market_key=market_key,
                            outcome_key=outcome_key,
                            odd=price,
                            source_url=self.url,
                        )
                    )

            for value in obj.values():
                quotes.extend(self._walk_payload(value, local_match_id, local_match_name))

        elif isinstance(obj, list):
            for item in obj:
                quotes.extend(self._walk_payload(item, match_id, match_name))

        return quotes

    def _fetch_from_main_page(self) -> List[OddQuote]:
        """Tenta extrair quotes diretamente da página principal."""
        captured_jsons: List[Any] = []
        browser_closed = False
        body_text = ""
        page_title = ""
        page_source_url = self.url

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

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()
            page.on("response", on_response)

            page.goto(self.url, wait_until="domcontentloaded", timeout=120000)

            # Scroll extensivo para carregar mais jogos
            for i in range(10):
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(1000)
                page.mouse.wheel(0, 2000)
                page.wait_for_timeout(1000)

            page_source_url = page.url
            print(f"[Sportingbet] Página principal carregada: {page_source_url}")

            try:
                page_title = page.title()
                print(f"[Sportingbet] Título: {page_title}")
            except Exception as e:
                print(f"[Sportingbet] Erro ao pegar título: {e}")

            page.wait_for_timeout(5000)

            try:
                body_text = page.locator("body").inner_text()
                print(f"[Sportingbet] Texto da página principal capturado ({len(body_text)} chars)")
            except Exception as e:
                print(f"[Sportingbet] Erro ao ler body: {e}")

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []

        for payload in captured_jsons:
            quotes.extend(self._walk_payload(payload))

        if not quotes and body_text:
            # Tenta extrair 1X2 de qualquer jogo mencionado no texto
            fallback_quotes = self._extract_1x2_from_main_page(body_text, page_source_url)
            if fallback_quotes:
                quotes.extend(fallback_quotes)
                print(f"[Sportingbet] Fallback da página principal: {len(fallback_quotes)} quotes")

        return quotes

    def _detect_available_games(self) -> List[str]:
        """Detecta URLs de jogos disponíveis na página principal."""
        game_urls = []
        
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()

            page.goto(self.url, wait_until="domcontentloaded", timeout=120000)

            # Aguardar carregamento inicial
            page.wait_for_timeout(3000)

            # Scroll para carregar jogos
            for i in range(5):
                page.mouse.wheel(0, 1500)
                page.wait_for_timeout(1000)

            # Aguardar mais para carregamento dinâmico
            page.wait_for_timeout(5000)

            # Debug: verificar estrutura da página
            try:
                body_text = page.locator("body").inner_text()
                print(f"[Sportingbet] Texto da página tem {len(body_text)} caracteres")
                if "futebol" in body_text.lower() or "football" in body_text.lower():
                    print("[Sportingbet] Página contém menção a futebol")
                else:
                    print("[Sportingbet] Página NÃO contém menção a futebol")
            except Exception as e:
                print(f"[Sportingbet] Erro ao ler texto da página: {e}")

            # Procura por links de jogos com múltiplos seletores
            try:
                # Primeiro, contar todos os links
                all_links = page.locator("a").all()
                print(f"[Sportingbet] Total de links na página: {len(all_links)}")
                
                # Mostrar alguns exemplos de links
                for i, link in enumerate(all_links[:10]):
                    try:
                        href = link.get_attribute("href") or ""
                        text = link.inner_text().strip()[:50]
                        print(f"[Sportingbet] Link {i+1}: {href} | '{text}'")
                    except Exception as e:
                        print(f"[Sportingbet] Erro ao ler link {i+1}: {e}")

                # Tentar vários seletores comuns para links de jogos
                selectors = [
                    "a[href*='/pt-br/sports/eventos/']",  # Seletor correto baseado no HTML
                    "a[href*='/sports/eventos/']",
                    "a[href*='eventos']",
                    "a[href*='match']",
                    "a[href*='fixture']",
                    "[data-testid*='event'] a",
                    "[data-testid*='match'] a",
                    ".event-link",
                    ".match-link"
                ]
                
                all_game_links = []
                for selector in selectors:
                    try:
                        links = page.locator(selector).all()
                        all_game_links.extend(links)
                        print(f"[Sportingbet] Seletor '{selector}' encontrou {len(links)} links")
                    except Exception as e:
                        print(f"[Sportingbet] Erro com seletor '{selector}': {e}")
                
                # Remover duplicatas
                seen_hrefs = set()
                for link in all_game_links[:20]:  # Limita a 20 para análise
                    try:
                        href = link.get_attribute("href")
                        if href and href not in seen_hrefs:
                            seen_hrefs.add(href)
                            # Verificar se parece ser um link de jogo
                            if any(keyword in href.lower() for keyword in ['eventos', 'match', 'fixture', 'game']):
                                full_url = f"https://www.sportingbet.bet.br{href}" if href.startswith("/") else href
                                if full_url not in game_urls:
                                    game_urls.append(full_url)
                    except Exception as e:
                        print(f"[Sportingbet] Erro ao processar link: {e}")
                        
                print(f"[Sportingbet] Links únicos encontrados: {len(seen_hrefs)}")
                print(f"[Sportingbet] URLs de jogos válidas: {len(game_urls)}")
                
            except Exception as e:
                print(f"Erro ao detectar jogos: {e}")

            browser.close()

        print(f"[Sportingbet] Detectados {len(game_urls)} jogos disponíveis")
        if game_urls:
            print(f"[Sportingbet] Exemplos: {game_urls[:3]}")
        return game_urls

    def _fetch_single_game(self, game_url: str) -> List[OddQuote]:
        """Coleta quotes de um jogo específico."""
        captured_jsons: List[Any] = []
        browser_closed = False
        body_text = ""
        page_title = ""
        page_source_url = game_url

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

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=self.state_file if os.path.exists(self.state_file) else None)
            page = context.new_page()
            page.on("response", on_response)

            page.goto(game_url, wait_until="domcontentloaded", timeout=120000)

            # Scroll para carregar mercados
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(2000)

            page_source_url = page.url

            try:
                page_title = page.title()
            except Exception:
                pass

            page.wait_for_timeout(3000)

            try:
                body_text = page.locator("body").inner_text()
            except Exception:
                pass

            browser_closed = True
            browser.close()

        quotes: List[OddQuote] = []

        for payload in captured_jsons:
            quotes.extend(self._walk_payload(payload))

        if not quotes and body_text:
            parsed_match_id, parsed_match_name = parse_match_from_url(page_source_url)
            match_id = parsed_match_id or "unknown_match"
            match_name = parsed_match_name or parse_match_name_from_title(page_title) or "unknown match"
            fallback_quotes = extract_1x2_from_text(body_text, match_id, match_name, page_source_url)
            if fallback_quotes:
                quotes.extend(fallback_quotes)

        return quotes

    def _extract_1x2_from_main_page(self, body_text: str, source_url: str) -> List[OddQuote]:
        """Extrai 1X2 de jogos mencionados na página principal."""
        quotes = []
        # Procura por padrões de 1X2 no texto da página principal
        # Isso é mais complexo, mas podemos tentar padrões simples
        
        lines = body_text.split('\n')
        current_match = None
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
                
            # Tenta identificar nomes de jogos (padrões comuns)
            if ' vs ' in line.lower() or ' x ' in line.lower() or ' - ' in line.lower():
                # Pode ser um nome de jogo
                current_match = line[:100]  # Limita tamanho
                
            # Procura por odds numéricas próximas
            import re
            odds_pattern = re.findall(r'\b(\d+\.\d+)\b', line)
            if len(odds_pattern) >= 3 and current_match:
                try:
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
                        print(f"[Sportingbet] Extraído da página principal: {current_match} {home_odd}/{draw_odd}/{away_odd}")
                        
                except (ValueError, IndexError):
                    pass
                    
        return quotes
