"""Release/reject of held changes (A03/A05). Only operator/admin reach this through the API."""
from __future__ import annotations

import json
import sqlite3

from tollgate.providerdb.store import ProviderDBError, _now, update_price


class Stale(ProviderDBError):
    """Current value no longer equals the value the held change was measured against."""


def _event(db, kind, msg):
    db.execute("INSERT INTO update_event(level,kind,message,created_at) VALUES('change',?,?,?)", (kind, msg, _now()))


def release(db: sqlite3.Connection, held_id: int, actor: str) -> int | None:
    h = db.execute("SELECT * FROM held_change WHERE held_id=?", (held_id,)).fetchone()
    if not h or h["state"] != "held":
        raise ProviderDBError("not held")
    if h["table_name"] != "price":
        raise ProviderDBError(f"release for table {h['table_name']} not supported")
    provider, model, component, variant = h["row_key"].split("|", 3)
    new = json.loads(h["new_data"])
    cur = db.execute("SELECT amount FROM v_price WHERE provider_id=? AND model_id=? AND component=? AND variant=?", (provider, model, component, variant)).fetchall()
    if len(cur) != 1:
        raise ProviderDBError("price key not found")
    if "old" in new and cur[0][0] != new["old"] and cur[0][0] != new["amount"]:
        raise Stale(f"current value {cur[0][0]} differs from the value the change was based on ({new['old']})")
    rev = update_price(db, provider, model, component, new["amount"], variant=variant, actor=f"manual:{actor}", reason=f"released held change {held_id}")
    db.execute("UPDATE held_change SET state='applied' WHERE held_id=?", (held_id,))
    _event(db, "held_released", f"held change {held_id} ({h['row_key']}) released by {actor}")
    return rev


def reject(db: sqlite3.Connection, held_id: int, actor: str) -> None:
    n = db.execute("UPDATE held_change SET state='rejected' WHERE held_id=? AND state='held'", (held_id,)).rowcount
    if not n:
        raise ProviderDBError("not held")
    _event(db, "held_rejected", f"held change {held_id} rejected by {actor}")
