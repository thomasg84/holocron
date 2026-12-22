"""Sonde ponctuelle : repère où sont rangés les prérequis du Journey Guide et les datacrons."""
import json, os, urllib.request

BASE = "http://localhost:3200"


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def short(o, n=1800):
    return json.dumps(o, ensure_ascii=False)[:n]


meta = post("/metadata", {"payload": {}, "enums": False})
ver = meta["latestGamedataVersion"]
seen = {}
for seg in range(0, 5):
    d = post("/data", {"payload": {"version": ver, "includePveUnits": False, "requestSegment": seg}, "enums": False})
    for k, v in d.items():
        if isinstance(v, list) and k not in seen:
            seen[k] = v
print("COLLECTIONS", sorted(seen))
for k, v in seen.items():
    hits = [x for x in v if "GLMANDOGROGU" in json.dumps(x)]
    if hits:
        print("\n=== GLMANDOGROGU in", k, len(hits))
        for h in hits[:3]:
            print(short(h))
for k, v in seen.items():
    if "datacron" in k.lower():
        print("\n=== DATACRON", k, len(v))
        for h in v[-2:]:
            print(short(h, 2500))
p = post("/player", {"payload": {"allyCode": os.environ.get("ALLY", "439171553")}, "enums": False})
print("\n=== PLAYER keys", sorted(p.keys()))
dc = p.get("datacron") or []
print("PLAYER datacrons", len(dc))
for x in dc[:2]:
    print(short(x, 2500))
