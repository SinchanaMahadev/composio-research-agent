"""PASS 3: recovery loop + strict field rules.

For every app, the pass 2 answer is re-checked against the field rules in common.RULES. Before that,
rows that carry a warning sign get a targeted extra search:
  - a field answered "unknown", or its quote failed the code check  -> look again for that topic
  - MCP "none_found", "community" or "unknown"                       -> look for a vendor MCP page
The extra search looks beyond the hint's domain: Gemini suggests official pages on any vendor domain
(developer portals and help centres often live elsewhere, e.g. dev.frontapp.com for Front), and common
MCP paths on the vendor's hosts are probed. As always, only pages that really load reach the model.
The triggers use the agent's own output only, never the human check.

Usage: python recover.py            (run after verify.py)
       python recover.py --ids 14,60
"""
import json, os, re, sys, urllib.parse
import common
from common import (CHOICES, EVIDENCE_FIELDS, RESULTS, RULES, Stop, _fetch_raw, _html_to_text, ask_llm,
                    base_domain, check_evidence, clean, composio_auth_note, format_pages, hint_urls, parse_args,
                    preflight, read_json, run_stage, schema_text, site_links)

TOPIC = {"auth_methods": "auth", "access": "access", "api_type": "api", "mcp": "mcp"}
ASK = {"auth": "how to authenticate API requests (API keys, tokens, OAuth)",
       "access": "how a developer gets API access or credentials, and whether it needs a paid plan, review or sales",
       "api": "the API reference or overview", "mcp": "the vendor's official MCP (Model Context Protocol) server"}
MAX_PAGES = 12


def reasons(rec):
    """Warning signs in an agent answer that justify a targeted extra search. Agent output only."""
    out = []
    for field in EVIDENCE_FIELDS:
        if rec[field] in ("unknown", ["unknown"]) or any(
                p.startswith(field + ":") and re.search(r"quote|never fetched", p) for p in rec["problems"]):
            out.append(TOPIC[field])
    if rec["mcp"] in ("none_found", "community", "unknown") and "mcp" not in out:
        out.append("mcp")
    return out


def recovery_pages(app, topics, known):
    """Look beyond the hint's domain for the missing topics. Returns {url: text}."""
    candidates = []
    try:
        reply = ask_llm(
            f'Give the exact URLs of the official documentation pages of "{app["app"]}" ({app["hint"]}) about:\n'
            + "\n".join(f"- {ASK[t]}" for t in topics)
            + "\nThe vendor's developer portal or help centre may be on a different domain or subdomain from the "
              'hint. Only official vendor pages. Reply with JSON: {"urls": ["https://..."]}')
        candidates += [u for u in reply.get("urls") or [] if isinstance(u, str) and u.startswith("http")]
    except Stop:
        raise
    except Exception as e:
        print(f"   URL suggestions failed: {str(e)[:80]}")
    seeds = hint_urls(app["hint"])
    if "mcp" in topics and seeds:
        domain = base_domain(seeds[0])
        hosts = [urllib.parse.urlparse(seeds[0]).hostname, domain] + [f"{s}.{domain}" for s in ("docs", "developers")]
        for host in dict.fromkeys(hosts):
            candidates += [f"https://{host}/mcp", f"https://{host}/docs/mcp"]
    pages, tried = {}, {u.rstrip("/") for u in known}
    queue = list(dict.fromkeys(candidates))
    while queue and len(pages) < 4 and len(tried) < len(known) + 20:
        url = queue.pop(0)
        if url.rstrip("/") in tried:
            continue
        tried.add(url.rstrip("/"))
        try:
            html = _fetch_raw(url)
        except Exception as e:
            print(f"   fetch failed: {url} ({str(e)[:60]})")
            continue
        text = _html_to_text(html)
        if len(text) <= 200 or text in pages.values():
            continue
        pages[url] = text
        # One step further on that site, for the topics still missing.
        for t, links in site_links(html, url, url).items():
            if t in topics:
                queue[:0] = links[:2]
    print(f"   recovery for {', '.join(topics)}: {len(pages)} new pages")
    return pages


def recheck(app, second):
    raw = {}
    for stage in ("pass1", "pass2"):
        f = RESULTS / "raw" / stage / f"{app['id']}.json"
        if f.exists():
            raw.update(read_json(f))
    topics = reasons(second)
    extra = recovery_pages(app, topics, raw) if topics else {}
    cited = {e["url"].rstrip("/") for e in second["evidence"].values()}
    listing = lambda u: "registry.modelcontextprotocol.io" in u or "api.github.com" in u
    pages = {u: t for u, t in raw.items() if u.rstrip("/") in cited or listing(u)}
    pages.update(extra)
    for u, t in raw.items():                         # fill the rest with pass 2's other pages
        if len(pages) >= MAX_PAGES:
            break
        pages.setdefault(u, t)
    if not pages:
        raise RuntimeError("no pages to check against")
    draft = {k: second[k] for k in [*CHOICES, "one_liner", "blocker_note", "evidence"]}
    prompt = f"""You are the final checker for "{app['app']}" ({app['hint']}). Two earlier passes produced the draft below.
Re-check EVERY field against the pages and the rules. The rules for auth_methods and api_type are strict:
drop labels that the rules do not allow (for example an SDK is not cli_or_library; an MCP server's OAuth is not
API auth; one credential gets one label). Automatic warning signs on the draft: {second['problems'] or 'none'}.
Topics that needed a further search: {', '.join(topics) or 'none'} (new pages were added for them if found).
{RULES}
- Prefer the vendor's own documentation over other sites.
Return the corrected full answer as JSON in this shape:
{schema_text()}

DRAFT:
{json.dumps(draft)}

{format_pages(pages)}"""
    record = clean(ask_llm(prompt))
    record.update(app)
    record["composio_toolkit"] = second.get("composio_toolkit") or {}
    record["problems"] = check_evidence(record, pages, app["app"]) + composio_auth_note(record, record["composio_toolkit"])
    record["pages_read"] = list(pages)
    record["recovered_pages"] = list(extra)
    record["recovery_reasons"] = topics
    record["changed"] = [f for f in CHOICES if record[f] != second[f]]
    return record, pages


def main():
    apps = parse_args("Pass 3: recovery loop and strict field rules")
    preflight()
    # PASS3_MODEL can give the final check a different (stronger) model from passes 1-2, so the passes share
    # fewer mistakes. Default: the same model, because on the free tier only gemini-3.5-flash-lite has enough
    # daily quota for 100 apps (gemini-3.5-flash and gemini-2.5-flash stopped after 13 and 24 apps).
    common.MODEL = os.getenv("PASS3_MODEL") or common.MODEL
    ready = [a for a in apps if (RESULTS / "pass2" / f"{a['id']}.json").exists()]
    run_stage("pass3", ready, lambda a: recheck(a, read_json(RESULTS / "pass2" / f"{a['id']}.json")))
    if len(ready) < len(apps):
        sys.exit(f"{len(apps) - len(ready)} selected apps have no pass 2 result. Run verify.py first.")


if __name__ == "__main__":
    main()
