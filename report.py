"""Build docs/index.html (the case study) and docs/data.json from the results. No AI used here.

Optional hand-written inputs, shown on the page when present:
  insights.md     - why the patterns appear (a few sentences or bullets)
  human_notes.md  - where a human was needed
"""
import html, json, os, re
from collections import Counter
from common import CHOICES, EVIDENCE_FIELDS, RESULTS, ROOT, load_apps, read_json, write_json

e = lambda x: html.escape(str(x), quote=True)
label = lambda v: ", ".join(v) if isinstance(v, list) else str(v)
pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "n/a"
GATED = ("paid_plan", "admin_approval", "partner_gated")
NICE = {"self_serve_free": "Self-serve free", "self_serve_trial": "Self-serve trial", "paid_plan": "Paid plan",
        "admin_approval": "Admin / app review", "partner_gated": "Partner / sales", "unknown": "Unknown",
        "buildable_now": "Buildable now", "buildable_with_caveats": "With caveats", "needs_outreach": "Needs outreach",
        "not_buildable": "Not buildable", "official": "Official", "community": "Community only",
        "none_found": "None found", "oauth2": "OAuth2", "api_key": "API key", "token": "Token", "basic": "Basic",
        "admin_or_app_review": "Admin / app review", "partnership": "Partnership", "no_public_api": "No public API",
        "thin_docs": "Thin docs", "rest": "REST", "graphql": "GraphQL", "cli_or_library": "CLI / SDK"}
nice = lambda v: NICE.get(v, str(v).replace("_", " "))
TONE = {"self_serve_free": "good", "self_serve_trial": "good", "buildable_now": "good", "official": "good",
        "buildable_with_caveats": "warn", "admin_approval": "warn", "paid_plan": "warn", "community": "warn",
        "needs_outreach": "bad", "partner_gated": "bad", "not_buildable": "bad"}


def pill(v):
    return f'<span class="pill {TONE.get(v, "")}">{e(nice(v))}</span>'


def collect():
    acc_file = RESULTS / "accuracy.json"
    acc = read_json(acc_file) if acc_file.exists() else None
    rows = []
    for app in load_apps():
        for stage in ("pass3", "pass2", "pass1"):
            f = RESULTS / stage / f"{app['id']}.json"
            if f.exists():
                r = read_json(f)
                r["stage"] = stage
                human = (acc or {}).get("truth", {}).get(app["id"])
                r["human_checked"] = sorted(human) if human else []
                if human:                       # final table shows the human-checked values
                    r.update(human)
                rows.append(r)
                break
    return rows, acc


def table(head, body, ident="", cls=""):
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in body)
    return f'<div class="scroll"><table id="{ident}" class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


def bar(parts, total):
    """A stacked bar: parts = [(css_class, count, title)]."""
    segs = "".join(f'<span class="seg {c}" style="width:{100 * n / total:.1f}%" title="{e(t)}: {n}"></span>'
                   for c, n, t in parts if n) if total else ""
    return f'<div class="bar">{segs}</div>'


def md(text):
    """Very small Markdown: headings, bullets, paragraphs, **bold**. Everything is escaped first."""
    out, items = [], []
    flush = lambda: (out.append("<ul>" + "".join(items) + "</ul>"), items.clear()) if items else None
    inline = lambda s: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(s))
    text = re.sub(r"\n[ \t]+(?=\S)", " ", text)      # an indented line continues the line above
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("- ", "* ")):
            items.append(f"<li>{inline(s[2:])}</li>")
            continue
        flush()
        if s.startswith("#"):
            out.append(f"<h4>{inline(s.lstrip('#').strip())}</h4>")
        elif s:
            out.append(f"<p>{inline(s)}</p>")
    flush()
    return "".join(out)


def flag_kind(p):
    field, _, what = p.partition(": ")
    what = re.sub(r"; MCP is mentioned on .*", " (a page mentions MCP)", what)
    what = re.sub(r"'official' but the cited repository belongs to '.*'", "'official' repo not owned by vendor", what)
    return f"{field}: {what}"


