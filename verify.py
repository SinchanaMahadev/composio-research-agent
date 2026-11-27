"""PASS 2: a skeptical second agent re-searches and tries to prove pass 1 wrong.
Usage: python verify.py            (run after research.py)
"""
import json, sys
from common import (CHOICES, RESULTS, RULES, ask_llm, check_evidence, clean, composio_auth_note,
                    composio_toolkit, format_pages, gather, parse_args, preflight, read_json, run_stage,
                    schema_text)

QUERIES = [
    "{app} API OAuth 2.0 OR API key OR token authentication reference",
    "{app} API requires paid plan OR partner program OR app review OR contact sales",
    "{app} Model Context Protocol server github",
]


def verify(app, first):
    old_pages_file = RESULTS / "raw" / "pass1" / f"{app['id']}.json"
    old_pages = read_json(old_pages_file) if old_pages_file.exists() else {}
    new_pages = gather(app["app"], app["hint"], QUERIES, max_pages=5, skip=set(old_pages))
    # Re-read pass 1's cited pages first, then the new ones.
    cited = {e["url"].rstrip("/") for e in first["evidence"].values()}
    listings = ("registry.modelcontextprotocol.io", "api.github.com")   # MCP listings are always re-read
    pages = {u: t for u, t in old_pages.items() if u.rstrip("/") in cited or any(h in u for h in listings)}
    pages.update(new_pages)
    if not pages:
        raise RuntimeError("no pages to verify against")
    draft = {k: first[k] for k in [*CHOICES, "one_liner", "blocker_note", "evidence"]}
    prompt = f"""You are a strict fact checker. Another agent drafted the answer below about "{app['app']}" ({app['hint']}).
Assume it may be wrong. Common mistakes: listing only one auth method when several exist; calling a product
self-serve when production access needs a paid plan or app review; trusting blogs over official docs;
calling a third-party MCP server "official"; missing an MCP server that the vendor's own docs describe;
quotes that are not copied exactly. An automatic check found: {first['problems']}
{RULES}
- Prefer the vendor's own documentation over other sites.
Return the corrected full answer as JSON in this shape:
{schema_text()}

DRAFT:
{json.dumps(draft)}

{format_pages(pages)}"""
    record = clean(ask_llm(prompt))
    record.update(app)
    record["composio_toolkit"] = first.get("composio_toolkit") or composio_toolkit(app)
    record["problems"] = check_evidence(record, pages, app["app"]) + composio_auth_note(record, record["composio_toolkit"])
    record["pages_read"] = list(pages)
    record["changed"] = [f for f in CHOICES if record[f] != first[f]]
    return record, pages


def main():
    apps = parse_args("Pass 2: verify pass 1")
    preflight()
    ready = [a for a in apps if (RESULTS / "pass1" / f"{a['id']}.json").exists()]
    run_stage("pass2", ready, lambda a: verify(a, read_json(RESULTS / "pass1" / f"{a['id']}.json")))
    if len(ready) < len(apps):
        sys.exit(f"{len(apps) - len(ready)} selected apps have no pass 1 result. Run research.py first.")


if __name__ == "__main__":
    main()
