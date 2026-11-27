"""Build docs/index.html (the case study) and docs/data.json from the results. No AI used here."""
import html, json, os
from collections import Counter
from common import CHOICES, RESULTS, ROOT, load_apps, read_json, write_json

e = lambda x: html.escape(str(x), quote=True)
label = lambda v: ", ".join(v) if isinstance(v, list) else str(v)
pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "n/a"


def collect():
    acc_file = RESULTS / "accuracy.json"
    acc = read_json(acc_file) if acc_file.exists() else None
    rows = []
    for app in load_apps():
        for stage in ("pass2", "pass1"):
            f = RESULTS / stage / f"{app['id']}.json"
            if f.exists():
                r = read_json(f)
                r["stage"] = stage
                human = (acc or {}).get("truth", {}).get(app["id"])
                r["human_checked"] = sorted(human) if human else []
                if human:                       # final table shows your corrections
                    r.update(human)
                rows.append(r)
                break
    return rows, acc


def table(head, body, ident=""):
    h = "".join(f"<th>{e(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in body)
    return f'<div class="scroll"><table id="{ident}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


def patterns(rows):
    n = len(rows)
    if not n:
        return "<p>No results yet. Run research.py.</p>", ""
    auth = Counter(a for r in rows for a in r["auth_methods"] if a != "unknown")
    self_serve = [r for r in rows if r["access"].startswith("self_serve")]
    blockers = Counter(r["blocker"] for r in rows if r["blocker"] not in ("none", "unknown"))
    easy = [r["app"] for r in self_serve if r["verdict"] == "buildable_now"]
    outreach = [r["app"] for r in rows if r["verdict"] == "needs_outreach" or r["access"] == "partner_gated"]
    unknown = sum(r["access"] == "unknown" for r in rows)
    items = []
    if auth:
        name, c = auth.most_common(1)[0]
        items.append(f"<b>{e(name)}</b> is the most common auth method: {c} of {n} apps ({pct(c, n)}).")
    items.append(f"<b>{len(self_serve)} of {n}</b> apps are self-serve (free or trial); access is unknown for {unknown}.")
    if blockers:
        name, c = blockers.most_common(1)[0]
        items.append(f"Most common blocker: <b>{e(name)}</b> ({c} apps).")
    items.append(f"<b>{len(easy)} easy wins</b>: {e(', '.join(easy) or 'none yet')}")
    items.append(f"<b>{len(outreach)} need outreach</b>: {e(', '.join(outreach) or 'none yet')}")
    toolkits = [r for r in rows if (r.get("composio_toolkit") or {}).get("status") == "exists"]
    checked = [r for r in rows if (r.get("composio_toolkit") or {}).get("status") in ("exists", "none_found")]
    if checked:
        missing = [r["app"] for r in checked if r not in toolkits and r["verdict"] in ("buildable_now", "buildable_with_caveats")]
        items.append(f"<b>{len(toolkits)} of {len(checked)}</b> apps already have a Composio toolkit. "
                     f"Buildable apps with no toolkit yet ({len(missing)}): {e(', '.join(missing) or 'none')}")
    cats = []
    for cat in dict.fromkeys(r["category"] for r in rows):
        group = [r for r in rows if r["category"] == cat]
        ss = sum(r["access"].startswith("self_serve") for r in group)
        gated = sum(r["access"] in ("paid_plan", "admin_approval", "partner_gated") for r in group)
        top = Counter(a for r in group for a in r["auth_methods"]).most_common(1)[0][0]
        cats.append([e(cat), len(group), ss, gated, len(group) - ss - gated, e(top),
                     sum(r["verdict"] == "buildable_now" for r in group)])
    return ("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>",
            table(["Category", "Apps", "Self-serve", "Gated", "Unknown", "Top auth", "Buildable now"], cats))


def accuracy(acc):
    if not acc:
        return "<p class='warn'>Not yet measured. Fill in human_check.csv, then run check.py score.</p>"
    p1, p2 = acc["passes"]["pass1"], acc["passes"]["pass2"]
    out = (f"<p>Hand-checked sample: <b>{acc['apps_checked']} apps</b>. "
           f"Pass 1: <b>{pct(p1['right'], p1['total'])}</b> ({p1['right']}/{p1['total']}). "
           f"After verification: <b>{pct(p2['right'], p2['total'])}</b> ({p2['right']}/{p2['total']}).</p>")
    out += table(["Field", "Pass 1", "Pass 2"],
                 [[e(f), f"{p1['per_field'][f][0]}/{p1['per_field'][f][1]}",
                   f"{p2['per_field'][f][0]}/{p2['per_field'][f][1]}"] for f in p1["per_field"]])
    for name, p in (("Pass 1 misses", p1), ("Remaining misses after pass 2", p2)):
        out += f"<details><summary>{name} ({len(p['misses'])})</summary>" + table(
            ["App", "Field", "Agent said", "Docs say (human)"],
            [[e(m["app"]), e(m["field"]), e(label(m["agent"])), e(label(m["human"]))] for m in p["misses"]]) + "</details>"
    return out + "<p>Percentages describe the sample only. Rows outside it are less certain.</p>"


def link(url, text):
    return f'<a href="{e(url)}" rel="noopener">{e(text)}</a>' if str(url).startswith(("https://", "http://")) else ""


def composio(r):
    t = r.get("composio_toolkit") or {}
    if t.get("status") == "exists":
        return f"{e(t.get('slug'))}<br><small>{e(', '.join(t.get('auth_schemes') or []))}</small>"
    return {"none_found": "none", "not_checked": "not checked"}.get(t.get("status"), "")


def main():
    rows, acc = collect()
    headline, cats = patterns(rows)
    body = []
    for r in rows:
        ev = " ".join(link(v.get("url"), k) for k, v in r["evidence"].items() if isinstance(v, dict))
        flags = "human checked: " + ", ".join(r["human_checked"]) if r["human_checked"] else (
            f"{len(r['problems'])} flag(s): " + "; ".join(r["problems"]) if r["problems"] else "quotes matched")
        body.append([e(r["id"]), f"<b>{e(r['app'])}</b><br><small>{e(r['one_liner'])}</small>", e(r["category"]),
                     *[e(label(r[f])) for f in ("auth_methods", "access", "api_type", "api_breadth", "mcp", "verdict")],
                     e(r["blocker"]) + f"<br><small>{e(r['blocker_note'])}</small>", composio(r), ev,
                     f"<small>{e(flags)}</small>"])
    notes_file = ROOT / "human_notes.md"
    notes = notes_file.read_text(encoding="utf-8") if notes_file.exists() else ""
    if not notes.strip() or notes.startswith("Replace this"):
        notes = "NOT WRITTEN YET. Edit human_notes.md, then rebuild this page."
    repo = os.getenv("REPO_URL", "")
    run = (f"<p>{link(repo, 'Source code and README')} · {link(repo.rstrip('/') + '/actions', 'Run the agent (GitHub Actions)')}</p>"
           if repo else "<p class='warn'>Set REPO_URL before building to show the repo and run links.</p>")
    flagged = sum(bool(r["problems"]) for r in rows)
    changed = sum(bool(r.get("changed")) for r in rows)
    verified = sum(r["stage"] == "pass2" for r in rows)
    models = ", ".join(sorted({r.get("model", "unrecorded") for r in rows})) or "none yet"
    done = {r["id"] for r in rows}
    missing = [a["app"] for a in load_apps() if a["id"] not in done]
    gap = f"<p class='warn'>Not researched ({len(missing)}): {e(', '.join(missing))}</p>" if missing else ""
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>100 Apps: Agent-Readiness Study</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:auto;padding:16px;color:#1c1c1c;background:#fff}}
h2{{border-bottom:2px solid #222;margin-top:36px}}.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}}th{{background:#f2f2f2}}
.warn{{background:#fff3cd;padding:8px}}.flow{{display:flex;flex-wrap:wrap;gap:8px}}.flow div{{border:1px solid #888;border-radius:8px;padding:8px 12px}}
input{{padding:8px;width:100%;max-width:360px;margin-bottom:8px}}pre{{white-space:pre-wrap}}</style></head><body>
<h1>Can these 100 apps become agent toolkits?</h1>
<p>{len(rows)} of 100 apps researched, {verified} through the second pass. Machine-readable copy: <a href="data.json">data.json</a></p>{gap}
<h2>Patterns</h2>{headline}{cats}
<h2>How the agent works</h2><div class="flow"><div>1. Read the app's own docs, Gemini-suggested pages, the MCP Registry and GitHub</div>
<div>2. AI fills a fixed schema with quotes</div>
<div>3. Code checks each quote exists and cross-checks Composio's toolkit catalogue</div><div>4. Second AI pass re-searches and challenges</div><div>5. Human checks a 20-app sample</div></div>
<p>Model: {e(models)}. Pass 2 changed at least one answer in {changed} apps.
{flagged} rows still carry an automatic flag.</p>{run}
<h2>Where a human was needed</h2><pre>{e(notes)}</pre>
<h2>Verification</h2>{accuracy(acc)}
<h2>All results</h2><input id="q" placeholder="Filter: app, oauth2, partner_gated..." aria-label="Filter results">
{table(["#", "App", "Category", "Auth", "Access", "API", "Breadth", "MCP", "Verdict", "Blocker", "Composio toolkit", "Evidence", "Check status"], body, "all")}
<script>document.getElementById('q').oninput=function(){{var q=this.value.toLowerCase();
document.querySelectorAll('#all tbody tr').forEach(function(t){{t.hidden=t.textContent.toLowerCase().indexOf(q)<0}})}}</script>
</body></html>"""
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page, encoding="utf-8")
    write_json(ROOT / "docs" / "data.json", {"allowed_values": CHOICES, "accuracy": acc, "apps": rows})
    print(f"Wrote docs/index.html with {len(rows)} apps")


if __name__ == "__main__":
    main()
