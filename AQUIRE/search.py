"""
Dynamic Recursive Agent Orchestrator v3
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Wired to a BYOK AI Credits API (OpenAI-compatible @ localhost:8669)
Chrome CDP integration — uses the user's real logged-in Chrome sessions
Heavy logging — every prompt, response, tool call, screenshot, and scraped page

PRE-REQUISITES:
  pip install openai playwright
  playwright install chromium

HOW TO START CHROME WITH CDP (run once before this script):
  1. Kill all Chrome:
      taskkill /F /IM chrome.exe /T

  2. Launch Chrome with remote debugging (one line):
      "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome-debug" --no-first-run --no-default-browser-check

  3. In the Chrome window that opens, manually log into any sites you need.

  4. Verify CDP is live:
      http://localhost:9222/json/version

  5. Run this script:
      python AQUIRE/search.py "your task here"

ARCHITECTURE:
  Your Chrome (logged in) --CDP--> browser-backed scraping tools
                                    |
                                    v
                             rendered text + screenshots
                                    |
                                    v
                               agent context + RAG
                                    |
                                    v
                             LLM reasoning -> spawn -> synthesize
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import json
import os
import re
import sys
import time
import base64
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime
from openai import OpenAI

# ─── CONFIG ───────────────────────────────────────────────────────────────────

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)

MODEL          = "oca/grok4"
MAX_DEPTH      = 4
MAX_AGENTS     = 20
CHROME_CDP     = "http://localhost:9222"   # Chrome remote debugging endpoint

call_counter   = 0    # global LLM call tracker
_chrome_ws_url = None  # cached browser websocket URL

# ─── LOG FILE SETUP ───────────────────────────────────────────────────────────

_log_file = None


def ensure_screenshot_dir() -> str:
    path = os.path.join("logs", "screenshots")
    os.makedirs(path, exist_ok=True)
    return path


def _slugify(value: str, limit: int = 60) -> str:
    return re.sub(r'[^a-zA-Z0-9]+', '_', value).strip('_').lower()[:limit] or "page"


def _save_screenshot(page, label: str, full_page: bool = True) -> str:
    folder = ensure_screenshot_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"{_slugify(label)}__{timestamp}.png"
    path = os.path.join(folder, filename)
    page.screenshot(path=path, full_page=full_page)
    log_info(f"Screenshot saved: {path}")
    return path


def _file_to_data_url(path: str) -> str:
    with open(path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _extract_screenshot_paths(text: str) -> list:
    if not text:
        return []
    paths = re.findall(r'logs[\\/]screenshots[\\/][^\s"\]]+\.png', text, flags=re.IGNORECASE)
    seen = []
    for path in paths:
        normalized = path.replace("/", os.sep).replace("\\", os.sep)
        if normalized not in seen and os.path.exists(normalized):
            seen.append(normalized)
    return seen


def _build_message_content(text: str, image_paths: list | None = None) -> list:
    content = [{"type": "text", "text": text}]
    for image_path in image_paths or []:
        try:
            data_url = _file_to_data_url(image_path)
        except OSError as exc:
            log_warn(f"Could not read screenshot {image_path}: {exc}")
            continue
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": data_url
                }
            }
        )
    return content

def init_log(task: str) -> str:
    global _log_file
    slug      = re.sub(r'[^a-zA-Z0-9]+', '_', task).strip('_').lower()[:50]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename  = f"{slug}__{timestamp}.log"
    os.makedirs("logs", exist_ok=True)
    filepath  = os.path.join("logs", filename)
    _log_file = open(filepath, "w", encoding="utf-8", buffering=1)
    _log_file.write(f"{'='*70}\n")
    _log_file.write(f"  AGENT ORCHESTRATOR LOG v3 - Chrome CDP Edition\n")
    _log_file.write(f"  Task    : {task}\n")
    _log_file.write(f"  Started : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    _log_file.write(f"  Log     : {filepath}\n")
    _log_file.write(f"{'='*70}\n\n")
    print(f"\nLogging to: {filepath}\n")
    return filepath

def _write(text: str):
    print(text)
    if _log_file:
        _log_file.write(text + "\n")

def close_log():
    global _log_file
    if _log_file:
        _log_file.write(f"\n{'='*70}\n")
        _log_file.write(f"  LOG CLOSED : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        _log_file.write(f"{'='*70}\n")
        _log_file.close()
        _log_file = None

# ─── LOGGING HELPERS ──────────────────────────────────────────────────────────

def ts():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]

def log_divider(char="─", width=70):
    _write(char * width)

def log_section(title: str, char="=", width=70):
    _write(f"\n{char * width}")
    _write(f"  {title}")
    _write(f"{char * width}")

def log_prompt(label: str, text: str):
    log_divider(".")
    _write(f">> PROMPT [{label}]  @ {ts()}")
    log_divider(".")
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    log_divider(".")

def log_response(label: str, text: str):
    log_divider(".")
    _write(f"<< RESPONSE [{label}]  @ {ts()}")
    log_divider(".")
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    log_divider(".")

def log_info(msg: str):
    _write(f"  [INFO]  [{ts()}] {msg}")

def log_warn(msg: str):
    _write(f"  [WARN]  [{ts()}] {msg}")

def log_success(msg: str):
    _write(f"  [OK]    [{ts()}] {msg}")

def log_tool(tool: str, args: dict, result_preview: str):
    _write(f"\n  [TOOL]  [{ts()}] EXECUTING: {tool}")
    _write(f"          Args   : {json.dumps(args)[:200]}")
    _write(f"          Result : {result_preview[:300]}")

def log_spawn(agents: list):
    _write(f"\n  [SPAWN] [{ts()}] SPAWNING {len(agents)} NEW AGENT(S):")
    for a in agents:
        _write(f"       -> Role : {a.get('role')}")
        _write(f"          Goal : {a.get('goal')}")
        _write(f"          Tools: {a.get('tools', [])}")


# =============================================================================
# CHROME CDP LAYER
# Connects to your real running Chrome via DevTools Protocol.
# Uses existing logged-in sessions. Opens new tab per fetch, closes when done.
# =============================================================================

def _get_chrome_ws() -> str:
    """Get browser-level WebSocket URL from Chrome CDP. Cached after first call."""
    global _chrome_ws_url
    if _chrome_ws_url:
        return _chrome_ws_url
    try:
        with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=5) as r:
            data = json.loads(r.read())
        _chrome_ws_url = data["webSocketDebuggerUrl"]
        log_success(f"Chrome CDP connected: {_chrome_ws_url}")
        return _chrome_ws_url
    except Exception as e:
        raise RuntimeError(
            f"Cannot connect to Chrome CDP at {CHROME_CDP}. "
            f"Make sure Chrome is running with --remote-debugging-port=9222. "
            f"Error: {e}"
        )


def _clean_page_text(raw: str) -> str:
    """Clean extracted page text for LLM consumption."""
    text = re.sub(r'\s+', ' ', raw)
    text = text.strip()
    return text


def _dismiss_common_overlays(page):
    overlay_labels = [
        "Not now",
        "No thanks",
        "Close",
        "Got it",
        "Maybe later",
        "Dismiss",
        "Skip",
    ]
    for label in overlay_labels:
        try:
            locator = page.get_by_role("button", name=re.compile(label, re.IGNORECASE))
            if locator.count():
                locator.first.click(timeout=1000)
                page.wait_for_timeout(500)
                log_info(f"Dismissed overlay button: {label}")
                return
        except Exception:
            continue


def _click_first_visible(page, selectors: list, timeout: int = 1500) -> bool:
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if locator.count() and locator.first.is_visible():
                locator.first.click(timeout=timeout)
                page.wait_for_timeout(800)
                log_info(f"Clicked selector: {selector}")
                return True
        except Exception:
            continue
    return False


def _fill_first_visible(page, selectors: list, value: str, timeout: int = 1500) -> bool:
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if locator.count() and locator.first.is_visible():
                locator.first.fill(value, timeout=timeout)
                page.wait_for_timeout(500)
                log_info(f"Filled selector: {selector} -> {value}")
                return True
        except Exception:
            continue
    return False


def _wait_for_listing_signal(page, timeout_ms: int = 12000) -> bool:
    signals = [
        "a[href*='/marketplace/']",
        "a[href*='/listing/']",
        "a[href*='/acquisition/']",
        "[data-testid*='listing']",
        "article",
        "main a",
    ]
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        for selector in signals:
            try:
                if page.locator(selector).count():
                    log_info(f"Listing signal found: {selector}")
                    return True
            except Exception:
                continue
        page.wait_for_timeout(500)
    return False


def _extract_listing_candidates(page, limit: int = 12) -> list:
    script = f"""
    () => {{
        const anchors = Array.from(document.querySelectorAll('a[href]'));
        const out = [];
        const seen = new Set();
        for (const anchor of anchors) {{
            const href = anchor.href || '';
            if (!href.includes('acquire.com')) continue;
            if (!/listing|marketplace|acquisition|deal/i.test(href)) continue;
            const text = (anchor.innerText || anchor.textContent || '').replace(/\s+/g, ' ').trim();
            if (!text || text.length < 8) continue;
            if (seen.has(href)) continue;
            seen.add(href);
            out.push({{ url: href, text }});
            if (out.length >= {limit}) break;
        }}
        return out;
    }}
    """
    try:
        listings = page.evaluate(script)
    except Exception as exc:
        log_warn(f"Listing extraction script failed: {exc}")
        return []
    if listings:
        log_info(f"Extracted {len(listings)} listing candidate(s)")
    return listings or []


def _extract_listing_links_from_text(text: str, limit: int = 12) -> list:
    if not text:
        return []
    pattern = r'https://app\.acquire\.com/startup/[^\s"\]]+'
    matches = re.findall(pattern, text)
    seen = []
    for match in matches:
        if match not in seen:
            seen.append(match)
        if len(seen) >= limit:
            break
    return seen


def _normalize_tool_payload(result: str) -> dict:
    try:
        parsed = json.loads(result)
    except Exception:
        return {"raw_text": result}
    if isinstance(parsed, dict):
        return parsed
    return {"raw_text": str(parsed)}


def _navigate_acquire_browse(page, min_price_usd: float, max_price_usd: float) -> dict:
    page.goto("https://app.acquire.com/browse", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(5000)
    _dismiss_common_overlays(page)

    healing_log = []

    for tab_name in ["All listings", "Browse"]:
        try:
            tab = page.get_by_role("link", name=re.compile(tab_name, re.IGNORECASE))
            if tab.count():
                tab.first.click(timeout=2000)
                page.wait_for_timeout(2000)
                healing_log.append(f"tab:{tab_name}")
                break
        except Exception:
            continue

    min_filled = _fill_first_visible(
        page,
        [
            "input[name*='min']",
            "input[placeholder*='Min']",
            "input[inputmode='numeric']",
            "[aria-label*='Min'] input",
            "input[type='number']",
        ],
        str(int(min_price_usd))
    )
    if min_filled:
        healing_log.append("min-filled")

    max_filled = _fill_first_visible(
        page,
        [
            "input[name*='max']",
            "input[placeholder*='Max']",
            "[aria-label*='Max'] input",
            "input[type='number'] >> nth=1",
        ],
        str(int(max_price_usd))
    )
    if max_filled:
        healing_log.append("max-filled")

    if _click_first_visible(
        page,
        [
            "button:has-text('Apply')",
            "button:has-text('Update')",
            "button:has-text('Search')",
            "button:has-text('Done')",
            "button[type='submit']",
        ]
    ):
        healing_log.append("filters-applied")

    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:
        pass

    if not _wait_for_listing_signal(page, timeout_ms=12000):
        healing_log.append("listing-signal-missed")
        try:
            page.goto("https://app.acquire.com/browse/all-listings", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(4000)
            _dismiss_common_overlays(page)
            healing_log.append("fallback-all-listings-url")
        except Exception as exc:
            healing_log.append(f"fallback-failed:{exc}")

    return {
        "healing_log": healing_log,
        "listings": _extract_listing_candidates(page),
    }


def tool_chrome_fetch(
    url: str,
    wait_for: str = "domcontentloaded",
    extra_wait_ms: int = 3000,
    scroll_times: int = 3,
    max_chars: int = 12000,
    take_screenshots: bool = True,
    screenshot_label: str = "page"
) -> str:
    """
    Fetch any URL using your real Chrome with all logged-in sessions.
    Opens a NEW TAB, navigates, scrolls, extracts text, closes tab.
    Your existing tabs and sessions are completely untouched.

    Args:
        url           : URL to fetch
        wait_for      : 'domcontentloaded' | 'networkidle' | 'load'
                        use 'networkidle' for JS-heavy SPAs like Acquire
        extra_wait_ms : extra ms after page load for lazy JS rendering
        scroll_times  : scroll steps to trigger lazy-loaded content
        max_chars     : max characters to return
    """
    from playwright.sync_api import sync_playwright

    log_info(f"chrome_fetch: {url}")

    try:
        ws_url = _get_chrome_ws()
    except RuntimeError as e:
        return f"[CHROME_ERROR] {e}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(ws_url)
            context = browser.contexts[0]  # your real profile with all sessions
            page    = context.new_page()

            try:
                page.goto(url, wait_until=wait_for, timeout=30000)

                if extra_wait_ms:
                    page.wait_for_timeout(extra_wait_ms)

                _dismiss_common_overlays(page)

                screenshots = []
                if take_screenshots:
                    screenshots.append(_save_screenshot(page, f"{screenshot_label}_initial", full_page=True))

                # Scroll to trigger lazy-loaded content (critical for Acquire.com)
                for _ in range(scroll_times):
                    page.evaluate("window.scrollBy(0, window.innerHeight)")
                    page.wait_for_timeout(800)

                if take_screenshots:
                    screenshots.append(_save_screenshot(page, f"{screenshot_label}_scrolled", full_page=True))

                raw_text = page.inner_text("body")
                text     = _clean_page_text(raw_text)

                # Warn if login wall detected
                login_indicators = ["log in", "sign in", "join now", "create account"]
                if any(ind in text.lower()[:500] for ind in login_indicators):
                    log_warn(f"Login wall possibly detected at {url}")

                log_success(f"chrome_fetch OK: {len(text)} chars from {url}")
                payload = {
                    "url": url,
                    "final_url": page.url,
                    "text": text[:max_chars],
                    "screenshots": screenshots,
                }
                return json.dumps(payload, ensure_ascii=False)

            except Exception as e:
                return f"[CHROME_FETCH_ERROR] {url} — {e}"
            finally:
                page.close()  # always close the new tab

    except Exception as e:
        return f"[CHROME_CONNECT_ERROR] {e}"


def tool_chrome_fetch_listing(listing_url: str) -> str:
    """
    Fetch a specific Acquire.com listing page with longer wait.
    Listing pages are JS-heavy — uses networkidle + extra scroll.
    """
    return tool_chrome_fetch(
        url=listing_url,
        wait_for="networkidle",
        extra_wait_ms=5000,
        scroll_times=6,
        max_chars=16000,
        screenshot_label="listing_detail"
    )


def tool_extract_and_fetch_listing_details(source_result: str, max_listings: int = 5) -> str:
    """
    Parse a prior tool result, extract listing URLs, and fetch detail pages.
    This is intended to force a second-pass drill-down instead of stopping at category pages.
    """
    payload = _normalize_tool_payload(source_result)
    listing_candidates = payload.get("listing_candidates", []) or []
    urls = []

    for candidate in listing_candidates:
        if isinstance(candidate, dict):
            url = candidate.get("url", "")
            if url and url not in urls:
                urls.append(url)
        elif isinstance(candidate, str) and candidate not in urls:
            urls.append(candidate)

    if not urls:
        text_sources = [
            payload.get("text", ""),
            payload.get("raw_text", ""),
        ]
        for text in text_sources:
            for url in _extract_listing_links_from_text(text, limit=max_listings):
                if url not in urls:
                    urls.append(url)

    urls = urls[:max_listings]
    if not urls:
        return json.dumps(
            {
                "status": "no-listing-urls-found",
                "details": [],
            },
            ensure_ascii=False,
        )

    details = []
    for url in urls:
        fetched = tool_chrome_fetch_listing(url)
        details.append(
            {
                "url": url,
                "result": _normalize_tool_payload(fetched),
            }
        )

    return json.dumps(
        {
            "status": "ok",
            "listing_urls": urls,
            "details": details,
        },
        ensure_ascii=False,
    )


def tool_acquire_browse(
    min_price_usd: float = 0,
    max_price_usd: float = 6500,
    sort_by: str = "price"
) -> str:
    """
    Browse Acquire.com marketplace with YOUR logged-in Chrome session.
    Returns listing text including titles, prices, revenue, descriptions.
    Budget: 5 lakhs INR = approx $6,000 USD. Default max $6,500 with buffer.
    """
    from playwright.sync_api import sync_playwright

    log_info(
        f"Browsing Acquire.com via UI state: min=${min_price_usd:,.0f}, max=${max_price_usd:,.0f}, sort={sort_by}"
    )

    try:
        ws_url = _get_chrome_ws()
    except RuntimeError as e:
        return f"[CHROME_ERROR] {e}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(ws_url)
            context = browser.contexts[0]
            page = context.new_page()
            try:
                nav_result = _navigate_acquire_browse(page, min_price_usd=min_price_usd, max_price_usd=max_price_usd)

                screenshots = [
                    _save_screenshot(page, "acquire_browse_filtered_initial", full_page=True)
                ]

                for _ in range(8):
                    page.evaluate("window.scrollBy(0, window.innerHeight)")
                    page.wait_for_timeout(800)

                screenshots.append(_save_screenshot(page, "acquire_browse_filtered_scrolled", full_page=True))

                text = _clean_page_text(page.inner_text("body"))
                result = {
                    "url": "https://app.acquire.com/browse",
                    "final_url": page.url,
                    "sort_by": sort_by,
                    "min_price_usd": min_price_usd,
                    "max_price_usd": max_price_usd,
                    "healing_log": nav_result.get("healing_log", []),
                    "listing_candidates": nav_result.get("listings", []),
                    "text": text[:15000],
                    "screenshots": screenshots,
                }
                return json.dumps(result, ensure_ascii=False)
            except Exception as exc:
                return f"[ACQUIRE_BROWSE_ERROR] {exc}"
            finally:
                page.close()
    except Exception as exc:
        return f"[CHROME_CONNECT_ERROR] {exc}"


def tool_google_search(query: str, max_results: int = 8) -> str:
    """Search Google, return titles + URLs. Falls back to Chrome if blocked."""
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    encoded = urllib.parse.quote_plus(query)
    url     = f"https://www.google.com/search?q={encoded}&num={max_results}&hl=en"
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read().decode("utf-8", errors="replace")

        urls   = re.findall(r'/url\?q=(https?://[^&"]+)', html)
        urls   = [u for u in urls if "google.com" not in u and "youtube.com" not in u]
        urls   = list(dict.fromkeys(urls))[:max_results]

        titles = re.findall(r'<h3[^>]*>(.*?)</h3>', html, re.DOTALL)
        titles = [re.sub(r'<[^>]+>', '', t).strip() for t in titles if t.strip()][:max_results]

        lines = [f"Google Results for: {query}\n"]
        for i, (title, u) in enumerate(zip(titles, urls), 1):
            lines.append(f"{i}. {title}")
            lines.append(f"   {urllib.parse.unquote(u)}")

        if not urls:
            lines.append("No results extracted — trying Chrome...")
            return tool_chrome_fetch(url, max_chars=5000)

        return "\n".join(lines)
    except Exception as e:
        return f"[SEARCH_ERROR] {e}"


def tool_fetch_url(url: str, max_chars: int = 8000) -> str:
    """
    Fast public URL fetch via urllib (no browser, no auth needed).
    Auto-falls back to Chrome if urllib is blocked (anti-bot).
    """
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw  = resp.read().decode("utf-8", errors="replace")
        text = re.sub(r'<script[\s\S]*?</script>', '', raw,  flags=re.IGNORECASE)
        text = re.sub(r'<style[\s\S]*?</style>',   '', text, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'&nbsp;', ' ', text)
        text = re.sub(r'&amp;',  '&', text)
        text = re.sub(r'\s+',    ' ', text).strip()
        return text[:max_chars]
    except Exception as e:
        log_warn(f"urllib fetch failed for {url}: {e} — falling back to Chrome")
        return tool_chrome_fetch(url, max_chars=max_chars)


# ─── RAG CHUNKER ──────────────────────────────────────────────────────────────

def chunk_for_rag(text: str, url: str, chunk_size: int = 400, overlap: int = 50) -> str:
    """
    Split page text into overlapping chunks for RAG embedding.
    Returns JSON string with metadata and chunks array.

    chunk_size : words per chunk (400 words ~ 600 tokens, fits most embedders)
    overlap    : word overlap between adjacent chunks (preserves boundary context)
    """
    words  = text.split()
    chunks = []
    i      = 0
    while i < len(words):
        chunk = " ".join(words[i: i + chunk_size])
        chunks.append(chunk)
        i += chunk_size - overlap
        if i >= len(words):
            break

    result = {
        "source_url"  : url,
        "total_chars" : len(text),
        "total_words" : len(words),
        "chunk_count" : len(chunks),
        "chunk_size"  : chunk_size,
        "overlap"     : overlap,
        "chunks"      : chunks
    }
    log_info(f"RAG chunker: {len(words)} words -> {len(chunks)} chunks from {url}")
    return json.dumps(result, ensure_ascii=False)


def tool_acquire_browse_rag(
    min_price_usd: float = 0,
    max_price_usd: float = 6500
) -> str:
    """
    Browse Acquire.com and return RAG-ready chunked JSON.
    Use when you need structured chunks for systematic listing comparison.
    """
    result = tool_acquire_browse(min_price_usd=min_price_usd, max_price_usd=max_price_usd)
    try:
        payload = json.loads(result)
    except json.JSONDecodeError:
        return result
    return chunk_for_rag(payload.get("text", ""), payload.get("final_url", "https://app.acquire.com/browse"), chunk_size=400, overlap=50)


def tool_listing_detail_rag(listing_url: str) -> str:
    """
    Fetch a single Acquire.com listing and return RAG-ready chunked JSON.
    Use for deep analysis of a specific listing — price, revenue, profit, transfer.
    """
    text = tool_chrome_fetch_listing(listing_url)
    return chunk_for_rag(text, listing_url, chunk_size=300, overlap=40)


# ─── TOOL REGISTRY ────────────────────────────────────────────────────────────

TOOL_REGISTRY: dict = {
    # General tools
    "chrome_fetch"          : tool_chrome_fetch,
    "google_search"         : tool_google_search,
    "fetch_url"             : tool_fetch_url,
    "extract_and_fetch_listing_details": tool_extract_and_fetch_listing_details,
    # Optional site-specific examples
    "acquire_browse"        : tool_acquire_browse,
    "acquire_browse_rag"    : tool_acquire_browse_rag,
    "chrome_fetch_listing"  : tool_chrome_fetch_listing,
    "listing_detail_rag"    : tool_listing_detail_rag,
}

TOOL_DESCRIPTIONS = """
Available tools - ALL ARE REAL AND WILL EXECUTE:

