# tensorcapital

Macro-regime estimation skill: a monthly probability estimate over four
market regimes (Goldilocks / Reflation / Stagflation / Risk_Off), replicating
J.P. Morgan's cross-asset systematic strategy team framework (Salopek,
Djambazovska, Tzotchev — "With a Little Help from My Friends: Agentic AI for
Market Regimes and Asset Allocation," 2026-07-09). v1 of the skill was built
off secondary coverage of that note, including
[MarketWatch's write-up](https://www.marketwatch.com/story/theres-good-and-bad-news-if-you-want-to-copy-jpmorgans-new-ai-agent-that-outperforms-the-60-40-portfolio-46920f9e);
v2 is built directly off the full JPM memo (see `agentic/skills/` for both).

A deterministic collector snapshots macro, market, and (optional) positioning
data; an ensemble of LLM classifiers converts it into a probability vector;
results are persisted and written up as a memo with allocation tilts.

## Structure
```
agentic/
  skills/
    estimating-macro-regime-v1.md    # v1 skill definition
    estimating-macro-regime-v2.md    # v2, supersedes v1 — use this one
  servers/
    fred/
      fred_client.py                 # keyless FRED client (fredgraph.csv)
      run_regime_snapshot.py         # deterministic Step-1 data collector
      server.py                      # optional FastMCP server (FRED tools)
      README.md                      # FRED gotchas, UW policy, look-ahead notes
      backtest/                      # historical snapshot JSONs (2025-01..2026-06)
      regime_snapshot_2026-07*.json  # first validation snapshots (UW + public)
    unusual-whales/
      uw_client.py                   # optional positioning-layer client
  am-research/
    macro_regime_memo_2026-07.md     # sample memo output
dashboard/
  data/
    regime_history.csv               # running history of monthly regime calls
  research/
    build_regime_viz.py              # regenerates the visualization's embedded data
    regime-visualization.html        # self-contained animated regime quadrant chart
```

## Skills: v1 vs v2
Both files implement the same four-regime classification (deterministic
collector → parallel LLM ensemble → aggregate → persist → memo), but v2
supersedes v1 rather than sitting alongside it as an alternative:

- **Source material.** v1 was built off MarketWatch/Bloomberg secondary
  coverage of the JPM note. v2 is built directly off the full 24-page JPM
  memo, which includes JPM's own prompt design, a four-model comparison
  (Opus 4.8, Sonnet 4.6, GPT-5.5, GPT-5.2), look-ahead-bias diagnostics, and
  an 8-way backtest — v2 folds in the reusable, validated pieces of that
  methodology.
- **Historical base-rate priors.** v2 adds JPM's measured regime frequency
  bands (e.g. Goldilocks ~38–57% of months) and regime-conditioned Sharpe
  signature, used as a sanity check on each month's call, not present in v1.
- **Reasoning effort.** v2 adds a `{{REASONING_EFFORT}}` variable (default
  `low`), backed by JPM's own ablation showing extra thinking doesn't
  improve cross-model consensus or backtest Sharpe on this task. v1 has no
  equivalent control.
- **No-context control check.** v2 adds Step 2b: a subagent given only the
  date (no data) guesses the regime from memory; comparing it to the
  data-driven ensemble's call is a diagnostic for look-ahead / memorization
  leakage. v1 has no equivalent check.
- **Sampling-noise and base-rate benchmarks.** v2's aggregation step adds
  JPM's measured ~84% top-1 ensemble-agreement benchmark and a base-rate
  sanity check, both used to flag a month's call as suspect. v1 only flags
  ambiguity via the >15pt ensemble-spread rule.
- **Residual look-ahead caveat.** v2 explicitly notes that date-stripping
  alone doesn't close all look-ahead channels — a distinctive data
  fingerprint (e.g. 2008- or 2020-like) can still be recognized from
  training memory — and asks for this to be flagged in the memo. v1 doesn't
  surface this caveat.
- **Fixed allocation playbook.** v2 embeds JPM's fixed regime→portfolio
  weight table (Fig. 19) directly in the skill as the Allocation Tilt
  starting point. v1 leaves the mapping to the regime definitions only.
- **Memo and history schema.** v2's memo adds a "Look-Ahead Diagnostics"
  section, and its `regime_history.csv` row adds `no_context_agree` and
  `control_flag` columns that v1's schema doesn't have.

Use v2 for all new runs; v1 is kept for reference/reproducibility of the
first (2026-07) validation run.

## Setup
```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Environment variables (both optional — the skill degrades gracefully to
public-only data without them):
- `FRED_API_KEY` — unlocks the official FRED API and ALFRED vintage queries
  for look-ahead-free backtests. Without it, `fred_client.py` falls back to
  keyless `fredgraph.csv`.
- `UW_API_KEY` — enables the Unusual Whales positioning overlay (put/call
  premium, intraday tide, ETF flows, insider tone, deterministic risk-off
  modifier). Without it, the skill runs on FRED + yfinance only.

## Running the skill
Run the v2 skill definition at `agentic/skills/estimating-macro-regime-v2.md`
with an agent (e.g. `claude -p`) that can execute its steps: it shells out to
the deterministic collector, spawns parallel LLM classifiers, aggregates and
persists the result, and writes a memo.

The collector can also be run standalone:
```
cd agentic/servers/fred
python3 run_regime_snapshot.py --uw auto   # auto|on|off
```

## Visualization
`dashboard/research/regime-visualization.html` is a self-contained,
no-server-needed animated chart of the regime history: months are plotted on
a growth × inflation quadrant (growth = 10y z-score of INDPRO YoY, inflation
= core CPI YoY minus the 2% target, both 3-month smoothed), colored by
dominant regime, with an "▶ Animate" button that steps month-by-month and
pauses at confirmed regime transitions (an argmax flip that persists ≥ 2
months).

`build_regime_viz.py` regenerates the chart's data after a `regime_history.csv`
update: it reads the CSV, pulls core CPI (`CPILFESL`) and industrial
production (`INDPRO`) from FRED's keyless CSV endpoint, derives the quadrant
axes and confirmed transitions, and rewrites the JSON payload embedded
between the `/*DATA_START*/` and `/*DATA_END*/` markers in the HTML in place.
It edits the HTML file rather than generating it, so `regime-visualization.html`
must already exist with those markers before running it:
```
cd dashboard/research
python3 build_regime_viz.py
```
Then open `regime-visualization.html` directly in a browser.

## Cadence
Monthly, on the 1st (evening IST), after the month-end core PCE release
propagates to FRED — see the skill file's Cadence section for the full
rationale and freshness-gate behavior.
