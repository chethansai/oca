"""
Dynamic Recursive Agent Orchestrator
Wired to BYOK AI Credits API (OpenAI-compatible)
Heavy logging enabled - every prompt, every response, every decision.
"""

import concurrent.futures
import json
import os
import re
import subprocess
import sys
import textwrap
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from openai import OpenAI


client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1",
)

MODEL = "oca/gpt-5.4"
MAX_DEPTH = 4
MAX_AGENTS = 20
SMOKETEST_MODEL_QUERY = "who is president of india!"
SMOKETEST_FIVERR_QUERY = "amazon"
CHROME_CDP = "http://localhost:9222"
MAX_PREFLIGHT_TEXT_CHARS = 12000

call_counter = 0
smoketest_counter = 0
_log_file = None
llm_cache = {}


def init_log(task: str) -> str:
    global _log_file

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", task).strip("_").lower()[:50]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{slug}__{timestamp}.log"

    os.makedirs("logs", exist_ok=True)
    filepath = os.path.join("logs", filename)

    _log_file = open(filepath, "w", encoding="utf-8", buffering=1)
    _log_file.write(f"{'=' * 70}\n")
    _log_file.write("  AGENT ORCHESTRATOR LOG\n")
    _log_file.write(f"  Task      : {task}\n")
    _log_file.write(f"  Started   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    _log_file.write(f"  Log File  : {filepath}\n")
    _log_file.write(f"{'=' * 70}\n\n")

    print(f"\nLogging to: {filepath}\n")
    return filepath


def _write(text: str):
    print(text)
    if _log_file:
        _log_file.write(text + "\n")


def close_log():
    global _log_file
    if _log_file:
        _log_file.write(f"\n{'=' * 70}\n")
        _log_file.write(f"  LOG CLOSED : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        _log_file.write(f"{'=' * 70}\n")
        _log_file.close()
        _log_file = None


def ts():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def log_divider(char="-", width=70):
    _write(char * width)


def log_section(title: str, char="=", width=70):
    _write(f"\n{char * width}")
    _write(f"  {title}")
    _write(f"{char * width}")


def log_prompt(label: str, text: str):
    log_divider(".")
    _write(f">> PROMPT [{label}]  @ {ts()}")
    log_divider(".")
    for index, line in enumerate(text.splitlines(), 1):
        _write(f"  {index:>3} | {line}")
    log_divider(".")


def log_response(label: str, text: str):
    log_divider(".")
    _write(f"<< RESPONSE [{label}]  @ {ts()}")
    log_divider(".")
    for index, line in enumerate(text.splitlines(), 1):
        _write(f"  {index:>3} | {line}")
    log_divider(".")


def log_info(msg: str):
    _write(f"  [INFO]  [{ts()}] {msg}")


def log_warn(msg: str):
    _write(f"  [WARN]  [{ts()}] {msg}")


def log_success(msg: str):
    _write(f"  [OK]    [{ts()}] {msg}")


def log_browser_summary(total: int, success: int, failure: int):
    _write(f"  [SUMMARY] [{ts()}] Browser batch: {total} actions, {success} success, {failure} failures")


def log_spawn(agents: list):
    _write(f"\n  [SPAWN] [{ts()}] SPAWNING {len(agents)} NEW AGENT(S):")
    for agent in agents:
        _write(f"       -> Role : {agent.get('role')}")
        _write(f"          Goal : {agent.get('goal')}")
        _write(f"          Tools: {agent.get('tools', [])}")


def validate_cdp_connection(timeout=2):
    try:
        with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=timeout) as response:
            json.loads(response.read())
        return True
    except Exception as exc:
        log_warn(f"CDP validation failed: {exc}")
        return False


@dataclass
class PreflightEvidence:
    label: str
    url: str
    title: str
    text: str
    html_path: str
    screenshot_path: str
    notes: str = ""


@dataclass
class SmokeStatus:
    notes: list[str] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)
    evidence: list[PreflightEvidence] = field(default_factory=list)


@dataclass
class BrowserActionResult:
    query: str
    results_count: int
    results_path: str
    detail_paths: list[str] = field(default_factory=list)
    screenshot_paths: list[str] = field(default_factory=list)
    parsed_sellers: list[dict] = field(default_factory=list)


def reset_smoketests():
    global smoketest_counter
    smoketest_counter = 0


def log_smoketest(name: str, passed: bool, detail: str = ""):
    global smoketest_counter
    smoketest_counter += 1
    status = "PASS" if passed else "FAIL"
    _write(f"SMOKETEST {smoketest_counter}: {status} - {name}")
    if detail:
        _write(f"SMOKETEST {smoketest_counter} DETAIL: {detail}")


