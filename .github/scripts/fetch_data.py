"""Catalogue des unités pour Holocron, lu dans les données du jeu via swgoh-comlink.

Lancé par GitHub Actions (comlink tourne dans un conteneur sur localhost:3200).
Écrit data/units.json : persos et vaisseaux (nom, portrait, côté, rôle, factions).
"""
import json, os, sys, time, urllib.request, datetime

BASE = os.environ.get("COMLINK", "http://localhost:3200")
os.makedirs("data", exist_ok=True)


def post(path, body, timeout=600):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def wait_ready():
    for _ in range(60):
        try:
            return post("/metadata", {"payload": {}, "enums": False}, timeout=30)
        except Exception as e:  # noqa: BLE001
            print("attente de comlink…", e)
            time.sleep(5)
    sys.exit("comlink ne répond pas")


meta = wait_ready()
ver, loc_ver = meta["latestGamedataVersion"], meta["latestLocalizationBundleVersion"]
print("version", ver, loc_ver)

units, cats = None, None
for seg in range(0, 5):
    try:
        d = post("/data", {"payload": {"version": ver, "includePveUnits": False, "requestSegment": seg}, "enums": False})
    except Exception as e:  # noqa: BLE001
        print("segment", seg, "erreur", e)
        continue
    print("segment", seg, {k: len(v) for k, v in d.items() if isinstance(v, list) and v})
    if d.get("units"):
        units = d["units"]
    if d.get("category"):
        cats = d["category"]

loc = post("/localization", {"payload": {"id": ver and loc_ver + ":ENG_US"}, "unzip": True})
text = next(iter(loc.values())) if isinstance(loc, dict) else ""
L = {}
for line in text.splitlines():
    if "|" in line and not line.startswith("#"):
        k, v = line.split("|", 1)
        L[k] = v

if os.environ.get("PROBE"):
    probe = {"unit_keys": sorted(units[0].keys()) if units else None,
             "unit_sample": {k: units[0][k] for k in ("baseId", "nameKey", "thumbnailName", "combatType", "forceAlignment", "categoryId", "rarity", "obtainable", "legend") if units and k in units[0]},
             "cat_sample": cats[:3] if cats else None}
    json.dump(probe, open("data/_probe.json", "w"), ensure_ascii=False, indent=1)

import re
clean = lambda t: re.sub(r"\[[^\]]*\]", "", t or "").strip()
catname = {c["id"]: clean(L.get(c.get("descKey", ""), c.get("descKey"))) for c in (cats or []) if c.get("visible")}
ROLE = {"role_support": "Support", "role_tank": "Tank", "role_attacker": "Attaquant", "role_healer": "Soigneur", "role_capital": "Vaisseau amiral"}
AL = {1: "N", 2: "L", 3: "D"}
out = {"chars": {}, "ships": {}}
for u in units or []:
    if u.get("rarity") != 7 or not u.get("obtainable") or u.get("combatType") not in (1, 2):
        continue
    cids = u.get("categoryId") or []
    rec = {"id": u["baseId"], "name": clean(L.get(u.get("nameKey"), u["baseId"])),
           "img": (u.get("thumbnailName") or "").removeprefix("tex."),
           "al": AL.get(u.get("forceAlignment"), "N"),
           "role": next((ROLE[c] for c in cids if c in ROLE), None),
           "cats": sorted({catname[c] for c in cids if c in catname and not c.startswith(("role_", "alignment_"))})}
    if "role_capital" in cids:
        rec["cap"] = True
    out["chars" if u["combatType"] == 1 else "ships"][rec["id"]] = rec

if not out["chars"]:
    sys.exit("aucune unité trouvée")
data = {"updated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "version": ver,
        "chars": sorted(out["chars"].values(), key=lambda r: r["id"]), "ships": sorted(out["ships"].values(), key=lambda r: r["id"])}
json.dump(data, open("data/units.json", "w"), ensure_ascii=False, separators=(",", ":"))
print("persos", len(data["chars"]), "vaisseaux", len(data["ships"]))
