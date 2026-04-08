import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

OUTPUT_DIR = Path(os.environ["SCRAPER_OUTPUT_DIR"])
HTML_DIR = Path(os.environ["SCRAPER_HTML_DIR"])
SCREENSHOT_DIR = Path(os.environ["SCRAPER_SCREENSHOT_DIR"])
TASK_QUERY = 'amazon'
DEBUG_LOG = []

def debug(message):
    DEBUG_LOG.append(str(message))

def get_ws_url() -> str:
    with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
        return json.loads(response.read())["webSocketDebuggerUrl"]

def capture_page(page, slug, note=""):
    page.wait_for_timeout(1000)
    page_text = page.inner_text("body").lower()
    if "it needs a human touch" not in page_text and "press & hold" not in page_text:
        for _ in range(3):
            page.evaluate("window.scrollBy(0, Math.max(window.innerHeight, 900))")
            page.wait_for_timeout(300)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    html_path = HTML_DIR / f"{slug}.html"
    screenshot_path = SCREENSHOT_DIR / f"{slug}.png"
    html_path.write_text(page.content(), encoding="utf-8")
    page.screenshot(path=str(screenshot_path), full_page=True)
    return {
        "label": slug,
        "url": page.url,
        "title": page.title(),
        "text": page.inner_text("body")[:12000],
        "html_path": str(html_path),
        "screenshot_path": str(screenshot_path),
        "notes": note,
    }

def wait_for_human_check(page):
    latest_path = None
    while True:
        page_text = page.inner_text("body").lower()
        if "it needs a human touch" not in page_text and "press & hold" not in page_text:
            return False
        screenshot_path = SCREENSHOT_DIR / "human_check_latest.png"
        temp_path = SCREENSHOT_DIR / f"human_check_{int(page.evaluate('Date.now()'))}.png"
        page.screenshot(path=str(temp_path), full_page=True)
        if latest_path and latest_path.exists():
            latest_path.unlink(missing_ok=True)
        temp_path.replace(screenshot_path)
        latest_path = screenshot_path
        page.wait_for_timeout(5000)

def extract_gig_links(page, limit=12):
    selectors = [
        "a[data-impression-collected='true'][href]",
        "main a[href*='/categories/'][href*='?source=']",
        "main a[href*='/gig/'][href]",
        "main a[href*='/users/'][href]",
        "main a[href][data-testid*='gig']",
    ]
    links = []
    seen = set()
    for selector in selectors:
        locator = page.locator(selector)
        count = locator.count()
        debug(f"extract selector={selector} count={count}")
        for index in range(min(count, 80)):
            href = locator.nth(index).get_attribute("href")
            text = locator.nth(index).inner_text().strip()
            if not href or href == "#":
                continue
            if href.startswith("/"):
                href = "https://www.fiverr.com" + href
            if "search/gigs" in href:
                continue
            if "/categories/graphics-design" in href:
                continue
            if "/categories/" in href and "?source=" not in href:
                continue
            if any(token in href for token in ["/categories/", "/gig/", "/users/"]) and href not in seen:
                seen.add(href)
                links.append({"href": href, "title": text})
                debug(f"accepted link selector={selector} href={href} title={text[:80]}")
            if len(links) >= limit:
                return links
    return links

def open_first_search_result(page):
    clickable_selectors = [
        "a[data-impression-collected='true'][href]",
        "main a[href*='/categories/'][href*='?source=']",
        "main a[href*='/gig/'][href]",
        "main a[href][data-testid*='gig']",
    ]

    for selector in clickable_selectors:
        locator = page.locator(selector)
        count = locator.count()
        debug(f"click selector={selector} count={count}")
        for index in range(min(count, 20)):
            href = locator.nth(index).get_attribute("href")
            if not href or href == "#":
                continue
            if href.startswith("/"):
                href = "https://www.fiverr.com" + href
            if "search/gigs" in href or "/categories/graphics-design" in href:
                continue
            if "/categories/" in href and "?source=" not in href:
                continue

            current_url = page.url
            try:
                debug(f"trying click selector={selector} index={index} href={href}")
                locator.nth(index).click(timeout=5000)
                wait_for_human_check(page)
                page.wait_for_timeout(1200)
                debug(f"post-click url={page.url}")
                if page.url != current_url and "search/gigs" not in page.url:
                    debug(f"click success selector={selector} href={href} final_url={page.url}")
                    return True
            except Exception as exc:
                debug(f"click failed selector={selector} index={index} href={href} error={exc}")

    links = extract_gig_links(page, limit=5)
    debug(f"fallback links count={len(links)}")
    for item in links:
        current_url = page.url
        debug(f"trying goto href={item['href']}")
        page.goto(item["href"], wait_until="domcontentloaded", timeout=45000)
        wait_for_human_check(page)
        page.wait_for_timeout(1000)
        debug(f"post-goto url={page.url}")
        if page.url != current_url and "search/gigs" not in page.url:
            debug(f"goto success href={item['href']} final_url={page.url}")
            return True
    debug("open_first_search_result failed: no valid detail page opened")
    return False

def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(get_ws_url())
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        evidence = []
        amazonoutput = None

        page.goto("https://www.google.com/", wait_until="domcontentloaded", timeout=45000)
        evidence.append(capture_page(page, "google_home", note="Google smoke test page"))

        page.goto("https://www.fiverr.com/", wait_until="domcontentloaded", timeout=45000)
        wait_for_human_check(page)
        home_text = page.inner_text("body")
        signed_in = not any(token in home_text.lower() for token in ["join", "sign in", "login"])
        evidence.append(capture_page(page, "fiverr_home", note=f"Signed in detected: {signed_in}"))

        search_url = "https://www.fiverr.com/search/gigs?query=" + urllib.parse.quote(TASK_QUERY)
        page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
        wait_for_human_check(page)
        debug(f"search results url={page.url}")
        evidence.append(capture_page(page, "fiverr_search_results", note=f"Search query: {TASK_QUERY}"))

        opened = open_first_search_result(page)
        debug(f"opened_first_search_result={opened}")
        if opened:
            wait_for_human_check(page)
            amazonoutput = capture_page(page, "fiverr_search_task", note="Opened first Fiverr search result matching task query")
            evidence.append(amazonoutput)
            debug(f"amazonoutput captured url={amazonoutput['url']}")
        else:
            debug("amazonoutput missing because no detail page was opened")

        (OUTPUT_DIR / "preflight.json").write_text(json.dumps({
            "task_query": TASK_QUERY,
            "signed_in": signed_in,
            "amazonoutput": amazonoutput,
            "debug_log": DEBUG_LOG,
            "evidence": evidence,
        }, indent=2), encoding="utf-8")
        page.close()

if __name__ == "__main__":
    main()
