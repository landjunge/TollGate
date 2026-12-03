#!/usr/bin/env python3
"""R06: merge docs/research/providers/*.json into one dataset + gap index (run from repo root)."""
import glob, json, datetime
out = {"schema": "tollgate-provider-dataset-v1", "record_schema": "tollgate-provider-data-v1",
       "generated": datetime.date.today().isoformat(), "providers": [], "index": {}, "gaps": []}
def walk(o, path, pid):
    if isinstance(o, dict):
        if o.get("status") == "unknown" and "source_ids" in o:
            out["gaps"].append({"provider_id": pid, "path": path})
        for k, v in o.items(): walk(v, f"{path}/{k}", pid)
    elif isinstance(o, list):
        for i, v in enumerate(o): walk(v, f"{path}[{i}]", pid)
for f in sorted(glob.glob("docs/research/providers/*.json")):
    d = json.load(open(f)); pid = d["provider_id"]
    out["providers"].append(d)
    out["index"][pid] = {
        "models": [m["model_id"] for m in d["models"]],
        "plans": [p["plan_id"] for p in d["plans"]],
        "usage_interfaces": [u["kind"] for u in d["usage_interfaces"]],
        "sources": [{"id": s["id"], "url": s["url"], "retrieved_at": s["retrieved_at"], "update_mechanism": s.get("update_mechanism")} for s in d["sources"]],
    }
    walk(d, "", pid)
json.dump(out, open("docs/research/provider-dataset-v1.json", "w"), ensure_ascii=False, indent=1)
print(len(out["providers"]), "providers,", sum(len(p["prices"]) for p in out["providers"]), "prices,", len(out["gaps"]), "gaps")
