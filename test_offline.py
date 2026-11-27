"""Offline tests with FAKE search and Gemini replies, run in a temporary folder.
They test the code. They say nothing about research accuracy.
Usage: python test_offline.py
"""
import contextlib, csv, io, json, os, shutil, sys, tempfile, types, unittest, urllib.error
from collections import Counter
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp())
for f in [*HERE.glob("*.py"), HERE / "apps.csv"]:
    shutil.copy(f, TMP)
sys.path.insert(0, str(TMP))
import common, research, verify, recover, check, report, check_setup  # noqa: E402

common.PAUSE = 0
QUOTE = "Authenticate every request with an API key from your free account settings"
# PAGE must survive _html_to_text; use plain text (no HTML tags to strip).
PAGE = (QUOTE + ". We offer a REST API. <script>alert(1)</script> ") * 5
URL = "https://example.com/docs"


# ---------------------------------------------------------------------------
# Fakes that replace the new direct-HTTP layer for offline tests
# ---------------------------------------------------------------------------

def fake_propose_urls(query, app="", hint=""):
    """Return one URL so that gather() has something to fetch."""
    return [URL]


def fake_fetch_raw(url, timeout=20, headers=None):
    """Return PAGE as raw HTML text for any URL."""
    return PAGE


CATALOGUE = [{"slug": "salesforce", "name": "Salesforce", "app_url": "https://www.salesforce.com",
              "auth_schemes": ["OAUTH2"]},
             {"slug": "acme_tool", "name": "Acme Tool", "app_url": "https://app.acme.io", "auth_schemes": []},
             {"slug": "zoho_books", "name": "Zoho Books", "app_url": "https://zoho.com", "auth_schemes": []},
             {"slug": "zoho_invoice", "name": "Zoho Invoice", "app_url": "https://zoho.com", "auth_schemes": []}]


def fake_llm(prompt):
    ev = {"url": URL, "quote": QUOTE}
    return {"one_liner": "<img src=x onerror=alert(1)>", "auth_methods": ["API_KEY", "magic"],
            "access": "self_serve_free", "api_type": ["rest"], "api_breadth": "huge", "mcp": "none_found",
            "verdict": "buildable_now", "blocker": "none",
            "evidence": {"auth_methods": ev, "access": ev,
                         "api_type": {"url": URL, "quote": "this sentence was invented by the model"},
                         "mcp": {"url": "javascript:alert(1)", "quote": "x"}}}


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def http_error(code, body=""):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body.encode()))


def reply(obj):
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]}).encode())


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "results", ignore_errors=True)
        shutil.rmtree(TMP / "docs", ignore_errors=True)
        for name in ("human_check.csv", "human_notes.md"):
            (TMP / name).unlink(missing_ok=True)


class AppList(Base):
    def test_100_apps_10_per_category(self):
        apps = common.load_apps()
        self.assertEqual([a["id"] for a in apps], [str(i) for i in range(1, 101)])
        self.assertEqual(sorted(Counter(a["category"] for a in apps).values()), [10] * 10)


class Cleaning(Base):
    def test_missing_answers_are_unknown_not_none(self):
        for raw in ({}, {"auth_methods": None, "api_type": [None], "blocker": None}, "junk"):
            r = common.clean(raw)
            self.assertEqual((r["auth_methods"], r["api_type"], r["blocker"]), (["unknown"], ["unknown"], "unknown"))

    def test_explicit_none_is_kept_and_mixed_values_resolved(self):
        self.assertEqual(common.clean({"auth_methods": ["none"]})["auth_methods"], ["none"])
        self.assertEqual(common.clean({"auth_methods": ["unknown", "oauth2"]})["auth_methods"], ["oauth2"])

    def test_extra_keys_and_bad_evidence_removed(self):
        r = common.clean({"changed": ["x"], "id": "999", "evidence": {
            "auth_methods": {"url": ["a"], "quote": "q"}, "access": "text", "other": {"url": "u", "quote": "q"}}})
        self.assertNotIn("changed", r)
        self.assertNotIn("id", r)
        self.assertEqual(r["evidence"], {})


