"""Sonde ponctuelle n°2 : sets de datacrons, textes d'effets, quêtes de prérequis hors GL."""
import json, os, urllib.request
BASE = "http://localhost:3200"
def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)
short = lambda o, n=1500: json.dumps(o, ensure_ascii=False)[:n]
meta = post("/metadata", {"payload": {}, "enums": False})
ver = meta["latestGamedataVersion"]
C = {}
for seg in range(0, 5):
    for k, v in post("/data", {"payload": {"version": ver, "includePveUnits": False, "requestSegment": seg}, "enums": False}).items():
        if isinstance(v, list) and k not in C:
            C[k] = v
loc = post("/localization", {"payload": {"id": meta["latestLocalizationBundleVersion"] + ":ENG_US"}, "unzip": True})
L = dict(l.split("|", 1) for l in next(iter(loc.values())).splitlines() if "|" in l and not l.startswith("#"))
s = C["datacronSet"][-1]
print("SET", short({k: v for k, v in s.items() if k != "tier"}), "->", L.get(s.get("displayName", "")))
ab = {a["id"]: a for a in C["ability"]}
for aid in ["datacron_alignment_generic_021", "datacron_faction_clone_002", "datacron_character_captainrex_002"]:
    a = ab.get(aid)
    print("ABILITY", aid, short({k: v for k, v in (a or {}).items() if k in ("nameKey", "descKey", "icon", "tier")}, 900))
    if a:
        print("  NAME", L.get(a.get("nameKey", ""), "")[:200], "| DESC", L.get(a.get("descKey", ""), "")[:400])
        for t in a.get("tier", [])[:2]:
            print("  TIERDESC", L.get(t.get("descKey", ""), "")[:400])
tr = {r["id"]: r for r in C.get("battleTargetingRule", [])}
print("TARGET", short(tr.get("target_datacron_clone"), 800))
print("UGD", [k for k in (C["unitGuideDefinition"][0] or {})], short([u for u in C["unitGuideDefinition"] if "EXECUTOR" in json.dumps(u)][:1], 1500))
ids = [c["id"] for c in C["challenge"] if any("PREREQ" in t.get("descKey", "") for t in c.get("task", []))]
print("PREREQ challenge prefixes", sorted({i.rsplit("_", 1)[0] for i in ids})[:80])
ex = [c for c in C["challenge"] if "EXECUTOR" in c["id"].upper() or "LEVIATHAN" in c["id"].upper()][:2]
for c in ex:
    print("CHAL", c["id"], short([(t.get("descKey"), (t.get("actionLinkDef") or {}).get("link")) for t in c.get("task", [])], 700))