def stats(rows):
    n = len(rows)
    access = Counter(r["access"] for r in rows)
    auth = Counter(a for r in rows for a in r["auth_methods"] if a not in ("unknown", "none"))
    mcp = Counter(r["mcp"] for r in rows)
    verdict = Counter(r["verdict"] for r in rows)
    blockers = Counter(r["blocker"] for r in rows if r["blocker"] not in ("none", "unknown"))
    self_serve = access["self_serve_free"] + access["self_serve_trial"]
    gated = sum(access[g] for g in GATED)
    quoted = checked = 0
    for r in rows:
        for f in EVIDENCE_FIELDS:
            if r[f] in ("unknown", ["unknown"], "none_found"):
                continue
            checked += 1
            bad = any(p.startswith(f + ":") and re.search(r"quote|never fetched", p) for p in r["problems"])
            quoted += not bad
    return dict(n=n, access=access, auth=auth, mcp=mcp, verdict=verdict, blockers=blockers,
                self_serve=self_serve, gated=gated, quoted=quoted, checked=checked,
                toolkit=sum((r.get("composio_toolkit") or {}).get("status") == "exists" for r in rows),
                toolkit_checked=sum((r.get("composio_toolkit") or {}).get("status") in ("exists", "none_found")
                                    for r in rows))


def headline(rows, s, acc):
    n = s["n"]
    if not n:
        return "<p>No results yet. Run research.py.</p>"
    items = []
    if s["auth"]:
        (a1, c1), *rest = s["auth"].most_common(2)
        extra = f", then <b>{e(nice(rest[0][0]))}</b> ({rest[0][1]})" if rest else ""
        items.append(f"<b>{e(nice(a1))}</b> is the most common auth method: {c1} of {n} apps ({pct(c1, n)}){extra}.")
    items.append(f"<b>{s['self_serve']} of {n}</b> apps let a developer get credentials alone "
                 f"({s['access']['self_serve_free']} free, {s['access']['self_serve_trial']} trial); "
                 f"<b>{s['gated']}</b> are gated by payment, review or partnership; {s['access']['unknown']} unclear.")
    cats = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["access"].startswith("self_serve")
        c[1] += 1
    if cats:
        open_cat = max(cats, key=lambda k: cats[k][0] / cats[k][1])
        closed_cat = min(cats, key=lambda k: cats[k][0] / cats[k][1])
        items.append(f"Most open category: <b>{e(open_cat)}</b> ({cats[open_cat][0]}/{cats[open_cat][1]} self-serve). "
                     f"Most gated: <b>{e(closed_cat)}</b> ({cats[closed_cat][0]}/{cats[closed_cat][1]} self-serve).")
    if s["blockers"]:
        b, c = s["blockers"].most_common(1)[0]
        items.append(f"Most common blocker: <b>{e(nice(b))}</b> ({c} apps).")
    items.append(f"<b>{s['mcp']['official']}</b> apps already publish an official MCP server; "
                 f"{s['mcp']['community']} have only community ones.")
    easy = [r["app"] for r in rows if r["verdict"] == "buildable_now" and r["access"].startswith("self_serve")]
    outreach = [r["app"] for r in rows if r["verdict"] == "needs_outreach" or r["access"] == "partner_gated"]
    items.append(f"<b>{len(easy)} easy wins</b> (self-serve and buildable now). "
                 f"<b>{len(outreach)} need outreach</b>: {e(', '.join(outreach) or 'none')}.")
    if s["toolkit_checked"]:
        new = [r["app"] for r in rows if (r.get("composio_toolkit") or {}).get("status") == "none_found"
               and r["verdict"] in ("buildable_now", "buildable_with_caveats")]
        items.append(f"<b>{s['toolkit']} of {s['toolkit_checked']}</b> already have a Composio toolkit. "
                     f"Buildable with no toolkit yet ({len(new)}): {e(', '.join(new) or 'none')}.")
    return "<ul class='headline'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def tiles(s, acc):
    n = s["n"]
    t = [(f"{n}", "apps researched", "of 100"),
         (pct(s["self_serve"], n), "self-serve", f"{s['self_serve']} apps"),
         (pct(s["verdict"]["buildable_now"], n), "buildable now", f"{s['verdict']['buildable_now']} apps"),
         (pct(s["mcp"]["official"], n), "official MCP", f"{s['mcp']['official']} apps"),
         (pct(s["quoted"], s["checked"]), "answers with a verified quote", f"{s['quoted']}/{s['checked']}")]
    if acc:
        names = list(acc["passes"])
        first, last = acc["passes"][names[0]], acc["passes"][names[-1]]
        t.append((f"{pct(first['right'], first['total'])} → {pct(last['right'], last['total'])}",
                  f"accuracy, pass 1 → {names[-1][-1]}", f"{acc['apps_checked']} apps hand-checked"))
    else:
        t.append(("—", "accuracy", "Not yet measured"))
    return '<div class="tiles">' + "".join(
        f'<div class="tile"><div class="big">{e(a)}</div><div>{e(b)}</div><small>{e(c)}</small></div>'
        for a, b, c in t) + "</div>"


