"""Product-owned Family markers and an authenticated, read-only budget view."""

from __future__ import annotations

import json
import math
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from tollgate.app_config import load_config
from tollgate.catalog import list_families
from tollgate.consumers import Consumer, consumer_id_is_valid, list_consumers
from tollgate.cost import estimate_usd
from tollgate.distill.loader import load_distill
from tollgate.filelock import FileLock
from tollgate.limits import consumer_envelope
from tollgate.paths import user_dir
from tollgate.usage_ledger import read_usage

Marker = Literal["K1", "K2", "K3"]
MARKERS = ("K1", "K2", "K3")
_MAX_MARKER_BYTES = 131_072
_POLICY_LIMITS = (
    "max_calls_day",
    "max_tokens_day",
    "max_usd_day",
    "max_usd_hour",
    "max_usd_request",
    "max_requests_minute",
    "max_tokens_request",
    "max_tool_calls",
)


class MarkerStoreError(ValueError):
    """The marker file cannot be safely used."""


def visible_accounts(auth: dict[str, Any]) -> list[Consumer]:
    """Apply the authenticated consumer scope before inspecting any marker."""
    if auth.get("ok") is not True or auth.get("mode") != "auth":
        return []
    principal = auth["consumer"]
    consumers = [
        row for row in list_consumers() if row.id not in {"_default", "anonymous"}
    ]
    counts = Counter(account.id for account in consumers)
    if counts[principal] != 1 or not any(
        row.id == principal and row.enabled for row in consumers
    ):
        return []
    return sorted(
        (
            row
            for row in consumers
            if row.enabled
            and counts[row.id] == 1
            and (auth["admin"] is True or row.id == principal)
        ),
        key=lambda row: row.id,
    )


def _marker_path() -> Path:
    return user_dir() / "family_markers.json"


def _read_markers(path: Path) -> dict[str, list[Marker]]:
    try:
        if path.is_symlink():
            raise MarkerStoreError("Invalid Family marker file")
        with path.open("rb") as handle:
            data = handle.read(_MAX_MARKER_BYTES + 1)
        if len(data) > _MAX_MARKER_BYTES:
            raise MarkerStoreError("Invalid Family marker file")
        raw = json.loads(data)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise MarkerStoreError("Invalid Family marker file") from error
    if (
        not isinstance(raw, dict)
        or set(raw) != {"version", "accounts"}
        or (type(raw["version"]) is not int or raw["version"] != 1)
    ):
        raise MarkerStoreError("Invalid Family marker file")
    accounts = raw["accounts"]
    if not isinstance(accounts, dict) or any(
        not consumer_id_is_valid(account)
        or account != account.strip()
        or not isinstance(markers, list)
        or any(marker not in MARKERS for marker in markers)
        or markers != [marker for marker in MARKERS if marker in markers]
        for account, markers in accounts.items()
    ):
        raise MarkerStoreError("Invalid Family marker file")
    return accounts


def _account(account: Consumer, marks: dict[str, list[Marker]]) -> dict[str, Any]:
    return {
        "id": account.id,
        "label": account.label or account.id,
        "markers": marks.get(account.id, []),
    }


def marker_catalog(accounts: list[Consumer]) -> dict[str, Any]:
    marks = _read_markers(_marker_path())
    return {
        "schema": "tollgate.family-markers.v1",
        "accounts": [_account(account, marks) for account in accounts],
    }


def set_marker(account: Consumer, marker: Marker, selected: bool) -> dict[str, Any]:
    path = _marker_path()
    if path.with_name(path.name + ".lock").is_symlink():
        raise MarkerStoreError("Invalid Family marker file")
    with FileLock(path):
        stored = _read_markers(path)
        previous = stored.get(account.id, [])
        current = [
            value
            for value in MARKERS
            if (selected if value == marker else value in previous)
        ]
        if current == previous:
            return _account(account, stored)
        if current:
            stored[account.id] = current
        else:
            del stored[account.id]
        serialized = (
            json.dumps({"version": 1, "accounts": stored}, sort_keys=True) + "\n"
        ).encode()
        if len(serialized) > _MAX_MARKER_BYTES:
            raise MarkerStoreError("Invalid Family marker file")
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=path.parent, mode="wb", delete=False
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(serialized)
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    return _account(account, stored)


