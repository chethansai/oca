"""
Dynamic Recursive Agent Orchestrator
Wired to BYOK AI Credits API (OpenAI-compatible)
Heavy logging enabled — every prompt, every response, every decision.
"""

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

# ─── CONFIG ───────────────────────────────────────────────────────────────────

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)

MODEL = "oca/gpt-5.4"
MAX_DEPTH = 4
MAX_AGENTS = 20
SMOKETEST_MODEL_QUERY = "who is president of india!"
SMOKETEST_FIVERR_QUERY = "amazon"
CHROME_CDP = "http://localhost:9222"
MAX_PREFLIGHT_TEXT_CHARS = 12000

call_counter = 0  # global LLM call tracker
smoketest_counter = 0

# ─── LOG FILE SETUP ───────────────────────────────────────────────────────────

_log_file = None   # will be set in init_log()

def init_log(task: str) -> str:
    """
    Create a timestamped log file based on the task name.
    e.g. task="QA test suite for OTP login"
         → logs/qa_test_suite_for_otp_login__20250317_142201.log
    """
    global _log_file

    # Sanitize task into a filename-safe slug (max 50 chars)
    slug = re.sub(r'[^a-zA-Z0-9]+', '_', task).strip('_').lower()[:50]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{slug}__{timestamp}.log"

    os.makedirs("logs", exist_ok=True)
    filepath = os.path.join("logs", filename)

    _log_file = open(filepath, "w", encoding="utf-8", buffering=1)  # line-buffered
    _log_file.write(f"{'='*70}\n")
    _log_file.write(f"  AGENT ORCHESTRATOR LOG\n")
    _log_file.write(f"  Task      : {task}\n")
    _log_file.write(f"  Started   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    _log_file.write(f"  Log File  : {filepath}\n")
    _log_file.write(f"{'='*70}\n\n")

    print(f"\n📝 Logging to: {filepath}\n")
    return filepath

def _write(text: str):
    """Write to both terminal and log file."""
    print(text)
    if _log_file:
        # Strip emoji for cleaner log file (optional — comment out if you want emoji in file)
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

def log_section(title: str, char="═", width=70):
    _write(f"\n{char * width}")
    _write(f"  {title}")
    _write(f"{char * width}")

def log_prompt(label: str, text: str):
    log_divider("·")
    _write(f">> PROMPT [{label}]  @ {ts()}")
    log_divider("·")
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    log_divider("·")

def log_response(label: str, text: str):
    log_divider("·")
    _write(f"<< RESPONSE [{label}]  @ {ts()}")
    log_divider("·")
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    log_divider("·")

def log_info(msg: str):
    _write(f"  [INFO]  [{ts()}] {msg}")

def log_warn(msg: str):
    _write(f"  [WARN]  [{ts()}] {msg}")

def log_success(msg: str):
    _write(f"  [OK]    [{ts()}] {msg}")

def log_spawn(agents: list):
    _write(f"\n  [SPAWN] [{ts()}] SPAWNING {len(agents)} NEW AGENT(S):")
    for a in agents:
        _write(f"       -> Role : {a.get('role')}")
        _write(f"          Goal : {a.get('goal')}")
        _write(f"          Tools: {a.get('tools', [])}")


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


        def get_ws_url() -> str:
            with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
                return json.loads(response.read())["webSocketDebuggerUrl"]


        def capture_page(page, slug, note=""):
            page.wait_for_timeout(2500)
            page_text = page.inner_text("body").lower()
            if "it needs a human touch" not in page_text and "press & hold" not in page_text:
                for _ in range(6):
                    page.evaluate("window.scrollBy(0, Math.max(window.innerHeight, 900))")
                    page.wait_for_timeout(700)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(500)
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
                page.wait_for_timeout(15000)


        def open_first_task_card(page):
            selectors = [
                "a[href*='/categories/']",
                "a[href*='/categories/']",
                "a[href*='/search/']",
                "a[href*='/gig/']",
                "a[data-impression-collected='true']",
                "main a[href]",
            ]
            for selector in selectors:
                locator = page.locator(selector)
                count = locator.count()
                for index in range(count):
                    href = locator.nth(index).get_attribute("href")
                    if href and href != "#":
                        locator.nth(index).click(timeout=5000)
                        return True
            return False


        def open_first_search_result(page):
            candidate_hrefs = []
            selectors = [
                "main a[href]",
                "a[href*='/categories/']",
                "a[data-impression-collected='true']",
            ]
            for selector in selectors:
                locator = page.locator(selector)
                count = locator.count()
                for index in range(min(count, 60)):
                    href = locator.nth(index).get_attribute("href")
                    text = locator.nth(index).inner_text().strip().lower()
                    if not href or href == "#":
                        continue
                    if href.startswith("/"):
                        href = "https://www.fiverr.com" + href
                    if "search/gigs" in href or "/categories/" in href:
                        continue
                    if any(token in text for token in ["amazon", "listing", "fba", "product", "seo", "shopify", "website", "expert", "manager", "content"]):
                        candidate_hrefs.append(href)
            for href in candidate_hrefs:
                current_url = page.url
                page.goto(href, wait_until="domcontentloaded", timeout=45000)
                wait_for_human_check(page)
                page.wait_for_timeout(2500)
                if page.url != current_url and "search/gigs" not in page.url:
                    return True
            return False


        def main():
            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(get_ws_url())
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = context.new_page()
                evidence = []

                page.goto("https://www.google.com/", wait_until="domcontentloaded", timeout=45000)
                evidence.append(capture_page(page, "google_home", note="Google smoke test page"))

                page.goto("https://www.fiverr.com/", wait_until="domcontentloaded", timeout=45000)
                wait_for_human_check(page)
                home_text = page.inner_text("body")
                signed_in = not any(token in home_text.lower() for token in ["join", "sign in", "login"])
                evidence.append(capture_page(page, "fiverr_home", note=f"Signed in detected: {{signed_in}}"))

                homepage_task_opened = False
                try:
                    homepage_task_opened = open_first_task_card(page)
                except Exception:
                    homepage_task_opened = False
                if homepage_task_opened:
                    evidence.append(capture_page(page, "fiverr_homepage_task", note="First clickable Fiverr task opened from homepage"))
                    page.go_back(wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(1500)

                search_url = "https://www.fiverr.com/search/gigs?query=" + urllib.parse.quote(TASK_QUERY)
                page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
                wait_for_human_check(page)
                evidence.append(capture_page(page, "fiverr_search_results", note=f"Search query: {{TASK_QUERY}}"))

                opened = open_first_search_result(page)
                if opened:
                    wait_for_human_check(page)
                    evidence.append(capture_page(page, "fiverr_search_task", note="Opened first Fiverr search result matching task query"))

                (OUTPUT_DIR / "preflight.json").write_text(json.dumps({{
                    "task_query": TASK_QUERY,
                    "signed_in": signed_in,
                    "homepage_task_opened": homepage_task_opened,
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

    ok = False
    try:
        __import__("playwright")
        ok = True
    except ImportError as exc:
        log_smoketest("Playwright import", False, str(exc))
        status.notes.append(f"Playwright import failed: {exc}")
        return status
    log_smoketest("Playwright import", ok, "playwright import available")

    try:
        with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=5) as response:
            payload = json.loads(response.read())
        ws_url = payload["webSocketDebuggerUrl"]
        log_smoketest("Chrome CDP reachable", True, ws_url)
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
    status.evidence = [PreflightEvidence(**item) for item in payload.get("evidence", [])]
    google_ok = any(item.label == "google_home" for item in status.evidence)
    fiverr_task_ok = any(item.label == "fiverr_search_task" for item in status.evidence)
    fiverr_ok = any(item.label.startswith("fiverr_") for item in status.evidence)
    log_smoketest("Google/browser preflight", google_ok, f"captured pages: {len(status.evidence)}")
    log_smoketest("Fiverr signed-in/task capture", fiverr_task_ok, "task detail page captured" if fiverr_task_ok else "no task detail page captured")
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
                            links.append({{"href": href, "title": title}})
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
                    html_path = HTML_DIR / f"detail_{{index}}.html"
                    png_path = SCREENSHOT_DIR / f"detail_{{index}}.png"
                    capture(html_path, detail_page.content())
                    detail_page.screenshot(path=str(png_path), full_page=True)
                    detail_text = detail_page.inner_text("body")[:6000]
                    detail_paths.append(str(html_path))
                    screenshot_paths.append(str(png_path))
                    collected.append({{
                        "title": item["title"],
                        "url": detail_page.url,
                        "text": detail_text,
                        "html_path": str(html_path),
                        "screenshot_path": str(png_path),
                    }})
                    detail_page.close()

                (OUTPUT_DIR / "browser_action.json").write_text(json.dumps({{
                    "query": SEARCH_QUERY,
                    "results_count": len(collected),
                    "results_path": str(results_html_path),
                    "detail_paths": detail_paths,
                    "screenshot_paths": screenshot_paths,
                    "results": collected,
                }}, indent=2), encoding="utf-8")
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
    return BrowserActionResult(
        query=payload["query"],
        results_count=payload["results_count"],
        results_path=payload["results_path"],
        detail_paths=payload.get("detail_paths", []),
        screenshot_paths=payload.get("screenshot_paths", []),
    )

# ─── CREDITS API CALL ─────────────────────────────────────────────────────────

def call_llm(label: str, system_prompt: str, user_prompt: str, show_stream: bool = False) -> str:
    global call_counter
    call_counter += 1
    call_id = f"#{call_counter}"

    combined = f"{system_prompt}\n\n{user_prompt}"

    log_section(f"LLM CALL {call_id} — {label}", char="▓")
    log_info(f"Model     : {MODEL}")
    log_info(f"Stream    : True (always)")
    log_info(f"Chars in  : {len(combined)}")
    log_prompt(f"CALL {call_id} — {label}", combined)

    start = time.time()

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": combined}],
        stream=True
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
    log_response(f"CALL {call_id} — {label}", result)

    return result


def run_model_smoketest() -> str:
    return call_llm(
        label="SMOKETEST MODEL QUERY",
        system_prompt="You are a concise factual assistant.",
        user_prompt=SMOKETEST_MODEL_QUERY,
        show_stream=False
    ).strip()


def smoketestall() -> dict:
    reset_smoketests()
    log_section("SMOKETESTALL", char="=")

    results = {
        "model_response": "",
        "all_passed": True,
        "smoke_status": None,
    }

    # SMOKETEST 1: AI endpoint and model response
    try:
        model_response = run_model_smoketest()
        passed = bool(model_response)
        log_smoketest("AI endpoint response", passed, model_response[:200])
        results["model_response"] = model_response
        results["all_passed"] = results["all_passed"] and passed
    except Exception as exc:
        log_smoketest("AI endpoint response", False, str(exc))
        raise

    # SMOKETEST 2: JSON-only agent response contract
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
    if smoke_status.evidence:
        results["all_passed"] = results["all_passed"] and True
    else:
        results["all_passed"] = False

    log_section("SMOKETESTALL RESULTS", char="=")

    return results


# ─── AGENT DEFINITION ─────────────────────────────────────────────────────────

class Agent:
    def __init__(self, role: str, goal: str, tools: list = None, depth: int = 0):
        self.role = role
        self.goal = goal
        self.tools = tools or []
        self.depth = depth

    def system_prompt(self) -> str:
        tools_str = ", ".join(self.tools) if self.tools else "none"
        return f"""You are a {self.role}.
Your goal: {self.goal}
Available tools (conceptual): {tools_str}

You MUST respond in this exact JSON format:
{{
  "thinking": "your step-by-step reasoning here",
  "output": "your result or findings in detail",
    "browser_actions": [
        {{"action": "fiverr_search", "query": "affiliate website", "max_results": 5}},
        ...
    ],
  "spawn": [
    {{"role": "Agent Role", "goal": "specific goal for this agent", "tools": ["tool1"]}},
    ...
  ],
  "done": true or false
}}

Rules:
- Use browser_actions when you need real Fiverr scraping from the already-open remote browser.
- If the goal asks for Fiverr evidence, search results, seller names, prices, reviews, delivery time, screenshots, or HTML, you should prefer browser_actions over spawning another evidence-collector role.
- Do not say you lack browser access if smoke-test evidence already proves Fiverr access worked in this run.
- Spawn only for analysis/ranking when raw evidence already exists; use browser_actions to collect missing evidence first.
- "spawn" is a list of NEW agents to create if more work is needed. Empty list [] if none needed.
- "done" is true only when your specific goal is fully satisfied.
- Be specific in spawn goals — each spawned agent should have a narrow, actionable goal.
- Do NOT spawn agents for work you can do yourself.
- Respond ONLY with the JSON. No extra text before or after."""

    def run(self, context: str) -> dict:
        indent = "  " * self.depth
        log_section(f"{indent}🤖 AGENT: {self.role}  [depth={self.depth}]")
        log_info(f"Role  : {self.role}")
        log_info(f"Goal  : {self.goal}")
        log_info(f"Tools : {self.tools}")
        log_info(f"Depth : {self.depth}")

        user_prompt = f"Context so far:\n{context}\n\nNow execute your goal: {self.goal}"

        raw = call_llm(
            label=f"{self.role} @ depth {self.depth}",
            system_prompt=self.system_prompt(),
            user_prompt=user_prompt,
            show_stream=False
        )

        log_info(f"Parsing JSON response from {self.role}...")
        log_info(f"Raw response length: {len(raw)} chars")

        result = None

        # Attempt 1: direct JSON parse
        try:
            result = json.loads(raw.strip())
            log_success("JSON parsed directly")
        except json.JSONDecodeError:
            pass

        # Attempt 2: extract JSON block via regex
        if not isinstance(result, dict):
            try:
                match = re.search(r'\{[\s\S]*\}', raw)
                if match:
                    result = json.loads(match.group())
                    log_success("JSON extracted via regex and parsed")
                else:
                    log_warn("No JSON block found in response")
            except json.JSONDecodeError as e:
                log_warn(f"Regex JSON parse also failed: {e}")

        # Attempt 3: strip markdown fences and retry
        if not isinstance(result, dict):
            try:
                cleaned = re.sub(r'```(?:json)?', '', raw).strip().strip('`')
                result = json.loads(cleaned)
                log_success("JSON parsed after stripping markdown fences")
            except json.JSONDecodeError as e:
                log_warn(f"Markdown-stripped parse also failed: {e}")

        # Final fallback
        if not isinstance(result, dict):
            log_warn("All JSON parse attempts failed. Using raw output as fallback.")
            log_warn(f"Raw was: {str(raw)[:500]}")
            result = {
                "thinking": "JSON parse failed — raw response used",
                "output": str(raw),
                "spawn": [],
                "done": True
            }

        # Ensure all keys exist with correct types
        result.setdefault("thinking", "")
        result.setdefault("output", "")
        result.setdefault("browser_actions", [])
        result.setdefault("spawn", [])
        result.setdefault("done", True)
        if not isinstance(result["browser_actions"], list):
            log_warn("browser_actions was not a list, resetting to []")
            result["browser_actions"] = []
        if not isinstance(result["spawn"], list):
            log_warn(f"spawn was not a list, resetting to []")
            result["spawn"] = []
        if not isinstance(result["output"], str):
            result["output"] = str(result["output"])

        # Log parsed fields
        _write(f"\n  [PARSED] RESULT for [{self.role}]:")
        _write(f"     thinking : {str(result.get('thinking', ''))[:300]}")
        _write(f"     output   : {str(result.get('output', ''))[:300]}")
        _write(f"     done     : {result.get('done')}")
        _write(f"     browser_actions: {len(result.get('browser_actions', []))} action(s)")
        _write(f"     spawn    : {len(result.get('spawn', []))} agent(s)")

        if result.get("spawn"):
            log_spawn(result["spawn"])

        return result


# ─── ORCHESTRATOR ─────────────────────────────────────────────────────────────

class Orchestrator:
    def __init__(self):
        self.all_outputs = []
        self.total_agents = 0
        self.agent_log = []
        self.start_time = None
        self.smoke_status = None

    def build_context(self) -> str:
        if not self.all_outputs:
            return "No prior context."
        context = "\n\n".join([
            f"[{o['role']} @ depth {o['depth']}]: {o['output']}"
            for o in self.all_outputs[-5:]
        ])
        log_info(f"Context built from last {min(5, len(self.all_outputs))} agent output(s), {len(context)} chars")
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
        self.agent_log.append({
            "num": agent_num,
            "role": role,
            "goal": goal,
            "depth": depth
        })

        result = agent.run(self.build_context())

        browser_actions = result.get("browser_actions", [])
        if browser_actions:
            for action in browser_actions:
                if action.get("action") != "fiverr_search":
                    continue
                query = action.get("query", "").strip()
                if not query:
                    continue
                max_results = int(action.get("max_results", 5) or 5)
                log_info(f"Executing browser action: fiverr_search | query={query} | max_results={max_results}")
                try:
                    browser_result = execute_fiverr_browser_search(query, max_results=max_results)
                    browser_summary = (
                        f"Executed Fiverr browser search for query: {browser_result.query}\n"
                        f"Results captured: {browser_result.results_count}\n"
                        f"Search results HTML: {browser_result.results_path}\n"
                        f"Detail HTML paths: {browser_result.detail_paths}\n"
                        f"Screenshot paths: {browser_result.screenshot_paths}"
                    )
                    self.all_outputs.append(
                        {
                            "role": f"BROWSER ACTION {query}",
                            "output": browser_summary,
                            "depth": depth,
                        }
                    )
                    log_success(f"Browser action completed for query: {query}")
                except Exception as exc:
                    log_warn(f"Browser action failed for query '{query}': {exc}")

        self.all_outputs.append({
            "role": role,
            "output": result.get("output", ""),
            "depth": depth
        })
        log_success(f"Agent #{agent_num} [{role}] completed. Output stored.")

        spawns = result.get("spawn", [])
        if spawns:
            log_info(f"Agent [{role}] requested {len(spawns)} child agent(s). Processing...")
            for i, spawn_config in enumerate(spawns):
                log_info(f"Processing spawn {i+1}/{len(spawns)}: [{spawn_config.get('role')}]")
                self.run_agent(
                    role=spawn_config.get("role", "Worker Agent"),
                    goal=spawn_config.get("goal", ""),
                    tools=spawn_config.get("tools", []),
                    depth=depth + 1
                )
        else:
            log_info(f"Agent [{role}] did not spawn any children.")

    def kickoff(self, goal: str) -> str:
        self.start_time = time.time()
        init_log(goal)   # << creates timestamped log file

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

        self.run_agent(
            role="Planner",
            goal=(
                "Smoketestall has run. Use the smoke-test evidence first, including Google/Fiverr captures if available. "
                f"Break down this goal into sub-tasks and spawn the right agents: {goal}"
            ),
            tools=["task_decomposition", "agent_spawning"],
            depth=0
        )

        log_section("📊 FINAL SYNTHESIS", char="█")
        log_info("All agents done. Running final synthesizer...")

        final = call_llm(
            label="FINAL SYNTHESIZER",
            system_prompt="You are a final report synthesizer. Combine all agent outputs into a clean, structured, detailed final answer.",
            user_prompt=f"Original Goal: {goal}\n\nAll Agent Outputs:\n{self.build_context()}\n\nWrite a clean, complete final result.",
            show_stream=True
        )

        elapsed = time.time() - self.start_time
        log_success(f"Orchestration complete in {elapsed:.2f}s")
        close_log()

        return final

    def summary(self):
        log_section("📈 FULL ORCHESTRATION SUMMARY", char="═")
        log_info(f"Total agents spawned : {self.total_agents}")
        log_info(f"Total LLM calls made : {call_counter}")
        _write(f"\n  Agent Tree:")
        for log in self.agent_log:
            indent = "    " * log["depth"]
            _write(f"  {indent}[#{log['num']}] {log['role']}")
            _write(f"  {indent}      Goal: {log['goal'][:80]}")
        log_divider("═")


# ─── RUN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Pass task as command-line arg, or edit default here
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
    else:
        task = '''
I have 50,000 rupees to keep for investment. Fiverr with scraping as evidence find a person who can do within that budget a no vigilence needed project earnign money from day 1 greater ROI, faster ROI. I just want something that i can earn in dollars so that even the smallest of return possible idea henc enot done by foreing  country people will also be more for me in india.
'''

    orchestrator = Orchestrator()
    orchestrator.kickoff(task)
    orchestrator.summary()