def category_matrix(rows):
    body = []
    for cat in dict.fromkeys(r["category"] for r in rows):
        g = [r for r in rows if r["category"] == cat]
        a = Counter(r["access"] for r in g)
        ss, gated = a["self_serve_free"] + a["self_serve_trial"], sum(a[x] for x in GATED)
        top = Counter(x for r in g for x in r["auth_methods"] if x != "unknown").most_common(1)
        body.append([f"<b>{e(cat)}</b>", len(g),
                     bar([("good", ss, "self-serve"), ("warn", a["paid_plan"] + a["admin_approval"], "paid or review"),
                          ("bad", a["partner_gated"], "partner / sales"), ("none", a["unknown"], "unknown")], len(g))
                     + f"<small>{ss} self-serve · {gated} gated · {a['unknown']} unknown</small>",
                     e(nice(top[0][0])) if top else "—",
                     sum(r["mcp"] == "official" for r in g),
                     sum(r["verdict"] == "buildable_now" for r in g),
                     sum((r.get("composio_toolkit") or {}).get("status") == "exists" for r in g)])
    legend = ('<p class="legend"><span class="seg good"></span>self-serve <span class="seg warn"></span>paid plan or '
              'review <span class="seg bad"></span>partner / sales <span class="seg none"></span>unknown</p>')
    return legend + table(["Category", "Apps", "Access", "Top auth", "Official MCP", "Buildable now",
                           "Composio toolkit exists"], body, cls="matrix")


def distribution(title, counter, n):
    rows = "".join(f'<div class="drow"><span>{e(nice(k))}</span>{bar([("accent", c, k)], n)}<b>{c}</b></div>'
                   for k, c in counter.most_common())
    return f'<div class="card"><h4>{e(title)}</h4>{rows or "<p>—</p>"}</div>'


def workflow():
    steps = [("agent", "1. Find pages", "App's own docs site: links, docs subdomains, sitemap.xml. Gemini-suggested "
                                         "addresses (kept only if they load). MCP Registry + GitHub search."),
             ("agent", "2. Pass 1: research", "Gemini reads only downloaded pages and fills a fixed schema, with an exact "
                                              "quote and URL for auth, access, API and MCP."),
             ("code", "3. Code checks", "Is each quote on the cited page? Stitched quotes, fake 'official' MCP repos, "
                                        "'no MCP' while a page mentions MCP, OAuth2 vs Composio's toolkit."),
             ("agent", "4. Pass 2: skeptic", "A fact-checker prompt re-reads cited pages plus new ones, is told the flags, "
                                             "and corrects the draft. Code checks run again."),
             ("agent", "5. Pass 3: recovery", "Rows with warning signs (unknown, no MCP, failed quote) get a search "
                                              "beyond the hint's domain; every row is re-checked with strict field rules."),
             ("human", "6. Human check", "20 apps (2 per category, fixed seed) filled from official docs before seeing "
                                         "the agent's answers; every pass is scored against them.")]
    boxes = "".join(f'<div class="step {k}"><span class="who">{e({"agent": "AI", "code": "code", "human": "human"}[k])}'
                    f'</span><b>{e(t)}</b><p>{e(d)}</p></div>' for k, t, d in steps)
    return f'<div class="flow">{boxes}</div>'