== GENERAL TOOLS ==

1. chrome_fetch(url, wait_for="domcontentloaded", extra_wait_ms=3000, scroll_times=3, max_chars=12000)
   -> General browser-backed fetch using the already-open logged-in Chrome session
   -> Returns rendered page text plus screenshots for visual reasoning

2. google_search(query, max_results=8)
   -> Search Google, returns titles + URLs

3. fetch_url(url, max_chars=8000)
   -> Fast public page fetch. Auto-falls back to Chrome if blocked.

4. extract_and_fetch_listing_details(source_result, max_listings=5)
   -> Parse listing URLs from an earlier browse/fetch result and open each detail page
   -> Use this when category pages or browse grids expose listings but detail pages were not yet fetched

== OPTIONAL SITE-SPECIFIC EXAMPLES ==

5. acquire_browse(min_price_usd, max_price_usd, sort_by="price")
    -> Site-specific example tool for Acquire.com browsing
    -> Returns structured text, screenshots, and extracted listing candidates

6. acquire_browse_rag(min_price_usd, max_price_usd)
    -> Site-specific example tool that returns RAG-chunked JSON

7. chrome_fetch_listing(listing_url)
    -> Site-specific deep fetch example for Acquire.com listing pages

8. listing_detail_rag(listing_url)
    -> Site-specific RAG chunking example for detail pages

