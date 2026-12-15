"""Accounting tools for the local TollGate operator's stdio server."""
from __future__ import annotations

from contextlib import closing
import sqlite3
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tollgate.accounting import budget, db


class BudgetPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    scope: Literal["global", "provider", "account", "project"]
    limit_microusd: int = Field(ge=0, le=2**63 - 1)
    scope_id: str = ""
    window: Literal["day", "month"] = "month"
    warn_ratio: float = Field(default=0.8, gt=0, le=1)
    mode: Literal["warn", "hard"] = "warn"


    @model_validator(mode="after")
    def check_scope_id(self):
        if (self.scope == "global") != (not self.scope_id):
            raise ValueError("scope_id is required for non-global policies only")
        return self


def budget_status() -> dict:
    """Read the local accounting budget snapshot without writing alerts."""
    path = db.db_path()
    if not path.exists():
        return {"initialized": False, "policies": []}

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        version = connection.execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()
        if version is None or int(version[0]) > db.SCHEMA_VERSION:
            raise budget.BudgetError("unsupported accounting schema")
        return {"initialized": True, "policies": budget.evaluate(connection, record_alerts=False)}


def set_budget_policy(**arguments) -> dict:
    """Upsert one policy using the local accounting store."""
    policy = BudgetPolicyInput.model_validate(arguments)
    with closing(db.connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        policy_id = budget.set_policy(
            connection,
            policy.scope,
            policy.limit_microusd,
            scope_id=policy.scope_id,
            win=policy.window,
            warn_ratio=policy.warn_ratio,
            mode=policy.mode,
        )
    return {"policy_id": policy_id, **policy.model_dump()}


LOCAL_ACCOUNTING_TOOLS = [
    {
        "name": "keys_accounting_budget_status",
        "description": "Read active accounting budget policies and observed spend without recording alerts.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True},
        "handler": budget_status,
    },
    {
        "name": "keys_accounting_budget_set_policy",
        "description": (
            "Create or update an accounting budget policy for this scope, scope ID and window. "
            "Limits are integer USD microdollars. Hard mode supplies a stop decision to callers "
            "using accounting budget checks."
        ),
        "inputSchema": BudgetPolicyInput.model_json_schema(),
        "annotations": {"readOnlyHint": False, "idempotentHint": True},
        "handler": set_budget_policy,
    },
]
