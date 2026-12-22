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


def get(path, timeout=120):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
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
    if any(str(r.get("skillId", "")).startswith("leaderskill") for r in u.get("skillReference", [])):
        rec["lead"] = True
    out["chars" if u["combatType"] == 1 else "ships"][rec["id"]] = rec
if not out["chars"]:
    sys.exit("aucune unité trouvée")
units = {"updated": NOW, "version": ver, "chars": sorted(out["chars"].values(), key=lambda r: r["id"]),
         "ships": sorted(out["ships"].values(), key=lambda r: r["id"])}
save("units.json", units)
print("persos", len(units["chars"]), "vaisseaux", len(units["ships"]), "chefs", sum(1 for r in units["chars"] if r.get("lead")))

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
        # noms lisibles des stats (secours pour les types que l'appli ne connaît pas)
        statNames = {}
        try:
            us = get("/enums").get("UnitStat", {})
            inv = {v: k for k, v in us.items()}
            for d in dcs:
                for a in d["aff"]:
                    n = inv.get(a.get("stat")) if a["k"] == "s" else None
                    if n:
                        statNames[a["stat"]] = re.sub(r"^UNIT_?STAT_?", "", n, flags=re.I).replace("_", " ").title()
        except Exception as e:  # noqa: BLE001
            print("enums : erreur", e)
        save(f"datacrons-{ALLY}.json", {"updated": NOW, "ally": ALLY, "statNames": statNames, "datacrons": dcs})
        print("statNames", statNames)
        print("datacrons", len(dcs))
    except Exception as e:  # noqa: BLE001
        print("datacrons : erreur", e)

# ---------- Photo quotidienne du roster (B4) ----------
STATS_URL = os.environ.get("STATS", "http://localhost:3223")
MODSTAT = {1: "Health", 5: "Speed", 16: "Critical Damage", 17: "Potency", 18: "Tenacity", 28: "Protection",
           41: "Offense", 42: "Defense", 48: "Offense", 49: "Defense", 52: "Accuracy", 53: "Critical Chance",
           54: "Critical Avoidance", 55: "Health", 56: "Protection"}
MODPCT = {16, 17, 18, 48, 49, 52, 53, 54, 55, 56}