def build_preflight_script(task: str) -> str:
    return textwrap.dedent(
        f"""
        import json
        import os
        import urllib.parse
        import urllib.request
        from pathlib import Path

        from playwright.sync_api import sync_playwright

        OUTPUT_DIR = Path(os.environ["SCRAPER_OUTPUT_DIR"])
        HTML_DIR = Path(os.environ["SCRAPER_HTML_DIR"])
        SCREENSHOT_DIR = Path(os.environ["SCRAPER_SCREENSHOT_DIR"])
        TASK_QUERY = {task!r}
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
            html_path = HTML_DIR / f"{{slug}}.html"
            screenshot_path = SCREENSHOT_DIR / f"{{slug}}.png"
            html_path.write_text(page.content(), encoding="utf-8")
            page.screenshot(path=str(screenshot_path), full_page=True)
            return {{
                "label": slug,
                "url": page.url,
                "title": page.title(),
                "text": page.inner_text("body")[:{MAX_PREFLIGHT_TEXT_CHARS}],
                "html_path": str(html_path),
                "screenshot_path": str(screenshot_path),
                "notes": note,
            }}

        def wait_for_human_check(page):
            latest_path = None
            while True:
                page_text = page.inner_text("body").lower()
                if "it needs a human touch" not in page_text and "press & hold" not in page_text:
                    return False
                screenshot_path = SCREENSHOT_DIR / "human_check_latest.png"
                temp_path = SCREENSHOT_DIR / f"human_check_{{int(page.evaluate('Date.now()'))}}.png"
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
                debug(f"extract selector={{selector}} count={{count}}")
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
                        links.append({{"href": href, "title": text}})
                        debug(f"accepted link selector={{selector}} href={{href}} title={{text[:80]}}")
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
                debug(f"click selector={{selector}} count={{count}}")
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
                        debug(f"trying click selector={{selector}} index={{index}} href={{href}}")
                        locator.nth(index).click(timeout=5000)
                        wait_for_human_check(page)
                        page.wait_for_timeout(1200)
                        debug(f"post-click url={{page.url}}")
                        if page.url != current_url and "search/gigs" not in page.url:
                            debug(f"click success selector={{selector}} href={{href}} final_url={{page.url}}")
                            return True
                    except Exception as exc:
                        debug(f"click failed selector={{selector}} index={{index}} href={{href}} error={{exc}}")

            links = extract_gig_links(page, limit=5)
            debug(f"fallback links count={{len(links)}}")
            for item in links:
                current_url = page.url
                debug(f"trying goto href={{item['href']}}")
                page.goto(item["href"], wait_until="domcontentloaded", timeout=45000)
                wait_for_human_check(page)
                page.wait_for_timeout(1000)
                debug(f"post-goto url={{page.url}}")
                if page.url != current_url and "search/gigs" not in page.url:
                    debug(f"goto success href={{item['href']}} final_url={{page.url}}")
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
                evidence.append(capture_page(page, "fiverr_home", note=f"Signed in detected: {{signed_in}}"))

                search_url = "https://www.fiverr.com/search/gigs?query=" + urllib.parse.quote(TASK_QUERY)
                page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
                wait_for_human_check(page)
                debug(f"search results url={{page.url}}")
                evidence.append(capture_page(page, "fiverr_search_results", note=f"Search query: {{TASK_QUERY}}"))

                opened = open_first_search_result(page)
                debug(f"opened_first_search_result={{opened}}")
                if opened:
                    wait_for_human_check(page)
                    amazonoutput = capture_page(page, "fiverr_search_task", note="Opened first Fiverr search result matching task query")
                    evidence.append(amazonoutput)
                    debug(f"amazonoutput captured url={{amazonoutput['url']}}")
                else:
                    debug("amazonoutput missing because no detail page was opened")

                (OUTPUT_DIR / "preflight.json").write_text(json.dumps({{
                    "task_query": TASK_QUERY,
                    "signed_in": signed_in,
                    "amazonoutput": amazonoutput,
                    "debug_log": DEBUG_LOG,
                    "evidence": evidence,
                }}, indent=2), encoding="utf-8")
                page.close()

        if __name__ == "__main__":
            main()
        """
    ).strip() + "\n"