class Quotes(Base):
    def flag(self, quote, page, url="u"):
        rec = common.clean({"api_type": ["rest"], "evidence": {"api_type": {"url": url, "quote": quote}}})
        return [p for p in common.check_evidence(rec, {"u": page}) if p.startswith("api_type")]

    def test_real_quote_accepted(self):
        self.assertEqual(self.flag(QUOTE, PAGE), [])

    def test_markdown_link_and_trailing_slash_accepted(self):
        page = "Use an [API key](https://x.com/keys) to authenticate every request."
        self.assertEqual(self.flag("Use an API key to authenticate every request", page, "u/"), [])

    def test_bad_quotes_rejected(self):
        self.assertIn("not found", self.flag("this sentence was invented by the model", PAGE)[0])
        self.assertIn("not found", self.flag("rest in your own security", "great interest in your own security")[0])
        self.assertIn("too short", self.flag("REST API", PAGE)[0])
        self.assertIn("never fetched", self.flag(QUOTE, PAGE, "elsewhere")[0])
        self.assertIn("'...'", self.flag("Authenticate every request ... free account settings", PAGE)[0])

    def test_mcp_checks(self):
        none = common.clean({"mcp": "none_found"})
        self.assertIn("mentioned on u", common.check_evidence(none, {"u": "Try our MCP server today"})[-1])
        self.assertEqual(common.check_evidence(none, {"u": "nothing here"})[-1], "mcp: absence needs a human check")
        page = "The Acme MCP server connects your AI tools to Acme"
        rec = common.clean({"mcp": "official", "evidence": {"mcp": {
            "url": "https://github.com/fan/acme-mcp/", "quote": page}}})
        self.assertIn("belongs to 'fan'", common.check_evidence(rec, {"https://github.com/fan/acme-mcp": page}, "Acme")[-1])
        rec["evidence"]["mcp"]["url"] = "https://github.com/acme-inc/acme-mcp"
        mcp_flags = [p for p in common.check_evidence(rec, {"https://github.com/acme-inc/acme-mcp": page}, "Acme")
                     if p.startswith("mcp")]
        self.assertEqual(mcp_flags, [])


class ComposioCalls(Base):
    """Tests for composio_run (kept for the stub) and the new search/fetch layer."""

    def client(self, response):
        calls = []

        class Tools:
            def execute(self, slug, **kw):
                calls.append((slug, kw))
                return response
        module = types.ModuleType("composio")
        module.Composio = lambda: types.SimpleNamespace(tools=Tools())
        return module, calls

    def test_success_and_call_arguments(self):
        module, calls = self.client({"successful": True, "data": {"a": 1}})
        common._client = None
        with mock.patch.dict(sys.modules, {"composio": module}):
            self.assertEqual(common.composio_run("S", {"q": 1}), {"a": 1})
        self.assertTrue(calls[0][1]["dangerously_skip_version_check"])
        self.assertEqual(calls[0][1]["arguments"], {"q": 1})
        common._client = None

    def test_failure_retried_then_raised(self):
        module, calls = self.client({"successful": False, "error": "bad key"})
        common._client = None
        with mock.patch.dict(sys.modules, {"composio": module}), mock.patch.object(common.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "bad key"):
                common.composio_run("S", {})
        self.assertEqual(len(calls), 3)
        common._client = None

    def test_gather_raises_when_nothing_can_be_found(self):
        with mock.patch.object(common, "_propose_urls_via_llm", side_effect=RuntimeError("bad key")), \
             mock.patch.object(common, "_fetch_raw", side_effect=OSError("offline")):
            with self.assertRaisesRegex(RuntimeError, "no pages found"):
                quiet(common.gather, "X", "x.com", ["a", "b"])

    def test_gather_prefers_own_docs_and_covers_every_topic(self):
        home = ('<a href="/blog/news">News</a> <a href="https://evil.com/api">Elsewhere</a>'
                '<a href="/partners">Partners</a> <a href="https://docs.x.com/auth">Authentication</a>'
                '<a href="/pricing">Pricing</a> <a href="/mcp">MCP server</a> <a href="/api">API</a> ') + PAGE
        fetched = []

        def fetch_raw(url, timeout=20, headers=None):
            fetched.append(url)
            if "api.github.com" in url or "registry" in url:
                raise OSError("offline")
            return home if url == "https://x.com" else PAGE + url      # distinct text per page

        with mock.patch.object(common, "_propose_urls_via_llm", return_value=["https://x.com/guess"]), \
             mock.patch.object(common, "_fetch_raw", fetch_raw):
            pages = quiet(common.gather, "X", "x.com", ["q"], 3, 6)
        self.assertEqual(list(pages)[:2], ["https://x.com", "https://docs.x.com"])
        for wanted in ("https://docs.x.com/auth", "https://x.com/pricing", "https://x.com/mcp"):
            self.assertIn(wanted, pages)
        for unwanted in ("https://evil.com/api", "https://x.com/blog/news", "https://x.com/partners"):
            self.assertNotIn(unwanted, fetched)
        self.assertLessEqual(len(pages), 6)

    def test_mcp_listings_show_owner_and_read_vendor_repo(self):
        registry = {"servers": [{"server": {"name": "com.x/mcp", "description": "X official tools",
                                            "repository": {"url": "https://github.com/x-inc/x-mcp"}}},
                                {"server": {"name": "io.other/thing", "description": "unrelated"}}]}
        search = {"items": [{"full_name": "x-inc/x-mcp", "html_url": "https://github.com/x-inc/x-mcp",
                             "owner": {"login": "x-inc", "type": "Organization"}, "stargazers_count": 5,
                             "description": "Official X MCP server"},
                            {"full_name": "fan/x-mcp", "html_url": "https://github.com/fan/x-mcp",
                             "owner": {"login": "fan", "type": "User"}, "stargazers_count": 9,
                             "description": "Official X MCP server"}]}

        def fetch_raw(url, timeout=20, headers=None):
            if "registry" in url:
                return json.dumps(registry)
            if "api.github.com" in url:
                return json.dumps(search)
            return PAGE
        with mock.patch.object(common, "_fetch_raw", fetch_raw):
            pages = quiet(common.mcp_sources, {"app": "X"})
        text = " ".join(pages.values())
        self.assertIn("com.x/mcp", text)
        self.assertNotIn("io.other", text)
        self.assertIn("owner fan, account type User", text)
        self.assertIn("https://github.com/x-inc/x-mcp", pages)      # vendor-owned repo is read
        self.assertNotIn("https://github.com/fan/x-mcp", pages)


