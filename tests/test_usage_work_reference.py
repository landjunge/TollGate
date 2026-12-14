"""Reported work references are scoped to one usage audit event."""

import json

import pytest

from tollgate.audit_log import append_audit, audit_path, query_audit
from tollgate.usage_ledger import record_usage, usage_path


def test_usage_references_belong_to_individual_rows(tmp_path):
    refs = ["tw-" + "a" * 32, "tw-" + "b" * 32, None]
    for ref in refs:
        record_usage("test", op="agent_run", work_id=ref, usd=0.25, root=tmp_path)
    rows = query_audit(root=tmp_path, event="usage")["events"]
    assert [row.get("work_id") for row in reversed(rows)] == refs
    totals = json.loads(usage_path(tmp_path).read_text())["providers"]["test"]
    assert totals["calls"] == 3 and totals["usd"] == 0.75
    assert "work_id" not in totals


@pytest.mark.parametrize("bad", ["tw-" + "A" * 32, "tw-" + "a" * 31, "tw-" + "a" * 32 + "\n", 1])
def test_invalid_or_untrusted_reference_does_not_change_booking(tmp_path, bad):
    other = "tw-" + "c" * 32
    record_usage("test", work_id=bad, meta={"work_id": other}, root=tmp_path)
    rows = query_audit(root=tmp_path, event="usage")["events"]
    assert len(rows) == 1 and "work_id" not in rows[0]
    assert other not in usage_path(tmp_path).read_text()


def test_extra_redaction_and_non_usage_events_are_unchanged(tmp_path):
    ref = "tw-" + "d" * 32
    append_audit("admit_deny", work_id=ref, extra={"work_id": ref}, root=tmp_path)
    assert ref not in audit_path(tmp_path).read_text()
