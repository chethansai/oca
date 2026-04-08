"""
Dynamic Recursive Agent Orchestrator
Wired to BYOK AI Credits API (OpenAI-compatible)
Heavy logging enabled — every prompt, every response, every decision.
"""

import json
import os
import re
import sys
import time
import base64
import urllib.request
import urllib.parse
from datetime import datetime
from openai import OpenAI

# ─── CONFIG ───────────────────────────────────────────────────────────────────

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)

MODEL = "oca/gpt-5.4"
MAX_DEPTH = 4
MAX_AGENTS = 20
MAX_TOOL_ITERATIONS = 3
CHROME_CDP = "http://localhost:9222"
MAX_TOOL_TEXT_CHARS = 1200
MAX_TOOL_HTML_CHARS = 400
MAX_TOOL_RAW_CHARS = 1200
MAX_EVIDENCE_CHUNK_CHARS = 3500
MAX_CONTEXT_CHARS = 8000

call_counter = 0  # global LLM call tracker
_chrome_ws_url = None

# ─── LOG FILE SETUP ───────────────────────────────────────────────────────────

_log_file = None   # will be set in init_log()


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
                "image_url": {"url": data_url}
            }
        )
    return content


def _normalize_tool_payload(result: str) -> dict:
    try:
        parsed = json.loads(result)
    except Exception:
        return {"raw_text": result}
    if isinstance(parsed, dict):
        return parsed
    return {"raw_text": str(parsed)}


def _truncate_text(text: str, limit: int) -> str:
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f" ... [truncated {len(text) - limit} chars]"


def _compact_value(value, limit: int = 300) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    return _truncate_text(str(value), limit)


def _chunk_text(text: str, limit: int) -> list:
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            split_at = text.rfind("\n", start, end)
            if split_at <= start:
                split_at = text.rfind(" ", start, end)
            if split_at > start:
                end = split_at
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end
        while start < len(text) and text[start].isspace():
            start += 1
    return chunks


def _payload_to_summary(payload: dict) -> str:
    preferred_keys = [
        "url",
        "final_url",
        "title",
        "status",
        "listing_urls",
        "listing_candidates",
        "healing_log",
    ]
    lines = []
    for key in preferred_keys:
        if key in payload and payload[key] not in (None, "", [], {}):
            lines.append(f"{key}: {_compact_value(payload[key], 500)}")

    if payload.get("text"):
        lines.append(f"text_excerpt: {_truncate_text(payload['text'], MAX_TOOL_TEXT_CHARS)}")
    if payload.get("html"):
        lines.append(f"html_excerpt: {_truncate_text(payload['html'], MAX_TOOL_HTML_CHARS)}")
    if payload.get("raw_text") and not payload.get("text"):
        lines.append(f"raw_excerpt: {_truncate_text(payload['raw_text'], MAX_TOOL_RAW_CHARS)}")
    if payload.get("screenshots"):
        lines.append(f"screenshots: {_compact_value(payload['screenshots'], 500)}")

    if not lines:
        lines.append(_truncate_text(json.dumps(payload, ensure_ascii=False), MAX_TOOL_RAW_CHARS))
    return "\n".join(lines)


def _build_tool_evidence_chunks(tool_results: list) -> tuple[list, list]:
    evidence_paths = []
    sections = []

    for index, item in enumerate(tool_results, 1):
        payload = _normalize_tool_payload(item["result"])
        evidence_paths.extend(payload.get("screenshots", []))
        evidence_paths.extend(_extract_screenshot_paths(item["result"]))
        section = (
            f"Tool result {index}: {item['tool']}\n"
            f"Arguments: {json.dumps(item['arguments'], ensure_ascii=False)}\n"
            f"Summary:\n{_payload_to_summary(payload)}"
        )
        sections.append(section)

    chunks = []
    current = ""
    for section in sections:
        if current and len(current) + len(section) + 2 > MAX_EVIDENCE_CHUNK_CHARS:
            chunks.append(current)
            current = section
        else:
            current = section if not current else current + "\n\n" + section
    if current:
        chunks.append(current)

    deduped_paths = []
    for path in evidence_paths:
        if path not in deduped_paths:
            deduped_paths.append(path)

    return chunks, deduped_paths