def _amount(value: Any) -> float | int | None:
    if type(value) not in (int, float) or value < 0:
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def _day(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        confirmed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return confirmed.isoformat() if confirmed.tzinfo is not None else None


def _providers(
    envelope: dict[str, Any], config: dict[str, Any]
) -> list[dict[str, Any]]:
    allowed = envelope.get("allowed_providers", [])
    blocked = envelope.get("blocked_providers", [])
    policies = config.get("providers") or {}
    rows = []
    for family in list_families():
        if family.id in blocked or (allowed and family.id not in allowed):
            continue
        policy = policies.get(family.id) or {}
        if not isinstance(policy, dict) or policy.get("enabled") is False:
            continue
        distill = load_distill(family.id)
        rates = distill.get("usd_estimate_per_1m_tokens") or {}
        estimated = {
            key: rate
            for key in ("input", "output")
            if (rate := _amount(rates.get(key))) is not None
        }
        source = "tollgate_catalog"
        observed_at = _day(distill.get("distilled_at"))
        if not estimated:
            fallback = {
                "input": estimate_usd(family.id, tokens_in=1_000_000),
                "output": estimate_usd(family.id, tokens_out=1_000_000),
            }
            if any(fallback.values()):
                estimated = fallback
                source = "tollgate_budget_estimator"
                observed_at = None
        rows.append(
            {
                "id": family.id,
                "label": family.title,
                "rates": (
                    {
                        **estimated,
                        "currency": "USD",
                        "unit": "million_tokens",
                        "status": "estimate",
                        "source": source,
                        "observed_at": observed_at,
                    }
                    if estimated
                    else None
                ),
                "balance": None,
            }
        )
    return rows


def budget_view(accounts: list[Consumer], marker: Marker) -> dict[str, Any]:
    marks = _read_markers(_marker_path())
    marked = [account for account in accounts if marker in marks.get(account.id, [])]
    out: dict[str, Any] = {
        "schema": "tollgate.family-budget.v1",
        "marker": marker,
        "accounts": [],
    }
    if not marked:
        return out
    ledger = read_usage()
    rows = ledger.get("consumers")
    usage_available = isinstance(rows, dict) and not ledger.get("_corrupt")
    stale = ledger.get("_stale") is True
    config = load_config(persist_defaults=False)
    for account in marked:
        recorded = rows.get(account.id) if usage_available else None
        values = recorded if isinstance(recorded, dict) else {}
        usage = {key: _amount(values.get(key)) for key in ("calls", "tokens", "usd")}
        valid_row = any(value is not None for value in usage.values())
        usage.update(
            {
                "status": "stale"
                if stale
                else (
                    ("ledger" if valid_row else "no_data")
                    if usage_available
                    else "unavailable"
                ),
                "period": "local_day",
                "day": _day(ledger.get("day")) if stale or usage_available else None,
                "currency": "USD",
                "observed_at": _timestamp(ledger.get("updated_at"))
                if stale or valid_row
                else None,
            }
        )
        envelope = (
            consumer_envelope(account.id, config=config)
            if not config.get("_corrupt")
            else {}
        )
        limits = {name: _amount(envelope.get(name)) or None for name in _POLICY_LIMITS}
        cap, used = limits["max_usd_day"], usage["usd"]
        remaining = (
            round(max(cap - used, 0), 6)
            if cap is not None and used is not None
            else None
        )
        out["accounts"].append(
            {
                **_account(account, marks),
                "usage": usage,
                "limits": limits,
                "limits_status": "configured" if envelope else "unavailable",
                "budget_remaining_usd": remaining,
                "providers": _providers(envelope, config) if envelope else [],
                "provider_balance_status": "unavailable",
            }
        )
    return out