class Sites(Base):
    def test_hint_and_seed_addresses(self):
        self.assertEqual(common.hint_urls("harvestapp.com (help.getharvest.com/api-v2)"),
                         ["https://harvestapp.com", "https://help.getharvest.com/api-v2"])
        self.assertEqual(common.hint_urls("paygent (NMI-powered)"), [])
        self.assertEqual(common.seed_urls("attio.com")[1:], ["https://docs.attio.com", "https://developers.attio.com",
                                                             "https://developer.attio.com"])
        self.assertEqual(common.seed_urls("developers.notion.com"), ["https://developers.notion.com"])
        self.assertEqual(common.seed_urls("github.com/a/b"), ["https://github.com/a/b"])

    def test_shared_hosts_need_matching_path(self):
        seed = "https://developers.facebook.com/docs/whatsapp"
        self.assertTrue(common.same_site("https://developers.facebook.com/docs/whatsapp/cloud-api", seed))
        self.assertTrue(common.same_site("https://developers.facebook.com/documentation/x/whatsapp/overview", seed))
        self.assertTrue(common.same_site("https://docs.github.com/en/rest/auth", "https://docs.github.com/rest"))
        self.assertFalse(common.same_site("https://www.zoho.com/zia/agents", "https://zoho.com/crm"))
        self.assertTrue(common.same_site("https://www.zoho.com/crm/developer/docs", "https://zoho.com/crm"))
        self.assertFalse(common.same_site("https://developers.facebook.com/docs/instagram", seed))
        self.assertTrue(common.same_site("https://docs.x.com/a", "https://x.com"))
        self.assertFalse(common.same_site("https://notx.com/a", "https://x.com"))

    def test_composio_toolkit_match(self):
        with mock.patch.object(common, "composio_catalogue", return_value=CATALOGUE):
            self.assertEqual(common.composio_toolkit({"app": "Salesforce", "hint": "x"})["slug"], "salesforce")
            self.assertEqual(common.composio_toolkit({"app": "Acme", "hint": "acme.io"})["slug"], "acme_tool")
            # two toolkits share zoho.com, so a domain match is too ambiguous
            self.assertEqual(common.composio_toolkit({"app": "Zoho CRM", "hint": "zoho.com/crm"})["status"],
                             "none_found")
        with mock.patch.object(common, "composio_catalogue", side_effect=RuntimeError("401")):
            self.assertEqual(quiet(common.composio_toolkit, {"app": "A", "hint": "a.com"})["status"], "not_checked")
        self.assertTrue(common.composio_auth_note({"auth_methods": ["api_key"]}, {"auth_schemes": ["OAUTH2"]}))
        self.assertFalse(common.composio_auth_note({"auth_methods": ["oauth2"]}, {"auth_schemes": ["OAUTH2"]}))


@mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"})
class Gemini(Base):
    def call(self, *effects):
        with mock.patch.object(common.urllib.request, "urlopen", side_effect=effects) as opened, \
                mock.patch.object(common.time, "sleep"):
            return quiet(common.ask_llm, "hi"), opened

    def test_parses_reply_without_deprecated_parameters(self):
        out, opened = self.call(reply({"ok": 1}))
        self.assertEqual(out, {"ok": 1})
        self.assertNotIn(b"temperature", opened.call_args[0][0].data)

    def test_bad_key_stops_run(self):
        with self.assertRaises(common.Stop):
            self.call(http_error(400, "API key not valid"))

    def test_daily_limit_stops_run(self):
        with self.assertRaises(common.DailyLimit):
            self.call(http_error(429, "GenerateRequestsPerDayPerProject"))

    def test_temporary_errors_retried(self):
        out, opened = self.call(http_error(429, "PerMinute"), ConnectionResetError(), reply({"ok": 2}))
        self.assertEqual((out, opened.call_count), ({"ok": 2}, 3))


class Setup(Base):
    def test_preflight_reports_missing_keys(self):
        with mock.patch.dict(os.environ, {"COMPOSIO_API_KEY": "", "GEMINI_API_KEY": ""}):
            with self.assertRaises(SystemExit) as caught:
                common.preflight()
        self.assertIn("COMPOSIO_API_KEY is not set", str(caught.exception))
        self.assertIn("GEMINI_API_KEY is not set", str(caught.exception))

    def test_env_file_loaded_without_overriding(self):
        env = TMP / "t.env"
        env.write_text('# c\nT_A="one"\nT_B=two\nT_C=\n', encoding="utf-8")
        with mock.patch.dict(os.environ, {"T_B": "real"}):
            common.load_env_file(env)
            self.assertEqual((os.environ["T_A"], os.environ["T_B"], "T_C" in os.environ), ("one", "real", False))

    def test_check_setup_fails_loudly(self):
        with mock.patch.object(check_setup, "preflight"), \
                mock.patch.object(check_setup, "composio_catalogue", side_effect=RuntimeError("401")), \
                mock.patch.object(check_setup, "mcp_sources", return_value={}), \
                mock.patch.object(check_setup, "fetch_pages", return_value={}), \
                mock.patch.object(check_setup, "ask_llm", return_value={"ready": True}):
            with self.assertRaisesRegex(SystemExit, "NOT ready"):
                quiet(check_setup.main)


