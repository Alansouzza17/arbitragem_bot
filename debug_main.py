from playwright.sync_api import sync_playwright
import os

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)  # Mudar para headless=False para ver o que está acontecendo
    context = browser.new_context(storage_state="state_sportingbet.json" if os.path.exists("state_sportingbet.json") else None)
    page = context.new_page()

    page.goto("https://www.sportingbet.bet.br/pt-br/sports", wait_until="domcontentloaded", timeout=120000)

    # Aguardar um pouco para ver se conteúdo carrega
    page.wait_for_timeout(5000)

    # Scroll para carregar jogos
    for i in range(5):
        page.mouse.wheel(0, 1500)
        page.wait_for_timeout(1000)

    # Aguardar mais um pouco
    page.wait_for_timeout(5000)

    # Salvar HTML
    html = page.content()
    with open("debug_sportingbet_main.html", "w", encoding="utf-8") as f:
        f.write(html)

    print(f"HTML salvo em debug_sportingbet_main.html ({len(html)} chars)")

    # Também salvar apenas os links
    links = page.locator("a").all()
    with open("debug_links.txt", "w", encoding="utf-8") as f:
        f.write(f"Total de links encontrados: {len(links)}\n\n")
        for i, link in enumerate(links[:50]):  # Primeiros 50 links
            try:
                href = link.get_attribute("href") or ""
                text = link.inner_text().strip()[:100]  # Limitar texto
                f.write(f"{i+1}: {href} | {text}\n")
            except:
                f.write(f"{i+1}: ERRO\n")

    print("Links salvos em debug_links.txt")

    browser.close()