"""Monthly macro-regime snapshot for the estimating-macro-regime skill.

Collects the four JPM regime pillars (growth, inflation, policy, stress)
from FRED (keyless), a market layer from yfinance (default source for
anything yfinance serves), and an optional Unusual Whales positioning
layer. Writes ONE date-anonymized JSON payload: the `anonymized` section
carries no dates so a downstream LLM classifies from data, not from
recalling what happened in a named month (JPM's look-ahead control).

The UW layer is strictly additive — the system must stay functional after
the UW trial lapses:
    --uw auto  use UW if UW_API_KEY is set and responding (default)
    --uw on    require UW; exit non-zero if unavailable
    --uw off   public datasets only

Usage:
    python run_regime_snapshot.py [--uw auto|on|off] [--out PATH]
"""
import argparse
import datetime
import json
import os
import sys

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "unusual-whales"))

from fred_client import FREDClient, FREDError

# series_id, pillar, monthly aggregation, native freq, [(indicator, transform, unit)]
# One FRED series can emit several derived indicators. Native freq drives the
# --as-of truncation rule (publication lag): monthly = as-of month minus 2,
# weekly = as-of minus 7 days, daily = strictly before as-of.
FRED_SPEC = [
    ("PAYEMS",       "growth",    "last", "m", [("payrolls_3m_annualized", "3m_ann", "%")]),
    ("UNRATE",       "growth",    "last", "m", [("unemployment_rate", "level", "%"),
                                                ("sahm_gap", "sahm", "pp")]),
    ("ICSA",         "growth",    "mean", "w", [("initial_claims", "yoy", "% y/y")]),
    ("INDPRO",       "growth",    "last", "m", [("industrial_production", "yoy", "% y/y")]),
    ("RRSFS",        "growth",    "last", "m", [("real_retail_sales", "yoy", "% y/y")]),
    ("PCEPILFE",     "inflation", "last", "m", [("core_pce", "yoy", "% y/y"),
                                                ("core_pce_3m_annualized", "3m_ann", "%")]),
    ("CPIAUCSL",     "inflation", "last", "m", [("headline_cpi", "yoy", "% y/y")]),
    ("T5YIFR",       "inflation", "last", "d", [("breakeven_5y5y_fwd", "level", "%")]),
    ("DFF",          "policy",    "last", "d", [("fed_funds_rate", "level", "%")]),
    ("T10Y2Y",       "policy",    "last", "d", [("curve_2s10s", "level", "pp")]),
    ("DFII10",       "policy",    "last", "d", [("real_10y_yield", "level", "%")]),
    ("BAMLH0A0HYM2", "stress",    "last", "d", [("hy_oas", "level", "pp")]),
    ("VIXCLS",       "stress",    "mean", "d", [("vix_monthly_avg", "level", "index")]),
    ("NFCI",         "stress",    "mean", "w", [("financial_conditions_nfci", "level", "index, 0=avg")]),
]

UW_FLOW_ETFS = ["SPY", "HYG", "TLT", "GLD", "XLK", "XLE", "XLF", "XLU"]


def r(x, nd=2):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(v) else round(v, nd)


def to_monthly(obs, agg):
    s = pd.Series({pd.Timestamp(d): v for d, v in obs}).sort_index()
    g = s.groupby(s.index.to_period("M"))
    return g.mean() if agg == "mean" else g.last()


def derive(monthly, transform):
    if transform == "level":
        return monthly
    if transform == "yoy":
        return monthly.pct_change(12) * 100
    if transform == "3m_ann":
        return ((monthly / monthly.shift(3)) ** 4 - 1) * 100
    if transform == "sahm":
        r3 = monthly.rolling(3).mean()
        return r3 - r3.shift(1).rolling(12).min()
    raise ValueError(transform)


def indicator_row(deriv, pillar, name, unit):
    d = deriv.dropna()
    if d.empty:
        return None
    val = d.iloc[-1]
    tail = d.iloc[-120:]
    z = (val - tail.mean()) / tail.std() if len(tail) >= 36 and tail.std() else None
    return {
        "pillar": pillar, "indicator": name, "unit": unit,
        "value": r(val),
        "chg_3m": r(val - d.iloc[-4]) if len(d) >= 4 else None,
        "chg_12m": r(val - d.iloc[-13]) if len(d) >= 13 else None,
        "z_10y": r(z),
    }


def freshness_gate(cl):
    """All monthly pillars must reference the same completed month.

    PAYEMS / CPIAUCSL / PCEPILFE agree on their latest month only in the
    window between the month-end PCE release and the next payrolls print —
    exactly when a full single-month picture exists. Returns (ok, months).
    """
    months = {}
    start = (datetime.date.today() - datetime.timedelta(days=200)).isoformat()
    for sid in ("PAYEMS", "CPIAUCSL", "PCEPILFE"):
        try:
            months[sid] = cl.series(sid, start=start)[-1][0][:7]
        except (FREDError, IndexError) as e:
            months[sid] = f"error: {e}"
    return len(set(months.values())) == 1, months


