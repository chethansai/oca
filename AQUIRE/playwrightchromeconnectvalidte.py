from playwright.sync_api import sync_playwright
import urllib.request, json

with urllib.request.urlopen("http://localhost:9222/json/version") as r:
    ws_url = json.loads(r.read())["webSocketDebuggerUrl"]

print(f"Connecting to: {ws_url}")

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp(ws_url)
    context = browser.contexts[0]
    page = context.new_page()

    # ── Step 1: go to the real browse URL
    print("Navigating to app.acquire.com/browse ...")
    page.goto("https://app.acquire.com/browse", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)

    text = page.inner_text("body")

    # ── Step 2: check if logged in
    if "Log in" in text or "Join now" in text or "Sign in" in text:
        print("\n⚠️  NOT LOGGED IN — opening login page in your Chrome...")
        print("Please log in manually in the Chrome window, then press ENTER here.")
        page.goto("https://app.acquire.com/login", wait_until="domcontentloaded")
        input("\n>>> Log in to Acquire.com in the Chrome window, then press ENTER to continue...")

        # After manual login, go back to browse
        page.goto("https://app.acquire.com/browse", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(5000)

    # ── Step 3: scroll down to trigger lazy-loaded listings
    print("Scrolling to load listings...")
    for _ in range(5):
        page.evaluate("window.scrollBy(0, 800)")
        page.wait_for_timeout(1000)

    # ── Step 4: extract text
    text = page.inner_text("body")
    print(f"\n--- PAGE TEXT (first 3000 chars) ---")
    print(text[:3000])

    page.close()
    print("\n--- DONE ---")