@mock.patch.object(research, "preflight", lambda: None)
@mock.patch.object(verify, "preflight", lambda: None)
@mock.patch.object(common, "_propose_urls_via_llm", fake_propose_urls)
@mock.patch.object(common, "_fetch_raw", fake_fetch_raw)
@mock.patch.object(common, "composio_catalogue", lambda: CATALOGUE)
@mock.patch.object(research, "ask_llm", fake_llm)
@mock.patch.object(verify, "ask_llm", fake_llm)
class Pipeline(Base):
    def run_main(self, module, *args):
        with mock.patch.object(sys, "argv", ["x", *args]):
            quiet(module.main)

    def count(self, stage):
        return len(list((TMP / "results" / stage).glob("*.json")))

    def test_all_100_apps_and_resume(self):
        self.run_main(research)
        self.run_main(verify)
        self.assertEqual((self.count("pass1"), self.count("pass2")), (100, 100))
        self.assertEqual(self.count("raw/pass2"), 100)
        rec = common.read_json(TMP / "results/pass2/1.json")
        self.assertEqual((rec["app"], rec["auth_methods"], rec["api_breadth"]), ("Salesforce", ["api_key"], "unknown"))
        self.assertIn("api_type: quote not found on cited page", rec["problems"])
        self.assertEqual(rec["composio_toolkit"]["slug"], "salesforce")
        self.assertIn("auth_methods: Composio's existing toolkit uses OAuth2, which this answer lacks", rec["problems"])
        self.assertTrue(rec["model"] and rec["run_at"])
        with mock.patch.object(research, "ask_llm", side_effect=AssertionError("should skip")):
            self.run_main(research)

    def test_ids_selects_apps(self):
        self.run_main(research, "--ids", "4,61")
        self.assertEqual(sorted(p.stem for p in (TMP / "results/pass1").glob("*.json")), ["4", "61"])
        with self.assertRaises(SystemExit):
            self.run_main(research, "--ids", "101")

    def test_failure_gives_error_exit(self):
        def sometimes(prompt):
            if '"HubSpot"' in prompt:
                raise RuntimeError("boom")
            return fake_llm(prompt)
        with mock.patch.object(research, "ask_llm", sometimes):
            with self.assertRaisesRegex(SystemExit, "1 failed: HubSpot"):
                self.run_main(research, "--limit", "3")
        self.assertEqual(self.count("pass1"), 2)

    def test_stops_after_three_failures_in_a_row(self):
        with mock.patch.object(research, "ask_llm", side_effect=RuntimeError("boom")) as llm:
            with self.assertRaisesRegex(SystemExit, "3 apps failed"):
                self.run_main(research)
        self.assertEqual(llm.call_count, 3)

    def test_recovery_pass(self):
        self.run_main(research, "--limit", "2")
        self.run_main(verify, "--limit", "2")
        rec = common.read_json(TMP / "results/pass2/1.json")
        # fake_llm answers mcp none_found and a made-up api_type quote: both are warning signs
        self.assertEqual(recover.reasons(rec), ["api", "mcp"])
        clean_rec = dict(rec, mcp="official", problems=[], auth_methods=["oauth2"])
        self.assertEqual(recover.reasons(clean_rec), [])
        with mock.patch.object(recover, "preflight", lambda: None), mock.patch.object(recover, "ask_llm", fake_llm):
            self.run_main(recover, "--limit", "2")
        out = common.read_json(TMP / "results/pass3/1.json")
        self.assertEqual(out["recovery_reasons"], ["api", "mcp"])
        self.assertIn("changed", out)
        with self.assertRaisesRegex(SystemExit, "no pass 2"):
            with mock.patch.object(recover, "preflight", lambda: None):
                self.run_main(recover, "--limit", "3")

    def test_verify_without_pass1_is_an_error(self):
        with self.assertRaisesRegex(SystemExit, "no pass 1"):
            self.run_main(verify, "--limit", "2")

    def fill_sheet(self, **answers):
        quiet(check.sample)
        with open(check.SHEET, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        rows[0].update(answers)
        with open(check.SHEET, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        return rows

    def test_sample_and_score(self):
        self.run_main(research)
        self.run_main(verify)
        rows = self.fill_sheet(auth_methods="oauth2; api_key", access="self_serve_free")
        self.assertEqual(sorted(Counter(common.load_apps()[int(r["id"]) - 1]["category"] for r in rows).values()), [2] * 10)
        quiet(check.score)
        p1 = common.read_json(TMP / "results/accuracy.json")["passes"]["pass1"]
        self.assertEqual((p1["right"], p1["total"]), (1, 2))
        with self.assertRaises(SystemExit):
            check.sample()

    def test_score_rejects_bad_input_and_missing_results(self):
        self.fill_sheet(access="free")
        with self.assertRaisesRegex(SystemExit, "Invalid answer"):
            check.score()
        check.SHEET.unlink()
        self.fill_sheet(access="paid_plan")
        with self.assertRaisesRegex(SystemExit, "both pass 1 and pass 2"):
            check.score()
        self.assertFalse((TMP / "results/accuracy.json").exists())

    def test_report_is_safe_and_honest(self):
        self.run_main(research, "--limit", "2")
        (TMP / "human_notes.md").write_text("Replace this with notes", encoding="utf-8")
        quiet(report.main)
        page = (TMP / "docs/index.html").read_text(encoding="utf-8")
        for bad in ("<img src=x", "<script>alert", 'href="javascript:'):
            self.assertNotIn(bad, page)
        for needed in ("2 of 100", "Not researched (98)", "Not yet measured", "NOT WRITTEN YET"):
            self.assertIn(needed, page)
        self.assertEqual(len(common.read_json(TMP / "docs/data.json")["apps"]), 2)

    def test_report_with_no_results(self):
        quiet(report.main)
        self.assertIn("No results yet", (TMP / "docs/index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
