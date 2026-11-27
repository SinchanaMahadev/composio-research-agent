"""PASS 1: for each app, search + read docs, then ask the AI to fill in the row.
Usage: python research.py --limit 1         (try one app first)
       python research.py --ids 4,17,61     (chosen apps)
       python research.py                   (all 100; safe to stop and re-run)
"""
from common import (RULES, ask_llm, check_evidence, clean, composio_auth_note, composio_toolkit,
                    format_pages, gather, parse_args, preflight, run_stage, schema_text)

QUERIES = [
    "{app} API authentication developer documentation ({hint})",
    "{app} API access pricing plan get API key developer account",
    "{app} official MCP server",
]


def research(app):
    pages = gather(app["app"], app["hint"], QUERIES)
    if not pages:
        raise RuntimeError("no pages could be fetched")
    prompt = f"""You are researching whether "{app['app']}" ({app['hint']}) can become a toolkit for AI agents.
{RULES}
Reply with JSON exactly in this shape:
{schema_text()}

{format_pages(pages)}"""
    record = clean(ask_llm(prompt))
    record.update(app)
    record["composio_toolkit"] = composio_toolkit(app)
    record["problems"] = check_evidence(record, pages, app["app"]) + composio_auth_note(record, record["composio_toolkit"])
    record["pages_read"] = list(pages)
    return record, pages


def main():
    apps = parse_args("Pass 1: research apps")
    preflight()
    run_stage("pass1", apps, research)


if __name__ == "__main__":
    main()
