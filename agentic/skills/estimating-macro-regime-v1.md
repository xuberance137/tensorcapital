---
agent_role: Macro Regime Analyst
department: Asset Allocation
author: Gopal Erinjippurath (gopal.e@gmail.com)
version: 1.0.0
last_updated: 2026-07-15
tags: [macro, regime-detection, asset-allocation, fred, options-flow]
capabilities: [regime_classification, probability_ensemble, allocation_tilt]
requires: [agentic/servers/fred/, yfinance; optional UW_API_KEY + agentic/servers/unusual-whales/]
---

# Skill: Estimating the Macro Regime (JPM 4-Regime Replication)

## Overview
Monthly probability estimate over the four market regimes defined by
J.P. Morgan's cross-asset systematic strategy team (Salopek et al., note of
2026-07-09, as reproduced in MarketWatch/Bloomberg coverage). A deterministic
collector snapshots the macro/market/positioning data; an ensemble of LLM
classifiers converts it into a probability vector; results are persisted and
written up as a memo with allocation tilts.

**Degrades gracefully without Unusual Whales:** the UW layer is an optional
positioning overlay. With `UW_MODE=off` (or a dead key under `auto`) the skill
runs entirely on public data (FRED keyless CSV + yfinance) and skips the
positioning modifier. Never block on UW.

## Variables
- `{{UW_MODE}}`: `auto` | `on` | `off` — passed through to
  `run_regime_snapshot.py --uw {{UW_MODE}}` (Default: `auto`)
- `{{ENSEMBLE_N}}`: independent classifier runs (Default: 3)

## Regime Definitions (use verbatim in classifier prompts)
1. **Goldilocks** — growth above trend, inflation falling toward target,
   policy supportive/neutral; risk assets benefit, duration neutral.
2. **Reflation** — growth accelerating AND inflation rising, policy
   tightening behind the curve; cyclicals/credit benefit, long-duration
   government bonds suffer.
3. **Stagflation** — growth weak/falling while inflation high/sticky, policy
   constrained; defensive government bonds and real assets favoured,
   equities/credit lag.
4. **Risk_Off** — growth slowing sharply or financial stress dominant
   (widening credit spreads, equity drawdown, vol spike); long-duration
   government bonds (USD/JPY) are the haven, HY and EM under pressure.

## Execution Steps

### Step 1: Data Collection (deterministic, no LLM)
```bash
cd ~/projects/tensorcapital/agentic/servers/fred
python3 run_regime_snapshot.py --uw {{UW_MODE}}
```
Pillars from FRED (keyless fredgraph.csv; one series per request — batched
ids return a ZIP): growth (payrolls 3m ann., unemployment + Sahm gap, claims,
industrial production, real retail sales), inflation (core PCE y/y and 3m
ann., CPI, 5y5y breakeven), policy (fed funds, 2s10s, 10y real yield), stress
(HY OAS, VIX monthly avg, NFCI). Market layer via yfinance (3m/12m returns,
SPY drawdown, cyclicals-vs-defensives). Optional UW positioning layer:
put/call premium ratio, intraday tide, ETF net flows, insider tone, and a
**deterministic** `riskoff_modifier` (0/3/7/12 pts from fixed rules coded in
the collector — the LLM never chooses the shift).

The output JSON's `anonymized` section is date-free by design (the JPM
look-ahead control). Check `meta.uw_used` to know which mode actually ran.

### Step 2: Ensemble Classification ({{ENSEMBLE_N}} independent runs)
Spawn {{ENSEMBLE_N}} subagents IN PARALLEL. Each receives ONLY: the four
regime definitions above + the `anonymized` JSON section. No dates, no month
names, no current-events context, no hints about other runs. Each returns
strict JSON:
```json
{"p_goldilocks": 0, "p_reflation": 0, "p_stagflation": 0, "p_risk_off": 0,
 "confidence_pct": 0,
 "pillar_calls": {"growth": "", "inflation": "", "policy": "", "stress": ""},
 "rationale": ["<=3 bullets"]}
```
Probabilities must sum to 100. Classifiers weigh macro pillars first;
positioning data is corroborating evidence only.

### Step 3: Aggregate
- Ensemble probabilities = mean across runs (renormalize to 100).
- `ensemble_spread_max` = max over regimes of (max - min) across runs.
  If > 15 pts, flag the month **AMBIGUOUS** in history and memo — ambiguity
  is itself signal (Goldstein: chatbots "disagree with themselves").

### Step 4: Apply UW Modifier (deterministic, only if `meta.uw_used`)
- Add `riskoff_modifier.shift_pts` to `p_risk_off`, remove proportionally
  from the other three, renormalize to 100.
- Confidence haircut: reported confidence −(shift_pts / 2), floor 50.
- Report BOTH pre- and post-modifier vectors in the memo.
- If `uw_used` is false: skip entirely; label output "macro-only (public data)".

### Step 5: Persist
Append one row to `~/projects/tensorcapital/dashboard/data/regime_history.csv`
(create with header if missing):
```
month,mode,p_goldilocks,p_reflation,p_stagflation,p_risk_off,dominant,confidence_pct,ensemble_spread_max,uw_shift_pts,ambiguous
```
`mode` = `uw` or `public`. Probabilities post-modifier, 1 decimal.

### Step 6: Memo Output
Write `~/projects/tensorcapital/agentic/am-research/macro_regime_memo_YYYY-MM.md`:
1. **Regime Call** — dominant regime, probability, confidence, ambiguity flag.
2. **Probability Table** — per regime: ensemble mean, min–max across runs,
   post-UW-modifier value.
3. **Pillar Evidence** — FACTS (indicator values/z-scores from the JSON) vs
   INFERENCE (the pillar call), one line per pillar.
4. **Positioning Overlay** — UW metrics + which modifier rules triggered;
   or "not available (public mode)".
5. **Allocation Tilt** — map the dominant regime to the JPM playbook
   (see regime definitions); state what the second-place regime would imply.
6. **What Would Change the Call** — 2-3 concrete indicator thresholds.
7. **Data Lineage** — snapshot path, `meta.as_of`, sources, errors, mode.
No hallucinated numbers: if a field is null, write "n/a".

## Cadence
Monthly on the **1st, evening IST** (after US month-end close propagates to
FRED). Binding constraint is core PCE, released the last business day of each
month: on the 1st, payrolls/CPI/IP/PCE all reference the same completed month
and the run lands 2-4 days before the next payrolls print — a consistent
information frontier month over month. Scheduled runs pass `--require-fresh`
(collector exits 3 on mixed vintages; retry next day). Optional mid-month
re-run after a large CPI surprise. Suitable for `/schedule` or cron via
`claude -p`.

## Expected Output Format
Markdown memo as in Step 6, plus the raw snapshot JSON retained alongside
and one appended `regime_history.csv` row for the dashboard.
