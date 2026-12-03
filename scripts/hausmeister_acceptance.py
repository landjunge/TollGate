#!/usr/bin/env python3
"""U08 acceptance of the Hausmeister on a server. Production data is only READ; every fault case runs on a temp copy.

  python scripts/hausmeister_acceptance.py --data-dir ~/.local/share/tollgate-server/data

The feed for the fault cases is the REAL raw OpenRouter response fetched now (then mutated), so the extractor,
hashing and plausibility gate are exercised on real shapes. Exit 0 = all checks passed.
"""
import argparse
import copy
import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

from tollgate import providerdb as P
from tollgate.hausmeister import fetch as F, pipeline as PL
from tollgate.hausmeister.adapters import REGISTRY
from tollgate.hausmeister.fetch import Raw
from tollgate.providerdb import backup as B

A = REGISTRY[("openrouter", "or_models_api")]


def mk(doc):
    body = json.dumps(doc, sort_keys=True).encode()
    return Raw(A.url, 200, body, hashlib.sha256(body).hexdigest())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    a = ap.parse_args()
    prod = Path(a.data_dir) / "provider.db"
    res = {}
    # ---- production state (read only)
    ro = sqlite3.connect(f"file:{prod}?mode=ro", uri=True)
    ro.row_factory = sqlite3.Row
    revs = [r[0] for r in ro.execute("SELECT rev_id FROM revision ORDER BY rev_id")]
    res["history: revisions contiguous"] = revs == list(range(1, len(revs) + 1))
    res["history: every hausmeister revision has change_log entries"] = all(ro.execute("SELECT COUNT(*) FROM change_log WHERE rev_id=?", (r[0],)).fetchone()[0] > 0 for r in ro.execute("SELECT rev_id FROM revision WHERE actor='hausmeister'"))
    res["history: every closed price row has a successor"] = ro.execute("SELECT COUNT(*) FROM price c WHERE rev_to IS NOT NULL AND NOT EXISTS (SELECT 1 FROM price n WHERE n.provider_id=c.provider_id AND n.model_id=c.model_id AND n.component=c.component AND n.variant=c.variant AND n.quality_tier=c.quality_tier AND n.unit IS c.unit AND n.rev_from=c.rev_to)").fetchone()[0] == 0
    last = ro.execute("SELECT outcome FROM update_run WHERE source_id='or_models_api' ORDER BY run_id DESC LIMIT 1").fetchone()
    res["production: last run succeeded (applied/unchanged)"] = bool(last) and last[0] in ("applied", "unchanged")
    res["production: every Hausmeister fetch carries a SHA-256 (legacy import rows excepted)"] = ro.execute("SELECT COUNT(*) FROM update_run r JOIN source_fetch f ON f.fetch_id=r.fetch_id WHERE f.content_sha256 IS NULL").fetchone()[0] == 0 and ro.execute("SELECT COUNT(*) FROM update_run WHERE fetch_id IS NOT NULL").fetchone()[0] >= 1
    h = ro.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id='or_models_api'").fetchone()
    res["production: source healthy (not stale)"] = bool(h) and tuple(h) == (0, 0)
    res["production: no estimated data"] = ro.execute("SELECT COUNT(*) FROM price WHERE status='estimated'").fetchone()[0] == 0
    ro.close()
    # ---- fault cases on a temp copy, fed with the real response
    tmp = Path(tempfile.mkdtemp())
    B.backup(prod, tmp / "bk")
    cp = tmp / "copy.db"
    B.restore(sorted((tmp / "bk").glob("*.db"))[-1], cp)
    d = P.connect(cp, server=True)
    live = F.fetch_raw(A.url)
    doc = json.loads(live.body)
    res["live: raw fetch returns hash + >100 models"] = len(live.sha256) == 64 and len(doc["data"]) > 100
    PL.run_source(d, A, lambda u: live)                                   # bring the copy to the live state
    r0 = P.current_rev(d)
    res["case: identical content -> unchanged, no revision"] = PL.run_source(d, A, lambda u: live) == "unchanged" and P.current_rev(d) == r0
    target = next(m for m in doc["data"] if (m["pricing"].get("prompt") or "0") not in ("0", "-1") and float(m["pricing"]["prompt"]) > 0)["id"]

    def variant(f):
        x = copy.deepcopy(doc)
        f(next(m for m in x["data"] if m["id"] == target))
        return x
    old = d.execute("SELECT amount FROM v_price WHERE model_id=? AND component='input' AND variant=''", (target,)).fetchone()[0]
    PL.run_source(d, A, lambda u: mk(variant(lambda m: m["pricing"].update(prompt=str(float(m["pricing"]["prompt"]) * 1.5)))))
    new = d.execute("SELECT amount FROM v_price WHERE model_id=? AND component='input' AND variant=''", (target,)).fetchone()[0]
    res["case: +50% applied, history kept"] = float(new) > float(old) and P.price_as_of(d, "openrouter", target, "input", r0) == old
    r1 = P.current_rev(d)
    out = PL.run_source(d, A, lambda u: mk(variant(lambda m: m["pricing"].update(prompt=str(float(m["pricing"]["prompt"]) * 40)))))
    res["case: x40 held, current price unchanged, no revision"] = out == "held" and P.current_rev(d) == r1 and d.execute("SELECT amount FROM v_price WHERE model_id=? AND component='input' AND variant=''", (target,)).fetchone()[0] == new
    res["case: garbage price -> invalid, data kept"] = PL.run_source(d, A, lambda u: mk(variant(lambda m: m["pricing"].update(prompt="abc")))) == "invalid" and P.current_rev(d) == r1
    res["case: empty source -> invalid, data kept"] = PL.run_source(d, A, lambda u: mk({"data": []})) == "invalid" and P.current_rev(d) == r1
    n_open = d.execute("SELECT COUNT(*) FROM v_price").fetchone()[0]

    def down(u):
        raise F.FetchError("HTTP 503")
    outs = [PL.run_source(d, A, down) for _ in range(3)]
    st = d.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id='or_models_api'").fetchone()
    lv = [r[0] for r in d.execute("SELECT level FROM update_event WHERE kind='source_unreachable' ORDER BY event_id")]
    res["case: source down x3 -> data kept, stale, escalates"] = outs == ["unreachable"] * 3 and tuple(st) == (1, 3) and lv[-3:] == ["info", "info", "problem"] and d.execute("SELECT COUNT(*) FROM v_price").fetchone()[0] == n_open
    res["case: recovery clears stale"] = PL.run_source(d, A, lambda u: live) in ("unchanged", "held", "applied") and tuple(d.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id='or_models_api'").fetchone()) == (0, 0)
    miss = {"data": [m for m in doc["data"] if m["id"] != target]}
    PL.run_source(d, A, lambda u: mk(miss))
    res["case: model vanishes -> reported, NOT closed"] = d.execute("SELECT COUNT(*) FROM v_model WHERE model_id=?", (target,)).fetchone()[0] == 1 and d.execute("SELECT COUNT(*) FROM update_event WHERE kind='model_missing'").fetchone()[0] >= 1
    for k, v in res.items():
        print(("PASS " if v else "FAIL ") + k)
    print(json.dumps({"passed": sum(res.values()), "total": len(res), "prod_revisions": len(revs)}))
    sys.exit(0 if all(res.values()) else 1)


if __name__ == "__main__":
    main()
