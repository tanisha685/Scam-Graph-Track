import json, collections

ind = {i["id"]: i for i in json.load(open("world/indicators.json"))}
rel = json.load(open("world/relationships.json"))
key = json.load(open("evaluation/answer_key.json"))

owner = {}
for cname, c in key["campaigns"].items():
    for iid in c["indicator_ids"]:
        owner[iid] = cname

uses = collections.defaultdict(set)  # fingerprint id -> domain ids
for r in rel:
    a, b = ind[r["source"]], ind[r["target"]]
    if a["type"] == "domain" and b["type"] != "domain":
        uses[b["id"]].add(a["id"])
    elif b["type"] == "domain" and a["type"] != "domain":
        uses[a["id"]].add(b["id"])

print("Total indicators:", len(ind))
for cname, c in key["campaigns"].items():
    print(f"  {cname}: {len(c['indicator_ids'])} indicators")

print("\nTop 12 most-shared fingerprints (fingerprint, domains using it, campaigns touched):")
for fid, doms in sorted(uses.items(), key=lambda x: -len(x[1]))[:12]:
    camps = collections.Counter(owner.get(d, "benign") for d in doms)
    print(f"  {ind[fid]['type']:<16} {ind[fid]['value'][:28]:<28} {len(doms):>3}  {dict(camps)}")

print("\nKits used by more than one campaign:")
for fid, doms in uses.items():
    if ind[fid]["type"] == "kit_id":
        camps = {owner[d] for d in doms if d in owner}
        if len(camps) > 1:
            print(" ", ind[fid]["value"], camps)