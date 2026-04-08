import json
import os
import re
import subprocess
import sys
import textwrap
import time
import urllib.request
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from openai import OpenAI


MODEL = "oca/gpt-5.4"
BASE_URL = "http://localhost:8669/v1"
CHROME_CDP = "http://localhost:9222"
MAX_DEPTH = 4
MAX_AGENTS = 20
MAX_HEALING_ATTEMPTS = 8
MAX_CONTEXT_CHARS = 16000
MAX_PREFLIGHT_TEXT_CHARS = 12000


client = OpenAI(api_key="dummy", base_url=BASE_URL)
call_counter = 0


_log_file = None
_smoketest_counter = 0


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def _write(text: str):
    print(text)
    if _log_file:
        _log_file.write(text + "\n")


def log_section(title: str, char: str = "=", width: int = 70):
    _write("\n" + char * width)
    _write(f"  {title}")
    _write(char * width)


def log_info(msg: str):
    _write(f"  [INFO]  [{ts()}] {msg}")


def log_warn(msg: str):
    _write(f"  [WARN]  [{ts()}] {msg}")


def log_success(msg: str):
    _write(f"  [OK]    [{ts()}] {msg}")


def log_prompt(label: str, text: str):
    _write("·" * 70)
    _write(f">> PROMPT [{label}]  @ {ts()}")
    _write("·" * 70)
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    _write("·" * 70)


def log_response(label: str, text: str):
    _write("·" * 70)
    _write(f"<< RESPONSE [{label}]  @ {ts()}")
    _write("·" * 70)
    for i, line in enumerate(text.splitlines(), 1):
        _write(f"  {i:>3} | {line}")
    _write("·" * 70)


def slugify(value: str, limit: int = 60) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()[:limit] or "task"


@dataclass
class RunArtifacts:
    run_dir: Path
    evidence_log: Path
    scripts_dir: Path
    html_dir: Path
    screenshots_dir: Path
    outputs_dir: Path
    revisions: list[Path] = field(default_factory=list)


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
class PreflightStatus:
    ai_ok: bool = False
    chrome_ok: bool = False
    fiverr_ok: bool = False
    notes: list[str] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)


def reset_smoketest_counter():
    global _smoketest_counter
    _smoketest_counter = 0


def next_smoketest_number() -> int:
    global _smoketest_counter
    _smoketest_counter += 1
    return _smoketest_counter


def init_run(task: str) -> RunArtifacts:
    global _log_file
    root = Path("logs") / "scraper_runtime"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = root / f"{slugify(task, 40)}__{stamp}"
    scripts_dir = run_dir / "scripts"
    html_dir = run_dir / "html"
    screenshots_dir = run_dir / "screenshots"
    outputs_dir = run_dir / "outputs"
    for path in [scripts_dir, html_dir, screenshots_dir, outputs_dir]:
        path.mkdir(parents=True, exist_ok=True)
    evidence_log = run_dir / "evidence.log"
    _log_file = evidence_log.open("w", encoding="utf-8", buffering=1)
    _write("=" * 70)
    _write("  SELF-HEALING SCRAPER RUNTIME")
    _write(f"  Task      : {task}")
    _write(f"  Run Dir   : {run_dir}")
    _write("=" * 70)
    return RunArtifacts(run_dir, evidence_log, scripts_dir, html_dir, screenshots_dir, outputs_dir)


def close_log():
    global _log_file
    if _log_file:
        _write("=" * 70)
        _write(f"  LOG CLOSED : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        _write("=" * 70)
        _log_file.close()
        _log_file = None


def append_evidence_heading(title: str):
    _write("")
    _write(f"## {title}")


def write_artifact(path: Path, content: str):
    path.write_text(content, encoding="utf-8")
    log_info(f"Artifact written: {path}")


def run_model_smoke_test() -> str:
    prompt = "who is president of india!"
    log_section("MODEL SMOKE TEST")
    log_info(f"Using prompt from ocaproxypythontemplate.py: {prompt}")
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        stream=True,
    )
    result = ""
    for chunk in response:
        result += chunk.choices[0].delta.content or ""
    append_evidence_heading("Model Smoke Test")
    _write(f"Prompt: {prompt}")
    _write(f"Response: {result.strip()}")
    return result.strip()


