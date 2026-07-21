# FRED Server — Macro Regime Data Layer

Keyless FRED access plus the monthly macro-regime snapshot behind the
`estimating-macro-regime` skill (`agentic/skills/estimating-macro-regime-v2.md`).
Replicates the four-regime framework from J.P. Morgan's cross-asset systematic
strategy team (Salopek et al., note of 2026-07-09: Goldilocks / Reflation /
Stagflation / Risk_Off on growth × inflation, plus policy and financial-stress
conditions), per the public MarketWatch/Bloomberg coverage.

## Files
- `fred_client.py` — minimal FRED client. **No API key needed**: uses
  `fredgraph.csv`. If `FRED_API_KEY` is set (free), switches to the official
  API and unlocks ALFRED vintage queries for look-ahead-free backtests.
- `run_regime_snapshot.py` — monthly collector: 16 derived indicators across
  growth / inflation / policy / stress pillars (FRED), 7 market metrics
  (yfinance), optional Unusual Whales positioning layer. Emits one
  **date-anonymized** JSON snapshot.
- `server.py` — FastMCP stdio server exposing `get_fred_series`,
  `get_fred_latest`, `get_regime_indicators`. Registered **user-scope** on
  this machine (`claude mcp add --scope user fred -- <dashboard venv python>
  <path>/server.py`) so every Claude Code session can use it. Re-register if
  the repo or venv moves.
- `regime_snapshot_2026-07*.json` — first validation snapshots (UW and
  public modes).

## FRED gotchas (encoded in the client — do not rediscover)
- `fredgraph.csv` serves **one series per request**; batching ids returns a
  ZIP archive, not CSV.
- Responses are UTF-8 with BOM → decode `utf-8-sig`.
- Missing observations are `"."` — skipped, never zeroed.
- Like UW, FRED's edge wants an explicit User-Agent.

## UW dependency policy
The system must outlive the UW trial. The positioning layer is strictly
additive, behind `--uw auto|on|off` (skill variable `{{UW_MODE}}` passes
through):
- `auto` (default): use UW if `UW_API_KEY` is set and responding, else run
  public-only and record the skip reason in `meta`.
- `on`: fail loudly (exit 1) if UW is unavailable.
- `off`: public datasets only (FRED + yfinance).
When UW is on, a **deterministic** risk-off modifier (0/3/7/12 pts from three
fixed rules: negative intraday tide, elevated 5d put/call premium, risk-on →
defensive ETF flow rotation) shifts probability into Risk_Off after the LLM
ensemble — the LLM never chooses the shift.

## Look-ahead bias: what's handled, what isn't
Live monthly runs have no look-ahead problem; **backtests do**, through four
doors:
1. **Data vintage & publication lag** — `fredgraph.csv` serves today's
   *revised* values, and month-M data must not appear in a mid-month-M
   backtest. Fix: ALFRED vintages (`realtime_end`) via `FRED_API_KEY`; the
   client supports it, the collector still needs an `--as-of` flag (TODO).
2. **Derived-series contamination** — z-scores / 3m / 12m changes must be
   computed on series truncated at the as-of date, never computed-then-sampled.
3. **LLM memorization** — the classifier may recognize famous macro
   constellations despite date anonymization (JPM: could not rule out the
   agents "cheated"). Cannot be eliminated; detect with a leak-detector field
   ("name the period if you think you know it"), perturbation tests (jitter
   inputs; big probability swings = recall, not reasoning), and **tool-less
   classifier subagents** (one web search breaks anonymization).
4. **Parameter hindsight** — modifier steps and the 15-pt ambiguity threshold
   were set a priori; if ever tuned on a backtest, that backtest is no longer
   validation. UW has only 90d trial lookback → backtests run `--uw off`.

## When to run each month
Binding constraint: **core PCE** (PCEPILFE) lands on the last business day of
the following month — the last essential input. Release calendar for
reference month M: payrolls first Friday of M+1, CPI ~10th–13th, IP/retail
~15th–17th, PCE month-end; policy/stress series are daily.

**Run on the 1st of each month, evening IST** (after US month-end close has
propagated to FRED). At that point every monthly pillar references the same
completed month, and the run lands 2–4 days before the next payrolls print —
a consistent information frontier month over month. Optional mid-month re-run
after a CPI surprise. TODO: freshness gate — verify PCEPILFE / CPIAUCSL /
PAYEMS agree on the latest reference month; exit "not ready" instead of
classifying on mixed vintages.

## First validation (2026-07, both modes)
3 independent date-anonymized classifier runs per mode; ensemble spread 10 pts
(UW) / 5 pts (public), well under the 15-pt ambiguity threshold:

| Regime | UW mode (post-modifier) | Public mode |
|---|---|---|
| Goldilocks | 17.4 | 11.7 |
| **Reflation** | **41.9** | **46.7** |
| Stagflation | 27.1 | 30.0 |
| Risk_Off | 13.7 | 11.7 |

Both modes agree: Reflation dominant (Fed easing into re-accelerating
inflation), Stagflation the tail to hedge. History accumulates in
`dashboard/data/regime_history.csv`; memos in
`agentic/am-research/macro_regime_memo_YYYY-MM.md`.
