import asyncio
import json
import os
import re

from crewai import Agent, Task, Crew, Process
from crewai.tools import BaseTool
from openai import OpenAI

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode


client = OpenAI(api_key="dummy", base_url="http://localhost:8669/v1")
MODEL = "oca/gpt-5.4"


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

    return BrowserConfig(headless=False, verbose=True, browser_type="chromium")


async def crawl_url(url: str, session_id: str = "crewai_shared") -> dict:
    config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        session_id=session_id,
        wait_until="domcontentloaded",
        screenshot=True,
        scan_full_page=True,
        delay_before_return_html=1.0,
    )
    async with AsyncWebCrawler(config=build_browser_config()) as crawler:
        result = await crawler.arun(url=url, config=config)
    return {
        "url": result.url,
        "success": result.success,
        "markdown": getattr(result.markdown, "raw_markdown", "") if getattr(result, "markdown", None) else "",
        "html": result.cleaned_html,
        "links": result.links,
        "error": result.error_message,
    }


class Crawl4AITool(BaseTool):
    name: str = "crawl4ai_crawl"
    description: str = "Crawl a dynamic or authenticated page with Crawl4AI and return structured content."

    def _run(self, url: str) -> str:
        return json.dumps(asyncio.run(crawl_url(url)), ensure_ascii=False)[:12000]


class Crawl4AIDetailTool(BaseTool):
    name: str = "crawl4ai_listing_details"
    description: str = "Extract Acquire startup URLs from prior content and fetch detail pages."

    def _run(self, source_text: str) -> str:
        matches = re.findall(r'https://app\.acquire\.com/startup/[^\s"\)]+', source_text or "")
        urls = []
        for match in matches:
            if match not in urls:
                urls.append(match)
            if len(urls) >= 5:
                break
        details = []
        for url in urls:
            details.append({"url": url, "detail": asyncio.run(crawl_url(url))})
        return json.dumps(details, ensure_ascii=False)[:12000]


browser_agent = Agent(
    role="Browser Researcher",
    goal="Browse dynamic/authenticated pages and collect real evidence with URLs.",
    backstory="Uses Crawl4AI with persistent browser state for real web extraction.",
    tools=[Crawl4AITool(), Crawl4AIDetailTool()],
    verbose=True,
)

detail_agent = Agent(
    role="Listing Detail Analyst",
    goal="Open listing detail pages and extract visible metrics, not just teaser grids.",
    backstory="Specializes in drilling from listings pages into individual detail pages.",
    tools=[Crawl4AITool(), Crawl4AIDetailTool()],
    verbose=True,
)

synthesis_agent = Agent(
    role="Synthesis Analyst",
    goal="Summarize findings with exact URLs, visible metrics, and clear evidence.",
    backstory="Converts crawl outputs into shortlist-ready structured conclusions.",
    verbose=True,
)


task_1 = Task(
    description="Browse Acquire.com all listings and collect rendered listing-page evidence.",
    expected_output="Structured crawl evidence from the listing pages.",
    agent=browser_agent,
)

task_2 = Task(
    description="From the listing-page evidence, open visible startup detail URLs and collect exact page-level metrics.",
    expected_output="Detail-page evidence with exact startup URLs and visible metrics.",
    agent=detail_agent,
)

task_3 = Task(
    description="Create a shortlist using only observed evidence and exact URLs.",
    expected_output="A concise shortlist with URLs, evidence, and risks.",
    agent=synthesis_agent,
)


if __name__ == "__main__":
    crew = Crew(
        agents=[browser_agent, detail_agent, synthesis_agent],
        tasks=[task_1, task_2, task_3],
        process=Process.sequential,
        verbose=True,
    )
    result = crew.kickoff()
    print(result)