## Setup done by hand
- Created the Composio and Gemini API keys, the GitHub repository, GitHub Pages and the Actions secrets.
- Chose the 100-app list and categories (given by the assignment) and wrote the field definitions.

## Decisions a human had to make
- **Composio search was retired.** The first live check showed `COMPOSIO_SEARCH` returns HTTP 410 for every call,
  and Composio's other search toolkits (Tavily, Exa, SerpAPI) need separate paid keys. I decided to find pages
  without a search engine (vendor docs site, sitemap, Gemini-suggested pages that must load, MCP Registry,
  GitHub search) and to keep Composio for its toolkit catalogue as a cross-check.
- **Model and quota.** Passes 1 and 2 used gemini-3.5-flash-lite. The free daily quotas of the stronger models
  (gemini-3.5-flash, gemini-2.5-flash) ran out after 13 and 24 apps of pass 3, and one attempt died when the PC
  slept. Those partial runs were set aside and pass 3 was re-run for all 100 apps on gemini-3.5-flash-lite after
  the daily quota reset, so every pass uses one model throughout. Each row records its model.
- **Composio toolkit matching.** The first version matched names exactly and missed toolkits such as `monday`,
  `mongodb` and `zoho`. I widened the match (filler words like ".com", "Atlas", "CRM") and recomputed the column.

## Fixes I made after reading the agent's output
- First sample run (Attio, GitHub, Notion): Notion and GitHub were marked "no MCP" although both publish an
  official MCP server, and Attio's auth was "unknown". Cause: the old search only read a handful of guessed
  pages. Fix: crawl the vendor's own docs site and sitemap, add the MCP Registry and GitHub search, and flag
  "no MCP" whenever a fetched page mentions MCP.
- Facebook's developer docs rejected browser-like requests (HTTP 400) and Zoho's site led the crawler into
  unrelated Zoho products. Fix: a plain-client retry and a per-product path filter for shared domains.
- After scoring pass 1 and 2 against my sample, most misses were about labels, not facts: SDKs counted as
  `cli_or_library`, one bearer key labelled both `api_key` and `token`, and MCP login counted as API auth.
  I tightened those rules and added pass 3 (recovery search for rows with warning signs). Because those rules
  were written after seeing misses on this sample, the pass 3 score on the same sample is optimistic.

## Human check
- 20 apps (2 per category, fixed seed 42) checked against official docs; answers and doc links are in
  `human_check.csv`. All five scored fields were filled for every app.

## Where the agent was wrong or was defeated
- After pass 2, 10 apps were mostly "unknown" because their docs could not be read (login walls, JavaScript-only
  pages, blocked requests). Pass 3's wider search recovered 6 of them. Still mostly unknown and flagged on the page:
  fanbasis, Binance, Ramp and Paygent Connect (the hint names no website; the search found a different company).
- Auth labels are the weakest field even after pass 3 (6/20 on the sample): vendors call the same credential a
  "key" in one place and a "token" in another, and pass 3's stricter rules fixed some apps but broke others.
- Access was hard for Meta's APIs (self-serve sign-up, but app review before real use) and for free trials vs free
  plans (Front, DataForSEO).
- Rows with open automatic flags should be read by a human before anyone builds on them.
