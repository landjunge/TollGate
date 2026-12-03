"""Cross-check against the LiteLLM price file: third-party data raises events, never changes data."""
import hashlib
import json
from pathlib import Path

import pytest

from tollgate import providerdb as P
from tollgate.hausmeister import crosscheck as X
from tollgate.hausmeister.fetch import Raw
from tollgate.providerdb import importer as I

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def db(tmp_path):
    d = P.connect(tmp_path / "s.db", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d


def ours(db, prov, comp="input"):
    """A model with exactly ONE open price row for the component (so 'ours' is unambiguous)."""
    r = db.execute("SELECT model_id,amount FROM v_price WHERE provider_id=? AND component=? AND unit='1M_tokens' AND amount IS NOT NULL AND CAST(amount AS REAL)>0 GROUP BY model_id HAVING COUNT(*)=1 LIMIT 1", (prov, comp)).fetchone()
    return r["model_id"], r["amount"]


def feed(entries):
    body = json.dumps(entries).encode()
    return lambda url: Raw(url, 200, body, hashlib.sha256(body).hexdigest())


def entry(provider, **kw):
    return {"litellm_provider": provider, **kw}


def test_agreement_within_tolerance_raises_nothing_and_disagreement_raises_one_event(db):
    m_in, a_in = ours(db, "openai_api", "input")
    m_out, a_out = ours(db, "openai_api", "output")
    same = {m_in: entry("openai", input_cost_per_token=float(a_in) / 1e6)}
    r = X.run(db, feed(same))
    assert r["matched"] >= 1 and r["mismatches"] == [] and r["new_events"] == 0
    off = {m_out: entry("openai", output_cost_per_token=float(a_out) / 1e6 * 2)}
    r = X.run(db, feed(off))
    assert len(r["mismatches"]) >= 1 and {m["ratio"] for m in r["mismatches"]} == {"2.000"} and r["new_events"] == len(r["mismatches"])
    ev = db.execute("SELECT level,provider_id,ref,message FROM update_event WHERE kind='crosscheck_mismatch' AND provider_id='openai_api'").fetchone()
    assert ev["level"] == "anomaly" and ev["ref"] == f"{m_out}/output" and "nothing changed" in ev["message"]
    assert X.run(db, feed(off))["new_events"] == 0                                   # same finding is not re-raised every run
    assert db.execute("SELECT COUNT(*) FROM update_event WHERE kind='crosscheck_done'").fetchone()[0] == 3


def test_third_party_data_never_changes_our_prices(db):
    m = db.execute("SELECT model_id FROM v_price WHERE provider_id='deepseek' AND component='input' LIMIT 1").fetchone()[0]
    rev = P.current_rev(db)
    before = [tuple(r) for r in db.execute("SELECT provider_id,model_id,component,amount,status FROM v_price ORDER BY 1,2,3,4")]
    X.run(db, feed({m: entry("deepseek", input_cost_per_token=999.0)}))
    assert P.current_rev(db) == rev and [tuple(r) for r in db.execute("SELECT provider_id,model_id,component,amount,status FROM v_price ORDER BY 1,2,3,4")] == before


def test_only_comparable_rows_are_compared(db):
    m, a = ours(db, "claude", "input")
    r = X.run(db, feed({
        m: entry("someone-else", input_cost_per_token=1.0),                          # wrong provider mapping: ignored
        "ghost-model": entry("anthropic", input_cost_per_token=1.0),                  # unknown model: ignored
        "no-prices": entry("anthropic"),                                              # no price fields: ignored
        "sample_spec": {"note": "not a model"},                                       # entry without provider: ignored
    }))
    assert r["matched"] == 0 and r["mismatches"] == []


def test_parse_converts_per_token_to_per_million_exactly():
    p = X.parse(json.dumps({"openai/gpt-x": entry("openai", input_cost_per_token=1.25e-06, output_cost_per_token=1e-05, cache_read_input_token_cost=1.25e-07)}).encode())
    from decimal import Decimal
    assert p[("openai", "gpt-x")] == {"input": Decimal("1.25"), "output": Decimal(10), "cache_read": Decimal("0.125")}


def test_tiers_and_variants_do_not_cause_false_mismatches(db):
    """Live finding while building this: DeepSeek lists peak AND off-peak prices; LiteLLM carries the peak one. Agreeing with ANY tier is agreement."""
    rows = db.execute("SELECT model_id,GROUP_CONCAT(amount) a FROM v_price WHERE provider_id='deepseek' AND component='input' AND unit='1M_tokens' AND amount IS NOT NULL GROUP BY model_id HAVING COUNT(*)>1 LIMIT 1").fetchone()
    assert rows, "dataset has no multi-tier price to test with"
    peak = max(float(x) for x in rows["a"].split(","))
    r = X.run(db, feed({rows["model_id"]: entry("deepseek", input_cost_per_token=peak / 1e6)}))
    assert r["matched"] == 1 and r["mismatches"] == []
    r = X.run(db, feed({rows["model_id"]: entry("deepseek", input_cost_per_token=peak * 7 / 1e6)}))
    assert len(r["mismatches"]) == 1 and ".." in r["mismatches"][0]["ours"]             # none of our tiers equals it: reported with our range