def get_chrome_ws_url() -> str:
    with urllib.request.urlopen(f"{CHROME_CDP}/json/version", timeout=5) as response:
        payload = json.loads(response.read())
    return payload["webSocketDebuggerUrl"]


def check_playwright_available() -> tuple[bool, str]:
    try:
        __import__("playwright")
    except ImportError as exc:
        return False, str(exc)
    return True, ""


def build_context(sections: list[str]) -> str:
    filtered = [section.strip() for section in sections if section and section.strip()]
    context = "\n\n".join(filtered)
    if len(context) > MAX_CONTEXT_CHARS:
        return context[-MAX_CONTEXT_CHARS:]
    return context


def summarize_preflight_evidence(items: list[PreflightEvidence]) -> str:
    sections = []
    for item in items:
        section = (
            f"[{item.label}]\n"
            f"URL: {item.url}\n"
            f"Title: {item.title}\n"
            f"Screenshot: {item.screenshot_path}\n"
            f"HTML: {item.html_path}\n"
            f"Notes: {item.notes}\n"
            f"Text:\n{item.text[:2500]}"
        )
        sections.append(section)
    return build_context(sections)


def build_preflight_script(task: str, target_url: str) -> str:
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
        TARGET_URL = {target_url!r}
        TASK_QUERY = {task!r}


        def get_ws_url() -> str:
            with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
                return json.loads(response.read())["webSocketDebuggerUrl"]


        def capture_page(page, slug, note=""):
            page.wait_for_timeout(2500)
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


        def open_first_task_card(page):
            selectors = [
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


        def main():
            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(get_ws_url())
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = context.new_page()
                evidence = []

                page.goto("https://www.google.com/", wait_until="domcontentloaded", timeout=45000)
                evidence.append(capture_page(page, "google_home", note="Google smoke test page"))

                page.goto("https://www.fiverr.com/", wait_until="domcontentloaded", timeout=45000)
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
                evidence.append(capture_page(page, "fiverr_search_results", note=f"Search query: {{TASK_QUERY}}"))

                opened = False
                selectors = [
                    "a[href*='/gig/']",
                    "a[data-impression-collected='true']",
                    "main a[href]",
                ]
                for selector in selectors:
                    locator = page.locator(selector)
                    count = locator.count()
                    for index in range(min(count, 8)):
                        href = locator.nth(index).get_attribute("href")
                        if href and "/gig/" in href:
                            locator.nth(index).click(timeout=5000)
                            opened = True
                            break
                    if opened:
                        break
                if opened:
                    evidence.append(capture_page(page, "fiverr_search_task", note="Opened first Fiverr search result matching task query"))

                (OUTPUT_DIR / "preflight.json").write_text(json.dumps({
                    "target_url": TARGET_URL,
                    "task_query": TASK_QUERY,
                    "signed_in": signed_in,
                    "homepage_task_opened": homepage_task_opened,
                    "evidence": evidence,
                }, indent=2), encoding="utf-8")
                page.close()


        if __name__ == "__main__":
            main()
        """
    ).strip() + "\n"


def call_llm(label: str, system_prompt: str, user_prompt: str) -> str:
    global call_counter
    call_counter += 1
    call_id = f"#{call_counter}"
    combined = f"{system_prompt}\n\n{user_prompt}"
    log_section(f"LLM CALL {call_id} - {label}", char="#")
    log_info(f"Model     : {MODEL}")
    log_info(f"Chars in  : {len(combined)}")
    log_prompt(f"CALL {call_id} - {label}", combined)
    started = time.time()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": combined}],
        stream=True,
    )
    result = ""
    for chunk in response:
        result += chunk.choices[0].delta.content or ""
    elapsed = time.time() - started
    log_info(f"Time taken: {elapsed:.2f}s")
    log_info(f"Chars out : {len(result)}")
    log_response(f"CALL {call_id} - {label}", result)
    return result


def parse_json_response(raw: str) -> dict:
    result = None
    try:
        result = json.loads(raw.strip())
    except json.JSONDecodeError:
        pass
    if not isinstance(result, dict):
        match = re.search(r"\{[\s\S]*\}", raw)
        if match:
            try:
                result = json.loads(match.group())
            except json.JSONDecodeError:
                result = None
    if not isinstance(result, dict):
        try:
            cleaned = re.sub(r"```(?:json)?", "", raw).strip().strip("`")
            result = json.loads(cleaned)
        except json.JSONDecodeError:
            result = None
    if not isinstance(result, dict):
        result = {
            "thinking": "JSON parse failed",
            "output": raw,
            "spawn": [],
            "done": True,
        }
    result.setdefault("thinking", "")
    result.setdefault("output", "")
    result.setdefault("spawn", [])
    result.setdefault("done", True)
    result.setdefault("script_code", "")
    result.setdefault("run_command", "")
    result.setdefault("analysis", "")
    result.setdefault("patch_instructions", "")
    result.setdefault("execute", False)
    result.setdefault("needs_healing", False)
    if not isinstance(result["spawn"], list):
        result["spawn"] = []
    return result


def default_script_template(task: str) -> str:
    return textwrap.dedent(
        f"""
        import json
        import os
        import urllib.request
        from pathlib import Path

        from playwright.sync_api import sync_playwright


        OUTPUT_DIR = Path(os.environ["SCRAPER_OUTPUT_DIR"])
        HTML_DIR = Path(os.environ["SCRAPER_HTML_DIR"])
        SCREENSHOT_DIR = Path(os.environ["SCRAPER_SCREENSHOT_DIR"])
        TARGET_URL = os.environ.get("SCRAPER_TARGET_URL", "https://www.fiverr.com/")


        def get_ws_url() -> str:
            with urllib.request.urlopen("http://localhost:9222/json/version", timeout=5) as response:
                return json.loads(response.read())["webSocketDebuggerUrl"]


        def main():
            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(get_ws_url())
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                page = context.new_page()
                page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3000)
                title = page.title()
                text = page.inner_text("body")
                html = page.content()
                screenshot_path = SCREENSHOT_DIR / "attempt.png"
                page.screenshot(path=str(screenshot_path), full_page=True)
                (OUTPUT_DIR / "result.json").write_text(json.dumps({{
                    "task": {task!r},
                    "target_url": TARGET_URL,
                    "title": title,
                    "text": text[:8000],
                    "html_path": str(HTML_DIR / "page.html"),
                    "screenshot_path": str(screenshot_path)
                }}, indent=2), encoding="utf-8")
                (HTML_DIR / "page.html").write_text(html, encoding="utf-8")
                print("TITLE:", title)
                print("TEXT_PREVIEW:", text[:1000])
                page.close()


        if __name__ == "__main__":
            main()
        """
    ).strip() + "\n"


class Agent:
    def __init__(self, role: str, goal: str, tools: list[str] | None = None, depth: int = 0):
        self.role = role
        self.goal = goal
        self.tools = tools or []
        self.depth = depth

    def system_prompt(self) -> str:
        tools_str = ", ".join(self.tools) if self.tools else "none"
        return f"""You are a {self.role}.
