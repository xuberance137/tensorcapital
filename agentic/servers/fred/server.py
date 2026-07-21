"""FRED MCP server — keyless access to FRED time series for any session.

Wraps fred_client.py (fredgraph.csv, no API key; FRED_API_KEY unlocks the
official API + ALFRED vintages). Registered with user scope so all Claude
Code sessions on this machine can pull macro series without touching the
horizon repo directly.

Run: python server.py (stdio transport)
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP

from fred_client import FREDClient, FREDError

fred_server = FastMCP(
    "fred",
    instructions="""
# FRED MCP Server

Federal Reserve Economic Data (St. Louis Fed) time series. Keyless — no
API key required. Series ids are the standard FRED mnemonics, e.g. PAYEMS
(nonfarm payrolls), UNRATE, CPIAUCSL, PCEPILFE, DFF (fed funds), T10Y2Y,
DFII10, BAMLH0A0HYM2 (HY OAS), VIXCLS, NFCI, GDPC1.

Available tools:
- get_fred_series: full observations for one series id (optionally from a start date)
- get_fred_latest: latest observation for one or more series ids
- get_regime_indicators: the horizon macro-regime indicator table (16 derived
  indicators across growth/inflation/policy/stress pillars with value, 3m/12m
  change, and 10y z-score) — same pillars the estimating-macro-regime skill uses
""",
)


@fred_server.tool(
    name="get_fred_series",
    description="""Get observations for a FRED series.
Args:
    series_id: str — FRED mnemonic, e.g. "UNRATE"
    start: str — optional ISO start date, e.g. "2020-01-01" (default: full history)
Returns JSON list of {"date": "YYYY-MM-DD", "value": float}. Missing observations are omitted.""",
)
async def get_fred_series(series_id: str, start: str = None) -> str:
    try:
        obs = FREDClient(api_key=os.environ.get("FRED_API_KEY")).series(
            series_id.strip().upper(), start=start)
        return json.dumps([{"date": d, "value": v} for d, v in obs])
    except FREDError as e:
        return json.dumps({"error": str(e)})


@fred_server.tool(
    name="get_fred_latest",
    description="""Latest observation for one or more FRED series.
Args:
    series_ids: str — comma-separated FRED mnemonics, e.g. "UNRATE,CPIAUCSL,DFF"
Returns JSON {series_id: {"date": ..., "value": ...} | {"error": ...}}.""",
)
async def get_fred_latest(series_ids: str) -> str:
    cl = FREDClient(api_key=os.environ.get("FRED_API_KEY"))
    out = {}
    for sid in [s.strip().upper() for s in series_ids.split(",") if s.strip()]:
        try:
            obs = cl.series(sid, start="2024-01-01") or cl.series(sid)
            d, v = obs[-1]
            out[sid] = {"date": d, "value": v}
        except (FREDError, IndexError) as e:
            out[sid] = {"error": str(e) or "no observations"}
    return json.dumps(out)


@fred_server.tool(
    name="get_regime_indicators",
    description="""The horizon macro-regime indicator table: 16 derived indicators across
growth / inflation / policy / stress pillars (payrolls 3m ann., Sahm gap, core PCE y/y,
HY OAS, ...), each with latest value, 3m change, 12m change, and z-score vs trailing 10y.
Same FRED pillar set the estimating-macro-regime skill classifies from. No arguments.""",
)
async def get_regime_indicators() -> str:
    import datetime
    from run_regime_snapshot import collect_fred
    errors = {}
    start = (datetime.date.today() - datetime.timedelta(days=365 * 12)).isoformat()
    rows = collect_fred(start, errors)
    return json.dumps({"indicators": rows, "errors": errors})


def main() -> None:
    print("Starting FRED MCP server...", file=sys.stderr)
    fred_server.run(transport="stdio")


if __name__ == "__main__":
    main()
