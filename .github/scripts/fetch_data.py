"""Données Holocron lues dans le jeu via swgoh-comlink (lancé par GitHub Actions chaque nuit).

Écrit dans data/ :
- units.json     : catalogue persos / vaisseaux (nom, portrait, côté, rôle, factions)
- journey.json   : prérequis du Journey Guide (GL, vaisseaux amiraux, événements), y compris ceux publiés à l'avance
- datacrons-<code allié>.json : datacrons du joueur avec set, visuels et textes des effets
"""
import json, os, re, sys, time, urllib.request, datetime

BASE = os.environ.get("COMLINK", "http://localhost:3200")
ALLY = re.sub(r"\D", "", os.environ.get("ALLY", ""))
os.makedirs("data", exist_ok=True)
NOW = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def post(path, body, timeout=600):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def save(name, obj):
    with open(os.path.join("data", name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


meta = None
for _ in range(60):
    try:
        meta = post("/metadata", {"payload": {}, "enums": False}, timeout=30)
        break
    except Exception as e:  # noqa: BLE001
        print("attente de comlink…", e)
        time.sleep(5)
if not meta:
    sys.exit("comlink ne répond pas")
ver = meta["latestGamedataVersion"]
print("version", ver)

C = {}
for seg in range(0, 5):
    for k, v in post("/data", {"payload": {"version": ver, "includePveUnits": False, "requestSegment": seg}, "enums": False}).items():
        if isinstance(v, list) and k not in C:
            C[k] = v
loc = post("/localization", {"payload": {"id": meta["latestLocalizationBundleVersion"] + ":ENG_US"}, "unzip": True})
L = {}
for line in next(iter(loc.values())).splitlines():
    if "|" in line and not line.startswith("#"):
        k, v = line.split("|", 1)
        L[k] = v
clean = lambda t: re.sub(r"\[[^\]]*\]", "", (t or "").replace("\\n", "\n")).strip()
tex = lambda t: (t or "").removeprefix("tex.")

# ---------- Catalogue des unités ----------
catname = {c["id"]: clean(L.get(c.get("descKey", ""), c.get("descKey"))) for c in C.get("category", []) if c.get("visible")}
ROLE = {"role_support": "Support", "role_tank": "Tank", "role_attacker": "Attaquant", "role_healer": "Soigneur", "role_capital": "Vaisseau amiral"}
AL = {1: "N", 2: "L", 3: "D"}
out = {"chars": {}, "ships": {}}
thumb2name = {}
for u in C.get("units", []):
    if u.get("rarity") != 7 or u.get("combatType") not in (1, 2):
        continue
    name = clean(L.get(u.get("nameKey"), u["baseId"]))
    thumb2name[tex(u.get("thumbnailName"))] = name
    if not u.get("obtainable"):
        continue
    cids = u.get("categoryId") or []
    rec = {"id": u["baseId"], "name": name, "img": tex(u.get("thumbnailName")), "al": AL.get(u.get("forceAlignment"), "N"),
           "role": next((ROLE[c] for c in cids if c in ROLE), None),
           "cats": sorted({catname[c] for c in cids if c in catname and not c.startswith(("role_", "alignment_"))})}
    if "role_capital" in cids:
        rec["cap"] = True
    out["chars" if u["combatType"] == 1 else "ships"][rec["id"]] = rec
if not out["chars"]:
    sys.exit("aucune unité trouvée")
units = {"updated": NOW, "version": ver, "chars": sorted(out["chars"].values(), key=lambda r: r["id"]),
         "ships": sorted(out["ships"].values(), key=lambda r: r["id"])}
save("units.json", units)
print("persos", len(units["chars"]), "vaisseaux", len(units["ships"]))

# ---------- Prérequis du Journey Guide ----------
REQ = {r["id"]: r for r in C.get("requirement", [])}
CHAL = {c["id"]: c for c in C.get("challenge", [])}
PRE = re.compile(r"PREREQ_(RELIC|STAR|GEAR|LEVEL|ERA_LEVEL)_(\d+)")


def is_prereq(c):
    return any(PRE.search(t.get("descKey", "")) for t in c.get("task", []))


def chals_from_req(rid, seen=None):
    seen = seen or set()
    if not rid or rid in seen or rid not in REQ:
        return []
    seen.add(rid)
    found = []
    for it in REQ[rid].get("requirementItem", []):
        i = it.get("id", "")
        if i in CHAL and is_prereq(CHAL[i]):
            found.append(i)
        elif i in REQ:
            found += chals_from_req(i, seen)
    return found


prereq_chals = [c for c in C.get("challenge", []) if is_prereq(c)]
journey = []
for g in C.get("unitGuideDefinition", []):
    uid = g.get("unitBaseId")
    if not uid:
        continue
    ids = chals_from_req(g.get("additionalActivationRequirementId")) or chals_from_req(g.get("recommendationRequirementId"))
    if not ids:  # repli : quêtes dont la récompense ou l'identifiant cite l'unité
        ids = [c["id"] for c in prereq_chals if uid in json.dumps(c.get("reward", [])) or c["id"].upper().endswith("_" + uid)]
    quests = []
    for cid in sorted(set(ids), key=lambda i: (CHAL[i].get("nameKey", ""), i)):
        c = CHAL[cid]
        reqs = []
        for t in c.get("task", []):
            m = PRE.search(t.get("descKey", ""))
            link = (t.get("actionLinkDef") or {}).get("link", "")
            b = re.search(r"base_id=([A-Z0-9_]+)", link)
            if m and b:
                reqs.append([b.group(1), {"RELIC": "R", "STAR": "S", "GEAR": "G", "LEVEL": "L", "ERA_LEVEL": "E"}[m.group(1)], int(m.group(2))])
        if reqs:
            quests.append({"name": clean(L.get(c.get("nameKey", ""), "")), "reqs": reqs})
    if quests:
        is_ship = uid in out["ships"]
        journey.append({"id": uid, "name": (out["ships"].get(uid) or out["chars"].get(uid) or {}).get("name") or clean(L.get(g.get("titleKey", ""), uid)),
                        "gl": bool(g.get("galacticLegend")), "cap": bool(out["ships"].get(uid, {}).get("cap")), "ship": is_ship,
                        "title": clean(L.get(g.get("titleKey", ""), "")), "quests": quests})
journey.sort(key=lambda j: (not j["gl"], not j["cap"], j["name"]))
save("journey.json", {"updated": NOW, "version": ver, "units": journey})
print("journey", len(journey), [(j["id"], sum(len(q["reqs"]) for q in j["quests"])) for j in journey if j["gl"] or j["cap"]])

# ---------- Datacrons du joueur ----------
if ALLY:
    try:
        p = post("/player", {"payload": {"allyCode": ALLY}, "enums": False})
        SETS = {s["id"]: s for s in C.get("datacronSet", [])}
        AB = {a["id"]: a for a in C.get("ability", [])}
        tagname = {}
        for cid, nm in catname.items():
            tagname.setdefault(cid.split("_", 1)[-1], nm)
        dcs = []
        for d in p.get("datacron", []):
            s = SETS.get(d.get("setId"), {})
            aff = []
            for a in d.get("affix", []):
                if a.get("abilityId"):
                    ab = AB.get(a["abilityId"], {})
                    icon = tex(a.get("scopeIcon"))
                    target = thumb2name.get(icon) or next((tagname[t] for t in reversed(a.get("tag", [])) if t in tagname), "") or {"lightside": "Light Side", "darkside": "Dark Side"}.get((a.get("tag") or [""])[-1], (a.get("tag") or [""])[-1].title())
                    aff.append({"k": "a", "icon": icon, "target": target, "txt": clean(L.get(ab.get("descKey", ""), "")).replace("{0}", target),
                                "relic": a.get("requiredRelicTier", 0)})
                else:
                    aff.append({"k": "s", "stat": a.get("statType"), "v": int(a.get("statValue") or 0)})
            dcs.append({"id": d.get("id"), "set": d.get("setId"), "setName": clean(L.get(s.get("displayName", ""), "")),
                        "icon": tex(s.get("icon")), "exp": int(s.get("expirationTimeMs") or 0), "focused": bool(d.get("focused")),
                        "lvl": len(d.get("affix", [])), "aff": aff})
        save(f"datacrons-{ALLY}.json", {"updated": NOW, "ally": ALLY, "datacrons": dcs})
        print("datacrons", len(dcs))
    except Exception as e:  # noqa: BLE001
        print("datacrons : erreur", e)
