#!/usr/bin/env python3
"""A02 prototype: ProviderAdapter v2 contract, legacy wrapper and conformance suite.

Run (needs tollgate importable, e.g. PYTHONPATH=src from origin/main):
    PYTHONPATH=src python3.12 docs/architecture/adapter_v2_prototype.py
Network is never used (status(live=False) only).
"""
from __future__ import annotations
import json, sqlite3
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

MICRO = Decimal(1_000_000)

@dataclass(frozen=True)
class PriceRow:                      # one row of v_price (A01)
    provider_id: str; model_id: str; component: str; amount: str | None
    currency: str | None; unit: str | None; status: str

@dataclass(frozen=True)
class QuoteRequest:
    model_id: str; max_input_tokens: int; max_output_tokens: int

@dataclass(frozen=True)
class QuoteProposal:                 # a PROPOSAL; only a trusted adapter registration turns it into workflow_control.Quote
    adapter_id: str; provider: str; operation: str; target_id: str
    max_cost_microusd: int; price_basis: str       # e.g. "provider-db:rev=2"

@dataclass(frozen=True)
class UsageReading:
    kind: str                        # measured | observed | estimated | unknown  (never merged)
    tokens_in: int | None = None; tokens_out: int | None = None
    cost_microusd: int | None = None # None = unknown, never 0-by-default
    remaining: str | None = None; resets_at: str | None = None; freshness: str | None = None

@dataclass(frozen=True)
class AdapterDescription:
    id: str; auth_env: tuple[str, ...]; base_url: str | None
    ops: tuple[str, ...]; high_risk: bool = False
    price_provider_id: str | None = None   # key into provider DB
    access_kinds: tuple[str, ...] = ("api",)

@runtime_checkable
class ProviderAdapterV2(Protocol):
    id: str
    def describe(self) -> AdapterDescription: ...                         # replaces router._base_for + catalog + distill glue
    def status(self, **kw: Any) -> dict[str, Any]: ...                    # existing contract
    def execute(self, op: str, **kw: Any) -> Any: ...                     # existing contract
    def propose_quote(self, req: QuoteRequest, prices: list[PriceRow], rev: int) -> QuoteProposal | None: ...
    def extract_usage(self, response: Any) -> UsageReading: ...           # usage object in a response
    def read_usage(self, **kw: Any) -> UsageReading: ...                  # balance/quota endpoint; unknown if none

def _dec(row: PriceRow | None) -> Decimal | None:
    if row is None or row.amount is None or row.status == "unknown" or row.currency != "USD" or row.unit != "1M_tokens":
        return None
    return Decimal(row.amount)

def price_quote(adapter_id: str, provider: str, req: QuoteRequest, prices: list[PriceRow], rev: int) -> QuoteProposal | None:
    """Upper bound from official per-1M-token prices; None (-> UNBOUNDED_COST) if any needed price is unknown.
    Uses the HIGHEST official input/output price for the model (tiers, long-context) – never a guess."""
    def top(comp: str) -> Decimal | None:
        rows = [r for r in prices if r.model_id == req.model_id and r.component == comp and r.status == "official"]
        vals = [_dec(r) for r in rows]
        return None if not vals or any(v is None for v in vals) else max(vals)
    pin, pout = top("input"), top("output")
    if pin is None or pout is None:
        return None
    cost = (pin * req.max_input_tokens + pout * req.max_output_tokens)      # USD per 1M tokens * tokens = micro-USD
    micro = int(cost.to_integral_value(rounding="ROUND_CEILING"))
    return QuoteProposal(adapter_id, provider, "chat", req.model_id, micro, f"provider-db:rev={rev}")

def openai_usage(resp: Any) -> UsageReading:
    u = (resp or {}).get("usage") if isinstance(resp, dict) else None
    if not isinstance(u, dict) or "prompt_tokens" not in u or "completion_tokens" not in u:
        return UsageReading("unknown")
    return UsageReading("observed", int(u["prompt_tokens"]), int(u["completion_tokens"]), None)

