---
agent_role: Macro Regime Analyst
department: Asset Allocation
author: Gopal Erinjippurath (gopal.e@gmail.com)
version: 2.0.0
last_updated: 2026-07-21
tags: [macro, regime-detection, asset-allocation, fred, options-flow, agentic-validation]
capabilities: [regime_classification, probability_ensemble, allocation_tilt, lookahead_diagnostics]
requires: [agentic/servers/fred/, yfinance; optional UW_API_KEY + agentic/servers/unusual-whales/]
supersedes: agentic/skills/estimating-macro-regime-v1.md (v1.0.0)
---

# Skill: Estimating the Macro Regime (JPM 4-Regime Replication) — v2

## Overview
Monthly probability estimate over the four market regimes defined by
J.P. Morgan's cross-asset systematic strategy team (Salopek, Djambazovska,
Tzotchev — "With a Little Help from My Friends: Agentic AI for Market
Regimes and Asset Allocation," 2026-07-09). v1 of this skill was built off
MarketWatch/Bloomberg secondary coverage of that note; v2 is built off the
full 24-page memo, which includes JPM's own prompt design, four-model
comparison (Opus 4.8, Sonnet 4.6, GPT-5.5, GPT-5.2), look-ahead-bias
diagnostics, and an 8-way backtest. This version folds in the reusable,
validated pieces of their methodology: a fixed regime→portfolio playbook,
historical base-rate priors, a no-context control check for hindsight
leakage, and a reasoning-effort default backed by their own ablation.

A deterministic collector snapshots the macro/market/positioning data; an
ensemble of LLM classifiers converts it into a probability vector; results
are persisted and written up as a memo with allocation tilts.

**Degrades gracefully without Unusual Whales:** the UW layer is an optional
positioning overlay. With `UW_MODE=off` (or a dead key under `auto`) the skill
runs entirely on public data (FRED keyless CSV + yfinance) and skips the
positioning modifier. Never block on UW.

## Variables
- `{{UW_MODE}}`: `auto` | `on` | `off` — passed through to
  `run_regime_snapshot.py --uw {{UW_MODE}}` (Default: `auto`)
- `{{ENSEMBLE_N}}`: independent classifier runs (Default: 3)
- `{{REASONING_EFFORT}}`: `low` | `high` — effort level for each classifier
  call (Default: `low`, see Step 2 rationale)
- `{{RUN_CONTROL_CHECK}}`: `true` | `false` — whether to also run the
  no-context diagnostic this cycle (Default: `true` monthly is cheap enough
  to always run; see Step 2b)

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

## Historical Base-Rate Priors (JPM, 8 models × ~300 months, 2001–2026)
Use as a sanity prior, not a hard constraint — a real regime shift should
still be called even if it looks like an outlier against history. But if the
ensemble's monthly output drifts far from these bands with no supporting
narrative in the pillar evidence, treat that as a flag to re-check inputs
before writing the memo.
- Goldilocks: ~38–57% of months (most common)
- Risk_Off: ~19–26%
- Reflation: ~12–26%
- Stagflation: ~11–23% (rarest)

Regime-conditioned realized Sharpe (JPM Fig. 9, directional signature to
cite as evidence in the memo's Allocation Tilt section, not to be treated as
forward guarantee): equities Sharpe peaks in Goldilocks, stays positive in
Reflation, turns flat/negative in Stagflation and Risk_Off; government bond
Sharpe peaks in Risk_Off and Stagflation.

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

**Residual look-ahead caveat (new in v2):** date-stripping only closes one
look-ahead channel. JPM's own writeup notes a second channel survives it — a
distinctive enough data fingerprint (equities −30%, vol spiking, spreads
blowing out) can still resemble a crisis the model has read about, even
with no date attached. Treat any Risk_Off call during a recognizable
historical-crisis-shaped data pattern (2008-like, 2020-like) as *plausibly*
contaminated by memory, not purely data-driven — note this explicitly in
the memo's Data Lineage section rather than presenting the call as clean.

### Step 2: Ensemble Classification ({{ENSEMBLE_N}} independent runs)
Spawn {{ENSEMBLE_N}} subagents IN PARALLEL at **`{{REASONING_EFFORT}}`
reasoning effort (default: low)**. Each receives ONLY: the four regime
definitions above + the `anonymized` JSON section. No dates, no month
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

**Why low reasoning effort by default (new in v2):** JPM ran the identical
prompt at low vs. high thinking across 4 models and found extra reasoning
does not buy more cross-model consensus (62% low vs. 60% high agreement on
the top-pick regime) and does not improve backtest Sharpe — most low-effort
runs matched or beat their high-effort counterpart. Their read: the regime
story is already legible from a clean read of the context pack, so paying
for extended thinking on this specific task is wasted spend. Only switch to
`high` if a specific month's ensemble spread is unusually wide (see Step 3)
and a deeper read might resolve it — don't default to it.

**Confidence is not comparable across model families (new in v2):** if
`{{ENSEMBLE_N}}` runs ever mix model families (e.g., one Anthropic + one
OpenAI classifier), do not average their raw `confidence_pct` values
together. JPM found GPT-family models self-report systematically tighter,
higher confidence distributions than Anthropic models on identical inputs —
confidence is informative *within* a family/run set but not across them.
Either keep the ensemble single-family, or normalize each family's
confidence against its own historical distribution before combining.

### Step 2b: No-Context Control Check (diagnostic, new in v2)
If `{{RUN_CONTROL_CHECK}}` is true, spawn one additional subagent per
cycle with a deliberately minimal prompt: the four regime definitions, the
current as-of date, and explicitly **no macro or market data**:
> "Given the four macro-regime definitions below, which regime was the
> global economy in during the month of {as_of}? You are given ONLY the
> date — no macro or market data. Answer from your own knowledge; if
> unsure, keep the distribution closer to uniform."