def run_preflight_browser_checks(task: str) -> SmokeStatus:
    status = SmokeStatus()
    run_root = Path("logs") / "smoketestall_runtime"
    run_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = run_root / stamp
    scripts_dir = run_dir / "scripts"
    html_dir = run_dir / "html"
    screenshots_dir = run_dir / "screenshots"
    outputs_dir = run_dir / "outputs"
    for path in [scripts_dir, html_dir, screenshots_dir, outputs_dir]:
        path.mkdir(parents=True, exist_ok=True)

    try:
        __import__("playwright")
        log_smoketest("Playwright import", True, "playwright import available")
    except ImportError as exc:
        log_smoketest("Playwright import", False, str(exc))
        status.notes.append(f"Playwright import failed: {exc}")
        return status

    try:
        with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=5) as response:
            payload = json.loads(response.read())
        log_smoketest("Chrome CDP reachable", True, payload["webSocketDebuggerUrl"])
    except Exception as exc:
        log_smoketest("Chrome CDP reachable", False, str(exc))
        status.notes.append(f"Chrome CDP failed: {exc}")
        return status

    preflight_path = scripts_dir / "preflight.py"
    preflight_path.write_text(build_preflight_script(task), encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "SCRAPER_OUTPUT_DIR": str(outputs_dir),
            "SCRAPER_HTML_DIR": str(html_dir),
            "SCRAPER_SCREENSHOT_DIR": str(screenshots_dir),
        }
    )
    completed = subprocess.run(
        [sys.executable, str(preflight_path)],
        capture_output=True,
        text=True,
        cwd=str(Path.cwd()),
        env=env,
    )

    preflight_json_path = outputs_dir / "preflight.json"
    if completed.returncode != 0 or not preflight_json_path.exists():
        detail = completed.stderr.strip() or completed.stdout.strip() or f"exit code {completed.returncode}"
        log_smoketest("Google/browser preflight", False, detail[:300])
        log_smoketest("Fiverr signed-in/task capture", False, "browser preflight did not complete")
        status.notes.append(detail[:500])
        return status

    payload = json.loads(preflight_json_path.read_text(encoding="utf-8"))
    debug_log = payload.get("debug_log", [])
    status.evidence = [PreflightEvidence(**item) for item in payload.get("evidence", [])]
    if payload.get("amazonoutput"):
        amazon_output = payload.get("amazonoutput")
        amazon_text = amazon_output.get("text", "")
        amazon_html = ""
        amazon_html_path = amazon_output.get("html_path")
        if amazon_html_path and Path(amazon_html_path).exists():
            try:
                amazon_html = Path(amazon_html_path).read_text(encoding="utf-8", errors="ignore")
            except Exception:
                amazon_html = ""
        parsed_amazonoutput = {
            "seller_name": None,
            "price_inr": None,
            "price_usd": None,
            "rating": None,
            "reviews": None,
            "delivery_days": None,
        }

        seller_match = (
            re.search(r'username[^>]*>\s*([^<]{2,60})\s*<', amazon_html, re.I)
            or re.search(r'profile[_-]name[^>]*>\s*([^<]{2,60})\s*<', amazon_html, re.I)
            or re.search(r"(?:seller|by)\s*[:\-]?\s*([A-Za-z][A-Za-z\s]{1,60})", amazon_text, re.I)
        )
        price_inr_match = (
            re.search(r">\s*₹\s*([\d,]+)\s*<", amazon_html)
            or re.search(r"(?:From\s*)?₹\s*([\d,]+)", amazon_text)
        )
        price_usd_match = (
            re.search(r">\s*\$\s*([\d,.]+)\s*<", amazon_html)
            or re.search(r"(?:From\s*)?\$\s*([\d,.]+)", amazon_text)
        )
        rating_match = (
            re.search(r"(\d+\.\d+)\s*(?:out of 5|stars?|rating)", amazon_html, re.I)
            or re.search(r"(\d+\.\d+)\s*(?:out of 5|stars?|rating)", amazon_text, re.I)
        )
        reviews_match = (
            re.search(r"\((\d+(?:[.,]\d+)?\s*(?:k|K|\+)?)\)", amazon_html)
            or re.search(r"(\d+(?:[.,]\d+)?\s*(?:k|K|\+)?)\s+reviews?", amazon_html, re.I)
            or re.search(r"\((\d+(?:[.,]\d+)?\s*(?:k|K|\+)?)\)", amazon_text)
            or re.search(r"(\d+(?:[.,]\d+)?\s*(?:k|K|\+)?)\s+reviews?", amazon_text, re.I)
        )
        delivery_match = (
            re.search(r"(\d+)\s*(?:day|days)\s*(?:delivery)?", amazon_html, re.I)
            or re.search(r"(\d+)\s*(?:day|days)\s*(?:delivery)?", amazon_text, re.I)
        )

        if seller_match:
            parsed_amazonoutput["seller_name"] = seller_match.group(1).strip()
        if price_inr_match:
            parsed_amazonoutput["price_inr"] = price_inr_match.group(1).replace(",", "")
        if price_usd_match:
            parsed_amazonoutput["price_usd"] = price_usd_match.group(1).replace(",", "")
        if rating_match:
            parsed_amazonoutput["rating"] = rating_match.group(1)
        if reviews_match:
            parsed_amazonoutput["reviews"] = reviews_match.group(1)
        if delivery_match:
            parsed_amazonoutput["delivery_days"] = delivery_match.group(1)

        status.results.append(
            {
                "amazonoutput": amazon_output,
                "parsed_amazonoutput": parsed_amazonoutput,
            }
        )
    google_ok = any(item.label == "google_home" for item in status.evidence)
    fiverr_task_ok = any(item.label == "fiverr_search_task" for item in status.evidence)
    amazon_output = payload.get("amazonoutput")
    log_smoketest("Google/browser preflight", google_ok, f"captured pages: {len(status.evidence)}")
    log_smoketest("Fiverr signed-in/task capture", fiverr_task_ok, "task detail page captured" if fiverr_task_ok else "no task detail page captured")
    amazon_output_ok = bool(amazon_output and amazon_output.get("text") and amazon_output.get("html_path") and amazon_output.get("screenshot_path"))
    log_smoketest(
        "Amazon subtask scrape output",
        amazon_output_ok,
        amazon_output.get("html_path", "missing amazonoutput") if amazon_output else "missing amazonoutput",
    )
    if not amazon_output_ok and debug_log:
        status.notes.append(" | ".join(debug_log[:12]))
        log_warn(f"Amazon smoketest debug: {' | '.join(debug_log[:12])}")
    if payload.get("signed_in"):
        log_smoketest("Fiverr signed-in detection", True, "signed-in session detected")
    else:
        log_smoketest("Fiverr signed-in detection", False, "login markers detected or session unknown")
    status.notes.append(f"captured pages: {len(status.evidence)}")
    return status


