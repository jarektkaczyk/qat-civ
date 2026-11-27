"""resources.json: power plants of 100 MW or more, and the gas and oil sites, on the hexes that hold them."""

from __future__ import annotations

import json
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .infrastructure import Locator, map_projection

REQUIRES = ["_world", "world.json", "qa_wri_gppd", "qa_osm_overpass"]
PRODUCES = ["resources.json"]

TYPES = [
    {"id": "gas_plant", "name": "Gas-fired power plant", "category": "energy", "emoji": "G", "icon": "r-gas_plant",
     "color": "#8a4a10", "unit": "MW", "description": "Power plants of 100 MW or more that burn natural gas. The value is the capacity.",
     "source": "qa_wri_gppd"},
    {"id": "solar_plant", "name": "Solar power plant", "category": "energy", "emoji": "S", "icon": "r-solar",
     "color": "#c79a1c", "unit": "MW", "description": "Solar plants of 100 MW or more. The value is the capacity.",
     "source": "qa_osm_overpass"},
]
RULES = {"plants": "Rule: every power plant of Qatar of 100 MW or more in the WRI Global Power Plant Database v1.3.0 (2021), "
                   "plus the plants that OpenStreetMap maps with a capacity tag and that the database lacks (Umm Al Houl, "
                   "the Al Kharsaah, Ras Laffan and Mesaieed solar plants). Plants of other countries in the window are left out."}
# OSM plants Qatar-side, by name -> (type, MW, status note)
OSM_PLANTS = {
    "Umm Al Houl Power Plant": ("gas_plant", None),
    "Al Kharsaah Solar Power Project": ("solar_plant", None),
    "Ras Laffan Solar Power Project": ("solar_plant", None),
    "Mesaieed Solar Power Project": ("solar_plant", None),
}


def mw(tag):
    if not tag:
        return None
    try:
        return float(str(tag).lower().replace("mw", "").strip())
    except ValueError:
        return None


def build() -> None:
    world = load_interim("_world")
    gp = load_interim("qa_wri_gppd")
    ovp = load_interim_payload("qa_osm_overpass")
    web = json.loads((Path(__file__).resolve().parents[2] / "web" / "data" / "world.json").read_text())
    web["zones"] = world["zones"]
    loc = Locator(web)
    items = []
    seen = []
    for p in gp["plants"]:
        if p["mw"] < 100:
            continue
        at = loc.place(p["lon"], p["lat"])
        if not at:
            continue
        seen.append((p["lon"], p["lat"]))
        items.append({"id": f"gppd:{p['gppd_id']}", "type": "gas_plant", "name": p["name"].replace(" Power Plant", " power plant"),
                      "value": p["mw"], "status": "operating", "operator": p["owner"], "detail": "Operating", "year": p["year"],
                      "ref": "https://datasets.wri.org/dataset/globalpowerplantdatabase", **at})
    names = {}
    for el in ovp["data"]["power"]:
        t = el.get("tags", {})
        nm = t.get("name:en") or t.get("name")
        if nm in OSM_PLANTS and nm not in names:
            c = el.get("center") or {}
            out = mw(t.get("plant:output:electricity") or t.get("generator:output:electricity"))
            names[nm] = (c.get("lon"), c.get("lat"), out, el["type"], el["id"])
    for nm, (lon, lat, out, typ, oid) in names.items():
        at = loc.place(lon, lat)
        if not at or out is None or out < 100:
            continue
        items.append({"id": f"osm:{typ}/{oid}", "type": OSM_PLANTS[nm][0], "name": nm.replace(" Power Plant", " power plant")
                      .replace(" Power Project", " power plant"), "value": out, "status": "operating", "operator": None,
                      "detail": "Operating", "year": None, "ref": f"https://www.openstreetmap.org/{typ}/{oid}", **at})
    items.sort(key=lambda i: -i["value"])
    total = {}
    for i in items:
        d = total.setdefault(i["type"], {"count": 0, "value": 0.0, "unit": "MW"})
        d["count"] += 1
        d["value"] += i["value"]
    write_web("resources.json", {
        "version": 1, "vintage": {"plants": "WRI GPPD v1.3.0 (2021) and OpenStreetMap " + ovp["vintage"][-10:]},
        "sources": ["qa_wri_gppd", "qa_osm_overpass"], "types": TYPES, "items": items,
        "summary": {"note": "Totals cover the mapped sites only.", "national": total, "states": {}},
        "rules": RULES,
    })
    print(f"    {len(items)} items")


def check(web_dir):
    p = Path(web_dir) / "resources.json"
    if not p.exists():
        return [("NOTE", "resources.json missing")]
    d = json.loads(p.read_text())
    out = [("PASS", f"resources: {len(d['items'])} items")]
    ids = {t["id"] for t in d["types"]}
    for it in d["items"]:
        if it["type"] not in ids:
            out.append(("FAIL", f"resource {it['id']} has an unknown type"))
    return out
