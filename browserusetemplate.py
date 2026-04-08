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

call_counter = 0  # global LLM call tracker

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
  "spawn": [
    {{"role": "Agent Role", "goal": "specific goal for this agent", "tools": ["tool1"]}},
    ...
  ],
  "done": true or false
}}

Rules:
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
        result.setdefault("spawn", [])
        result.setdefault("done", True)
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

You are an autonomous browsing agent with access to the MCP server at:
http://127.0.0.1:9000/mcp

Usually copilot in vscode access it with  mcp.json like this 
{
  "servers": {
    "browser-os": {
      "type": "http",
      "url": "http://127.0.0.1:9000/mcp"
    }
  }
}
you do whatever is required to open twitter.com in that adn take screenshot.

'''

    orchestrator = Orchestrator()
    orchestrator.kickoff(task)
    orchestrator.summary()