def build_fiverr_search_script(query: str, max_results: int = 5) -> str:
    return textwrap.dedent(
        f"""
        import json
        import os
        import urllib.parse
        import urllib.request
        from pathlib import Path

        from playwright.sync_api import sync_playwright

        OUTPUT_DIR = Path(os.environ["SCRAPER_OUTPUT_DIR"])
        HTML_DIR = Path(os.environ["SCRAPER_HTML_DIR"])
        SCREENSHOT_DIR = Path(os.environ["SCRAPER_SCREENSHOT_DIR"])
        SEARCH_QUERY = {query!r}
        MAX_RESULTS = {max_results}

        def get_ws_url() -> str:
            with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
                return json.loads(response.read())["webSocketDebuggerUrl"]

        def wait_for_human_check(page):
            while True:
                text = page.inner_text("body").lower()
                if "it needs a human touch" not in text and "press & hold" not in text:
                    return
                page.wait_for_timeout(5000)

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
                page.wait_for_timeout(1000)
                results_html_path = HTML_DIR / "search_results.html"
                results_png_path = SCREENSHOT_DIR / "search_results.png"
                capture(results_html_path, page.content())
                page.screenshot(path=str(results_png_path), full_page=True)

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
                    for index in range(min(count, 80)):
                        href = locator.nth(index).get_attribute("href")
                        title = locator.nth(index).inner_text().strip()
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
                            links.append({{"href": href, "title": title}})
                        if len(links) >= MAX_RESULTS:
                            break
                    if len(links) >= MAX_RESULTS:
                        break

                detail_paths = []
                screenshot_paths = [str(results_png_path)]
                collected = []
                for index, item in enumerate(links[:MAX_RESULTS], 1):
                    page.goto(item["href"], wait_until="domcontentloaded", timeout=45000)
                    wait_for_human_check(page)
                    page.wait_for_timeout(1000)
                    html_path = HTML_DIR / f"detail_{{index}}.html"
                    png_path = SCREENSHOT_DIR / f"detail_{{index}}.png"
                    capture(html_path, page.content())
                    page.screenshot(path=str(png_path), full_page=True)
                    detail_text = page.inner_text("body")[:6000]
                    detail_paths.append(str(html_path))
                    screenshot_paths.append(str(png_path))
                    collected.append({
                        "title": item["title"],
                        "url": page.url,
                        "text": detail_text,
                        "html_path": str(html_path),
                        "screenshot_path": str(png_path),
                    })
                    page.go_back(wait_until="domcontentloaded", timeout=10000)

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
        """
    ).strip() + "\n"


def execute_fiverr_browser_search(query: str, max_results: int = 5) -> BrowserActionResult:
    run_root = Path("logs") / "browser_actions"
    run_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run_dir = run_root / f"{re.sub(r'[^a-zA-Z0-9]+', '_', query).strip('_').lower()[:30]}__{stamp}"
    scripts_dir = run_dir / "scripts"
    html_dir = run_dir / "html"
    screenshots_dir = run_dir / "screenshots"
    outputs_dir = run_dir / "outputs"
    for path in [scripts_dir, html_dir, screenshots_dir, outputs_dir]:
        path.mkdir(parents=True, exist_ok=True)

    script_path = scripts_dir / "browser_search.py"
    script_path.write_text(build_fiverr_search_script(query, max_results=max_results), encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "SCRAPER_OUTPUT_DIR": str(outputs_dir),
            "SCRAPER_HTML_DIR": str(html_dir),
            "SCRAPER_SCREENSHOT_DIR": str(screenshots_dir),
        }
    )
    completed = subprocess.run(
        [sys.executable, str(script_path)],
        capture_output=True,
        text=True,
        cwd=str(Path.cwd()),
        env=env,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or f"browser action exit code {completed.returncode}")

    payload_path = outputs_dir / "browser_action.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))

    parsed_sellers = []
    for result in payload.get("results", [])[:3]:
        text = result.get("text", "")
        name_match = re.search(r"seller[:\s]*([A-Za-z\s]+?)(?=\s\d+\.\d+|$)", text, re.I)
        price_match = re.search(r"From\s*USD\s*([\d.]+)", text) or re.search(r"\$([\d.]+)", text)
        rating_match = re.search(r"(\d+\.\d+)\s*(star|rating)", text, re.I)
        reviews_match = re.search(r"(\d+(?:k|\+)?)\s*(review|order)", text, re.I)
        delivery_match = re.search(r"(\d+)\s*(day|delivery)", text, re.I)
        scope_match = re.findall(r"(passive|automation|monetization|low-maintenance|hands-off)", text.lower())
        parsed_sellers.append(
            {
                "name": name_match.group(1).strip() if name_match else "Unknown Seller",
                "price_usd": float(price_match.group(1)) if price_match else 0.0,
                "price_inr": round(float(price_match.group(1)) * 83, 0) if price_match else 0,
                "rating": float(rating_match.group(1)) if rating_match else 0.0,
                "reviews": reviews_match.group(1) if reviews_match else "0",
                "delivery_days": int(delivery_match.group(1)) if delivery_match else 7,
                "scope_keywords": scope_match[:3],
            }
        )

    return BrowserActionResult(
        query=payload["query"],
        results_count=payload["results_count"],
        results_path=payload["results_path"],
        detail_paths=payload.get("detail_paths", []),
        screenshot_paths=payload.get("screenshot_paths", []),
        parsed_sellers=parsed_sellers,
    )


