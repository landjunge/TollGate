"""U01–U06: adapters, raw fetch, scheduling, change detection, validation, versioned apply, failure handling. No network."""
import copy
import datetime
import hashlib
import json
from pathlib import Path

import pytest

from tollgate import providerdb as P
from tollgate.hausmeister import fetch as F, pipeline as PL
from tollgate.hausmeister.adapters import REGISTRY, SourceAdapter, openrouter_models, register
from tollgate.hausmeister.fetch import Raw
from tollgate.providerdb import held, importer as I

ROOT = Path(__file__).resolve().parent.parent
FIX = json.loads((ROOT / "tests" / "fixtures" / "openrouter_models_sample.json").read_text())
A = REGISTRY[("openrouter", "or_models_api")]


def raw(doc, status=200):
    body = json.dumps(doc, sort_keys=True).encode()
    return Raw("https://openrouter.ai/api/v1/models", status, body, hashlib.sha256(body).hexdigest())


@pytest.fixture
def db(tmp_path):
    d = P.connect(tmp_path / "s.db", server=True)
    I.import_dataset(d, I.load_files(ROOT / "docs" / "research" / "providers"))
    return d


def feed(doc):
    return lambda url: raw(doc)


def rows(db, q, *a):
    return [tuple(r) for r in db.execute(q, a)]


def test_extractor_maps_components_variants_and_skips_dynamic_prices():
    offers = {o.model_id: o for o in openrouter_models(json.dumps(FIX).encode())}
    glm = offers["z-ai/glm-5.4"].prices
    assert glm[("input", "")] == "1.4" and glm[("output", "")] == "4.4" and glm[("cache_read", "")] == "0.26"
    assert offers["recursive/flint-v1.1:free"].prices[("input", "")] == "0"
    assert "~unbiased/pareto-latest" not in offers                       # '-1' dynamic price is not a price


def test_first_run_adds_models_in_one_revision_and_never_closes_missing(db):
    r0, n_models = P.current_rev(db), db.execute("SELECT COUNT(*) FROM v_model WHERE provider_id='openrouter'").fetchone()[0]
    assert PL.run_source(db, A, feed(FIX)) == "applied"
    assert P.current_rev(db) == r0 + 1                                   # whole run = one revision
    assert db.execute("SELECT COUNT(*) FROM v_model WHERE provider_id='openrouter'").fetchone()[0] > n_models - 1
    assert db.execute("SELECT COUNT(*) FROM v_model WHERE provider_id='openrouter' AND model_id='z-ai/glm-5.4'").fetchone()[0] == 1
    miss = rows(db, "SELECT level,message FROM update_event WHERE kind='model_missing'")
    assert miss and miss[0][0] == "anomaly" and "NOT closed" in miss[0][1]
    assert db.execute("SELECT COUNT(*) FROM price WHERE rev_to IS NOT NULL").fetchone()[0] == 0   # nothing closed by absence


def test_same_content_is_unchanged_and_costs_no_revision(db):
    PL.run_source(db, A, feed(FIX))
    r = P.current_rev(db)
    assert PL.run_source(db, A, feed(FIX)) == "unchanged" and P.current_rev(db) == r
    chain = rows(db, "SELECT content_sha256,prev_sha256 FROM source_fetch WHERE source_id='or_models_api' ORDER BY fetch_id DESC LIMIT 2")
    assert chain[0][0] == chain[1][0] and chain[0][0] == raw(FIX).sha256   # hash chain recorded for every raw fetch


def test_plausible_change_applied_with_history_and_evidence(db):
    PL.run_source(db, A, feed(FIX))
    doc = copy.deepcopy(FIX)
    m = next(x for x in doc["data"] if x["id"] == "z-ai/glm-5.4")
    m["pricing"]["prompt"] = "0.0000021"                                  # 1.4 -> 2.1 (+50 %)
    r0 = P.current_rev(db)
    assert PL.run_source(db, A, feed(doc)) == "applied"
    assert P.price_as_of(db, "openrouter", "z-ai/glm-5.4", "input", r0) == "1.4" and P.price_as_of(db, "openrouter", "z-ai/glm-5.4", "input", r0 + 1) == "2.1"
    fid = db.execute("SELECT fetch_id FROM change_log WHERE rev_id=?", (r0 + 1,)).fetchone()[0]
    assert db.execute("SELECT content_sha256 FROM source_fetch WHERE fetch_id=?", (fid,)).fetchone()[0] == raw(doc).sha256
    assert db.execute("SELECT COUNT(*) FROM update_event WHERE kind='price_changed'").fetchone()[0] == 1


