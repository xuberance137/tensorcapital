"""Regenerate the DATA payload inside regime-visualization.html.

Reads ../data/regime_history.csv, fetches macro series from FRED's keyless
CSV endpoint (core CPI CPILFESL, industrial production INDPRO), derives the
quadrant axes — growth = z-score of INDPRO YoY over a 10-year window,
inflation = core CPI YoY minus 2% target, both 3-month smoothed — computes
confirmed regime transitions (argmax flip persisting >= 2 months), and
rewrites the JSON between /*DATA_START*/ and /*DATA_END*/ in the HTML.

Usage: python3 build_regime_viz.py
"""
import csv
import datetime
import io
import json
import re
import ssl
import statistics
import urllib.request
from pathlib import Path

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()

HERE = Path(__file__).resolve().parent
HTML = HERE / "regime-visualization.html"
REGIME_CSV = HERE.parent / "data" / "regime_history.csv"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=2014-01-01"
KEYMAP = {"p_goldilocks": "goldilocks", "p_reflation": "reflation",
          "p_stagflation": "stagflation", "p_risk_off": "risk_off"}
DOMMAP = {"Goldilocks": "goldilocks", "Reflation": "reflation",
          "Stagflation": "stagflation", "Risk_Off": "risk_off"}


def fred_series(sid):
    with urllib.request.urlopen(FRED.format(sid=sid), timeout=30,
                                context=_SSL_CTX) as r:
        rows = list(csv.DictReader(io.StringIO(r.read().decode())))
    out = {}
    for row in rows:
        try:
            out[row["observation_date"][:7]] = float(row[sid])
        except (ValueError, KeyError):
            pass
    return out


def yoy(series):
    out = {}
    for m, v in series.items():
        y, mo = int(m[:4]), int(m[5:7])
        prior = f"{y-1:04d}-{mo:02d}"
        if prior in series:
            out[m] = 100.0 * (v / series[prior] - 1.0)
    return out


def smooth3(series):
    keys = sorted(series)
    return {k: statistics.mean(series[kk] for kk in keys[max(0, i - 2):i + 1])
            for i, k in enumerate(keys)}


def main():
    cpi, indpro = fred_series("CPILFESL"), fred_series("INDPRO")
    cpi_yoy, ind_yoy = yoy(cpi), yoy(indpro)
    # inflation deviation vs 2% target
    infl = smooth3({m: v - 2.0 for m, v in cpi_yoy.items()})
    # growth: z-score of INDPRO YoY over trailing 10y of available data
    keys = sorted(ind_yoy)
    window = [ind_yoy[k] for k in keys if k >= f"{int(keys[-1][:4])-10}"]
    mu, sd = statistics.mean(window), statistics.pstdev(window)
    growth = smooth3({m: (v - mu) / sd for m, v in ind_yoy.items()})

    def latest_at_or_before(series, m):
        cands = [k for k in series if k <= m]
        return max(cands) if cands else None

    rows = list(csv.DictReader(open(REGIME_CSV)))
    by_month = {}
    for r in rows:
        m = r["month"]
        rec = {
            "p": {KEYMAP[k]: float(r[k]) for k in KEYMAP},
            "dom": DOMMAP[r["dominant"]],
            "conf": float(r["confidence_pct"]),
            "ambiguous": r["ambiguous"].strip().lower() == "true",
        }
        entry = by_month.setdefault(m, {})
        entry[r["mode"]] = rec
    # center both axes on the displayed window's median so the origin means
    # "typical conditions for this period" — absolute centering (2% target /
    # 10y z) parks the whole path in one quadrant when, e.g., inflation never
    # crosses target, hiding the rotation the chart exists to show
    reg_months = sorted(by_month)
    g_med = statistics.median(growth[latest_at_or_before(growth, m)] for m in reg_months)
    i_med = statistics.median(infl[latest_at_or_before(infl, m)] for m in reg_months)

    months = []
    for m in reg_months:
        modes = by_month[m]
        main_rec = modes.get("uw") or modes.get("backtest") or modes.get("public")
        gm = latest_at_or_before(growth, m)
        im = latest_at_or_before(infl, m)
        macro_asof = min(gm, im)
        rec = {
            "m": m, **main_rec,
            "growth": round(growth[gm] - g_med, 3),
            "infl": round(infl[im] - i_med, 3),
            "growth_abs": round(growth[gm], 3), "infl_abs": round(infl[im], 3),
            "macro_asof": macro_asof,
        }
        if "uw" in modes and "public" in modes:
            rec["alt"] = {"dom": modes["public"]["dom"],
                          "conf": modes["public"]["conf"]}
        months.append(rec)
    for i, rec in enumerate(months):
        rec["gi"] = i

    # confirmed transitions: argmax flip that persists >= 2 months
    transitions = []
    doms = [r["dom"] for r in months]
    for i in range(1, len(doms)):
        if doms[i] != doms[i - 1]:
            persists = i == len(doms) - 1 or doms[i + 1] == doms[i]
            if persists:
                transitions.append({"i": i, "to": doms[i], "frm": doms[i - 1]})

    payload = {
        "generated": datetime.date.today().isoformat(),
        "macro_through": min(max(growth), max(infl)),
        "months": months,
        "transitions": transitions,
    }
    html = HTML.read_text()
    new = re.sub(r"/\*DATA_START\*/.*?/\*DATA_END\*/",
                 "/*DATA_START*/" + json.dumps(payload) + "/*DATA_END*/",
                 html, flags=re.S)
    HTML.write_text(new)
    print(f"injected {len(months)} months, {len(transitions)} confirmed transitions; "
          f"macro through {payload['macro_through']}")


if __name__ == "__main__":
    main()
