from playwright.sync_api import sync_playwright

def save_session(site_name: str, url: str, state_file: str):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)

        input(f"[{site_name}] Faça login manualmente e pressione ENTER... ")

        context.storage_state(path=state_file)
        print(f"[{site_name}] sessão salva em {state_file}")
        browser.close()

if __name__ == "__main__":
    save_session("Superbet", "https://superbet.bet.br/", "state_superbet.json")
    save_session("Sportingbet", "https://www.sportingbet.bet.br/", "state_sportingbet.json")