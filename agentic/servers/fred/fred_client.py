"""Minimal FRED client, keyless by default.

Primary path needs NO API key: fredgraph.csv serves one series per request
(multi-series requests return a ZIP archive — do not batch ids). If
FRED_API_KEY is set, the official observations API is used instead; that
path also supports ALFRED vintage queries (realtime_start/realtime_end)
for look-ahead-free backtests, which fredgraph.csv cannot do.

Known gotchas encoded here:
  - fredgraph.csv responses are UTF-8 with BOM (decode utf-8-sig)
  - missing observations are "." in both paths; skipped, not zeroed
  - FRED's edge, like UW's, is happier with an explicit User-Agent
"""
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "horizon-fred-client/1.0"

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()


class FREDError(Exception):
    pass


class FREDClient:
    def __init__(self, api_key=None, max_retries=2):
        self.api_key = api_key
        self.max_retries = max_retries

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=30, context=_SSL_CTX) as resp:
                    return resp.read()
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise FREDError(f"fetch failed for {url}: {e}") from None

    def series(self, series_id, start=None, realtime_end=None):
        """Observations for one series as a list of (iso_date, float).

        realtime_end (ALFRED vintage date) requires FRED_API_KEY; passing it
        on the keyless path raises rather than silently returning revised data.
        """
        if self.api_key:
            return self._series_api(series_id, start, realtime_end)
        if realtime_end:
            raise FREDError("vintage queries need FRED_API_KEY (ALFRED API)")
        return self._series_csv(series_id, start)

    def _series_csv(self, series_id, start):
        params = {"id": series_id}
        if start:
            params["cosd"] = start
        url = "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urllib.parse.urlencode(params)
        body = self._fetch(url).decode("utf-8-sig")
        lines = body.strip().splitlines()
        if not lines or not lines[0].startswith("observation_date"):
            raise FREDError(f"unexpected fredgraph response for {series_id}: {lines[:1]}")
        out = []
        for line in lines[1:]:
            date, _, val = line.partition(",")
            try:
                out.append((date, float(val)))
            except ValueError:
                continue  # "." = missing observation
        return out

    def _series_api(self, series_id, start, realtime_end):
        params = {
            "series_id": series_id,
            "api_key": self.api_key,
            "file_type": "json",
            "observation_start": start or "1990-01-01",
        }
        if realtime_end:
            params["realtime_start"] = "1776-07-04"
            params["realtime_end"] = realtime_end
        url = "https://api.stlouisfed.org/fred/series/observations?" + urllib.parse.urlencode(params)
        payload = json.loads(self._fetch(url).decode())
        out = []
        for ob in payload.get("observations", []):
            try:
                out.append((ob["date"], float(ob["value"])))
            except (KeyError, ValueError):
                continue
        return out