def _clean_page_text(raw: str) -> str:
    return re.sub(r'\s+', ' ', raw).strip()


def _is_acquire_url(url: str) -> bool:
    if not url:
        return False
    lowered = url.lower()
    return "acquire.com" in lowered


def _detect_acquire_page_state(url: str, text: str, html: str) -> dict:
    lowered_url = (url or "").lower()
    lowered_text = (text or "").lower()
    lowered_html = (html or "").lower()

    if not _is_acquire_url(lowered_url):
        return {"status": "ok"}

    if any(fragment in lowered_url for fragment in ["/startups", "/startup/"]):
        if "404" in lowered_text or "looks like you got lost" in lowered_text or "page not found" in lowered_text:
            return {
                "status": "acquire-invalid-route",
                "reason": "Acquire returned a 404 or invalid route page.",
                "recommended_url": "https://app.acquire.com/",
            }

    login_markers = [
        "join now",
        "log in",
        "login",
        "free saas valuation",
    ]
    if any(marker in lowered_text for marker in login_markers):
        if any(marker in lowered_html for marker in ["join now", "log in", "free saas valuation"]):
            return {
                "status": "acquire-login-required",
                "reason": "Acquire page appears to be logged out or in a public marketing state.",
                "recommended_url": "https://app.acquire.com/",
            }

    if "looks like you got lost" in lowered_text or "page not found" in lowered_text:
        return {
            "status": "acquire-page-not-found",
            "reason": "Acquire returned a not-found page.",
            "recommended_url": "https://app.acquire.com/",
        }

    return {"status": "ok"}


def _get_chrome_ws() -> str:
    global _chrome_ws_url
    if _chrome_ws_url:
        return _chrome_ws_url
    with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=5) as response:
        data = json.loads(response.read())
    _chrome_ws_url = data["webSocketDebuggerUrl"]
    return _chrome_ws_url


