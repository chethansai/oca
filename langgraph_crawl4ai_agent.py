import asyncio
import json
import os
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph, add_messages
from langchain_core.messages import AIMessage, HumanMessage, BaseMessage, ToolMessage
from langchain_core.tools import tool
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


async def crawl_url(url: str, session_id: str = "langgraph_shared") -> str:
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
    payload = {
        "url": result.url,
        "success": result.success,
        "markdown": getattr(result.markdown, "raw_markdown", "") if getattr(result, "markdown", None) else "",
        "html": result.cleaned_html,
        "links": result.links,
        "error": result.error_message,
    }
    return json.dumps(payload, ensure_ascii=False)[:12000]


def extract_listing_urls(text: str, limit: int = 5) -> list[str]:
    matches = re.findall(r'https://app\.acquire\.com/startup/[^\s"\)]+', text or "")
    urls: list[str] = []
    for match in matches:
        if match not in urls:
            urls.append(match)
        if len(urls) >= limit:
            break
    return urls


@tool
def crawl(url: str) -> str:
    """Crawl a dynamic or authenticated page using Crawl4AI and return a structured payload."""
    return asyncio.run(crawl_url(url))


@tool
def crawl_listing_details(source_text: str) -> str:
    """Extract listing detail URLs from a prior crawl result and fetch them."""
    urls = extract_listing_urls(source_text, limit=5)
    results = []
    for url in urls:
        results.append({"url": url, "detail": asyncio.run(crawl_url(url))})
    return json.dumps(results, ensure_ascii=False)[:12000]


TOOLS = {tool_.name: tool_ for tool_ in [crawl, crawl_listing_details]}


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def call_model(state: AgentState) -> AgentState:
    messages = state["messages"]
    prompt = "\n".join(
        message.content if isinstance(message.content, str) else str(message.content)
        for message in messages
    )
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": (
                    "You are a LangGraph browser research agent. Use tool calls when browsing is needed. "
                    "If you find Acquire listing pages, call crawl_listing_details on the result before concluding.\n\n"
                    + prompt
                ),
            }
        ],
        stream=True,
    )
    content = ""
    for chunk in response:
        content += chunk.choices[0].delta.content or ""

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return {"messages": [AIMessage(content=content)]}

    tool_calls = parsed.get("tool_calls", [])
    if tool_calls:
        return {
            "messages": [
                AIMessage(
                    content=parsed.get("thinking", ""),
                    tool_calls=[
                        {
                            "name": tool_call["tool"],
                            "args": tool_call.get("args", {}),
                            "id": f"tool_{index}",
                        }
                        for index, tool_call in enumerate(tool_calls)
                    ],
                )
            ]
        }
    return {"messages": [AIMessage(content=parsed.get("output", content))]}


def call_tools(state: AgentState) -> AgentState:
    last_message = state["messages"][-1]
    outputs: list[BaseMessage] = []
    for tool_call in getattr(last_message, "tool_calls", []):
        tool_name = tool_call["name"]
        tool_args = tool_call.get("args", {})
        result = TOOLS[tool_name].invoke(tool_args)
        outputs.append(ToolMessage(content=result, tool_call_id=tool_call["id"]))
    return {"messages": outputs}


def should_continue(state: AgentState):
    last_message = state["messages"][-1]
    if getattr(last_message, "tool_calls", None):
        return "tools"
    return END


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", call_tools)
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", should_continue)
    graph.add_edge("tools", "agent")
    return graph.compile()


if __name__ == "__main__":
    app = build_graph()
    result = app.invoke(
        {
            "messages": [
                HumanMessage(
                    content="Browse Acquire.com all listings, open visible startup detail pages, and return exact detail URLs with visible metrics."
                )
            ]
        }
    )
    for message in result["messages"]:
        print(message)