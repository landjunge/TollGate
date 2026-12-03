"""Raw retrieval (U01): bytes + status + SHA-256, never a summary. Bounded size/time, generic User-Agent."""
from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from dataclasses import dataclass

MAX_BYTES = 20 * 2**20
TIMEOUT_S = 30
USER_AGENT = "tollgate-hausmeister"          # generic on purpose: no personal details in outgoing requests


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Raw:
    url: str
    status: int
    body: bytes
    sha256: str


def fetch_raw(url: str, *, timeout: float = TIMEOUT_S, max_bytes: int = MAX_BYTES) -> Raw:
    if not url.lower().startswith("https://"):
        raise FetchError("only https sources are fetched")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.8, */*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(max_bytes + 1)
            status = r.status
    except urllib.error.HTTPError as e:
        raise FetchError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(f"unreachable: {type(e).__name__}") from None
    if len(body) > max_bytes:
        raise FetchError("response too large")
    return Raw(url, status, body, hashlib.sha256(body).hexdigest())