def flags_before_after(rows):
    """Automatic flags on the same apps before (pass 1) and after (pass 2) verification."""
    before = after = 0
    for r in rows:
        f1 = RESULTS / "pass1" / f"{r['id']}.json"
        if r["stage"] != "pass1" and f1.exists():
            before += len(read_json(f1)["problems"])
            after += len(r["problems"])
    return before, after


def accuracy(acc, rows, s):
    flags = Counter(flag_kind(p) for r in rows for p in r["problems"])
    before, after = flags_before_after(rows)
    later = [r for r in rows if r["stage"] != "pass1"]
    stage_rows = lambda st: [read_json(RESULTS / st / f"{r['id']}.json") for r in rows
                             if (RESULTS / st / f"{r['id']}.json").exists()]
    p2rows, p3rows = stage_rows("pass2"), stage_rows("pass3")
    changes = lambda rs: (f"changed at least one answer in <b>{sum(bool(r.get('changed')) for r in rs)}</b> of {len(rs)} apps"
                          + (" (" + e(", ".join(f"{k} {v}" for k, v in Counter(
                              f for r in rs for f in r.get("changed", [])).most_common())) + ")"
                             if any(r.get("changed") for r in rs) else ""))
    cards = [("Loop 1: code quote check", f"<b>{s['quoted']}/{s['checked']}</b> answers ({pct(s['quoted'], s['checked'])}) "
                                         "are backed by a quote found word-for-word on the cited page.")]
    if p2rows:
        cards.append(("Loop 2: skeptical second pass", f"A fact-checker prompt {changes(p2rows)}."))
    if p3rows:
        rec = [r for r in p3rows if r.get("recovery_reasons")]
        cards.append(("Loop 3: recovery + strict rules",
                      f"{len(rec)} rows had warning signs and got a wider search "
                      f"({sum(bool(r.get('recovered_pages')) for r in rec)} found new pages); the final check {changes(p3rows)}."))
    if later:
        cards.append(("Automatic flags", f"On the same {len(later)} apps: <b>{before}</b> after pass 1 → "
                                         f"<b>{after}</b> after the last pass."))
    cards.append(("Human sample", f"<b>{acc['apps_checked']}</b> apps checked by hand against official docs." if acc else
                  "Not yet measured. Fill in human_check.csv, then run check.py score."))
    loops = "<div class='cards'>" + "".join(f"<div class='card'><h4>{t}</h4><p>{b}</p></div>" for t, b in cards) + "</div>"
    flagged = sum(bool(r["problems"]) for r in rows)
    flag_table = (f"<details><summary>{sum(flags.values())} open flags on {flagged} of {len(rows)} rows "
                  f"(click to see by type)</summary>"
                  + table(["Open flag (sent to a human)", "Rows"], [[e(k), v] for k, v in flags.most_common()])
                  + "</details>") if flags else "<p>No open flags.</p>"
    if not acc:
        return loops + "<h3>Open automatic flags</h3>" + flag_table
    names = list(acc["passes"])
    passes = [acc["passes"][n] for n in names]
    first, last, last_name = passes[0], passes[-1], names[-1][-1]
    fields = [f for f in first["per_field"] if first["per_field"][f][1]]
    unscored = [f for f in first["per_field"] if not first["per_field"][f][1]]
    bars = "".join(
        f'<div class="arow"><span>{e(f)}</span><div class="pair">' + "".join(
            f'<div class="abar p{n[-1]}" style="width:{100 * p["per_field"][f][0] / p["per_field"][f][1]:.0f}%">'
            f'{p["per_field"][f][0]}/{p["per_field"][f][1]}</div>' for n, p in zip(names, passes))
        + "</div></div>" for f in fields)
    key = lambda m: (m["app"], m["field"])
    m1, mz = {key(m): m for m in first["misses"]}, {key(m): m for m in last["misses"]}
    fixed = [m1[k] for k in m1 if k not in mz]
    broke = [mz[k] for k in mz if k not in m1]
    still = [mz[k] for k in mz if k in m1]
    miss_table = lambda ms: table(["App", "Field", "Agent said", "Docs say (human)"],
                                  [[e(m["app"]), e(m["field"]), e(label(m["agent"])), e(label(m["human"]))] for m in ms])
    trail = " → ".join(f"pass {n[-1]}: <b>{pct(p['right'], p['total'])}</b> ({p['right']}/{p['total']})"
                       for n, p in zip(names, passes))
    out = loops + (f"<p class='big-acc'>Accuracy on {acc['apps_checked']} hand-checked apps: {trail}.</p>"
                   "<p class='legend'>" + "".join(f"<span class='seg p{n[-1]}'></span>pass {n[-1]} " for n in names)
                   + f"</p>{bars}")
    if unscored:
        out += f"<p class='warn'>Not scored (no human answers in the sample): {e(', '.join(unscored))}.</p>"
    if "pass3" in names:
        out += ("<p class='warn'>Honesty note: pass 3's stricter field rules were written after reading the pass 1-2 misses "
                "on this same sample, so pass 3's score here is optimistic. The recovery search itself is triggered only "
                "by the agent's own warning signs, never by the human answers.</p>")
    for title, ms, open_ in ((f"Fixed between pass 1 and pass {last_name} ({len(fixed)})", fixed, True),
                             (f"Still wrong after pass {last_name} ({len(still)})", still, True),
                             (f"Right in pass 1 but wrong in pass {last_name} ({len(broke)})", broke, bool(broke))):
        out += f"<details{' open' if open_ and ms else ''}><summary>{title}</summary>{miss_table(ms) if ms else '<p>None.</p>'}</details>"
    return out + "<p>Percentages describe the sample only. Rows outside it are less certain; their flags are listed below.</p>" + \
        "<h3>Open automatic flags</h3>" + flag_table