== CAPABILITY GUIDE ==
- Use chrome_fetch when a site is JS-heavy, login-gated, or requires the existing Chrome session.
- Use screenshots returned by Chrome tools as visual context for reasoning.
- Use RAG-oriented tools when page text should be chunked for downstream analysis.
- If a browse or category page exposes candidate listings, follow through by opening the detail pages before finalizing.
- Use site-specific tools only when they match the user's target site.
"""


# ─── LLM CALL ─────────────────────────────────────────────────────────────────

def call_llm(label: str, system_prompt: str, user_prompt: str, show_stream: bool = False, image_paths: list | None = None) -> str:
    global call_counter
    call_counter += 1
    call_id = f"#{call_counter}"

    combined = f"{system_prompt}\n\n{user_prompt}"

    log_section(f"LLM CALL {call_id} - {label}", char="=")
    log_info(f"Model     : {MODEL}")
    log_info(f"Chars in  : {len(combined)}")
    log_prompt(f"CALL {call_id} - {label}", combined)

    start = time.time()

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": _build_message_content(combined, image_paths=image_paths)}],
        stream=True
    )

    result      = ""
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
        result      += delta
        token_count += 1

    if show_stream:
        print()
        if _log_file:
            _log_file.write("\n")
        _write("  " + "-" * 60)

    elapsed = time.time() - start
    log_info(f"Time: {elapsed:.2f}s | Chunks: {token_count} | Chars out: {len(result)}")
    log_response(f"CALL {call_id} - {label}", result)
    return result


# ─── TOOL EXECUTOR ────────────────────────────────────────────────────────────

def execute_tool_calls(tool_calls: list) -> str:
    if not tool_calls:
        return ""

    results = []
    for tc in tool_calls:
        tool_name = tc.get("tool", "")
        args      = tc.get("args", {})

        log_info(f"Executing tool: {tool_name} | args: {json.dumps(args)[:200]}")

        if tool_name not in TOOL_REGISTRY:
            result = f"[TOOL NOT FOUND] '{tool_name}' - available: {list(TOOL_REGISTRY.keys())}"
            log_warn(result)
        else:
            try:
                fn     = TOOL_REGISTRY[tool_name]
                result = fn(**args)
                log_tool(tool_name, args, result[:200])
            except Exception as e:
                result = f"[TOOL ERROR] {tool_name}: {e}"
                log_warn(result)

        results.append(f"--- Tool: {tool_name} ---\n{result}\n")

    combined = "\n".join(results)
    log_info(f"Tool execution done. Total chars: {len(combined)}")
    return combined


def extract_tool_result_images(tool_results: str) -> list:
    return _extract_screenshot_paths(tool_results)


# ─── AGENT DEFINITION ─────────────────────────────────────────────────────────

class Agent:
    def __init__(self, role: str, goal: str, tools: list = None, depth: int = 0):
        self.role  = role
        self.goal  = goal
        self.tools = tools or []
        self.depth = depth

    def system_prompt(self) -> str:
        tools_str = ", ".join(self.tools) if self.tools else "none"
        return f"""You are a {self.role}.
