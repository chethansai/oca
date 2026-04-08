import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright


OUTPUT_DIR = Path(os.environ["SCRAPER_OUTPUT_DIR"])
HTML_DIR = Path(os.environ["SCRAPER_HTML_DIR"])
SCREENSHOT_DIR = Path(os.environ["SCRAPER_SCREENSHOT_DIR"])
SEARCH_QUERY = 'affiliate marketing website adsense amazon affiliate niche website'
MAX_RESULTS = 10


def get_ws_url() -> str:
    with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
        return json.loads(response.read())["webSocketDebuggerUrl"]


def wait_for_human_check(page):
    while True:
        text = page.inner_text("body").lower()
        if "it needs a human touch" not in text and "press & hold" not in text:
            return
        page.wait_for_timeout(15000)


def capture(path: Path, content: str):
    path.write_text(content, encoding="utf-8")


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(get_ws_url())
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        search_url = "https://www.fiverr.com/search/gigs?query=" + urllib.parse.quote(SEARCH_QUERY)
        page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
        wait_for_human_check(page)
        page.wait_for_timeout(3000)
        results_html_path = HTML_DIR / "search_results.html"
        results_png_path = SCREENSHOT_DIR / "search_results.png"
        capture(results_html_path, page.content())
        page.screenshot(path=str(results_png_path), full_page=True)

        selectors = [
            "a[href*='/categories/']",
            "a[href*='fiverr.com']",
            "main a[href]",
        ]
        links = []
        for selector in selectors:
            locator = page.locator(selector)
            count = locator.count()
            for index in range(min(count, 40)):
                href = locator.nth(index).get_attribute("href")
                title = locator.nth(index).inner_text().strip()
                if not href or href == "#":
                    continue
                if href.startswith("/"):
                    href = "https://www.fiverr.com" + href
                if "search/gigs" in href:
                    continue
                if href not in [item["href"] for item in links]:
                    links.append({"href": href, "title": title})
            if links:
                break

        detail_paths = []
        screenshot_paths = [str(results_png_path)]
        collected = []
        for index, item in enumerate(links[:MAX_RESULTS], 1):
            detail_page = context.new_page()
            detail_page.goto(item["href"], wait_until="domcontentloaded", timeout=45000)
            wait_for_human_check(detail_page)
            detail_page.wait_for_timeout(2500)
            html_path = HTML_DIR / f"detail_{index}.html"
            png_path = SCREENSHOT_DIR / f"detail_{index}.png"
            capture(html_path, detail_page.content())
            detail_page.screenshot(path=str(png_path), full_page=True)
            detail_text = detail_page.inner_text("body")[:6000]
            detail_paths.append(str(html_path))
            screenshot_paths.append(str(png_path))
            collected.append({
                "title": item["title"],
                "url": detail_page.url,
                "text": detail_text,
                "html_path": str(html_path),
                "screenshot_path": str(png_path),
            })
            detail_page.close()

        (OUTPUT_DIR / "browser_action.json").write_text(json.dumps({
            "query": SEARCH_QUERY,
            "results_count": len(collected),
            "results_path": str(results_html_path),
            "detail_paths": detail_paths,
            "screenshot_paths": screenshot_paths,
            "results": collected,
        }, indent=2), encoding="utf-8")
        page.close()


if __name__ == "__main__":
    main()
