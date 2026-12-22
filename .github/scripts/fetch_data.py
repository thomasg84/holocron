"""Récupère le catalogue swgoh.gg (persos, vaisseaux, prérequis GL) pour Holocron.

Exécuté chaque nuit par GitHub Actions ; écrit des fichiers JSON compacts dans data/.
"""
import json, os, sys, urllib.request, datetime

UA = {"User-Agent": "Holocron/1.0 (+https://thomasg84.github.io/holocron/)", "Accept": "application/json"}
PRE = "https://game-assets.swgoh.gg/textures/tex."


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def img(u):
    i = u.get("image") or ""
    return i[len(PRE):-4] if i.startswith(PRE) and i.endswith(".png") else i


def unit(u):
    return {"id": u["base_id"], "name": u.get("name"), "img": img(u), "role": u.get("role"),
            "al": (u.get("alignment") or "N")[0], "cats": u.get("categories") or [],
            **({"cap": True} if u.get("capital_ship") or "Capital Ship" in (u.get("role") or "") else {}),
            **({"ship": u["ship"]} if u.get("ship") else {})}


def write(name, obj):
    with open(os.path.join("data", name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


os.makedirs("data", exist_ok=True)
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
errors = []
try:
    chars = get("https://swgoh.gg/api/characters/")
    ships = get("https://swgoh.gg/api/ships/")
    write("units.json", {"updated": now, "chars": [unit(u) for u in chars], "ships": [unit(u) for u in ships]})
    probe = {"ship_keys": sorted(ships[0].keys()), "ship_sample": {k: ships[0][k] for k in ships[0] if k not in ("description",)}}
except Exception as e:  # noqa: BLE001
    errors.append(f"units: {e}")
    probe = {}

try:
    gl = get("https://swgoh.gg/api/gl-checklist/")
    write("gl.json", {"updated": now, "data": gl})
except Exception as e:  # noqa: BLE001
    errors.append(f"gl-checklist: {e}")

# Sonde temporaire : structure des datacrons et des vaisseaux d'un profil (à retirer ensuite)
if os.environ.get("PROBE_ALLY"):
    try:
        p = get(f"https://swgoh.gg/api/player/{os.environ['PROBE_ALLY']}/")
        probe["datacrons"] = (p.get("datacrons") or [])[:2]
        probe["player_ship"] = next((u["data"] for u in p["units"] if u["data"].get("combat_type") == 2), None)
        probe["player_keys"] = sorted(p.get("data", {}).keys())
    except Exception as e:  # noqa: BLE001
        errors.append(f"probe: {e}")
    write("_probe.json", probe)

if errors:
    print("ERREURS:\n" + "\n".join(errors))
    write("_errors.json", {"at": now, "errors": errors})
    if not os.path.exists("data/units.json"):
        sys.exit(1)
elif os.path.exists("data/_errors.json"):
    os.remove("data/_errors.json")