def test_implausible_change_is_held_not_applied_and_alarm_not_repeated(db):
    PL.run_source(db, A, feed(FIX))
    doc = copy.deepcopy(FIX)
    next(x for x in doc["data"] if x["id"] == "z-ai/glm-5.4")["pricing"]["completion"] = "0.000088"   # 4.4 -> 88 (x20)
    r = P.current_rev(db)
    assert PL.run_source(db, A, feed(doc)) == "held" and P.current_rev(db) == r
    assert db.execute("SELECT amount FROM v_price WHERE model_id='z-ai/glm-5.4' AND component='output'").fetchone()[0] == "4.4"
    assert PL.run_source(db, A, lambda u: raw(doc, 200)) == "unchanged"      # identical bytes -> not even re-evaluated
    doc2 = copy.deepcopy(doc); doc2["data"][0]["name"] = "x"                  # different bytes, same proposal
    PL.run_source(db, A, feed(doc2))
    assert db.execute("SELECT COUNT(*) FROM held_change WHERE state='held'").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM update_event WHERE kind='price_held'").fetchone()[0] == 1


def test_held_change_can_be_released_by_an_operator(db):
    PL.run_source(db, A, feed(FIX))
    doc = copy.deepcopy(FIX)
    next(x for x in doc["data"] if x["id"] == "z-ai/glm-5.4")["pricing"]["completion"] = "0.000088"
    PL.run_source(db, A, feed(doc))
    hid = db.execute("SELECT held_id FROM held_change").fetchone()[0]
    held.release(db, hid, "daniel")
    assert db.execute("SELECT amount FROM v_price WHERE model_id='z-ai/glm-5.4' AND component='output'").fetchone()[0] == "88"


def test_free_model_becoming_paid_is_held(db):
    PL.run_source(db, A, feed(FIX))
    doc = copy.deepcopy(FIX)
    next(x for x in doc["data"] if x["id"] == "recursive/flint-v1.1:free")["pricing"]["prompt"] = "0.000001"
    assert PL.run_source(db, A, feed(doc)) == "held"


@pytest.mark.parametrize("mutate,why", [
    (lambda d: d["data"][0]["pricing"].update(prompt="-5"), None),         # negative handled as 'dynamic': skipped, not invalid
    (lambda d: d["data"][0]["pricing"].update(prompt="abc"), "non-decimal"),
    (lambda d: d.update(data=[]), "empty extraction"),
    (lambda d: d.update(data=d["data"] + [d["data"][0]]), "duplicate"),
])
def test_invalid_source_data_keeps_last_valid_data(db, mutate, why):
    PL.run_source(db, A, feed(FIX))
    before, r = rows(db, "SELECT provider_id,model_id,component,variant,amount FROM v_price ORDER BY 1,2,3,4"), P.current_rev(db)
    doc = copy.deepcopy(FIX); mutate(doc)
    out = PL.run_source(db, A, feed(doc))
    if why:
        assert out == "invalid" and why in db.execute("SELECT detail FROM update_run ORDER BY run_id DESC").fetchone()[0]
        assert rows(db, "SELECT provider_id,model_id,component,variant,amount FROM v_price ORDER BY 1,2,3,4") == before and P.current_rev(db) == r
    else:
        assert out in ("applied", "unchanged", "held")


