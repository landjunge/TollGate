"""python -m tollgate.hausmeister <due|run|sources|events> --data-dir DIR   (timer entry point, manual trigger, reports)"""
from __future__ import annotations

import argparse
import json
import sys

from tollgate.hausmeister import pipeline
from tollgate.hausmeister.adapters import REGISTRY
from tollgate.providerdb import store


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tollgate-hausmeister")
    ap.add_argument("cmd", choices=["due", "run", "sources", "events", "crosscheck"])
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--provider")
    ap.add_argument("--source")
    ap.add_argument("--since", type=int, default=0)
    ap.add_argument("--level", choices=["info", "change", "anomaly", "problem"])
    a = ap.parse_args(argv)
    db = store.connect(store.server_directory(a.data_dir, require_auth=False) / "provider.db", server=True)
    if a.cmd == "crosscheck":
        from tollgate.hausmeister import crosscheck
        r = crosscheck.run(db)
        print(json.dumps({k: r[k] for k in ("matched", "new_events", "sha256")} | {"differ": len(r["mismatches"])}))
        return 0
    if a.cmd == "due":
        res = pipeline.run_due(db)
        print(json.dumps(res))
        return 1 if any(r[2] in ("unreachable", "invalid") for r in res) else 0
    if a.cmd == "run":
        ad = REGISTRY.get((a.provider, a.source))
        if not ad:
            print("unknown source", file=sys.stderr)
            return 2
        out = pipeline.run_source(db, ad, trigger="manual")
        print(out)
        return 0 if out not in ("unreachable", "invalid") else 1
    if a.cmd == "sources":
        for (p, s), ad in sorted(REGISTRY.items()):
            row = db.execute("SELECT enabled,interval_s FROM schedule WHERE provider_id=? AND source_id=?", (p, s)).fetchone()
            h = db.execute("SELECT last_ok_at,consecutive_failures,stale FROM source_health WHERE provider_id=? AND source_id=?", (p, s)).fetchone()
            print(json.dumps({"provider": p, "source": s, "tier": ad.tier, "interval_s": row[1] if row else ad.interval_s, "enabled": bool(row[0]) if row else None,
                              "last_ok_at": h[0] if h else None, "failures": h[1] if h else 0, "stale": bool(h[2]) if h else False}))
        return 0
    q, args = "SELECT event_id,level,kind,provider_id,ref,message,created_at FROM update_event WHERE event_id>?", [a.since]
    if a.level:
        q += " AND level=?"
        args.append(a.level)
    for r in db.execute(q + " ORDER BY event_id", args):
        print(json.dumps(dict(r), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