def tool_fetch_url(url: str, max_chars: int = 8000) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read().decode("utf-8", errors="replace")
        text = re.sub(r'<script[\s\S]*?</script>', '', raw, flags=re.IGNORECASE)
        text = re.sub(r'<style[\s\S]*?</style>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'&nbsp;', ' ', text)
        text = re.sub(r'&amp;', '&', text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text[:max_chars]
    except Exception as exc:
        log_warn(f"urllib fetch failed for {url}: {exc} — falling back to browser")
        return tool_browser_fetch(url=url, max_chars=max_chars)


def tool_google_search(query: str, max_results: int = 8) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    encoded = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={encoded}&num={max_results}&hl=en"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as response:
            html = response.read().decode("utf-8", errors="replace")
        urls = re.findall(r'/url\?q=(https?://[^&"]+)', html)
        urls = [item for item in urls if "google.com" not in item and "youtube.com" not in item]
        urls = list(dict.fromkeys(urls))[:max_results]
        titles = re.findall(r'<h3[^>]*>(.*?)</h3>', html, re.DOTALL)
        titles = [re.sub(r'<[^>]+>', '', item).strip() for item in titles if item.strip()][:max_results]
        lines = [f"Google Results for: {query}", ""]
        for index, (title, item_url) in enumerate(zip(titles, urls), 1):
            lines.append(f"{index}. {title}")
            lines.append(f"   {urllib.parse.unquote(item_url)}")
        if len(lines) == 2:
            return tool_browser_fetch(url=url, max_chars=5000)
        return "\n".join(lines)
    except Exception as exc:
        return f"[SEARCH_ERROR] {exc}"


def tool_browser_fetch(
    url: str,
    wait_for: str = "domcontentloaded",
    extra_wait_ms: int = 3000,
    scroll_times: int = 3,
    max_chars: int = 12000,
    take_screenshots: bool = True,
    screenshot_label: str = "page"
) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return f"[PLAYWRIGHT_IMPORT_ERROR] {exc}"

    try:
        ws_url = _get_chrome_ws()
    except Exception as exc:
        return f"[CHROME_ERROR] {exc}"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(ws_url)
            context = browser.contexts[0]
            page = context.new_page()
            try:
                page.goto(url, wait_until=wait_for, timeout=30000)
                if extra_wait_ms:
                    page.wait_for_timeout(extra_wait_ms)
                screenshots = []
                if take_screenshots:
                    screenshots.append(_save_screenshot(page, f"{screenshot_label}_initial", full_page=True))
                for _ in range(scroll_times):
                    page.evaluate("window.scrollBy(0, window.innerHeight)")
                    page.wait_for_timeout(800)
                if take_screenshots:
                    screenshots.append(_save_screenshot(page, f"{screenshot_label}_scrolled", full_page=True))
                raw_text = page.inner_text("body")
                html = page.content()
                page_state = _detect_acquire_page_state(page.url, raw_text, html)
                if page_state.get("status") != "ok":
                    log_warn(
                        f"Acquire page state detected: {page_state.get('status')} at {page.url}"
                    )
                payload = {
                    "url": url,
                    "final_url": page.url,
                    "status": page_state.get("status", "ok"),
                    "page_state": page_state,
                    "text": _clean_page_text(raw_text)[:max_chars],
                    "html": html[:max_chars * 2],
                    "screenshots": screenshots,
                }
                return json.dumps(payload, ensure_ascii=False)
            except Exception as exc:
                return f"[BROWSER_FETCH_ERROR] {url} — {exc}"
            finally:
                page.close()
    except Exception as exc:
        return f"[CHROME_CONNECT_ERROR] {exc}"


TOOL_REGISTRY = {
    "google_search": {
        "description": "Search Google and return extracted result titles and URLs.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer"}
            },
            "required": ["query"]
        },
        "handler": tool_google_search,
    },
    "fetch_url": {
        "description": "Fetch a public URL quickly with HTML stripped to readable text.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_chars": {"type": "integer"}
            },
            "required": ["url"]
        },
        "handler": tool_fetch_url,
    },
    "browser_fetch": {
        "description": "Open a page in the connected Chrome browser, return page text, HTML, final URL, and screenshot file paths.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "wait_for": {"type": "string"},
                "extra_wait_ms": {"type": "integer"},
                "scroll_times": {"type": "integer"},
                "max_chars": {"type": "integer"},
                "take_screenshots": {"type": "boolean"},
                "screenshot_label": {"type": "string"}
            },
            "required": ["url"]
        },
        "handler": tool_browser_fetch,
    },
}

DEFAULT_WEB_TOOLS = ["google_search", "fetch_url", "browser_fetch"]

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


def log_tool(tool: str, args: dict, result_preview: str):
    _write(f"\n  [TOOL]  [{ts()}] EXECUTING: {tool}")
    _write(f"          Args   : {json.dumps(args, ensure_ascii=False)[:300]}")
    _write(f"          Result : {result_preview[:400]}")

# ─── CREDITS API CALL ─────────────────────────────────────────────────────────