def truncate_asof(obs, freq, as_of):
    """Drop observations not yet published on the as-of date (see FRED_SPEC)."""
    if not as_of:
        return obs
    if freq == "m":
        cut = (pd.Period(as_of, freq="M") - 2).end_time.date().isoformat()
    elif freq == "w":
        cut = (datetime.date.fromisoformat(as_of) - datetime.timedelta(days=7)).isoformat()
    else:
        cut = as_of
    return [(d, v) for d, v in obs if (d < cut if freq == "d" else d <= cut)]


def collect_fred(start, errors, as_of=None):
    cl = FREDClient(api_key=os.environ.get("FRED_API_KEY"))
    rows = []
    for sid, pillar, agg, freq, derived in FRED_SPEC:
        try:
            obs = truncate_asof(cl.series(sid, start=start), freq, as_of)
            monthly = to_monthly(obs, agg)
        except FREDError as e:
            errors[f"fred:{sid}"] = str(e)
            continue
        for name, transform, unit in derived:
            row = indicator_row(derive(monthly, transform), pillar, name, unit)
            if row:
                rows.append(row)
    return rows


def collect_market(errors, as_of=None):
    tickers = ["SPY", "TLT", "GLD", "UUP", "XLY", "XLP"]
    try:
        if as_of:
            start = (datetime.date.fromisoformat(as_of)
                     - datetime.timedelta(days=730)).isoformat()
            px = yf.download(tickers, start=start, end=as_of, interval="1d",
                             auto_adjust=True, progress=False)["Close"]
        else:
            px = yf.download(tickers, period="2y", interval="1d",
                             auto_adjust=True, progress=False)["Close"]
    except Exception as e:
        errors["yf_market"] = f"{type(e).__name__}: {e}"
        return {}

    def ret(t, days):
        s = px[t].dropna()
        return r(100 * (s.iloc[-1] / s.iloc[-days - 1] - 1)) if len(s) > days else None

    out = {
        "spy_ret_3m_pct": ret("SPY", 63),
        "spy_ret_12m_pct": ret("SPY", 252),
        "tlt_ret_3m_pct": ret("TLT", 63),
        "gld_ret_3m_pct": ret("GLD", 63),
        "usd_uup_ret_3m_pct": ret("UUP", 63),
    }
    spy = px["SPY"].dropna()
    if len(spy) > 252:
        out["spy_drawdown_from_52w_high_pct"] = r(
            100 * (spy.iloc[-1] / spy.iloc[-252:].max() - 1))
    xly, xlp = px["XLY"].dropna(), px["XLP"].dropna()
    if len(xly) > 63 and len(xlp) > 63:
        ratio = (xly / xlp).dropna()
        out["cyclicals_vs_defensives_3m_pct"] = r(
            100 * (ratio.iloc[-1] / ratio.iloc[-64] - 1))
    return out