Your goal: {self.goal}
Requested tools: {tools_str}

{TOOL_DESCRIPTIONS}

YOUR RESPONSE MUST BE A SINGLE JSON OBJECT. NOTHING BEFORE IT. NOTHING AFTER IT.
DO NOT write any explanation, preamble, or text outside the JSON.
First character of your response MUST be {{ and last character MUST be }}

{{
  "thinking": "ALL your reasoning goes INSIDE this string - never outside the JSON",
  "tool_calls": [
    {{"tool": "tool_name", "args": {{"arg1": "value1"}}}},
    ...
  ],
  "output": "your findings - reference actual data returned by tools in context",
  "spawn": [
    {{"role": "Agent Role", "goal": "specific narrow goal", "tools": ["tool1", "tool2"]}},
    ...
  ],
  "done": true or false
}}

RULES:
- ALWAYS use tool_calls to get real data. Never say you cannot browse - you CAN.
- You have access to the user's already-open Chrome session through the Chrome tools.
- Prefer general tools first unless a site-specific tool clearly matches the current task.
- When a Chrome tool returns screenshots, use them as visual context for your reasoning.
- If you find listing candidates or teaser cards, fetch the underlying detail pages before concluding whenever possible.
- Do not stop at category pages if deeper clickable pages are available in tool results.
- Treat the provided goal as the active task to execute. Do not ask for clarification unless a required parameter is truly missing and blocks tool use.
- If the goal already names a site, category, or objective, begin browsing and extraction immediately.
- Put ALL thinking inside the "thinking" string - NEVER before the JSON.
- "done" = false if you called tools and need to process results next round.
- "done" = true only when you have real data satisfying your goal.
- Spawn child agents only for genuinely separate sub-tasks.
- YOUR ENTIRE RESPONSE = ONE JSON OBJECT. No text outside the braces."""

    def run(self, context: str) -> dict:
        log_section(f"{'  '*self.depth}AGENT: {self.role}  [depth={self.depth}]")
        log_info(f"Role  : {self.role}")
        log_info(f"Goal  : {self.goal}")
        log_info(f"Tools : {self.tools}")

        accumulated_tool_results = ""
        accumulated_images       = []
        max_tool_rounds          = 3
        result                   = {}

        for round_num in range(1, max_tool_rounds + 1):
            user_prompt = (
                f"Context so far:\n{context}\n\n"
                + (f"Tool results from this round:\n{accumulated_tool_results}\n\n"
                   if accumulated_tool_results else "")
                + f"Now execute your goal: {self.goal}"
            )

            raw    = call_llm(
                label         = f"{self.role} @ depth {self.depth} [round {round_num}]",
                system_prompt = self.system_prompt(),
                user_prompt   = user_prompt,
                show_stream   = False,
                image_paths   = accumulated_images
            )
            result = self._parse_json(raw)

            tool_calls = result.get("tool_calls", [])

            if not tool_calls:
                log_info(f"No tool_calls in round {round_num} - agent finished tool use.")
                break

            log_info(f"Round {round_num}: {len(tool_calls)} tool call(s). Executing...")
            tool_results              = execute_tool_calls(tool_calls)
            accumulated_tool_results += f"\n[Round {round_num} Tool Results]\n{tool_results}\n"
            accumulated_images.extend(extract_tool_result_images(tool_results))
            accumulated_images = list(dict.fromkeys(accumulated_images))

            if result.get("done", False):
                log_info("Agent marked done=True. Stopping rounds.")
                break

        # Log final result
        _write(f"\n  [PARSED] RESULT for [{self.role}]:")
        _write(f"     thinking : {str(result.get('thinking',''))[:300]}")
        _write(f"     output   : {str(result.get('output',''))[:300]}")
        _write(f"     done     : {result.get('done')}")
        _write(f"     spawn    : {len(result.get('spawn', []))} agent(s)")

        if result.get("spawn"):
            log_spawn(result["spawn"])

        # Append raw tool data to output so downstream agents can use it
        if accumulated_tool_results and result.get("output"):
            result["output"] = (
                result["output"]
                + "\n\n[RAW TOOL DATA - USE THIS FOR ANALYSIS]\n"
                + accumulated_tool_results[:4000]
            )

        return result

    # ── JSON PARSING ──────────────────────────────────────────────────────────

    def _extract_json_candidates(self, raw: str) -> list:
        """
        Brace-balanced scanner - finds ALL valid JSON object candidates.
        Sorts longest-first since the real agent JSON is always the biggest block.
        Fixes the LLM preamble-before-JSON failure mode seen in logs.
        """
        candidates = []
        for i, ch in enumerate(raw):
            if ch != '{':
                continue
            depth = 0
            for j in range(i, len(raw)):
                if raw[j] == '{':
                    depth += 1
                elif raw[j] == '}':
                    depth -= 1
                if depth == 0:
                    candidates.append(raw[i:j+1])
                    break
        candidates.sort(key=len, reverse=True)
        return candidates

    def _parse_json(self, raw: str) -> dict:
        result  = None
        cleaned = re.sub(r'```(?:json)?', '', raw).strip().strip('`')

        for source_label, source_text in [("raw", raw), ("markdown-stripped", cleaned)]:
            if result:
                break
            candidates = self._extract_json_candidates(source_text)
            log_info(f"JSON extraction ({source_label}): {len(candidates)} candidate(s)")
            for i, candidate in enumerate(candidates):
                try:
                    parsed = json.loads(candidate)
                    if isinstance(parsed, dict):
                        log_success(f"JSON parsed: {source_label} candidate #{i+1} ({len(candidate)} chars)")
                        result = parsed
                        break
                except json.JSONDecodeError:
                    pass

        if not isinstance(result, dict):
            log_warn("Structured parse failed - trying rescue...")
            result = self._rescue_parse(raw)

        if not isinstance(result, dict):
            log_warn("All parse attempts failed. Using fallback.")
            result = {
                "thinking"   : "JSON parse failed",
                "output"     : str(raw),
                "tool_calls" : [],
                "spawn"      : [],
                "done"       : True
            }

        result.setdefault("thinking",   "")
        result.setdefault("output",     "")
        result.setdefault("tool_calls", [])
        result.setdefault("spawn",      [])
        result.setdefault("done",       True)

        if not isinstance(result["spawn"],      list): result["spawn"]      = []
        if not isinstance(result["tool_calls"], list): result["tool_calls"] = []
        if not isinstance(result["output"],     str):  result["output"]     = str(result["output"])

        return result

    def _rescue_parse(self, raw: str) -> dict:
        """
        Last-resort: scan from rightmost brace first (real JSON is usually last),
        then fall back to key-by-key regex extraction.
        """
        brace_positions = [i for i, c in enumerate(raw) if c == '{']
        for pos in reversed(brace_positions):
            candidate = raw[pos:]
            depth     = 0
            for j, ch in enumerate(candidate):
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                if depth == 0:
                    try:
                        parsed = json.loads(candidate[:j+1])
                        if isinstance(parsed, dict) and any(
                            k in parsed for k in ("tool_calls", "output", "spawn", "thinking")
                        ):
                            log_success(f"Rescue parse succeeded at position {pos}")
                            return parsed
                    except json.JSONDecodeError:
                        pass
                    break

        # Key-by-key regex extraction as final fallback
        tc_m    = re.search(r'"tool_calls"\s*:\s*(\[[\s\S]*?\])', raw)
        spawn_m = re.search(r'"spawn"\s*:\s*(\[[\s\S]*?\])',      raw)
        out_m   = re.search(r'"output"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
        think_m = re.search(r'"thinking"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
        done_m  = re.search(r'"done"\s*:\s*(true|false)',          raw)

        if tc_m or out_m:
            try:
                return {
                    "thinking"   : think_m.group(1) if think_m else "",
                    "output"     : out_m.group(1)   if out_m   else raw[:500],
                    "tool_calls" : json.loads(tc_m.group(1))    if tc_m    else [],
                    "spawn"      : json.loads(spawn_m.group(1)) if spawn_m else [],
                    "done"       : (done_m.group(1) == "true")  if done_m  else False,
                }
            except Exception as e:
                log_warn(f"Key-by-key rescue failed: {e}")

        return None


# ─── ORCHESTRATOR ─────────────────────────────────────────────────────────────

class Orchestrator:
    def __init__(self):
        self.all_outputs  = []
        self.total_agents = 0
        self.agent_log    = []
        self.start_time   = None

    def build_context(self) -> str:
        if not self.all_outputs:
            return "No prior context."
        context = "\n\n".join([
            f"[{o['role']} @ depth {o['depth']}]: {o['output']}"
            for o in self.all_outputs[-5:]
        ])
        log_info(f"Context: last {min(5, len(self.all_outputs))} agent(s), {len(context)} chars")
        return context

    def run_agent(self, role: str, goal: str, tools: list, depth: int):
        if depth > MAX_DEPTH:
            log_warn(f"Max depth {MAX_DEPTH} reached for [{role}]. Skipping.")
            return
        if self.total_agents >= MAX_AGENTS:
            log_warn(f"Max agents {MAX_AGENTS} reached. Skipping [{role}].")
            return

        self.total_agents += 1
        agent_num = self.total_agents
        log_info(f"Spawning agent #{agent_num}: [{role}] depth={depth}")

        agent = Agent(role=role, goal=goal, tools=tools, depth=depth)
        self.agent_log.append({"num": agent_num, "role": role, "goal": goal, "depth": depth})

        result = agent.run(self.build_context())

        self.all_outputs.append({
            "role"   : role,
            "output" : result.get("output", ""),
            "depth"  : depth
        })
        log_success(f"Agent #{agent_num} [{role}] done.")

        for i, spawn_cfg in enumerate(result.get("spawn", [])):
            log_info(f"Processing spawn {i+1}: [{spawn_cfg.get('role')}]")
            self.run_agent(
                role  = spawn_cfg.get("role",  "Worker Agent"),
                goal  = spawn_cfg.get("goal",  ""),
                tools = spawn_cfg.get("tools", []),
                depth = depth + 1
            )

    def kickoff(self, goal: str) -> str:
        self.start_time = time.time()
        init_log(goal)

        log_section("ORCHESTRATOR v3 - Generic Chrome CDP Edition", char="=", width=70)
        log_info(f"Goal      : {goal}")
        log_info(f"Max Depth : {MAX_DEPTH}")
        log_info(f"Max Agents: {MAX_AGENTS}")
        log_info(f"Model     : {MODEL}")
        log_info(f"Chrome CDP: {CHROME_CDP}")
        log_info(f"Tools     : {list(TOOL_REGISTRY.keys())}")

        # Verify Chrome CDP before starting
        log_info("Verifying Chrome CDP connection...")
        try:
            ws = _get_chrome_ws()
            log_success(f"Chrome CDP OK: {ws}")
        except RuntimeError as e:
            log_warn(f"Chrome CDP not available: {e}")
            log_warn("Agents will receive CHROME_ERROR in tool results until Chrome is started.")

        self.run_agent(
            role  = "Planner",
            goal  = f"Break down this goal and spawn the right agents: {goal}",
            tools = ["chrome_fetch", "fetch_url", "google_search"],
            depth = 0
        )

        log_section("FINAL SYNTHESIS", char="=")
        final = call_llm(
            label         = "FINAL SYNTHESIZER",
            system_prompt = (
                "You are a final report synthesizer. "
                "Combine all agent outputs into a clean, structured, actionable final answer. "
                "Include all real URLs found and clearly distinguish observed facts from inferences. "
                "Format: Executive Summary -> Key Findings -> Evidence and URLs -> Risks or Gaps -> Recommendation."
            ),
            user_prompt   = (
                f"Original Goal: {goal}\n\n"
                f"All Agent Outputs:\n{self.build_context()}\n\n"
                "Write the complete final report using the available evidence."
            ),
            show_stream   = True,
            image_paths   = _extract_screenshot_paths(self.build_context())
        )

        elapsed = time.time() - self.start_time
        log_success(f"Orchestration complete in {elapsed:.2f}s")
        close_log()
        return final

    def summary(self):
        log_section("FULL ORCHESTRATION SUMMARY", char="=")
        log_info(f"Total agents spawned : {self.total_agents}")
        log_info(f"Total LLM calls made : {call_counter}")
        _write(f"\n  Agent Tree:")
        for entry in self.agent_log:
            indent = "    " * entry["depth"]
            _write(f"  {indent}[#{entry['num']}] {entry['role']}")
            _write(f"  {indent}      Goal: {entry['goal'][:80]}")
        log_divider("=")


# ─── ENTRY POINT ──────────────────────────────────────────────────────────────

if __name__ == "__main__":

    # Pre-flight: check Chrome CDP
    print("\n" + "="*70)
    print("  AGENT ORCHESTRATOR v3 - Generic Chrome CDP Edition")
    print("="*70)
    print(f"\n  Checking Chrome CDP at {CHROME_CDP} ...")
    try:
        with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=3) as r:
            info = json.loads(r.read())
        print(f"  Chrome CDP : {info.get('Browser', 'connected')}")
        print(f"  WebSocket  : {info.get('webSocketDebuggerUrl', '')}")
        print(f"  Status     : READY\n")
    except Exception as e:
        print(f"  Chrome CDP NOT AVAILABLE: {e}")
        print(f"\n  Fix:")
        print(f"    taskkill /F /IM chrome.exe /T")
        print(f'    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" '
              f'--remote-debugging-port=9222 --user-data-dir="C:\\chrome-debug"')
        print(f"\n  Then log into any required site in Chrome.")
        print(f"\n  Continuing anyway...\n")

    # Run
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
    else:
        task = (
            "Browse Acquire.com all listings using the already-open Chrome session, open visible listing detail pages, "
            "extract exact detail URLs plus visible metrics, and return a shortlist with evidence and screenshots. You can find listings here https://app.acquire.com/all-listing go into each scrape to get the required decision info"
        )

    orchestrator = Orchestrator()
    orchestrator.kickoff(task)
    orchestrator.summary()