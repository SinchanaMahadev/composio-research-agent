# App research agent

Researches 100 apps (`apps.csv`): auth, self-serve vs gated, API surface, MCP, buildability and evidence.
Details are in `SPEC.md`.

## Pipeline
1. `research.py` - finds and reads real pages, then Gemini fills a fixed schema with quotes. Pages come from:
   - the app's own docs site (the hint address, `docs.`/`developers.` subdomains, and links on them that
     match auth, access/pricing, API reference or MCP),
   - addresses Gemini suggests (a guess that does not load is dropped; only downloaded text reaches the model),
   - the official MCP Registry and GitHub repository search, which show who owns each MCP server.
2. Code check - does each quote appear on the cited page? Plus: quotes stitched with "...", an
   "official" MCP server whose repository is not owned by the vendor, "no MCP" when a page mentions MCP,
   and login methods that disagree with Composio's existing toolkit for the app.
3. `verify.py` - a second, skeptical pass re-searches and challenges every answer.
4. `recover.py` - a third pass. Rows with warning signs (an "unknown" answer, a failed quote, "no MCP" or
   "community MCP") get a wider search beyond the hint's domain, and every row is re-checked with strict
   field rules (one label per credential, SDKs are not `cli_or_library`, MCP login is not API auth).
5. `check.py` - a human checks a 20-app sample (2 per category) and scores every pass.
6. `report.py` - builds `docs/index.html` and `docs/data.json`.

### Why not Composio search?
Composio retired its `COMPOSIO_SEARCH` toolkit: every call returns HTTP 410 (checked 2026-11-28). Its other
search toolkits (Tavily, Exa, SerpAPI...) need separate paid keys, and Gemini's Google Search grounding is not
available on a free Gemini key. Composio is still used for its toolkit catalogue: each row says whether
Composio already has a toolkit for the app and which login methods it uses.

## Setup

**1. Install Python 3.11 or newer** from python.org. On Windows, tick "Add Python to PATH".

**2. Open a terminal in this folder and install the package.**

macOS / Linux:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

Windows (PowerShell):

    py -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt

If PowerShell blocks the activate script, run `Set-ExecutionPolicy -Scope Process Bypass` and try again.
Activate the environment again in every new terminal.

**3. Get two API keys.**
- Composio: sign in at https://dashboard.composio.dev, then your project's **Settings > API Keys**.
- Optional: a GitHub token (`GITHUB_TOKEN`, no scopes needed) raises GitHub's search limit from 10 to 30 calls a minute.
- Gemini: sign in to Google AI Studio (https://aistudio.google.com) and create an API key.

**4. Save the keys.** Copy `.env.example` to a new file named exactly `.env` (`cp .env.example .env`, or
`copy .env.example .env` on Windows) and paste each key after its `=`, with no spaces.
`.env` is ignored by git. Never share it or paste keys into chats or screenshots.
A variable already set in your terminal takes priority over `.env`.

## Run

Run these in order. On macOS/Linux `python` works once the environment is active.

    python test_offline.py                   # code tests, no keys or internet needed
    python check_setup.py                    # one real search, fetch and AI call
    python research.py --ids 4,61,71         # small sample
    python verify.py --ids 4,61,71

Open `results/pass2/4.json`, `61.json`, `71.json`. For each, open the cited links, find the quotes and
check the answers. Compare with `reference_sample.md`. Only then run all 100:

    python research.py
    python verify.py
    python recover.py
    python check.py sample                   # fill human_check.csv from official docs
    python check.py score
    python report.py

Fill `human_check.csv` **before** reading the agent's answers for those 20 apps.
Write `human_notes.md` (where a human was needed) and `insights.md` (why the patterns appear), set `REPO_URL`
in `.env`, then run `python report.py` again. Both files are shown on the page.

## When something fails
| Message | What to do |
| --- | --- |
| `Setup problem` | Follow the listed lines (missing key or package). |
| `FAIL Composio toolkit catalogue` | Check the Composio key. Research still runs; the toolkit column says "not checked". |
| `GitHub search rate limited` | The run waits 60 seconds by itself. Set `GITHUB_TOKEN` to avoid it. |
| `Gemini rejected the request` | Check the key and `GEMINI_MODEL`. |
| `Daily free limit reached` | Run again later, or change `GEMINI_MODEL`. |
| `rate limited` repeatedly | Set `LLM_PAUSE_SECONDS=10`. |
| `3 apps failed in a row` | Run `python check_setup.py`. |
| `N failed: ...` | Run the same command again; saved apps are skipped. |

To redo an app, delete its files in `results/pass1` and `results/pass2`.

## Deploy
1. Push this folder to a GitHub repository, including `docs/`. Check that `.env` is not in it.
2. Settings > Pages > Deploy from a branch > `main`, folder `/docs`.
3. Settings > Secrets and variables > Actions: add `COMPOSIO_API_KEY` and `GEMINI_API_KEY`.
4. Actions > Run research agent. It runs tests, the setup check and a few apps, and attaches the report.

Only people with write access to the repository can start that run; others can run it locally.

## Limits
- A matching quote proves the text exists, not that the AI read it correctly.
- "No MCP found" is not proof that none exists.
- Pages are cut at 15,000 characters; JavaScript-heavy or login-only pages may be missed.
- There is no general web search engine: pages that are not linked from the vendor's site and that Gemini
  does not suggest are never read (blog posts, third-party docs).
- Code checks that an "official" MCP repository on GitHub belongs to the vendor, but does not check that
  other sources are the vendor's own site. Check that by hand.
- No browser agent is included.