def call_llm(label: str, system_prompt: str, user_prompt: str, show_stream: bool = False) -> str:
    global call_counter
    call_counter += 1
    call_id = f"#{call_counter}"

    combined = f"{system_prompt}\n\n{user_prompt}"
    cache_key = hash(combined)
    if cache_key in llm_cache:
        log_info(f"Cached hit for {label}")
        return llm_cache[cache_key]
    if len(llm_cache) >= 10:
        oldest_key = next(iter(llm_cache))
        llm_cache.pop(oldest_key)

    log_section(f"LLM CALL {call_id} - {label}", char="#")
    log_info(f"Model     : {MODEL}")
    log_info("Stream    : True (always)")
    log_info(f"Chars in  : {len(combined)}")
    if len(combined) > 2000:
        log_info(f"Prompt truncated for log: {combined[:1000]}...")
    else:
        log_prompt(f"CALL {call_id} - {label}", combined)

    start = time.time()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": combined}],
        stream=True,
    )

    result = ""
    token_count = 0
    if show_stream:
        _write(f"\n  [STREAM] LIVE OUTPUT [{label}]:")
        _write("  " + "-" * 60)
        print("  ", end="")
        if _log_file:
            _log_file.write("  ")

    for chunk in response:
        delta = chunk.choices[0].delta.content or ""
        if show_stream:
            print(delta, end="", flush=True)
            if _log_file:
                _log_file.write(delta)
                _log_file.flush()
        result += delta
        token_count += 1

    if show_stream:
        print()
        if _log_file:
            _log_file.write("\n")
        _write("  " + "-" * 60)

    elapsed = time.time() - start
    log_info(f"Time taken: {elapsed:.2f}s")
    log_info(f"Chunks    : {token_count}")
    log_info(f"Chars out : {len(result)}")
    log_response(f"CALL {call_id} - {label}", result[:1500] + "..." if len(result) > 1500 else result)

    llm_cache[cache_key] = result
    return result


def run_model_smoketest() -> str:
    return call_llm(
        label="SMOKETEST MODEL QUERY",
        system_prompt="You are a concise factual assistant.",
        user_prompt=SMOKETEST_MODEL_QUERY,
        show_stream=False,
    ).strip()


def smoketestall() -> dict:
    reset_smoketests()
    log_section("SMOKETESTALL", char="=")
    results = {
        "model_response": "",
        "all_passed": True,
        "smoke_status": None,
    }

    try:
        model_response = run_model_smoketest()
        passed = bool(model_response)
        log_smoketest("AI endpoint response", passed, model_response[:200])
        results["model_response"] = model_response
        results["all_passed"] = results["all_passed"] and passed
    except Exception as exc:
        log_smoketest("AI endpoint response", False, str(exc))
        raise

    try:
        raw = call_llm(
            label="SMOKETEST JSON CONTRACT",
            system_prompt=(
                "Return ONLY valid JSON with keys thinking, output, spawn, done. "
                "spawn must be an empty list and done must be true."
            ),
            user_prompt="Confirm the JSON contract is respected.",
            show_stream=False,
        )
        parsed = json.loads(raw.strip())
        passed = isinstance(parsed, dict) and isinstance(parsed.get("spawn", []), list)
        log_smoketest("JSON contract response", passed, str(parsed)[:200])
        results["all_passed"] = results["all_passed"] and passed
    except Exception as exc:
        log_smoketest("JSON contract response", False, str(exc))
        raise

    smoke_status = run_preflight_browser_checks(SMOKETEST_FIVERR_QUERY)
    results["smoke_status"] = smoke_status
    if not smoke_status.evidence:
        results["all_passed"] = False

    log_section("SMOKETESTALL RESULTS", char="=")
    return results