def collect_uw(mode, errors):
    """Returns (positioning|None, used: bool, why_not: str|None)."""
    if mode == "off":
        return None, False, "disabled by --uw off"
    if not os.environ.get("UW_API_KEY"):
        if mode == "on":
            sys.exit("--uw on but UW_API_KEY is not set")
        return None, False, "UW_API_KEY not set"

    from uw_client import UWClient
    cl = UWClient()
    d, e = cl.try_get("market/total-options-volume", limit=90)
    if e:
        if mode == "on":
            sys.exit(f"--uw on but UW probe failed: {e}")
        return None, False, f"UW probe failed: {e}"

    pos = {}

    # market-wide put/call premium ratio: 5d avg + z vs trial lookback window
    rows = (d or {}).get("data") or []
    pcr = pd.Series([
        float(x["put_premium"]) / float(x["call_premium"])
        for x in rows
        if x.get("put_premium") and x.get("call_premium") and float(x["call_premium"])
    ][::-1])  # API returns newest first
    if len(pcr) >= 10:
        pcr5 = pcr.iloc[-5:].mean()
        pos["put_call_premium_ratio_5d"] = r(pcr5)
        pos["put_call_premium_ratio_z"] = r((pcr5 - pcr.mean()) / pcr.std()) if pcr.std() else None

    # intraday market tide: sign of net call vs put premium, latest bucket
    d, e = cl.try_get("market/market-tide")
    if e:
        errors["uw:market-tide"] = e
    else:
        rows = (d or {}).get("data") or []
        if rows:
            last = rows[-1]
            net = (float(last.get("net_call_premium") or 0)
                   - float(last.get("net_put_premium") or 0))
            pos["tide_net_call_minus_put_prem_usd_m"] = r(net / 1e6, 1)

    # ETF options-flow proxies: 5d and 21d net premium change
    flows = {}
    for t in UW_FLOW_ETFS:
        d, e = cl.try_get(f"etfs/{t}/in-outflow", limit=30)
        if e:
            errors[f"uw:flow:{t}"] = e
            continue
        rows = sorted((d or {}).get("data") or [],
                      key=lambda x: x.get("date") or "", reverse=True)
        vals = [float(x["change_prem"]) for x in rows if x.get("change_prem") is not None]
        if vals:
            flows[t] = {"5d": sum(vals[:5]), "21d": sum(vals[:21])}
    pos["etf_net_flow_5d_usd_m"] = {t: r(v["5d"] / 1e6, 1) for t, v in flows.items()}
    pos["etf_net_flow_21d_usd_m"] = {t: r(v["21d"] / 1e6, 1) for t, v in flows.items()}

    # market-wide insider tone (context only; insiders are structurally net sellers)
    d, e = cl.try_get("market/insider-buy-sells", limit=21)
    if e:
        errors["uw:insider"] = e
    else:
        rows = (d or {}).get("data") or []
        buys = sum(float(x.get("purchases_notional") or 0) for x in rows)
        # UW reports sells_notional signed negative
        sells = sum(abs(float(x.get("sells_notional") or 0)) for x in rows)
        if sells:
            pos["insider_buy_sell_notional_ratio_21d"] = r(buys / sells)

    # Deterministic Risk_Off modifier — fixed, auditable rules; the LLM does
    # not choose the shift, it only applies it. Max shift 12pts (score 3).
    rules = []
    tide = pos.get("tide_net_call_minus_put_prem_usd_m")
    if tide is not None and tide < 0:
        rules.append("intraday tide: net put premium dominating")
    pcr_z = pos.get("put_call_premium_ratio_z")
    pcr5 = pos.get("put_call_premium_ratio_5d")
    if (pcr_z is not None and pcr_z > 1) or (pcr5 is not None and pcr5 > 1):
        rules.append("5d put/call premium elevated vs lookback")
    f5 = pos.get("etf_net_flow_5d_usd_m") or {}
    risk_on = sum(f5.get(t) or 0 for t in ("SPY", "HYG"))
    defensive = sum(f5.get(t) or 0 for t in ("TLT", "GLD"))
    if defensive > 0 and risk_on < 0:
        rules.append("5d ETF flows rotating risk-on -> defensive")
    shift = {0: 0, 1: 3, 2: 7, 3: 12}[len(rules)]
    pos["riskoff_modifier"] = {"shift_pts": shift, "rules_triggered": rules}

    pos["uw_daily_req_count"] = cl.daily_count
    return pos, True, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uw", choices=["auto", "on", "off"], default="auto")
    ap.add_argument("--out", default=None,
                    help="default: regime_snapshot_YYYY-MM[_public].json next to this script")
    ap.add_argument("--require-fresh", action="store_true",
                    help="exit 3 unless PAYEMS/CPIAUCSL/PCEPILFE reference the "
                         "same month (scheduled runs: prevents mixed-vintage snapshots)")
    ap.add_argument("--as-of", default=None, metavar="YYYY-MM-DD",
                    help="backtest mode: simulate a run on this date. Truncates "
                         "series by publication lag, forces --uw off, skips the "
                         "freshness gate. NOTE: fredgraph serves final-vintage "
                         "(revised) values; true vintages need FRED_API_KEY/ALFRED.")
    args = ap.parse_args()

    if args.as_of:
        args.uw = "off"
        fresh_ok, ref_months = None, None
    else:
        fresh_ok, ref_months = freshness_gate(
            FREDClient(api_key=os.environ.get("FRED_API_KEY")))
        if args.require_fresh and not fresh_ok:
            print(f"not ready: monthly pillars reference mixed months {ref_months}; "
                  f"retry after the month-end PCE release", file=sys.stderr)
            sys.exit(3)

    errors = {}
    anchor = (datetime.date.fromisoformat(args.as_of) if args.as_of
              else datetime.date.today())
    start = (anchor - datetime.timedelta(days=365 * 12)).isoformat()
    indicators = collect_fred(start, errors, as_of=args.as_of)
    market = collect_market(errors, as_of=args.as_of)
    positioning, uw_used, why_not = collect_uw(args.uw, errors)

    uw_req_count = (positioning or {}).pop("uw_daily_req_count", None)
    month = anchor.strftime("%Y-%m")
    suffix = "_backtest" if args.as_of else ("" if uw_used else "_public")
    out_path = args.out or os.path.join(HERE, f"regime_snapshot_{month}{suffix}.json")

    snapshot = {
        "meta": {
            "as_of": args.as_of or datetime.datetime.now().isoformat(timespec="seconds"),
            "backtest": bool(args.as_of),
            "vintage_caveat": ("final-vintage fredgraph data truncated by publication "
                               "lag; not true ALFRED vintages" if args.as_of else None),
            "month": month,
            "uw_mode_requested": args.uw,
            "uw_used": uw_used,
            "uw_skip_reason": why_not,
            "uw_daily_req_count": uw_req_count,
            "fred_source": "api" if os.environ.get("FRED_API_KEY") else "fredgraph.csv (keyless)",
            "vintage_aligned": fresh_ok,
            "reference_months": ref_months,
            "note": "anonymized section is date-free by design; classify from it only",
            "errors": errors,
        },
        "anonymized": {
            "indicators": indicators,
            "market": market,
            "positioning": positioning,
        },
    }
    with open(out_path, "w") as fh:
        json.dump(snapshot, fh, indent=1)
    print(f"wrote {out_path}: {len(indicators)} indicators, "
          f"market={len(market)} metrics, uw={'on' if uw_used else f'off ({why_not})'}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