def call_llm(
    label: str,
    system_prompt: str,
    user_prompt: str,
    show_stream: bool = False,
    image_paths: list | None = None,
    tools: list | None = None,
) -> tuple[str, list]:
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
        messages=[{"role": "user", "content": _build_message_content(combined, image_paths)}],
        tools=tools,
        tool_choice="auto" if tools else None,
        stream=True
    )

    result = ""
    token_count = 0
    tool_calls: dict[int, dict] = {}

    if show_stream:
        _write(f"\n  [STREAM] LIVE OUTPUT [{label}]:")
        _write("  " + "-" * 60)
        print("  ", end="")
        if _log_file:
            _log_file.write("  ")

    for chunk in response:
        delta_obj = chunk.choices[0].delta
        delta = delta_obj.content or ""
        if show_stream:
            print(delta, end="", flush=True)
            if _log_file:
                _log_file.write(delta)
                _log_file.flush()
        result += delta
        token_count += 1

        for tool_call in delta_obj.tool_calls or []:
            index = tool_call.index
            existing = tool_calls.setdefault(index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            if tool_call.id:
                existing["id"] = tool_call.id
            if tool_call.function:
                if tool_call.function.name:
                    existing["function"]["name"] = tool_call.function.name
                if tool_call.function.arguments:
                    existing["function"]["arguments"] += tool_call.function.arguments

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

    return result, [tool_calls[key] for key in sorted(tool_calls)]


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
    "tool_calls": [
        {{"tool": "browser_fetch", "arguments": {{"url": "https://example.com"}}, "why": "short reason"}},
        ...
    ],
  "spawn": [
    {{"role": "Agent Role", "goal": "specific goal for this agent", "tools": ["tool1"]}},
    ...
  ],
  "done": true or false
}}