def link(url, text):
    return f'<a href="{e(url)}" rel="noopener" target="_blank">{e(text)}</a>' if str(url).startswith(("https://", "http://")) else ""


def composio(r):
    t = r.get("composio_toolkit") or {}
    if t.get("status") == "exists":
        return f"{e(t.get('slug'))}<br><small>{e(', '.join(t.get('auth_schemes') or []))}</small>"
    return {"none_found": "none", "not_checked": "not checked"}.get(t.get("status"), "")


def results_table(rows):
    body = []
    for r in rows:
        ev = " ".join(link(v.get("url"), k.replace("_methods", "")) for k, v in r["evidence"].items() if isinstance(v, dict))
        status = ("<span class='pill good'>human checked</span>" if r["human_checked"] else
                  f"<details><summary>{len(r['problems'])} flag(s)</summary><small>{e('; '.join(r['problems']))}</small></details>"
                  if r["problems"] else "<span class='pill good'>quotes matched</span>")
        body.append([e(r["id"]), f"<b>{e(r['app'])}</b><br><small>{e(r['one_liner'])}</small>",
                     f"<small>{e(r['category'])}</small>",
                     e(", ".join(nice(a) for a in r["auth_methods"])), pill(r["access"]),
                     e(", ".join(nice(a) for a in r["api_type"])) + f"<br><small>{e(r['api_breadth'])}</small>",
                     pill(r["mcp"]), pill(r["verdict"]),
                     e(nice(r["blocker"])) + f"<br><small>{e(r['blocker_note'])}</small>", composio(r), ev, status])
    return table(["#", "App", "Category", "Auth", "Access", "API", "MCP", "Verdict", "Blocker", "Composio toolkit",
                  "Evidence", "Check status"], body, "all", "results")