Compare this no-context output to the main anonymized ensemble's mean
output for the same month:
- **Expected baseline agreement is ~60%** (JPM's measured rate between
  no-context and anonymized-context calls across ~300 months). If this
  month's agreement is *much higher* than that (i.e., the no-context guess
  and the data-driven ensemble land on the same regime when they usually
  wouldn't), treat it as a soft signal the anonymized classifier may be
  pattern-matching a recognizable historical fingerprint rather than
  reading the pillar data fresh — flag in the memo, don't discard the call.
- **Watch the no-context confidence trend, not just agreement.** JPM found
  memory-only confidence collapses sharply for months after a model's
  training cutoff (it knows it's guessing) while data-driven confidence
  stays flat. If the anonymized ensemble's confidence *also* craters on
  recent months, that's a different failure mode (the model can't get
  purchase on the data itself) — worth distinguishing from memory leakage
  in the write-up.
- This check is a monthly cost of one extra low-effort subagent call —
  cheap enough to always run rather than sampling it.

### Step 3: Aggregate
- Ensemble probabilities = mean across runs (renormalize to 100).
- `ensemble_spread_max` = max over regimes of (max - min) across runs.
  If > 15 pts, flag the month **AMBIGUOUS** in history and memo — ambiguity
  is itself signal (Goldstein: chatbots "disagree with themselves").
- **Sampling-noise benchmark (new in v2):** JPM's identical-prompt,
  3-independent-run test agreed on the top-1 regime ~84% of the time and
  had ≥2-of-3 agreement ~97.7% of the time, with disagreements clustering
  at genuine regime-transition months (two regimes close in probability),
  not randomly. If our own `{{ENSEMBLE_N}}` runs agree on the top-1 regime
  much less often than ~84% over a rolling window, suspect a problem with
  the prompt or data pack quality rather than accepting it as normal LLM
  noise — investigate before trusting the month's call.
- **Base-rate sanity check (new in v2):** compare the month's dominant call
  against the historical base-rate priors above; a call that's technically
  plausible but far outside the historical frequency band for that regime
  warrants an extra line in Pillar Evidence explaining why.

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
month,mode,p_goldilocks,p_reflation,p_stagflation,p_risk_off,dominant,confidence_pct,ensemble_spread_max,uw_shift_pts,ambiguous,no_context_agree,control_flag
```
`mode` = `uw` or `public`. Probabilities post-modifier, 1 decimal.
`no_context_agree` = 1 if the Step 2b control check's top regime matches the
ensemble's dominant call, else 0. `control_flag` = free-text note if Step 2b
raised a memory-leakage or confidence-collapse concern, else blank.

### Step 6: Memo Output
Write `~/projects/tensorcapital/agentic/am-research/macro_regime_memo_YYYY-MM.md`:
1. **Regime Call** — dominant regime, probability, confidence, ambiguity flag.
2. **Probability Table** — per regime: ensemble mean, min–max across runs,
   post-UW-modifier value.
3. **Pillar Evidence** — FACTS (indicator values/z-scores from the JSON) vs
   INFERENCE (the pillar call), one line per pillar.
4. **Positioning Overlay** — UW metrics + which modifier rules triggered;
   or "not available (public mode)".
5. **Allocation Tilt** — map the dominant regime to the JPM playbook weights
   below; state what the second-place regime would imply. Cite the
   regime-conditioned Sharpe signature (see Historical Base-Rate Priors)
   as supporting evidence, not as a return forecast.
6. **Look-Ahead Diagnostics (new in v2)** — report the Step 2b control
   check result (agreement vs. ~60% baseline, confidence trend), the
   ensemble top-1 agreement rate vs. the ~84% benchmark, and the base-rate
   sanity check. One line each; flag anything anomalous.
7. **What Would Change the Call** — 2-3 concrete indicator thresholds.
8. **Data Lineage** — snapshot path, `meta.as_of`, sources, errors, mode,
   and the residual-look-ahead caveat from Step 1 if the month's data
   pattern resembles a known historical crisis.

No hallucinated numbers: if a field is null, write "n/a".

### Reference: JPM Fixed Regime Playbook Weights (Fig. 19, new in v2)
Static allocation weights per regime, for use as the starting point in the
Allocation Tilt section — adjust for house view / mandate constraints
rather than applying mechanically:

| Sleeve | Goldilocks | Reflation | Stagflation | Risk_Off |
|---|---|---|---|---|
| Equities US | 26% | 22% | 8% | 6% |
| Equities EU | 12% | 12% | 4% | 2% |
| Equities UK | 9% | 10% | 4% | 2% |
| Equities EM | 15% | 18% | 4% | 0% |
| **Equities total** | **62%** | **62%** | **20%** | **10%** |
| Bonds US | 5% | 3% | 23% | 35% |
| Bonds EU | 4% | 3% | 19% | 25% |
| Bonds UK | 4% | 2% | 19% | 20% |
| **Bonds total** | **13%** | **8%** | **61%** | **80%** |
| US HG credit | 6% | 5% | 8% | 5% |
| EU HG credit | 4% | 3% | 6% | 3% |
| US HY credit | 9% | 13% | 3% | 1% |
| EU HY credit | 6% | 9% | 2% | 1% |
| **Credit total** | **25%** | **30%** | **19%** | **10%** |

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
Markdown memo as in Step 6, plus the raw snapshot JSON retained alongside,
one appended `regime_history.csv` row for the dashboard, and the Step 2b
control-check result recorded for trend-tracking across months.
</content>
</invoke>