Rules:
- Use tool_calls when you need external evidence before finishing.
- Only call tools that are actually available to you.
- Prefer browser_fetch when the page is dynamic, logged-in, or needs screenshots and HTML evidence.
- "spawn" is a list of NEW agents to create if more work is needed. Empty list [] if none needed.
- "done" is true only when your specific goal is fully satisfied.
- Be specific in spawn goals — each spawned agent should have a narrow, actionable goal.
- Do NOT spawn agents for work you can do yourself.
- Respond ONLY with the JSON. No extra text before or after."""

    def available_tool_specs(self) -> list:
        specs = []
        for tool_name in self.tools:
            if tool_name not in TOOL_REGISTRY:
                continue
            spec = TOOL_REGISTRY[tool_name]
            specs.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool_name,
                        "description": spec["description"],
                        "parameters": spec["parameters"],
                    },
                }
            )
        return specs

    def _parse_json_result(self, raw: str) -> dict:
        result = None

        try:
            result = json.loads(raw.strip())
            log_success("JSON parsed directly")
        except json.JSONDecodeError:
            pass

        if not isinstance(result, dict):
            try:
                match = re.search(r'\{[\s\S]*\}', raw)
                if match:
                    result = json.loads(match.group())
                    log_success("JSON extracted via regex and parsed")
                else:
                    log_warn("No JSON block found in response")
            except json.JSONDecodeError as exc:
                log_warn(f"Regex JSON parse also failed: {exc}")

        if not isinstance(result, dict):
            try:
                cleaned = re.sub(r'```(?:json)?', '', raw).strip().strip('`')
                result = json.loads(cleaned)
                log_success("JSON parsed after stripping markdown fences")
            except json.JSONDecodeError as exc:
                log_warn(f"Markdown-stripped parse also failed: {exc}")

        if not isinstance(result, dict):
            log_warn("All JSON parse attempts failed. Using raw output as fallback.")
            log_warn(f"Raw was: {str(raw)[:500]}")
            result = {
                "thinking": "JSON parse failed — raw response used",
                "output": str(raw),
                "tool_calls": [],
                "spawn": [],
                "done": True
            }

        result.setdefault("thinking", "")
        result.setdefault("output", "")
        result.setdefault("tool_calls", [])
        result.setdefault("spawn", [])
        result.setdefault("done", True)

        if not isinstance(result["tool_calls"], list):
            result["tool_calls"] = []
        if not isinstance(result["spawn"], list):
            log_warn("spawn was not a list, resetting to []")
            result["spawn"] = []
        if not isinstance(result["output"], str):
            result["output"] = str(result["output"])

        return result

    def _execute_tool_calls(self, tool_requests: list) -> list:
        results = []
        for request in tool_requests:
            tool_name = request.get("tool")
            args = request.get("arguments", {})
            if tool_name not in TOOL_REGISTRY:
                error_text = f"[UNKNOWN_TOOL] {tool_name}"
                log_warn(error_text)
                results.append({"tool": tool_name, "arguments": args, "result": error_text})
                continue
            try:
                handler = TOOL_REGISTRY[tool_name]["handler"]
                tool_result = handler(**args)
            except TypeError as exc:
                tool_result = f"[TOOL_ARGUMENT_ERROR] {exc}"
            except Exception as exc:
                tool_result = f"[TOOL_EXECUTION_ERROR] {exc}"
            log_tool(tool_name, args, tool_result)
            results.append({"tool": tool_name, "arguments": args, "result": tool_result})
        return results

    def _format_tool_context(self, tool_results: list) -> str:
        lines = []
        for index, item in enumerate(tool_results, 1):
            payload = _normalize_tool_payload(item["result"])
            lines.append(f"Tool result {index}: {item['tool']}")
            lines.append(f"Arguments: {json.dumps(item['arguments'], ensure_ascii=False)}")
            lines.append(f"Summary:\n{_payload_to_summary(payload)}")
        return "\n".join(lines)

    def _build_follow_up_base_prompt(self, context: str) -> str:
        trimmed_context = _truncate_text(context, MAX_CONTEXT_CHARS)
        return (
            f"Context so far:\n{trimmed_context}\n\n"
            f"Your goal: {self.goal}\n\n"
            f"You previously requested tools. Use the evidence below to continue."
        )

    def run(self, context: str) -> dict:
        indent = "  " * self.depth
        log_section(f"{indent}🤖 AGENT: {self.role}  [depth={self.depth}]")
        log_info(f"Role  : {self.role}")
        log_info(f"Goal  : {self.goal}")
        log_info(f"Tools : {self.tools}")
        log_info(f"Depth : {self.depth}")

        user_prompt = f"Context so far:\n{context}\n\nNow execute your goal: {self.goal}"

        raw, native_tool_calls = call_llm(
            label=f"{self.role} @ depth {self.depth}",
            system_prompt=self.system_prompt(),
            user_prompt=user_prompt,
            show_stream=False,
            tools=self.available_tool_specs(),
        )

        log_info(f"Parsing JSON response from {self.role}...")
        log_info(f"Raw response length: {len(raw)} chars")

        if native_tool_calls and not raw.strip():
            result = {
                "thinking": "Model issued native tool calls before returning JSON.",
                "output": "",
                "tool_calls": [],
                "spawn": [],
                "done": False,
            }
        else:
            result = self._parse_json_result(raw)

        if native_tool_calls:
            converted = []
            for call in native_tool_calls:
                function_meta = call.get("function", {})
                arguments_text = function_meta.get("arguments", "") or "{}"
                try:
                    arguments = json.loads(arguments_text)
                except json.JSONDecodeError:
                    arguments = {}
                converted.append(
                    {
                        "tool": function_meta.get("name"),
                        "arguments": arguments,
                        "why": "native tool call",
                    }
                )
            if converted:
                result["tool_calls"] = converted

        aggregated_tool_results = []
        for iteration in range(MAX_TOOL_ITERATIONS):
            pending_tool_calls = result.get("tool_calls", [])
            if not pending_tool_calls:
                break

            log_info(f"Executing {len(pending_tool_calls)} tool call(s) for {self.role}, pass {iteration + 1}")
            tool_results = self._execute_tool_calls(pending_tool_calls)
            aggregated_tool_results.extend(tool_results)

            evidence_chunks, evidence_paths = _build_tool_evidence_chunks(tool_results)
            log_info(f"Prepared {len(evidence_chunks)} evidence chunk(s) for follow-up analysis")

            chunk_summaries = []
            for chunk_index, evidence_chunk in enumerate(evidence_chunks, 1):
                follow_up_prompt = (
                    f"{self._build_follow_up_base_prompt(context)}\n\n"
                    f"Evidence chunk {chunk_index} of {len(evidence_chunks)}:\n"
                    f"{evidence_chunk}\n\n"
                    f"Respond in the required JSON format. If more evidence is still needed after this chunk, use tool_calls."
                )
                raw, _ = call_llm(
                    label=f"{self.role} follow-up chunk {chunk_index} @ depth {self.depth}",
                    system_prompt=self.system_prompt(),
                    user_prompt=follow_up_prompt,
                    show_stream=False,
                    image_paths=evidence_paths,
                    tools=self.available_tool_specs(),
                )
                if raw.strip():
                    chunk_result = self._parse_json_result(raw)
                else:
                    chunk_result = {
                        "thinking": "Chunk follow-up returned no JSON content.",
                        "output": evidence_chunk,
                        "tool_calls": [],
                        "spawn": [],
                        "done": chunk_index == len(evidence_chunks),
                    }
                chunk_summaries.append(chunk_result)
                if chunk_result.get("tool_calls"):
                    result = chunk_result
                    break
            else:
                if len(chunk_summaries) == 1:
                    result = chunk_summaries[0]
                else:
                    synthesis_lines = []
                    for chunk_index, chunk_result in enumerate(chunk_summaries, 1):
                        synthesis_lines.append(f"Chunk {chunk_index} output:")
                        synthesis_lines.append(chunk_result.get("output", ""))
                    synthesis_prompt = (
                        f"{self._build_follow_up_base_prompt(context)}\n\n"
                        f"Combine the evidence chunk analyses below into one final JSON response.\n\n"
                        f"{'\n\n'.join(synthesis_lines)}"
                    )
                    raw, _ = call_llm(
                        label=f"{self.role} chunk synthesis @ depth {self.depth}",
                        system_prompt=self.system_prompt(),
                        user_prompt=synthesis_prompt,
                        show_stream=False,
                        image_paths=evidence_paths,
                        tools=self.available_tool_specs(),
                    )
                    if raw.strip():
                        result = self._parse_json_result(raw)
                    else:
                        result = {
                            "thinking": "Chunk synthesis returned no JSON content.",
                            "output": "\n\n".join(synthesis_lines),
                            "tool_calls": [],
                            "spawn": [],
                            "done": True,
                        }

        if aggregated_tool_results:
            result["tool_results"] = aggregated_tool_results

        # Log parsed fields
        _write(f"\n  [PARSED] RESULT for [{self.role}]:")
        _write(f"     thinking : {str(result.get('thinking', ''))[:300]}")
        _write(f"     output   : {str(result.get('output', ''))[:300]}")
        _write(f"     done     : {result.get('done')}")
        _write(f"     tool_calls: {len(result.get('tool_calls', []))} pending")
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

    def build_context(self) -> str:
        if not self.all_outputs:
            return "No prior context."
        context = "\n\n".join([
            f"[{o['role']} @ depth {o['depth']}]: {o['output']}"
            for o in self.all_outputs[-5:]
        ])
        log_info(f"Context built from last {min(5, len(self.all_outputs))} agent output(s), {len(context)} chars")
        return context

    def resolve_tools(self, tools: list | None) -> list:
        resolved = []
        for tool_name in (tools or []):
            if tool_name not in resolved:
                resolved.append(tool_name)
        for tool_name in DEFAULT_WEB_TOOLS:
            if tool_name not in resolved:
                resolved.append(tool_name)
        return resolved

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

        resolved_tools = self.resolve_tools(tools)
        agent = Agent(role=role, goal=goal, tools=resolved_tools, depth=depth)
        self.agent_log.append({
            "num": agent_num,
            "role": role,
            "goal": goal,
            "depth": depth,
            "tools": resolved_tools,
        })

        result = agent.run(self.build_context())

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

        self.run_agent(
            role="Planner",
            goal=f"Break down this goal into sub-tasks and spawn the right agents: {goal}",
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
        )[0]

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
            _write(f"  {indent}      Tools: {', '.join(log.get('tools', []))[:120]}")
        log_divider("═")


# ─── RUN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Pass task as command-line arg, or edit default here
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
    else:
        task = '''
I have 50,000 rupees to keep for investment. Fiverr with scraping as evidence find a person who can do within that budget a no vigilence needed project earnign money from day 1 greater ROI, faster ROI.
'''

    orchestrator = Orchestrator()
    orchestrator.kickoff(task)
    orchestrator.summary()