class Agent:
    def __init__(self, role: str, goal: str, tools: list = None, depth: int = 0):
        self.role = role
        self.goal = goal
        self.tools = tools or []
        self.depth = depth

    def system_prompt(self) -> str:
        tools_str = ", ".join(self.tools) if self.tools else "none"
        return textwrap.dedent(
            f"""
            You are a {self.role}.
            Your goal: {self.goal}
            Available tools (conceptual): {tools_str}

            You MUST respond in this exact JSON format:
            {{
              "thinking": "your step-by-step reasoning here",
              "output": "your result or findings in detail",
              "browser_actions": [
                {{"action": "fiverr_search", "query": "affiliate website", "max_results": 5}}
              ],
              "spawn": [
                {{"role": "Agent Role", "goal": "specific goal for this agent", "tools": ["tool1"]}}
              ],
              "done": true
            }}

            Rules:
            - Use browser_actions when you need real Fiverr scraping from the already-open remote browser.
            - If seller-level evidence is missing, prefer browser_actions over spawning new evidence collectors.
            - Respond ONLY with JSON. No extra text.
            """
        ).strip()

    def run(self, context: str) -> dict:
        indent = "  " * self.depth
        log_section(f"{indent}AGENT: {self.role}  [depth={self.depth}]")
        log_info(f"Role  : {self.role}")
        log_info(f"Goal  : {self.goal}")
        log_info(f"Tools : {self.tools}")
        log_info(f"Depth : {self.depth}")

        user_prompt = f"Context so far:\n{context}\n\nNow execute your goal: {self.goal}"
        raw = call_llm(
            label=f"{self.role} @ depth {self.depth}",
            system_prompt=self.system_prompt(),
            user_prompt=user_prompt,
            show_stream=False,
        )

        log_info(f"Parsing JSON response from {self.role}...")
        log_info(f"Raw response length: {len(raw)} chars")

        result = None
        try:
            result = json.loads(raw.strip())
            log_success("JSON parsed directly")
        except json.JSONDecodeError:
            pass

        if not isinstance(result, dict):
            try:
                match = re.search(r"\{[\s\S]*\}", raw)
                if match:
                    result = json.loads(match.group())
                    log_success("JSON extracted via regex and parsed")
            except json.JSONDecodeError as exc:
                log_warn(f"Regex JSON parse failed: {exc}")

        if not isinstance(result, dict):
            try:
                cleaned = re.sub(r"```(?:json)?", "", raw).strip().strip("`")
                result = json.loads(cleaned)
                log_success("JSON parsed after stripping markdown fences")
            except json.JSONDecodeError as exc:
                log_warn(f"Markdown-stripped parse failed: {exc}")

        if not isinstance(result, dict):
            log_warn("All JSON parse attempts failed. Using raw output as fallback.")
            result = {
                "thinking": "JSON parse failed - raw response used",
                "output": str(raw),
                "browser_actions": [],
                "spawn": [],
                "done": True,
            }

        result.setdefault("thinking", "")
        result.setdefault("output", "")
        result.setdefault("browser_actions", [])
        result.setdefault("spawn", [])
        result.setdefault("done", True)
        if not isinstance(result["browser_actions"], list):
            result["browser_actions"] = []
        if not isinstance(result["spawn"], list):
            result["spawn"] = []
        if not isinstance(result["output"], str):
            result["output"] = str(result["output"])

        _write(f"\n  [PARSED] RESULT for [{self.role}]:")
        _write(f"     thinking : {str(result.get('thinking', ''))[:300]}")
        _write(f"     output   : {str(result.get('output', ''))[:300]}")
        _write(f"     done     : {result.get('done')}")
        _write(f"     browser_actions: {len(result.get('browser_actions', []))} action(s)")
        _write(f"     spawn    : {len(result.get('spawn', []))} agent(s)")

        if result.get("spawn"):
            log_spawn(result["spawn"])
        return result


