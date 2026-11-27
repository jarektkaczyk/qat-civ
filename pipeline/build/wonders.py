"""wonders.json: the stadiums of the 2022 World Cup, the Al Zubarah World Heritage site and a short list of museums and
forts, each with its rule. Memorial and heritage sites are shown as quiet landmarks."""

from __future__ import annotations

import json
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web
from .infrastructure import Locator

REQUIRES = ["_world", "world.json", "qa_osm_hot", "qa_osm_overpass"]
PRODUCES = ["wonders.json"]

WC_WIKIDATA = {  # the eight stadiums of the 2022 FIFA World Cup, by Wikidata id
    "Q1186333": "Lusail Stadium", "Q1050220": "Al Bayt Stadium", "Q772988": "Khalifa International Stadium",
    "Q1048774": "Education City Stadium", "Q285531": "Al Janoub Stadium", "Q1134439": "Stadium 974",
    "Q401643": "Ahmad bin Ali Stadium", "Q39049425": "Al Thumama Stadium",
}
# Named sites of the HOT cultural-places export: OSM name -> (display name, kind, rule, note)
SITES = {
    "Al Zubara Fort": ("Al Zubarah Archaeological Site", "unesco", "unesco", "World Heritage property since 2013"),
    "Museum of Islamic Art": ("Museum of Islamic Art", "landmark", "museum", "Museum"),
    "National Museum of Qatar": ("National Museum of Qatar", "landmark", "museum", "Museum"),
    "Mathaf: Arab Museum of Modern Art": ("Mathaf: Arab Museum of Modern Art", "landmark", "museum", "Museum"),
    "Al Koot Fort": ("Al Koot Fort", "landmark", "fort", "Fort"),
    "Abdulrahman Bin Jassim Fort": ("Abdulrahman bin Jassim Fort", "landmark", "fort", "Fort"),
    "Zekreet Fort": ("Zekreet Fort", "landmark", "fort", "Fort"),
    "Kalet Al Rakay": ("Kalet Al Rakay", "landmark", "fort", "Fort"),
    "Al Jassasiya Petroglyphs": ("Al Jassasiya Petroglyphs", "landmark", "heritage", "Rock carvings"),
    "Murwab": ("Murwab", "landmark", "heritage", "Archaeological site"),
    "Pearl": ("Pearl Monument", "landmark", "monument", "Monument on the Corniche"),
}
MOTIF = {"unesco": "fort", "museum": "museum", "fort": "fort", "heritage": "fort", "monument": "obelisk"}
RULES = [
    {"id": "world_cup", "kind": "landmark", "text": "The eight stadiums of the 2022 FIFA World Cup, found in OpenStreetMap by their Wikidata ids."},
    {"id": "unesco", "kind": "unesco", "text": "Every UNESCO World Heritage property of Qatar: Al Zubarah Archaeological Site (2013)."},
    {"id": "museum", "kind": "landmark", "text": "The three national art and history museums: the Museum of Islamic Art, the National Museum of Qatar and Mathaf."},
    {"id": "fort", "kind": "landmark", "text": "The forts that the OpenStreetMap cultural-places export names and that stand in the Doha area or on a heritage trail: Al Koot, Abdulrahman bin Jassim, Zekreet and Kalet Al Rakay."},
    {"id": "heritage", "kind": "landmark", "text": "Two archaeological areas with rock carvings or Bronze Age settlement that the export names: Al Jassasiya and Murwab."},
    {"id": "monument", "kind": "landmark", "text": "The Pearl Monument on the Doha Corniche."},
]


def build() -> None:
    world = load_interim("_world")
    osm = load_interim("qa_osm_hot")
    ov = load_interim_payload("qa_osm_overpass")["data"]
    web = json.loads((Path(__file__).resolve().parents[2] / "web" / "data" / "world.json").read_text())
    web["zones"] = world["zones"]
    loc = Locator(web)
    out = []
    for el in ov["stadiums"]:
        t = el.get("tags", {})
        q = t.get("wikidata")
        if q not in WC_WIKIDATA:
            continue
        c = el.get("center") or {}
        at = loc.place(c["lon"], c["lat"])
        if not at:
            continue
        out.append({"id": f"wc_{q}", "name": WC_WIKIDATA[q], "short": WC_WIKIDATA[q], "kind": "landmark", "rule": "world_cup",
                    "rank": None, "curated": False, "motif": "ballpark", "metrics": {"record": "Venue of the 2022 FIFA World Cup"},
                    "ref": f"https://www.wikidata.org/wiki/{q}", "cells": None, **at})
    seen = set()
    for s in osm["sites"]:
        spec = SITES.get(s["name"])
        if not spec or spec[0] in seen:
            continue
        seen.add(spec[0])
        at = loc.place(s["lon"], s["lat"])
        if not at:
            continue
        out.append({"id": "site_" + s["id"].replace("/", "_"), "name": spec[0], "short": spec[0], "kind": spec[1],
                    "rule": spec[2], "rank": None, "curated": True, "motif": MOTIF[spec[2]], "metrics": {"record": spec[3]},
                    "ref": "https://www.openstreetmap.org/" + s["id"], "cells": None, **at})
    write_web("wonders.json", {
        "version": 1, "vintage": {"stadiums": "OpenStreetMap " + load_interim_payload("qa_osm_overpass")["vintage"][-10:],
                                  "sites": "OpenStreetMap, HOT export of 2026-11-04"},
        "sources": ["qa_osm_overpass", "qa_osm_hot"], "rules": RULES,
        "national": {"world_cup_stadiums": sum(1 for o in out if o["rule"] == "world_cup"), "unesco_properties": 1},
        "wonders": out,
    })
    print(f"    {len(out)} landmarks")


def check(web_dir):
    p = Path(web_dir) / "wonders.json"
    if not p.exists():
        return [("NOTE", "wonders.json missing")]
    d = json.loads(p.read_text())
    out = [("PASS", f"wonders: {len(d['wonders'])} landmarks")]
    n = sum(1 for w in d["wonders"] if w["rule"] == "world_cup")
    if n != 8:
        out.append(("WARN", f"{n} of the 8 World Cup stadiums were found"))
    return out
