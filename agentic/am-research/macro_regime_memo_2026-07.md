# Macro Regime Memo — 2026-07

Skill: `estimating-macro-regime` v1.0.0 · Snapshot: `agentic/servers/fred/regime_snapshot_2026-07.json` (as_of 2026-07-15T20:23) · First run; validated in both UW and public modes.

## 1. Regime Call
**Reflation**, 41.9% (UW mode, post-modifier) / 46.7% (public mode). Confidence 53.5% / 55%. Ensemble spread 10 / 5 pts — **not ambiguous** (threshold 15). Both modes agree on the dominant regime and the ordering: Reflation > Stagflation > Goldilocks ≈ Risk_Off.

## 2. Probability Table

| Regime | UW ensemble mean | UW min–max | UW post-modifier | Public ensemble mean |
|---|---|---|---|---|
| Goldilocks | 18.0 | 12–22 | 17.4 | 11.7 |
| Reflation | 43.3 | 41–45 | **41.9** | **46.7** |
| Stagflation | 28.0 | 25–32 | 27.1 | 30.0 |
| Risk_Off | 10.7 | 10–12 | 13.7 | 11.7 |

UW modifier: +3 pts to Risk_Off (1 of 3 rules triggered), removed pro-rata from the rest; confidence haircut −1.5.

## 3. Pillar Evidence
- **Growth — modest, improving at the margin (INFERENCE: not contracting, not booming).** FACTS: payrolls 3m ann. 0.84% but +0.29 over 3m; unemployment 4.2% (−0.1 y/y); Sahm gap 0.07pp and shrinking; industrial production +1.67% y/y accelerating; real retail sales +1.38% y/y softening.
- **Inflation — sticky and re-accelerating above target (INFERENCE: rules out Goldilocks).** FACTS: core PCE 3.41% y/y, +0.63 over 12m; headline CPI 3.73%, +1.35 over 12m; core 3m ann. 3.52% though decelerating (−1.24); 5y5y breakeven anchored at 2.22%.
- **Policy — easing into rising inflation (INFERENCE: behind the curve, the Reflation signature).** FACTS: fed funds 3.62%, −0.71pp over 12m; 2s10s +0.40pp; real 10y 2.36% at z +1.54 — long end repricing.
- **Stress — absent (INFERENCE: caps Risk_Off and Stagflation).** FACTS: HY OAS 2.72pp at z −1.07 (decade-tight); VIX avg 16.2 falling; NFCI −0.53 loose.

Market corroboration: SPY +10.1% 3m / +22.1% 12m, −0.6% from 52w high; TLT −1.8% 3m; gold −14.6% 3m; USD +3.5% 3m; cyclicals-vs-defensives flat.

## 4. Positioning Overlay (UW mode only)
Put/call premium ratio 5d 0.67 (z −0.16, benign); intraday tide net **−$191M** (puts dominating — the one modifier rule triggered); 5d ETF flows: SPY +$5.2B, TLT +$1.3B, GLD +$0.3B vs HYG −$1.2B; 21d: SPY −$4.4B, XLK −$0.7B, XLE −$0.9B vs XLF +$1.1B, XLU +$0.5B — mild rotation out of beta/credit into defensives on the longer window; insider buy/sell notional ratio 0.04 (structurally low, context only). Net: positioning slightly more cautious than the macro pillars → +3 Risk_Off.

## 5. Allocation Tilt
Per the JPM playbook for **Reflation**: favor cyclicals and credit-sensitive equity, underweight long-duration government bonds (real 10y z +1.54 already confirming). Second-place **Stagflation** (27–30%) implies the hedge: if growth momentum stalls while core stays mid-3s, add real assets and defensive duration — do not run the reflation tilt unhedged against sticky inflation.

## 6. What Would Change the Call
- Payrolls 3m annualized back below ~0.5% with claims y/y turning positive → tips Reflation → Stagflation.
- Core PCE 3m annualized under ~2.8% for two consecutive months → re-opens Goldilocks.
- HY OAS z crossing 0 (≈3.9pp) or SPY drawdown > 10% → Risk_Off becomes live; watch the UW tide/flow rules flipping 2-of-3.

## 7. Data Lineage
FRED via keyless fredgraph.csv (16 indicators, no errors); market layer yfinance; UW REST (trial key, ~60 requests, no endpoint errors; run also validated with key removed → `regime_snapshot_2026-07_public.json`, positioning null). Ensemble: 3 independent date-anonymized classifier runs per mode, all returned conforming JSON. History: `dashboard/data/regime_history.csv` rows for 2026-07 (uw, public).