Your goal: {self.goal}
Available tools: {tools_str}

You are part of a self-healing scraping runtime. You may decompose work into child agents, but executable scraping must be expressed as Python code to be saved and run by the orchestrator.

Return exactly one JSON object with this shape:
{{
  "thinking": "internal reasoning summary",
  "output": "human-meaningful result summary",
  "analysis": "what the orchestrator should understand about the evidence",
  "script_code": "python script to save and run, or empty string",
  "run_command": "command to execute the saved script, or empty string",
  "execute": true,
  "needs_healing": false,
  "patch_instructions": "if healing is required, explain what to change",
  "spawn": [
    {{"role": "Agent Role", "goal": "specific child goal", "tools": ["tool1"]}}
  ],
  "done": false
}}

Rules:
- Only emit JSON.
- If code execution is needed, provide Python in script_code and set execute=true.
- If evidence shows failure, set needs_healing=true and describe the fix in patch_instructions.
- Use spawn only for narrower subproblems.
"""

    def run(self, context: str) -> dict:
        raw = call_llm(
            label=f"{self.role} @ depth {self.depth}",
            system_prompt=self.system_prompt(),
            user_prompt=f"Context so far:\n{context}\n\nNow execute your goal: {self.goal}",
        )
        return parse_json_response(raw)


class HealingOrchestrator:
    def __init__(self, task: str, target_url: str | None = None):
        self.task = task
        self.target_url = target_url or "https://www.fiverr.com/"
        self.total_agents = 0
        self.agent_log = []
        self.all_outputs = []
        self.artifacts: RunArtifacts | None = None
        self.healing_attempts = 0
        self.preflight_items: list[PreflightEvidence] = []
        self.model_smoke_response = ""
        self.preflight_status = PreflightStatus()

    def record_smoketest(self, name: str, passed: bool, detail: str = "") -> dict:
        number = next_smoketest_number()
        status = "PASS" if passed else "FAIL"
        entry = {
            "number": number,
            "name": name,
            "status": status,
            "detail": detail,
        }
        self.preflight_status.results.append(entry)
        line = f"SMOKETEST {number}: {status} - {name}"
        _write(line)
        if detail:
            _write(f"SMOKETEST {number} DETAIL: {detail}")
        return entry

    def log_smoketest_summary(self):
        append_evidence_heading("SMOKETESTSALL RESULTS")
        if not self.preflight_status.results:
            _write("No smoke tests were recorded.")
            return
        for entry in self.preflight_status.results:
            _write(f"SMOKETEST {entry['number']}: {entry['status']} - {entry['name']}")
            if entry["detail"]:
                _write(f"SMOKETEST {entry['number']} DETAIL: {entry['detail']}")

    def build_context(self) -> str:
        sections = [
            f"Task: {self.task}",
            f"Target URL: {self.target_url}",
        ]
        if self.model_smoke_response:
            sections.append(f"Model smoke test response: {self.model_smoke_response}")
        if self.preflight_status.notes:
            sections.append("Preflight status notes:\n" + "\n".join(self.preflight_status.notes))
        if self.preflight_items:
            sections.append("Preflight evidence:\n" + summarize_preflight_evidence(self.preflight_items))
        sections.extend(
            f"[{item['role']} @ depth {item['depth']}]\n{item['output']}"
            for item in self.all_outputs[-8:]
        )
        if self.artifacts:
            sections.append(f"Evidence log path: {self.artifacts.evidence_log}")
        return build_context(sections)

    def write_script_revision(self, script_code: str) -> Path:
        assert self.artifacts is not None
        revision_num = len(self.artifacts.revisions) + 1
        path = self.artifacts.scripts_dir / f"revision_{revision_num:02d}.py"
        write_artifact(path, script_code)
        self.artifacts.revisions.append(path)
        append_evidence_heading(f"Generated Script Revision {revision_num}")
        _write(script_code)
        return path

    def execute_script(self, script_path: Path) -> dict:
        assert self.artifacts is not None
        append_evidence_heading(f"Execution {self.healing_attempts + 1}")
        env = os.environ.copy()
        env.update(
            {
                "SCRAPER_OUTPUT_DIR": str(self.artifacts.outputs_dir),
                "SCRAPER_HTML_DIR": str(self.artifacts.html_dir),
                "SCRAPER_SCREENSHOT_DIR": str(self.artifacts.screenshots_dir),
                "SCRAPER_TARGET_URL": self.target_url,
            }
        )
        command = [sys.executable, str(script_path)]
        _write(f"Run Command: {' '.join(command)}")
        started = time.time()
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            cwd=str(Path.cwd()),
            env=env,
        )
        elapsed = time.time() - started
        stdout_path = self.artifacts.outputs_dir / f"stdout_attempt_{self.healing_attempts + 1:02d}.txt"
        stderr_path = self.artifacts.outputs_dir / f"stderr_attempt_{self.healing_attempts + 1:02d}.txt"
        write_artifact(stdout_path, completed.stdout)
        write_artifact(stderr_path, completed.stderr)
        _write(f"Exit Code: {completed.returncode}")
        _write("### Stdout")
        _write(completed.stdout.strip() or "<empty>")
        _write("### Stderr")
        _write(completed.stderr.strip() or "<empty>")
        _write(f"Execution Time Seconds: {elapsed:.2f}")
        result_json_path = self.artifacts.outputs_dir / "result.json"
        html_files = sorted(self.artifacts.html_dir.glob("*.html"))
        screenshots = sorted(self.artifacts.screenshots_dir.glob("*.png"))
        result_payload = {}
        if result_json_path.exists():
            try:
                result_payload = json.loads(result_json_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                result_payload = {"raw": result_json_path.read_text(encoding="utf-8")}
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "result_payload": result_payload,
            "html_files": [str(path) for path in html_files],
            "screenshots": [str(path) for path in screenshots],
        }

    def smoketestsall(self):
        assert self.artifacts is not None
        reset_smoketest_counter()
        append_evidence_heading("Runtime Checks")

        ok, reason = check_playwright_available()
        if not ok:
            self.record_smoketest("Playwright import", False, reason)
            self.preflight_status.notes.append("Playwright import failed.")
            self.log_smoketest_summary()
            raise RuntimeError("playwright is required. Install dependencies before running this runtime.")
        self.record_smoketest("Playwright import", True, "playwright import available")

        self.model_smoke_response = run_model_smoke_test()
        self.preflight_status.ai_ok = bool(self.model_smoke_response)
        if self.preflight_status.ai_ok:
            self.preflight_status.notes.append("AI smoke test succeeded.")
            self.record_smoketest("AI endpoint response", True, self.model_smoke_response[:200])
        else:
            self.preflight_status.notes.append("AI smoke test returned empty output.")
            self.record_smoketest("AI endpoint response", False, "empty model response")

        append_evidence_heading("Chrome CDP Check")
        try:
            ws_url = get_chrome_ws_url()
            self.record_smoketest("Chrome CDP reachable", True, ws_url)
        except Exception as exc:
            self.preflight_status.notes.append(f"Chrome CDP check failed: {exc}")
            self.record_smoketest("Chrome CDP reachable", False, str(exc))
            self.log_smoketest_summary()
            raise

        _write(f"WebSocketDebuggerUrl: {ws_url}")
        append_evidence_heading("Preflight Script")
        preflight_code = build_preflight_script(self.task, self.target_url)
        preflight_path = self.artifacts.scripts_dir / "preflight.py"
        write_artifact(preflight_path, preflight_code)
        result = self.execute_script(preflight_path)
        if result["returncode"] != 0:
            self.preflight_status.notes.append("Browser preflight script failed.")
            self.record_smoketest("Google capture and browser preflight", False, f"preflight.py exit code {result['returncode']}")
            self.record_smoketest("Fiverr homepage and task capture", False, "browser preflight did not complete")
            self.log_smoketest_summary()
            raise RuntimeError("Preflight browser checks failed before main task execution.")
        preflight_json_path = self.artifacts.outputs_dir / "preflight.json"
        if not preflight_json_path.exists():
            self.record_smoketest("Google capture and browser preflight", False, "preflight.json missing")
            self.record_smoketest("Fiverr homepage and task capture", False, "preflight.json missing")
            self.log_smoketest_summary()
            raise RuntimeError("Preflight script did not produce preflight.json")
        payload = json.loads(preflight_json_path.read_text(encoding="utf-8"))
        self.preflight_items = [PreflightEvidence(**item) for item in payload.get("evidence", [])]
        self.preflight_status.chrome_ok = True
        self.preflight_status.fiverr_ok = any(item.label.startswith("fiverr_") for item in self.preflight_items)
        self.preflight_status.notes.append(f"Chrome preflight succeeded with {len(self.preflight_items)} captured pages.")
        google_ok = any(item.label == "google_home" for item in self.preflight_items)
        self.record_smoketest(
            "Google capture and browser preflight",
            google_ok,
            f"captured pages: {len(self.preflight_items)}"
        )
        if self.preflight_status.fiverr_ok:
            self.preflight_status.notes.append("Fiverr evidence was captured before planning.")
        self.record_smoketest(
            "Fiverr homepage and task capture",
            self.preflight_status.fiverr_ok,
            "fiverr evidence captured" if self.preflight_status.fiverr_ok else "no fiverr evidence captured"
        )
        append_evidence_heading("Preflight Summary")
        _write(json.dumps(payload, ensure_ascii=False, indent=2))
        self.log_smoketest_summary()
        return ws_url

    def build_evidence_context(self, execution_result: dict) -> str:
        payload = execution_result.get("result_payload", {})
        html_excerpt = ""
        if execution_result["html_files"]:
            html_excerpt = Path(execution_result["html_files"][-1]).read_text(encoding="utf-8")[:4000]
        sections = [
            f"Return code: {execution_result['returncode']}",
            "Stdout:\n" + execution_result["stdout"][:4000],
            "Stderr:\n" + execution_result["stderr"][:4000],
            "Result payload:\n" + json.dumps(payload, ensure_ascii=False, indent=2)[:4000],
            "HTML excerpt:\n" + html_excerpt,
            "Screenshots:\n" + "\n".join(execution_result["screenshots"]),
        ]
        return build_context(sections)

    def heal_script(self, previous_script: str, execution_result: dict) -> str:
        evidence_context = self.build_evidence_context(execution_result)
        healing_prompt = textwrap.dedent(
            f"""
            The previous scraper script failed or needs improvement.

            Previous script:
            {previous_script}

            Execution evidence:
            {evidence_context}

            Return only JSON with keys: thinking, output, analysis, script_code, run_command, execute, needs_healing, patch_instructions, spawn, done.
            The script_code must be a full corrected Python script that still uses Playwright over the existing Chrome CDP session at http://localhost:9222.
            """
        ).strip()
        raw = call_llm("HEALING", "You are a scraping self-heal agent.", healing_prompt)
        parsed = parse_json_response(raw)
        return parsed.get("script_code") or previous_script

    def run_execution_loop(self, script_code: str) -> dict:
        latest_code = script_code or default_script_template(self.task)
        last_result = None
        while True:
            script_path = self.write_script_revision(latest_code)
            last_result = self.execute_script(script_path)
            success = last_result["returncode"] == 0 and bool(last_result.get("result_payload") or last_result["html_files"])
            if success:
                append_evidence_heading("Execution Outcome")
                _write("Status: success")
                return last_result
            self.healing_attempts += 1
            append_evidence_heading("Healing Decision")
            _write(f"Healing attempt: {self.healing_attempts}")
            if self.healing_attempts >= MAX_HEALING_ATTEMPTS:
                response = input("Healing attempts reached 8. Continue? [y/N]: ").strip().lower()
                if response not in {"y", "yes"}:
                    _write("Operator chose to stop healing.")
                    return last_result
            latest_code = self.heal_script(latest_code, last_result)

    def run_agent(self, role: str, goal: str, tools: list[str], depth: int):
        if depth > MAX_DEPTH or self.total_agents >= MAX_AGENTS:
            return
        self.total_agents += 1
        agent = Agent(role=role, goal=goal, tools=tools, depth=depth)
        result = agent.run(self.build_context())
        self.agent_log.append({"role": role, "goal": goal, "depth": depth})
        self.all_outputs.append({"role": role, "output": result.get("output", ""), "depth": depth})
        append_evidence_heading(f"Agent {role} Depth {depth}")
        _write(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("execute") or result.get("script_code"):
            execution_result = self.run_execution_loop(result.get("script_code") or default_script_template(self.task))
            evidence_summary = self.build_evidence_context(execution_result)
            self.all_outputs.append({"role": f"{role} Execution", "output": evidence_summary, "depth": depth})
        for spawn in result.get("spawn", []):
            self.run_agent(
                spawn.get("role", "Worker Agent"),
                spawn.get("goal", ""),
                spawn.get("tools", []),
                depth + 1,
            )

    def kickoff(self):
        self.artifacts = init_run(self.task)
        append_evidence_heading("Task")
        _write(self.task)
        try:
            self.smoketestsall()
        except Exception as exc:
            self.preflight_status.notes.append(f"smoketestsall failed: {exc}")
            close_log()
            raise
        self.run_agent(
            role="Planner",
            goal=(
                "Before the main task, confirm smoketestsall succeeded, use the captured Google and Fiverr evidence, "
                f"and then break down this scraping goal into executable work with evidence-driven self-healing: {self.task}"
            ),
            tools=["agent_spawning", "script_generation", "execution_analysis", "self_healing"],
            depth=0,
        )
        append_evidence_heading("Final Synthesis")
        synthesis = call_llm(
            "FINAL SYNTHESIS",
            "You are a final report synthesizer for a self-healing scraper runtime.",
            f"Task: {self.task}\n\nEvidence:\n{self.build_context()}\n\nWrite a concise final report.",
        )
        _write(synthesis)
        close_log()


def main():
    task = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else "Scrape Fiverr with evidence using the logged-in Chrome session."
    orchestrator = HealingOrchestrator(task=task)
    orchestrator.kickoff()


if __name__ == "__main__":
    main()