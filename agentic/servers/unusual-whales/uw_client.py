"""Minimal rate-limit-aware client for the Unusual Whales REST API.

Reads UW_API_KEY from the environment. GET-only, bearer auth.
Known gotchas encoded here:
  - short interest must use /interest-float/v2 (v1 serves stale 2021 data)
  - HTTP 422 with "Missing access" is an entitlement gate, not a validation bug
  - HTTP 403 historic_data_access_missing = lookback limit; report as unavailable
"""
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.unusualwhales.com"
# UW's edge 403s the default Python-urllib user agent; any explicit UA passes.
USER_AGENT = "horizon-uw-client/1.0"

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()


class UWError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code = status, code
        super().__init__(f"HTTP {status} [{code}]: {message[:200]}")


class UWClient:
    def __init__(self, api_key=None, max_retries=2):
        self.api_key = api_key or os.environ["UW_API_KEY"]
        self.max_retries = max_retries
        self.daily_count = None  # from x-uw-daily-req-count

    def get(self, path, **params):
        """GET /api/<path>. Returns parsed JSON. Raises UWError on 4xx/5xx."""
        qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{BASE}/api/{path}" + (f"?{qs}" if qs else "")
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        })
        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=30, context=_SSL_CTX) as resp:
                    self.daily_count = resp.headers.get("x-uw-daily-req-count")
                    return json.loads(resp.read().decode())
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                try:
                    payload = json.loads(body)
                except (json.JSONDecodeError, ValueError):
                    payload = {"msg": body}
                msg = payload.get("msg") or payload.get("message") or body
                code = payload.get("code") or ""
                if e.code == 422 and "Missing access" in msg:
                    raise UWError(422, "entitlement_gate", msg) from None
                if e.code == 403 and "historic" in (code + msg):
                    raise UWError(403, "lookback_limit", msg) from None
                if e.code == 429 or e.code >= 500:
                    if attempt < self.max_retries:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                raise UWError(e.code, code or "http_error", msg) from None
            except (urllib.error.URLError, TimeoutError):
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise

    def try_get(self, path, **params):
        """Like get() but returns (data, error_string) instead of raising."""
        try:
            return self.get(path, **params), None
        except UWError as e:
            return None, f"{e.code}({e.status})"
        except Exception as e:  # network etc.
            return None, f"error:{type(e).__name__}"