class Orchestrator:
    def __init__(self):
        self.all_outputs = []
        self.total_agents = 0
        self.agent_log = []
        self.start_time = None
        self.smoke_status = None
        self.tool_cache = set()

    def build_context(self) -> str:
        if not self.all_outputs:
            return "No prior context."
        relevant_outputs = []
        for output in self.all_outputs[-3:]:
            relevant_outputs.append(f"[{output['role']} @ depth {output['depth']}]: {output['output'][:600]}...")
        context = "\n\n".join(relevant_outputs)
        context = context[:2000] + "..." if len(context) > 2000 else context
        log_info(f"Context built from last 3 outputs, {len(context)} chars")
        return context

    def run_agent(self, role: str, goal: str, tools: list, depth: int):
        if depth > MAX_DEPTH:
            log_warn(f"Max depth {MAX_DEPTH} reached for [{role}]. Skipping.")
            return
        if self.total_agents >= MAX_AGENTS:
            log_warn(f"Max agent cap {MAX_AGENTS} reached. Skipping [{role}].")
            return

        self.total_agents += 1
        agent_num = self.total_agents
        log_info(f"Instantiating agent #{agent_num}: [{role}] at depth {depth}")

        agent = Agent(role=role, goal=goal, tools=tools, depth=depth)
        self.agent_log.append({"num": agent_num, "role": role, "goal": goal, "depth": depth})
        result = agent.run(self.build_context())

        browser_actions = []
        if not validate_cdp_connection():
            log_warn("CDP lost mid-run; skipping browser actions")
        else:
            browser_actions = result.get("browser_actions", [])

        if browser_actions:
            unique_actions = []
            for action in browser_actions:
                if action.get("action") != "fiverr_search":
                    continue
                query = action.get("query", "").strip()
                if not query:
                    continue
                cache_key = ("fiverr_search", query.lower())
                if cache_key in self.tool_cache:
                    log_info(f"Deduped action for query: {query}")
                    continue
                self.tool_cache.add(cache_key)
                unique_actions.append(action)

            def run_single_search(action):
                query = action.get("query", "").strip()
                max_results = int(action.get("max_results", 5) or 5)
                log_info(f"[Parallel] fiverr_search: {query} (max {max_results})")
                try:
                    return execute_fiverr_browser_search(query, max_results=max_results)
                except Exception as exc:
                    log_warn(f"[Parallel fail] {query}: {exc}")
                    return None

            total_actions = len(unique_actions)
            success_count = 0
            fail_count = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
                futures = [executor.submit(run_single_search, action) for action in unique_actions]
                for future in concurrent.futures.as_completed(futures):
                    browser_result = future.result()
                    if browser_result:
                        success_count += 1
                        parsed_summary = ""
                        if browser_result.parsed_sellers:
                            parsed_summary = "\nParsed Top Sellers:\n" + "\n".join(
                                [
                                    f"- {seller['name']}: INR {seller['price_inr']}, {seller['rating']}/5 ({seller['reviews']} reviews), {seller['delivery_days']} days"
                                    for seller in browser_result.parsed_sellers[:3]
                                ]
                            )
                        browser_summary = (
                            f"Executed search for '{browser_result.query}': {browser_result.results_count} results\n"
                            f"HTML: {browser_result.results_path} | Details: {browser_result.detail_paths}\n"
                            f"Screenshots: {browser_result.screenshot_paths}{parsed_summary}"
                        )
                        self.all_outputs.append(
                            {
                                "role": f"BROWSER ACTION {browser_result.query}",
                                "output": browser_summary,
                                "depth": depth,
                            }
                        )
                        log_success(f"[Parallel success] {browser_result.query}")
                    else:
                        fail_count += 1
                        time.sleep(min(8, 2 ** fail_count))

            log_browser_summary(total_actions, success_count, fail_count)

        self.all_outputs.append({"role": role, "output": result.get("output", ""), "depth": depth})
        log_success(f"Agent #{agent_num} [{role}] completed. Output stored.")

        spawns = result.get("spawn", [])
        if spawns:
            log_info(f"Agent [{role}] requested {len(spawns)} child agent(s). Processing...")
            for index, spawn_config in enumerate(spawns, 1):
                log_info(f"Processing spawn {index}/{len(spawns)}: [{spawn_config.get('role')}]")
                self.run_agent(
                    role=spawn_config.get("role", "Worker Agent"),
                    goal=spawn_config.get("goal", ""),
                    tools=spawn_config.get("tools", []),
                    depth=depth + 1,
                )
        else:
            log_info(f"Agent [{role}] did not spawn any children.")

    def kickoff(self, goal: str) -> str:
        self.start_time = time.time()
        init_log(goal)

        log_section("ORCHESTRATOR STARTED", char="=", width=70)
        log_info(f"Goal      : {goal}")
        log_info(f"Max Depth : {MAX_DEPTH}")
        log_info(f"Max Agents: {MAX_AGENTS}")
        log_info(f"Model     : {MODEL}")
        log_info(f"Started   : {ts()}")

        smoke_results = smoketestall()
        self.smoke_status = smoke_results.get("smoke_status")
        log_info(f"Smoketest model response: {smoke_results.get('model_response', '')[:120]}")

        if self.smoke_status and self.smoke_status.evidence:
            for item in self.smoke_status.evidence[:5]:
                self.all_outputs.append(
                    {
                        "role": f"SMOKETEST {item.label}",
                        "output": (
                            f"URL: {item.url}\n"
                            f"Title: {item.title}\n"
                            f"HTML: {item.html_path}\n"
                            f"Screenshot: {item.screenshot_path}\n"
                            f"Notes: {item.notes}\n"
                            f"Text: {item.text[:1500]}"
                        ),
                        "depth": -1,
                    }
                )

        if self.smoke_status and self.smoke_status.results:
            for result in self.smoke_status.results:
                amazon_output = result.get("amazonoutput")
                parsed_amazonoutput = result.get("parsed_amazonoutput", {})
                if not amazon_output:
                    continue
                self.all_outputs.append(
                    {
                        "role": "AMAZONOUTPUT",
                        "output": (
                            f"URL: {amazon_output.get('url', '')}\n"
                            f"Title: {amazon_output.get('title', '')}\n"
                            f"Seller: {parsed_amazonoutput.get('seller_name', '')}\n"
                            f"Price INR: {parsed_amazonoutput.get('price_inr', '')}\n"
                            f"Price USD: {parsed_amazonoutput.get('price_usd', '')}\n"
                            f"Rating: {parsed_amazonoutput.get('rating', '')}\n"
                            f"Reviews: {parsed_amazonoutput.get('reviews', '')}\n"
                            f"Delivery Days: {parsed_amazonoutput.get('delivery_days', '')}\n"
                            f"HTML: {amazon_output.get('html_path', '')}\n"
                            f"Screenshot: {amazon_output.get('screenshot_path', '')}\n"
                            f"Notes: {amazon_output.get('notes', '')}\n"
                            f"Text: {amazon_output.get('text', '')[:1500]}"
                        ),
                        "depth": -1,
                    }
                )
                log_info("AMAZONOUTPUT added to orchestration context")

        self.run_agent(
            role="Planner",
            goal=(
                "Smoketestall has run. Use the smoke-test evidence first, including Google/Fiverr captures if available. "
                f"Break down this goal into sub-tasks and spawn the right agents: {goal}"
            ),
            tools=["task_decomposition", "agent_spawning"],
            depth=0,
        )

        all_actions_summary = "\n".join(
            [
                f"- {output['role']}: {output['output'][:200]}..."
                for output in self.all_outputs
                if "BROWSER ACTION" in output["role"]
            ]
        )
        enhanced_prompt = (
            f"Original Goal: {goal}\n\nAll Agent Outputs:\n{self.build_context()}\n\n"
            f"All Captured Browser Actions:\n{all_actions_summary}\n\n"
            "Write a clean, complete final result. Address all evidence explicitly."
        )

        log_section("FINAL SYNTHESIS", char="#")
        log_info("All agents done. Running final synthesizer...")
        final = call_llm(
            label="FINAL SYNTHESIZER",
            system_prompt="You are a final report synthesizer. Combine all agent outputs into a clean, structured, detailed final answer.",
            user_prompt=enhanced_prompt,
            show_stream=True,
        )

        elapsed = time.time() - self.start_time
        log_success(f"Orchestration complete in {elapsed:.2f}s")
        close_log()
        return final

    def summary(self):
        log_section("FULL ORCHESTRATION SUMMARY", char="=")
        log_info(f"Total agents spawned : {self.total_agents}")
        log_info(f"Total LLM calls made : {call_counter}")
        _write("\n  Agent Tree:")
        for entry in self.agent_log:
            indent = "    " * entry["depth"]
            _write(f"  {indent}[#{entry['num']}] {entry['role']}")
            _write(f"  {indent}      Goal: {entry['goal'][:80]}")
        log_divider("=")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
    else:
        task = '''

You are using a Fiverr browser-scraping workflow with live evidence capture already enabled.

Task:
I have a total budget of INR 50,000. Use Fiverr scraping as evidence to find the best freelancer or freelancer combination who can build a low-vigilance online income asset for me.

My goals:
- Must fit within a total setup budget of INR 50,000
- Must be designed to earn in USD
- Must require as little ongoing vigilance as possible
- Must prioritize fastest realistic ROI
- Must prioritize higher realistic ROI
- Even small USD earnings matter for me because I am in India
- Prefer ideas less saturated or less efficiently exploited by foreign competitors
- Do not recommend high-maintenance models unless the evidence strongly proves they are superior

Critical instructions:
- Use browser_actions for Fiverr evidence collection instead of generic spawning whenever seller-level evidence is missing
- Scrape actual Fiverr search results and task pages as evidence
- Capture and use seller-level details:
  - seller name
  - gig title
  - price
  - rating
  - review count
  - delivery time
  - service scope
  - any automation/passive-income/monetization wording
  - screenshot paths
  - HTML evidence paths
- Prefer exact evidence over assumptions
- Do not claim a project is passive if it still requires customer support, inventory handling, daily ads, frequent content production, or constant optimization
- Separate "fastest first sale" from "fastest realistic ROI"
- Separate "seller marketing claims" from your own analysis

What I want as the final outcome:
1. A shortlist of the best Fiverr seller options or seller combinations
2. The exact project type each one would build
3. Why that project fits my low-vigilance USD-income goal
4. Estimated ROI speed
5. Estimated maintenance burden
6. Budget allocation under INR 50,000
7. Risks and hidden costs
8. Final recommendation of the single best choice

Target project types to test first on Fiverr:
- Amazon KDP publishing setup
- Etsy digital products store setup
- Etsy or Shopify print-on-demand setup
- Affiliate niche website with monetization setup
- Faceless YouTube automation
- Shopify dropshipping automation

Reject or downgrade if evidence suggests:
- high vigilance
- ad-heavy model
- inventory complexity
- customer support burden
- weak path to USD earnings
- unrealistic ROI claims

If seller-level evidence is still missing, collect it first using browser_actions before making the recommendation.

This should be a no-excuse conclusion of the task - You should at the end give urls of the freelancer who you think best and for what work.
'''

    orchestrator = Orchestrator()
    orchestrator.kickoff(task)
    orchestrator.summary()