CSS = """
:root{--bg:#fbfbfa;--fg:#1d1d1f;--muted:#5f6368;--card:#fff;--line:#e3e3e0;--accent:#3b5bdb;--good:#2f9e44;--warn:#e8a317;
--bad:#d9480f;--none:#c4c4c0;--p1:#adb5bd;--warnbg:#fff4d6;--goodbg:#e6f4ea;--badbg:#fdeaea;--warnpill:#fff1cc}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececee;--muted:#a0a0a8;--card:#1e1e22;--line:#33333a;--accent:#7c93ff;
--good:#51cf66;--warn:#fcc419;--bad:#ff8a5b;--none:#55555c;--p1:#6c6c74;--warnbg:#3a3010;--goodbg:#173322;--badbg:#3d1d14;--warnpill:#3a3010}}
*{box-sizing:border-box}body{font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
main{max-width:1240px;margin:auto;padding:24px 16px 64px}a{color:var(--accent)}small{color:var(--muted)}
h1{font-size:30px;line-height:1.2;margin:8px 0}h2{font-size:21px;margin:44px 0 12px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:16px;margin:22px 0 8px}h4{margin:0 0 8px;font-size:14px}.lead{font-size:17px;color:var(--muted);max-width:820px}
nav{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:14px;margin:12px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:18px 0}
.tile,.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}
.big{font-size:26px;font-weight:700;line-height:1.1}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px}
.headline li{margin:6px 0}.insight{background:var(--card);border-left:4px solid var(--accent);border-radius:8px;padding:10px 16px}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;font-size:13px;background:var(--card)}
td,th{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{position:sticky;top:0;background:var(--card);font-size:12px;color:var(--muted)}
.results td:nth-child(2){min-width:220px}.results td:nth-child(9){min-width:180px}
.bar{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--line);min-width:120px;margin:3px 0}
.seg{display:inline-block;height:100%}.legend .seg{width:12px;height:12px;border-radius:3px;vertical-align:middle;margin:0 4px 0 10px}
.good{background:var(--good)}.warn{background:var(--warn)}.bad{background:var(--bad)}.none{background:var(--none)}.accent{background:var(--accent)}
.p1{background:var(--p1)}.p2{background:#9775fa}.p3{background:var(--accent)}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;white-space:nowrap;background:var(--line)}
.pill.good{background:var(--goodbg);color:var(--fg)}.pill.warn{background:var(--warnpill);color:var(--fg)}.pill.bad{background:var(--badbg);color:var(--fg)}
.drow{display:grid;grid-template-columns:140px 1fr 32px;gap:8px;align-items:center;font-size:13px}
.flow{display:grid;grid-template-columns:1fr;gap:10px}@media(min-width:620px){.flow{grid-template-columns:repeat(2,1fr)}}
@media(min-width:960px){.flow{grid-template-columns:repeat(3,1fr)}}
.step{background:var(--card);border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:10px;padding:12px;font-size:13px}
.step.code{border-top-color:var(--good)}.step.human{border-top-color:var(--warn);background:var(--warnbg)}.step p{margin:6px 0 0}
.who{float:right;font-size:11px;text-transform:uppercase;color:var(--muted)}
.warn-box,.warn{background:var(--warnbg);padding:10px 12px;border-radius:8px}p.warn{background:var(--warnbg)}
.arow{display:grid;grid-template-columns:130px 1fr;gap:8px;margin:6px 0;font-size:13px}.pair{display:grid;gap:3px}
.abar{color:#fff;font-size:11px;padding:1px 6px;border-radius:4px;min-width:42px;white-space:nowrap}.big-acc{font-size:18px}
details summary{cursor:pointer;margin:6px 0}input{padding:9px 12px;width:100%;max-width:420px;margin:8px 0;border:1px solid var(--line);
border-radius:8px;background:var(--card);color:var(--fg)}pre{white-space:pre-wrap}
@media print{:root{--bg:#fff;--fg:#111;--muted:#555;--card:#fff;--line:#ddd;--accent:#3b5bdb;--warnbg:#fff4d6;--goodbg:#e6f4ea;--badbg:#fdeaea;--warnpill:#fff1cc;--p1:#adb5bd}
body{font-size:11px}main{max-width:none;padding:0}.scroll{overflow:visible;border:0}table{font-size:8.5px}td,th{padding:3px 4px}
th{position:static}.results td:nth-child(2),.results td:nth-child(9){min-width:0}input{display:none}
tr,.card,.tile,.step{break-inside:avoid}h2{break-after:avoid}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def main():
    rows, acc = collect()
    s = stats(rows)
    insights_file = ROOT / "insights.md"
    insights = insights_file.read_text(encoding="utf-8").strip() if insights_file.exists() else ""
    notes_file = ROOT / "human_notes.md"
    notes = notes_file.read_text(encoding="utf-8") if notes_file.exists() else ""
    notes_html = md(notes) if notes.strip() and not notes.startswith("Replace this") else \
        "<p class='warn'>NOT WRITTEN YET. Edit human_notes.md, then rebuild this page.</p>"
    repo = os.getenv("REPO_URL", "")
    run = (f"{link(repo, 'Source code and README')} · {link(repo.rstrip('/') + '/actions', 'Run the agent (GitHub Actions)')} · "
           if repo else "")
    verified = sum(r["stage"] != "pass1" for r in rows)
    passes_text = ("the skeptical and recovery passes" if any(r["stage"] == "pass3" for r in rows)
                   else "a second, skeptical pass")
    models = ", ".join(sorted({r.get("model", "unrecorded") for r in rows})) or "none yet"
    done = {r["id"] for r in rows}
    missing = [a["app"] for a in load_apps() if a["id"] not in done]
    gap = f"<p class='warn'>Not researched ({len(missing)}): {e(', '.join(missing))}</p>" if missing else ""
    n = max(s["n"], 1)
    dists = ('<div class="cards">' + distribution("Auth methods (an app can have several)", s["auth"], n)
             + distribution("Access", s["access"], n) + distribution("Existing MCP server", s["mcp"], n)
             + distribution("Verdict", s["verdict"], n) + distribution("Main blocker", s["blockers"], n) + "</div>")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>100 Apps: Agent-Readiness Study</title>
<meta name="description" content="An AI research agent checked 100 apps for auth, access, API surface and MCP, with quote-level evidence and a verified accuracy sample.">
<style>{CSS}</style></head><body><main>
<small>Case study · App research agent</small>
<h1>Can these 100 apps become agent toolkits?</h1>
<p class="lead">An AI agent researched {s['n']} of 100 apps: auth, self-serve vs gated access, API surface, MCP and
buildability, each key answer backed by a quote from a real page. {verified} also went through {passes_text}.
Code checks every quote; a human checks a sample.</p>
<nav>{run}<a href="data.json">data.json (for agents)</a> · <a href="#patterns">Patterns</a> · <a href="#agent">Agent</a> ·
<a href="#verification">Verification</a> · <a href="#results">All results</a></nav>{gap}
{tiles(s, acc)}
<h2 id="patterns">Patterns</h2>{headline(rows, s, acc)}
{('<div class="insight"><h4>Why these patterns appear</h4>' + md(insights) + '</div>') if insights else ''}
<h3>By category</h3>{category_matrix(rows) if rows else ''}
<h3>Distributions</h3>{dists if rows else ''}
<h2 id="agent">The agent</h2>{workflow()}
<p><small>Model: {e(models)}. Composio retired its COMPOSIO_SEARCH toolkit (HTTP 410), so pages are found without a search
engine; Composio's SDK supplies the toolkit catalogue used as a cross-check.</small></p>
<h3>Where a human was needed</h3>{notes_html}
<h2 id="verification">Verification</h2>{accuracy(acc, rows, s)}
<h2 id="results">All results</h2><p><small>Click an evidence link to see the source page. Rows with flags need a human look.</small></p>
<input id="q" placeholder="Filter: app, category, oauth2, partner, official..." aria-label="Filter results">
{results_table(rows)}
<p><small>{s['n']} of 100 apps · {verified} through the verification passes · built by report.py (no AI)</small></p>
<script>document.getElementById('q').oninput=function(){{var q=this.value.toLowerCase();
document.querySelectorAll('#all tbody tr').forEach(function(t){{t.hidden=t.textContent.toLowerCase().indexOf(q)<0}})}}</script>
</main></body></html>"""
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page, encoding="utf-8")
    write_json(ROOT / "docs" / "data.json", {"allowed_values": CHOICES, "accuracy": acc, "apps": rows})
    print(f"Wrote docs/index.html with {len(rows)} apps")


if __name__ == "__main__":
    main()
