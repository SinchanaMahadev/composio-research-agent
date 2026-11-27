"""LIVE SETUP CHECK: one real call to each outside service the agent uses.
Run this before research.py. It prints exactly which step is broken.
Usage: python check_setup.py
"""
import sys
from common import MODEL, ask_llm, composio_catalogue, fetch_pages, mcp_sources, preflight


def step(name, action):
    try:
        print(f"OK    {name}: {action()}")
        return True
    except Exception as e:
        print(f"FAIL  {name}: {e}")
        return False


def composio():
    catalogue = composio_catalogue()
    if not catalogue:
        raise RuntimeError("Composio returned no toolkits (check COMPOSIO_API_KEY)")
    return f"{len(catalogue)} toolkits in the catalogue"


def fetch():
    url = "https://docs.github.com/en/rest/authentication/authenticating-to-the-rest-api"
    pages = fetch_pages([url])
    if not pages:
        raise RuntimeError("no page text fetched from docs.github.com (check the internet connection)")
    return f"{len(pages[url])} characters read"


def mcp():
    pages = mcp_sources({"app": "GitHub"})
    if len(pages) < 2:
        raise RuntimeError(f"only {len(pages)} of the MCP Registry and GitHub search answered")
    return f"{len(pages)} MCP listing pages read"


def model():
    reply = ask_llm('Reply with this JSON only: {"ready": true}')
    if reply.get("ready") is not True:
        raise RuntimeError(f"unexpected reply: {reply}")
    return f"{MODEL} answered"


def main():
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 or newer is needed.")
    preflight()
    results = [
        step("Composio toolkit catalogue", composio),
        step("Page fetch", fetch),
        step("MCP Registry and GitHub search", mcp),
        step("Gemini", model),
    ]
    if not all(results):
        sys.exit("Setup is NOT ready.")
    print("Setup is ready. Next: python research.py --ids 4,61,71")


if __name__ == "__main__":
    main()