def mod_stat(s):
    st = (s or {}).get("stat") or {}
    sid = st.get("unitStatId")
    v = float(st.get("statValueDecimal") or 0)
    if sid in MODPCT:
        disp = f"{v / 100:.2f}".rstrip("0").rstrip(".") + "%"
    else:
        disp = str(int(v // 10000)) if sid == 5 else f"{v / 10000:.0f}"
    return [MODSTAT.get(sid, f"Stat {sid}"), disp]


def calc_stats(player):
    """Stats et PG calculés par swgoh-stats (calculateur de Crinolo). None si le service n'est pas joignable."""
    body = json.dumps([player]).encode()
    for _ in range(60):
        try:
            req = urllib.request.Request(STATS_URL + "/api?flags=gameStyle,calcGP,statIDs", data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)[0]
        except Exception as e:  # noqa: BLE001
            print("attente de swgoh-stats…", str(e)[:120])
            time.sleep(10)
    return None


if ALLY:
    try:
        p = post("/player", {"payload": {"allyCode": ALLY}, "enums": False})
        UDEF = {}
        for u in C.get("units", []):
            if u.get("rarity") == 7:
                UDEF[u["baseId"]] = u
        SK = {s["id"]: s for s in C.get("skill", [])}
        AB = {a["id"]: a for a in C.get("ability", [])}
        SM = {m["id"]: m for m in C.get("statMod", [])}
        GLS = {j["id"] for j in journey if j["gl"]}
        cs = calc_stats(p)
        withstats = bool(cs)
        byid = {}
        if cs:
            for ru in cs.get("rosterUnit", []):
                byid[ru.get("id")] = ru
        units_out = []
        for ru in p.get("rosterUnit", []):
            bid = ru["definitionId"].split(":")[0]
            d = UDEF.get(bid, {})
            meta_u = out["chars"].get(bid) or out["ships"].get(bid) or {}
            ct = d.get("combatType") or (2 if bid in out["ships"] else 1)
            have = {s["id"]: s.get("tier", -1) for s in ru.get("skill", [])}
            ab = []
            z = o = 0
            for ref in d.get("skillReference", []) + [r for c in d.get("crew", []) for r in c.get("skillReference", [])]:
                sk = SK.get(ref.get("skillId"))
                if not sk:
                    continue
                tiers = sk.get("tier", [])
                cur = have.get(sk["id"], -2)  # niveau = tier + 2 ; absent = niveau 1
                isz = any(t.get("isZetaTier") for t in tiers)
                iso = any(t.get("isOmicronTier") for t in tiers)
                zl = any(t.get("isZetaTier") for i, t in enumerate(tiers) if i <= cur)
                ol = any(t.get("isOmicronTier") for i, t in enumerate(tiers) if i <= cur)
                z += zl
                o += ol
                ab.append({"n": clean(L.get(AB.get(sk.get("abilityReference"), {}).get("nameKey", ""), sk["id"])),
                           "t": max(cur + 2, 1), "m": len(tiers) + 1, "z": isz, "zl": zl, "o": iso, "ol": ol})
            mods = []
            for m in ru.get("equippedStatMod", []):
                dm = SM.get(m.get("definitionId"), {})
                did = str(m.get("definitionId", "000"))
                mods.append({"slot": dm.get("slot") or int(did[2]) + 1, "set": int(dm.get("setId") or did[0]),
                             "rar": dm.get("rarity") or int(did[1]), "lvl": m.get("level"), "tier": m.get("tier"),
                             "pri": mod_stat(m.get("primaryStat")),
                             "sec": [mod_stat(s) + [s.get("statRolls") or 1] for s in m.get("secondaryStat", [])]})
            mods.sort(key=lambda x: x["slot"])
            rel = (ru.get("relic") or {}).get("currentTier")
            gear = ru.get("currentTier") or 1
            st = {}
            gp = 0
            c = byid.get(ru.get("id"))
            if c:
                fin = (c.get("stats") or {}).get("final", {})
                for k in ("1", "5", "6", "7", "28", "16", "17", "18", "14", "15", "8", "9"):
                    if k in fin:
                        v = fin[k] * (100 if k in ("14", "15", "8", "9") else 1)
                        st[k] = round(v, 4)
                gp = int(c.get("gp") or 0)
            units_out.append({"id": bid, "name": meta_u.get("name") or bid, "ct": ct, "stars": ru.get("currentRarity"),
                              "lvl": ru.get("currentLevel"), "gear": gear,
                              "relic": rel - 2 if gear >= 13 and rel is not None and rel >= 2 else None, "era": 0, "gp": gp,
                              "gl": bid in GLS or "galactic_legend" in (d.get("categoryId") or []),
                              "ult": bool(ru.get("purchasedAbilityId")), "z": z, "o": o, "ab": ab, "st": st, "mods": mods})
        units_out.sort(key=lambda u: u["id"])
        pstat = {s.get("nameKey"): int(s.get("value") or 0) for s in p.get("profileStat", [])}
        gp = pstat.get("STAT_GALACTIC_POWER_ACQUIRED_NAME") or sum(u["gp"] for u in units_out)
        pr = p.get("playerRating") or {}
        player = {"name": p.get("name"), "ally": int(ALLY), "gp": gp,
                  "cgp": pstat.get("STAT_CHARACTER_GALACTIC_POWER_ACQUIRED_NAME"),
                  "sgp": pstat.get("STAT_SHIP_GALACTIC_POWER_ACQUIRED_NAME"), "guild": p.get("guildName"),
                  "league": (pr.get("playerRankStatus") or {}).get("leagueId"),
                  "sr": (pr.get("playerSkillRating") or {}).get("skillRating"), "updated": NOW}
        if withstats:
            # une unité par ligne : petits écarts dans l'historique git
            with open(os.path.join("data", f"player-{ALLY}.json"), "w", encoding="utf-8") as f:
                f.write('{"updated":%s,"source":"comlink","player":%s,"units":[\n' % (json.dumps(NOW), json.dumps(player, ensure_ascii=False)))
                f.write(",\n".join(json.dumps(u, ensure_ascii=False, separators=(",", ":")) for u in units_out))
                f.write("\n]}\n")
        else:
            print("roster : stats indisponibles, photo du roster non écrite")
        # point d'historique quotidien
        chars_ = [u for u in units_out if u["ct"] == 1]
        m15 = sum(1 for u in chars_ for m in u["mods"] if not (m["slot"] == 3 and m["pri"][0] == "Speed")
                  and any(s[0] == "Speed" and float(s[1]) >= 15 for s in m["sec"]))
        pt = {"t": int(time.time() * 1000), "gp": gp, "r7": sum(1 for u in chars_ if (u["relic"] or -1) >= 7),
              "gl": sum(1 for u in chars_ if u["gl"]), "m15": m15}
        hp = os.path.join("data", f"history-{ALLY}.json")
        try:
            hist = json.load(open(hp, encoding="utf-8")).get("points", [])
        except Exception:  # noqa: BLE001
            hist = []
        day = time.strftime("%Y-%m-%d", time.gmtime(pt["t"] / 1000))
        hist = [h for h in hist if time.strftime("%Y-%m-%d", time.gmtime(h["t"] / 1000)) != day] + [pt]
        save(f"history-{ALLY}.json", {"updated": NOW, "ally": ALLY, "points": hist[-800:]})
        print("roster", len(units_out), "unités, stats", withstats, "| point", pt)
        for u in units_out:
            if u["id"] in ("GLREY", "JEDIMASTERKENOBI", "SUPREMELEADERKYLOREN", "BADBATCHHUNTER", "COMMANDERLUKESKYWALKER"):
                print("  ", u["id"], u["stars"], u["gear"], u["relic"], "z", u["z"], "o", u["o"], "gp", u["gp"], "st", u["st"].get("5"), u["st"].get("1"),
                      "mods", [(m["slot"], m["set"], m["rar"], m["pri"], m["sec"][:2]) for m in u["mods"][:2]])
        print("PG calculé", sum(u["gp"] for u in units_out), "PG profil", gp)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print("roster : erreur", e)