def test_unreachable_source_keeps_data_sets_stale_and_escalates_then_recovers(db):
    PL.run_source(db, A, feed(FIX))
    snap = rows(db, "SELECT model_id,component,variant,amount FROM v_price ORDER BY 1,2,3,4")
    def down(url):
        raise F.FetchError("HTTP 503")
    for n in (1, 2, 3):
        assert PL.run_source(db, A, down) == "unreachable"
        h = db.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id='or_models_api'").fetchone()
        assert tuple(h) == (1, n)
    levels = [r[0] for r in db.execute("SELECT level FROM update_event WHERE kind='source_unreachable' ORDER BY event_id")]
    assert levels == ["info", "info", "problem"]
    assert rows(db, "SELECT model_id,component,variant,amount FROM v_price ORDER BY 1,2,3,4") == snap
    PL.run_source(db, A, feed(FIX))
    assert tuple(db.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id='or_models_api'").fetchone()) == (0, 0)


def test_t2_page_source_only_hashes_and_requests_review(db):
    page = SourceAdapter("brave", "brave_pricing_page", "https://example.invalid/pricing", "T2", "official_page", 86400, None)
    r = P.current_rev(db)
    b1 = lambda u: Raw(u, 200, b"<html>v1</html>", hashlib.sha256(b"<html>v1</html>").hexdigest())  # noqa: E731
    b2 = lambda u: Raw(u, 200, b"<html>v2</html>", hashlib.sha256(b"<html>v2</html>").hexdigest())  # noqa: E731
    assert PL.run_source(db, page, b1) == "baseline"
    assert PL.run_source(db, page, b1) == "unchanged"
    assert PL.run_source(db, page, b2) == "needs_review"
    assert P.current_rev(db) == r and db.execute("SELECT COUNT(*) FROM update_event WHERE kind='page_changed'").fetchone()[0] == 1


def test_adapter_is_replaceable_without_touching_the_core(db):
    def ex(raw_):
        return [__import__("tollgate.hausmeister.adapters", fromlist=["Offer"]).Offer("acme-model", {("input", ""): "1", ("output", ""): "2"}, 1000)]
    fake = register(SourceAdapter("brave", "fake_api", "https://example.invalid/m", "T1", "machine_directory", 60, ex))
    try:
        assert PL.run_source(db, fake, lambda u: Raw(u, 200, b"{}", hashlib.sha256(b"{}").hexdigest())) == "applied"
        assert db.execute("SELECT amount FROM v_price WHERE model_id='acme-model' AND component='output'").fetchone()[0] == "2"
    finally:
        REGISTRY.pop(("brave", "fake_api"), None)
    with pytest.raises(ValueError):
        register(SourceAdapter("brave", "bad", "https://x", "T1", extract=None))


def test_schedule_runs_only_due_sources_and_manual_trigger_always_runs(db):
    calls = []
    def f(u):
        calls.append(u); return raw(FIX)
    t0 = datetime.datetime.now(datetime.timezone.utc)
    only = {("openrouter", "or_models_api"): A}
    assert PL.run_due(db, fetch=f, now=t0, adapters=only) == [("openrouter", "or_models_api", "applied")]
    assert PL.run_due(db, fetch=f, now=t0 + datetime.timedelta(hours=1), adapters=only) == []          # not due yet
    assert PL.run_due(db, fetch=f, now=t0 + datetime.timedelta(hours=25), adapters=only)[0][2] == "unchanged"
    db.execute("UPDATE schedule SET interval_s=60 WHERE source_id='or_models_api'")                    # per-provider adjustable
    assert len(PL.run_due(db, fetch=f, now=t0 + datetime.timedelta(hours=26), adapters=only)) == 1
    db.execute("UPDATE schedule SET enabled=0 WHERE source_id='or_models_api'")
    assert PL.run_due(db, fetch=f, now=t0 + datetime.timedelta(days=9), adapters=only) == []
    n = len(calls)
    assert PL.run_source(db, A, f, trigger="manual") == "unchanged" and len(calls) == n + 1             # manual ignores schedule
    assert db.execute("SELECT trigger FROM update_run ORDER BY run_id DESC").fetchone()[0] == "manual"


def test_fetch_raw_refuses_plain_http_and_oversize_and_hashes_the_bytes(monkeypatch):
    with pytest.raises(F.FetchError, match="https"):
        F.fetch_raw("http://example.com/x")

    def fake(body):
        class R:
            status = 200
            def read(self, n): return body[:n]
            def __enter__(self): return self
            def __exit__(self, *a): return False
        return lambda *a, **k: R()
    monkeypatch.setattr(F.urllib.request, "urlopen", fake(b"x" * 100))
    with pytest.raises(F.FetchError, match="too large"):
        F.fetch_raw("https://example.com/x", max_bytes=10)
    monkeypatch.setattr(F.urllib.request, "urlopen", fake(b"hello"))
    r = F.fetch_raw("https://example.com/x", max_bytes=10)
    assert r.body == b"hello" and r.sha256 == hashlib.sha256(b"hello").hexdigest()


def test_run_never_leaves_a_half_applied_revision(db, monkeypatch):
    PL.run_source(db, A, feed(FIX))
    doc = copy.deepcopy(FIX)
    next(x for x in doc["data"] if x["id"] == "z-ai/glm-5.4")["pricing"]["prompt"] = "0.0000021"
    r = P.current_rev(db)
    monkeypatch.setattr(PL, "_insert_model", lambda *a: (_ for _ in ()).throw(RuntimeError("crash")))
    doc["data"].append({"id": "new/model", "pricing": {"prompt": "0.000001", "completion": "0.000002"}})
    with pytest.raises(RuntimeError):
        PL.run_source(db, A, feed(doc))
    assert P.current_rev(db) == r and db.execute("SELECT amount FROM v_price WHERE model_id='z-ai/glm-5.4' AND component='input'").fetchone()[0] == "1.4"


def test_cli_due_sources_and_events(tmp_path, monkeypatch, capsys):
    from tollgate.hausmeister import __main__ as cli
    d = P.connect(tmp_path / "provider.db", server=True)
    I.import_dataset(d, I.load_files(ROOT / "docs" / "research" / "providers"))
    d.close()
    monkeypatch.setattr(PL, "fetch_raw", lambda url: raw(FIX))
    assert cli.main(["due", "--data-dir", str(tmp_path)]) == 0
    assert '"applied"' in capsys.readouterr().out
    assert cli.main(["sources", "--data-dir", str(tmp_path)]) == 0 and "or_models_api" in capsys.readouterr().out
    assert cli.main(["events", "--data-dir", str(tmp_path), "--level", "change"]) == 0 and "model_added" in capsys.readouterr().out
    assert cli.main(["run", "--data-dir", str(tmp_path), "--provider", "nobody", "--source", "x"]) == 2


def test_published_capabilities_backfill_and_revoke(db):
    item = {"id": "test/model:free", "pricing": {"prompt": "0", "completion": "0"}}
    fetch = feed({"data": [item]})
    assert PL.run_source(db, A, fetch) == "applied"
    price_count = rows(db, "SELECT count(*) FROM price")
    q = "SELECT capabilities FROM v_model WHERE provider_id='openrouter' AND model_id='test/model:free'"
    assert rows(db, q) == [(None,)]
    item.update(architecture={"output_modalities": ["text"]}, supported_parameters=["tools"])
    # Simulate the last successful fetch with the old parser.
    db.execute("UPDATE source_fetch SET content_sha256=? WHERE source_id=?", (fetch(A.url).sha256, A.source_id))
    assert PL.run_source(db, A, fetch) == "applied"
    assert rows(db, q) == [('["text", "tools"]',)]
    assert PL.run_source(db, A, fetch) == "unchanged"
    item["supported_parameters"] = []
    assert PL.run_source(db, A, fetch) == "applied"
    assert rows(db, q) == [('["text"]',)]
    assert rows(db, "SELECT count(*) FROM price") == price_count
    assert rows(db, "SELECT count(*) FROM model WHERE model_id='test/model:free' AND rev_to IS NOT NULL") == [(2,)]


def test_new_capabilities_require_explicit_output_and_tool_evidence(db):
    item = {"id": "test/new", "pricing": {"prompt": "0"}, "architecture": {"output_modalities": ["text"]},
            "supported_parameters": "tools"}
    PL.run_source(db, A, feed({"data": [item]}))
    assert rows(db, "SELECT capabilities FROM v_model WHERE model_id='test/new'") == [('["text"]',)]
    item["architecture"] = {"input_modalities": ["text"]}
    assert openrouter_models(raw({"data": [item]}).body)[0].capabilities is None