class LegacyAdapter:
    """Wraps an existing registry provider 1:1 – no change to deepseek.py & co."""
    def __init__(self, provider_id: str):
        from tollgate.provider_ops import registry
        from tollgate.distill.loader import load_distill
        self.id, self._reg, self._d = provider_id, registry, (load_distill(provider_id) or {})
    def describe(self) -> AdapterDescription:
        auth = (self._d.get("auth") or {}).get("env") or []
        base = ((self._d.get("base_urls") or {}).get("default"))
        return AdapterDescription(self.id, tuple(auth), base, tuple(sorted(self._reg.get_ops(self.id))),
                                  bool(self._d.get("high_risk")), self.id if self.id != "worker" else "deepseek")
    def status(self, **kw): return self._reg.get_status(self.id)(live=False, **kw)
    def execute(self, op, **kw): return self._reg.execute_op(self.id, op, **kw)
    def propose_quote(self, req, prices, rev): return price_quote(self.id, self.describe().price_provider_id, req, prices, rev)
    def extract_usage(self, response): return openai_usage(response)
    def read_usage(self, **kw): return UsageReading("unknown")

# ---------------------------------------------------------------- conformance suite (reused for every adapter)
def conformance(a: ProviderAdapterV2) -> list[str]:
    errs = []
    if not isinstance(a, ProviderAdapterV2): errs.append("protocol")
    d = a.describe()
    if d.id != a.id: errs.append("describe.id")
    st = a.status()
    if not isinstance(st, dict): errs.append("status not dict")
    import os
    out = json.dumps(st, default=str)
    secrets = [v for k, v in os.environ.items() if any(w in k.upper() for w in ("KEY", "TOKEN", "SECRET")) and len(v) >= 8]
    if any(s in out for s in secrets): errs.append("status leaks a secret value")
    if a.extract_usage({"usage": {"prompt_tokens": 3, "completion_tokens": 4}}).kind != "observed": errs.append("usage observed")
    if a.extract_usage({}).kind != "unknown": errs.append("usage unknown must stay unknown")
    if a.extract_usage({}).cost_microusd is not None: errs.append("unknown cost must be None")
    req = QuoteRequest("m", 1000, 1000)
    unk = a.propose_quote(req, [], 1)
    if unk is not None: errs.append("quote without prices must be None (UNBOUNDED_COST)")
    unk2 = a.propose_quote(req, [PriceRow(d.price_provider_id or a.id, "m", "input", None, "USD", "1M_tokens", "unknown"),
                                  PriceRow(d.price_provider_id or a.id, "m", "output", "1", "USD", "1M_tokens", "official")], 1)
    if unk2 is not None: errs.append("quote with unknown component must be None")
    ok = a.propose_quote(req, [PriceRow(d.price_provider_id or a.id, "m", "input", "2", "USD", "1M_tokens", "official"),
                               PriceRow(d.price_provider_id or a.id, "m", "output", "8", "USD", "1M_tokens", "official")], 7)
    if ok is None or ok.max_cost_microusd != 2*1000 + 8*1000 or ok.price_basis != "provider-db:rev=7": errs.append(f"quote math {ok}")
    # long-context tier: highest official price wins
    hi = a.propose_quote(req, [PriceRow(a.id, "m", "input", "2", "USD", "1M_tokens", "official"), PriceRow(a.id, "m", "input", "4", "USD", "1M_tokens", "official"),
                               PriceRow(a.id, "m", "output", "8", "USD", "1M_tokens", "official")], 1)
    if hi is None or hi.max_cost_microusd != 4*1000 + 8*1000: errs.append("tier max")
    return errs

class FakeAdapter:                     # a NEW provider needs only this + a DB entry; kernel untouched
    id = "fake"
    def describe(self): return AdapterDescription("fake", ("FAKE_KEY",), "https://example.invalid", ("status", "chat"))
    def status(self, **kw): return {"id": "fake", "ok": True}
    def execute(self, op, **kw): return {"echo": op}
    def propose_quote(self, req, prices, rev): return price_quote("fake", "fake", req, prices, rev)
    def extract_usage(self, response): return openai_usage(response)
    def read_usage(self, **kw): return UsageReading("unknown")

if __name__ == "__main__":
    from tollgate.provider_ops import registry
    total_bad = 0
    for pid in [*registry.list_provider_ids(), "fake"]:
        a = FakeAdapter() if pid == "fake" else LegacyAdapter(pid)
        errs = conformance(a); total_bad += bool(errs)
        print(f"{pid:13s} ops={len(a.describe().ops):2d} base={a.describe().base_url or '-':38s} {'OK' if not errs else errs}")
    print("adapters failing:", total_bad)
