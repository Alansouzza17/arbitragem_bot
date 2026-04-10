from playwright.sync_api import sync_playwright
import os

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(storage_state='state_superbet.json' if os.path.exists('state_superbet.json') else None)
    page = context.new_page()
    page.goto('https://superbet.bet.br/', wait_until='domcontentloaded', timeout=120000)
    page.wait_for_timeout(10000)
    html = page.content()
    with open('debug_superbet_main.html', 'w', encoding='utf-8') as f:
        f.write(html)
    links = page.locator('a').all()
    with open('debug_superbet_links.txt', 'w', encoding='utf-8') as f:
        f.write(f'Total links: {len(links)}\n')
        for i, link in enumerate(links[:80]):
            try:
                href = link.get_attribute('href') or ''
                text = link.inner_text().strip()[:100]
                f.write(f'{i+1}: {href} | {text}\n')
            except Exception as e:
                f.write(f'{i+1}: ERROR {e}\n')
    print('superbet debug saved')
    browser.close()
