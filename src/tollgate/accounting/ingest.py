"""Feed `agent_events` USAGE events into the personal accounting (closes the capture gap without touching the event journal).

`AgentEvent` carries job/session but no provider/model: the CALLER supplies that context (it is the one that knows which
account ran the job). Quality maps 1:1 (measured/observed/estimated/unknown); a measured event that carries its own cost
is booked as provider-reported. Idempotent per (job, session, event).
"""
from __future__ import annotations

from tollgate.accounting import costing, usage
from tollgate.agent_events import AgentEvent, EventType


def ingest_usage_event(adb, pdb, event: AgentEvent, *, provider: str, model: str, account: str = "", project: str = "", consumer: str = "") -> dict:
    if event.event_type is not EventType.USAGE:
        return {"booked": False, "reason": "not a usage event"}
    evidence = f"agentevent:{event.job_id}:{event.session_id}:{event.event_id}"
    ev = adb.execute("SELECT event_id FROM usage_event WHERE evidence_ref=?", (evidence,)).fetchone()
    if ev:
        return {"booked": False, "reason": "duplicate", "event_id": ev["event_id"]}
    units = costing.tokens(event.tokens_in, event.tokens_out)
    kind = event.usage_kind.value
    reported = event.cost_microusd if (kind == "measured" and event.cost_microusd > 0) else None
    eid = usage.record(adb, pdb, provider=provider, model=model, units=units, usage_quality=kind, account=account, consumer=consumer, project=project,
                       task=event.job_id, agent=event.session_id, duration_ms=int(event.runtime_s * 1000) if event.runtime_s else None, evidence=evidence, reported_microusd=reported)
    return {"booked": True, "event_id": eid}
