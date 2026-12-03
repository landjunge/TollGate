"""Source adapters (U01): one small, independently replaceable unit per source. T1 = machine-readable (auto-apply after
validation), T2 = human page (hash/diff only, raises needs_review). Extractors are pure functions of the raw bytes."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Callable

# component names as in the data standard; (source key -> (component, variant))
OPENROUTER_PRICE_KEYS = {"prompt": ("input", ""), "completion": ("output", ""), "input_cache_read": ("cache_read", ""),
                         "input_cache_write": ("cache_write", ""), "input_cache_write_1h": ("cache_write", "1h")}


@dataclass(frozen=True)
class Offer:
    model_id: str
    prices: dict            # (component, variant) -> amount string per 1M tokens (USD)
    context_tokens: int | None = None


@dataclass(frozen=True)
class SourceAdapter:
    provider_id: str
    source_id: str
    url: str
    tier: str = "T2"                                   # 'T1' machine-readable | 'T2' page
    kind: str = "machine_directory"
    interval_s: int = 86400                            # per-provider adjustable (U02)
    extract: Callable[[bytes], list[Offer]] | None = field(default=None, compare=False)
    unit: str = "1M_tokens"
    currency: str = "USD"


def _per_million(v: str) -> str | None:
    d = Decimal(str(v))
    if d < 0:                                           # OpenRouter uses -1 for 'dynamic/routed price': not a price
        return None
    return format(d * 1_000_000, "f").rstrip("0").rstrip(".") or "0"


def openrouter_models(raw: bytes) -> list[Offer]:
    """OpenRouter /api/v1/models -> offers. Deterministic; unknown keys ignored; -1 (dynamic) prices skipped."""
    out = []
    for m in json.loads(raw)["data"]:
        prices = {}
        for key, ck in OPENROUTER_PRICE_KEYS.items():
            v = (m.get("pricing") or {}).get(key)
            if v is None:
                continue
            try:
                p = _per_million(v)
            except InvalidOperation:
                raise ValueError(f"non-decimal price {m.get('id')}/{key}") from None
            if p is not None:
                prices[ck] = p
        if prices:
            out.append(Offer(m["id"], prices, m.get("context_length")))
    return out


REGISTRY: dict[tuple[str, str], SourceAdapter] = {}


def register(adapter: SourceAdapter) -> SourceAdapter:
    if adapter.tier == "T1" and adapter.extract is None:
        raise ValueError("a T1 source needs an extractor")
    REGISTRY[(adapter.provider_id, adapter.source_id)] = adapter
    return adapter


register(SourceAdapter("openrouter", "or_models_api", "https://openrouter.ai/api/v1/models", "T1", "machine_directory", 86400, openrouter_models))
