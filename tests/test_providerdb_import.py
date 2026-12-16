"""S03: import and validation of the researched provider dataset."""
import copy
import json
from pathlib import Path

import pytest

from tollgate import providerdb as P
from tollgate.providerdb import importer as I

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture(scope="module")
def records():
    return I.load_files(DATA)


@pytest.fixture
def db(tmp_path):
    return P.connect(tmp_path / "s.db", server=True)


def test_import_counts_equal_source_and_verify_clean(db, records):
    assert I.import_dataset(db, records) == 1
    assert I.verify(db, records) == []
    c = I.actual_counts(db)
    assert c["provider"] == 14 and c["model"] == 139 and c["plan"] == 58 and c["limit_rule"] == 88 and c["price"] == 461


def test_every_price_row_equals_the_source_exactly(db, records):
    I.import_dataset(db, records)
    n = 0
    for d in records:
        for r in d["prices"]:
            rows = db.execute("SELECT amount,currency,unit,status FROM v_price WHERE provider_id=? AND model_id=? AND component=? AND unit IS ? AND quality_tier=? AND IFNULL(conditions,'')=IFNULL(?,'')",
                              (d["provider_id"], r["model_id"], r["component"], r["price"].get("unit"), r.get("quality_tier") or "", r["price"].get("conditions"))).fetchall()
            assert len(rows) >= 1, (d["provider_id"], r["model_id"], r["component"])
            assert any(x["amount"] == r["price"].get("amount") and x["currency"] == r["price"].get("currency") and x["status"] == r["meta"]["status"] for x in rows)
            n += 1
    assert n == 461


def test_unknown_stays_unknown_never_estimated(db, records):
    I.import_dataset(db, records)
    src_unknown = sum(1 for d in records for r in d["prices"] if r["meta"]["status"] == "unknown")
    assert src_unknown > 0
    assert db.execute("SELECT COUNT(*) FROM price WHERE status='unknown' AND amount IS NULL").fetchone()[0] == src_unknown
    assert db.execute("SELECT COUNT(*) FROM price WHERE status='estimated'").fetchone()[0] == 0


def test_reimport_of_identical_data_changes_nothing(db, records):
    I.import_dataset(db, records)
    assert I.import_dataset(db, records) is None and P.current_rev(db) == 1


def test_different_data_is_refused_not_merged(db, records):
    I.import_dataset(db, records)
    other = copy.deepcopy(records)
    other[0]["prices"][0]["price"]["amount"] = "123456"                 # same counts, one changed value
    with pytest.raises(P.ProviderDBError, match="Hausmeister"):
        I.import_dataset(db, other)


@pytest.mark.parametrize("mutate,match", [
    (lambda r: r[0]["prices"][0]["meta"].update(source_ids=["nope"]), "dangling source"),
    (lambda r: r[0]["prices"][0]["meta"].update(status="estimated"), "bad status"),
    (lambda r: r[0]["prices"][0]["price"].update(amount=None), "amount/status mismatch"),
])
def test_invalid_dataset_is_refused_and_nothing_is_written(db, records, mutate, match):
    bad = copy.deepcopy(records)
    mutate(bad)
    with pytest.raises(P.ProviderDBError, match=match):
        I.import_dataset(db, bad)
    assert db.execute("SELECT COUNT(*) FROM provider").fetchone()[0] == 0 and P.current_rev(db) == 0


def test_verify_detects_a_lost_row(db, records):                      # negative control for the acceptance check
    I.import_dataset(db, records)
    db.execute("DELETE FROM model WHERE rowid=(SELECT MIN(rowid) FROM model)")
    assert any("mismatch" in p for p in I.verify(db, records))


def test_open_price_keys_are_unique_after_import(db, records):
    I.import_dataset(db, records)
    assert db.execute("SELECT COUNT(*) FROM (SELECT 1 FROM v_price GROUP BY provider_id,model_id,component,quality_tier,variant,unit HAVING COUNT(*)>1)").fetchone()[0] == 0


def test_verify_detects_a_silently_changed_value(db, records):      # same counts, one price edited
    I.import_dataset(db, records)
    db.execute("UPDATE price SET data=REPLACE(data,'\"amount\"','\"amount_x\"') WHERE row_id=(SELECT MIN(row_id) FROM price)")
    assert any("mismatch" in p for p in I.verify(db, records))


def test_schema_v11_records_carry_explicit_variants_and_honest_source_kinds(records):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((DATA.parent / "provider-data-schema-v1.json").read_text())
    for d in records:
        jsonschema.Draft202012Validator(schema).validate(d)
        assert d["schema"] == "tollgate-provider-data-v1.1" and all("variant" in r for r in d["prices"])
        keys = [(r["model_id"], r["component"], r.get("quality_tier") or "", r["price"].get("unit"), r["variant"]) for r in d["prices"]]
        assert len(keys) == len(set(keys))                                  # variant makes every price key unique
        for s in d["sources"]:
            assert s["fetch_kind"] == ("raw" if s.get("content_sha256") else "summary")    # no hash -> declared as summary-read, not verifiable


def test_records_without_variant_still_import_with_the_v1_fallback(db, records):
    old = copy.deepcopy(records)
    for d in old:
        for r in d["prices"]:
            r.pop("variant", None)
    assert I.import_dataset(db, old) == 1 and I.verify(db, old) == []


def test_groq_sync_catalog_and_unknown_enterprise_cost(db, records, tmp_path, monkeypatch):
    from tollgate.accounting import costing
    from tollgate.mcp_tools import _kiros_capabilities
    from tollgate.providerdb import client, sync

    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path / "client"))
    assert I.import_dataset(db, records) == 1
    assert I.verify(db, records) == []
    status = client.sync_once(fetch=lambda *args: sync.server_bundle(db, *args))
    assert status["synced"] and status["rev"] == 1 and not status["last_error"]
    page = _kiros_capabilities(need=["text", "tools"], provider="groq")
    models = {item["model"]: item for item in page["matches"]}
    rates = {
        "openai/gpt-oss-120b": {"input": "0.33", "output": "0.71", "cache_read": "0.17"},
        "openai/gpt-oss-20b": {"input": "0.17", "output": "0.36", "cache_read": "0.09"},
        "llama-3.1-8b-instant": {"input": None, "output": None},
        "llama-3.3-70b-versatile": {"input": None, "output": None},
    }
    assert models.keys() == rates.keys()
    local = client.open_local_readonly()
    try:
        for name, expected in rates.items():
            item = models[name]
            assert item["provider"] == "groq" and item["context_tokens"] == 131072
            assert {p["component"]: p["amount"] for p in item["prices"]} == expected
            for price in item["prices"]:
                assert (price["currency"], price["unit"]) == ("USD", "1M_tokens")
                assert price["status"] == ("unknown" if price["amount"] is None else "official")
            cost = costing.cost(local, "groq", name, costing.tokens(1000, 1000), "estimated")
            if expected["input"] is None:
                assert cost["quality"] == "unknown" and cost["microusd"] is None
            else:
                assert "reasoning" in item["capabilities"]
                assert cost["microusd"] == (1040 if name.endswith("120b") else 530)
    finally:
        local.close()
