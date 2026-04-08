# Scraping Workflow Instructions

This workspace uses a Chrome-CDP-based scraping orchestrator.

## Core Rules

1. Use the already-open logged-in Chrome session when a page is dynamic, authenticated, or visually rendered.
2. Do not stop at category pages, browse grids, or teaser cards if clickable detail pages exist.
3. Capture screenshots during important browsing steps and include them in model context.
4. Prefer real page evidence over inferred summaries.
5. When listing candidates are found, open each relevant detail page and extract detail-level data before ranking or recommending.

## Recommended Tool Order

1. Use `chrome_fetch` for general dynamic page extraction.
2. If a page exposes multiple listing cards or teasers, extract the candidate URLs.
3. Use `extract_and_fetch_listing_details` to drill into the detail pages.
4. Use RAG chunking only after the correct detail-page content has been collected.

## Output Expectations

Final outputs should:

- include exact detail URLs whenever available
- separate observed facts from interpretation
- mention if only teaser-level or category-level evidence was available
- identify missing evidence explicitly

## Self-Healing Behavior

The scraper should retry with alternate selectors, alternate tabs, and fallback paths when necessary. If the page exposes clickable listing cards, the scraper must follow them rather than summarizing only the grid view.