import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode


client = OpenAI(api_key="dummy", base_url="http://localhost:8669/v1")
MODEL = "oca/gpt-5.4"


@dataclass
class AgentTask:
    role: str
    goal: str
    tools: list[str] = field(default_factory=list)
    depth: int = 0


def call_llm(system_prompt: str, user_prompt: str) -> dict[str, Any]:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": f"{system_prompt}\n\n{user_prompt}",
            }
        ],
        stream=True,
    )

    content = ""
    for chunk in response:
        delta = chunk.choices[0].delta.content or ""
        content += delta

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return {
            "thinking": "Failed to parse JSON response.",
            "tool_calls": [],
            "output": content,
            "spawn": [],
            "done": True,
        }


def extract_listing_urls(payload: dict[str, Any], limit: int = 5) -> list[str]:
    urls: list[str] = []

    links = payload.get("links") or {}
    internal_links = links.get("internal") if isinstance(links, dict) else []
    if isinstance(internal_links, list):
        for item in internal_links:
            href = item.get("href") if isinstance(item, dict) else None
            if href and "/startup/" in href and href not in urls:
                urls.append(href)
            if len(urls) >= limit:
                return urls

    text_sources = [payload.get("markdown", ""), payload.get("html", "")]
    for text in text_sources:
        if not text:
            continue
        matches = re.findall(r'https://app\.acquire\.com/startup/[^\s"\)]+', text)
        for match in matches:
            if match not in urls:
                urls.append(match)
            if len(urls) >= limit:
                return urls

    return urls


async def crawl_page(crawler: AsyncWebCrawler, url: str, session_id: str) -> dict[str, Any]:
    config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        session_id=session_id,
        wait_until="domcontentloaded",
        screenshot=True,
        scan_full_page=True,
        delay_before_return_html=1.0,
    )
    result = await crawler.arun(url=url, config=config)
    return {
        "url": result.url,
        "success": result.success,
        "markdown": getattr(result.markdown, "raw_markdown", "") if getattr(result, "markdown", None) else "",
        "html": result.cleaned_html,
        "screenshot": result.screenshot,
        "links": result.links,
        "error": result.error_message,
    }


class Crawl4AIOrchestrator:
    def __init__(self, browser_config: BrowserConfig):
        self.browser_config = browser_config
        self.outputs: list[dict[str, Any]] = []

    def build_context(self) -> str:
        if not self.outputs:
            return "No prior outputs."
        return "\n\n".join(
            f"[{item['role']}]: {item['output']}" for item in self.outputs[-5:]
        )

    def system_prompt(self, agent: AgentTask) -> str:
        tools = ", ".join(agent.tools) if agent.tools else "none"
        return f"""
You are a {agent.role}.
Goal: {agent.goal}
Available tools: {tools}

You are part of a multi-agent workflow where agents may spawn additional agents for narrower subtasks.
If the task involves web browsing, use the provided crawl results and ask to spawn a sub-agent only when a narrower subproblem exists.
Treat the provided goal as actionable. Do not ask for clarification unless a required parameter truly blocks browsing.
If the goal already specifies a site, category, or extraction objective, begin browsing immediately.
If a browse page exposes listing cards or detail links, open those detail pages before concluding.

Return ONE JSON object:
{{
  "thinking": "internal reasoning",
    "tool_calls": [{{"tool": "crawl", "args": {{"url": "https://example.com"}}}}],
  "output": "concise evidence-based result",
  "spawn": [{{"role": "Sub Agent", "goal": "narrow task", "tools": ["crawl"]}}],
  "done": true
}}
"""

    async def run_agent(self, crawler: AsyncWebCrawler, agent: AgentTask) -> None:
        context = self.build_context()
        prompt = f"Context so far:\n{context}\n\nNow execute your goal: {agent.goal}"
        result = call_llm(self.system_prompt(agent), prompt)

        tool_outputs = []
        for tool_call in result.get("tool_calls", []):
            if tool_call.get("tool") == "crawl":
                url = tool_call.get("args", {}).get("url")
                if url:
                    crawl_result = await crawl_page(crawler, url, session_id="shared_session")
                    tool_outputs.append(crawl_result)

                    listing_urls = extract_listing_urls(crawl_result, limit=5)
                    for listing_url in listing_urls:
                        detail_result = await crawl_page(crawler, listing_url, session_id="shared_session")
                        tool_outputs.append(
                            {
                                "detail_url": listing_url,
                                "detail_result": detail_result,
                            }
                        )

        if tool_outputs:
            result["output"] = result.get("output", "") + "\n\n" + json.dumps(tool_outputs, ensure_ascii=False)[:4000]

        self.outputs.append(
            {
                "role": agent.role,
                "output": result.get("output", ""),
                "depth": agent.depth,
            }
        )

        for spawn in result.get("spawn", []):
            await self.run_agent(
                crawler,
                AgentTask(
                    role=spawn.get("role", "Sub Agent"),
                    goal=spawn.get("goal", ""),
                    tools=spawn.get("tools", ["crawl"]),
                    depth=agent.depth + 1,
                ),
            )

    async def kickoff(self, task: str) -> None:
        async with AsyncWebCrawler(config=self.browser_config) as crawler:
            planner = AgentTask(
                role="Planner",
                goal=task,
                tools=["crawl"],
                depth=0,
            )
            await self.run_agent(crawler, planner)
            print("\n=== FINAL OUTPUTS ===\n")
            for item in self.outputs:
                print(f"[{item['role']}]\n{item['output']}\n")


def build_browser_config() -> BrowserConfig:
    profile_path = os.environ.get("CRAWL4AI_PROFILE_PATH")
    cdp_url = os.environ.get("CRAWL4AI_CDP_URL")

    if cdp_url:
        return BrowserConfig(
            browser_mode="cdp",
            cdp_url=cdp_url,
            use_managed_browser=True,
            headless=False,
            verbose=True,
        )

    if profile_path:
        return BrowserConfig(
            headless=False,
            verbose=True,
            use_managed_browser=True,
            user_data_dir=profile_path,
            browser_type="chromium",
        )

    return BrowserConfig(
        headless=False,
        verbose=True,
        browser_type="chromium",
    )


async def main() -> None:
    task = (
        "Browse Acquire.com all listings using the already-open authenticated browser state if available, open visible startup detail pages, extract exact detail URLs and visible metrics, and return a shortlist with evidence."
    )
    orchestrator = Crawl4AIOrchestrator(build_browser_config())
    await orchestrator.kickoff(task)


if __name__ == "__main__":
    asyncio.run(main())