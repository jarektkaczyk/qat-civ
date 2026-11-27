"""OpenStreetMap features that the HOT exports leave out, through the Overpass API: metro and tram lines and their
stops, stadiums, power plants and the Ras Laffan port and industrial area."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse

from ..core.source import Source, SourceInfo

ENDPOINT = "https://overpass-api.de/api/interpreter"
BBOX = "24.3,50.5,26.4,51.9"
QUERIES = {
    "transit": f'[out:json][timeout:120];(way["railway"~"^(subway|light_rail|tram)$"]({BBOX});'
               f'rel["route"~"^(subway|light_rail|tram)$"]({BBOX}););out tags geom;',
    "transit_stops": f'[out:json][timeout:120];(node["railway"="station"]["station"~"subway|light_rail"]({BBOX});'
                     f'node["railway"="tram_stop"]({BBOX});node["public_transport"="station"]["subway"="yes"]({BBOX}););out tags;',
    "stadiums": f'[out:json][timeout:120];(nwr["leisure"="stadium"]["name"]({BBOX}););out tags center;',
    "power": f'[out:json][timeout:120];(nwr["power"="plant"]({BBOX});nwr["power"="generator"]["generator:source"="solar"]'
             f'["name"]({BBOX}););out tags center;',
    "ras_laffan": '[out:json][timeout:120];(nwr["landuse"~"^(industrial|port)$"](25.82,51.38,26.02,51.68);'
                  'nwr["harbour"="yes"](25.82,51.38,26.02,51.68);nwr["waterway"="dock"](25.82,51.38,26.02,51.68);'
                  'nwr["man_made"~"^(pier|breakwater)$"](25.82,51.38,26.02,51.68););out tags geom;',
}


class QaOsmOverpass(Source):
    info = SourceInfo(
        id="qa_osm_overpass",
        title="OpenStreetMap (Overpass API): metro and tram lines, stadiums, power plants",
        publisher="OpenStreetMap contributors",
        homepage="https://www.openstreetmap.org/",
        license="ODbL 1.0 (Open Database License). (c) OpenStreetMap contributors",
        description="Doha Metro, Lusail tram and Education City tram lines with their route relations, the stadiums "
        "(including the 2022 World Cup venues) and power plants.",
        used_for=["Metro and tram lines and stops", "Stadium markers", "Power plants"],
    )

    def fetch(self, force=False):
        # The public server answers 429 (slot limit) and 5xx (busy) in bursts: wait and retry, one query at a time.
        for key, q in QUERIES.items():
            for attempt in range(8):
                try:
                    self.download(f"{ENDPOINT}?data={urllib.parse.quote(q)}", f"{key}.json", force=force)
                    break
                except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as exc:
                    code = getattr(exc, "code", None)
                    if (code is not None and code not in (429, 502, 503, 504)) or attempt == 7:
                        raise
                    print(f"      Overpass busy ({code or type(exc).__name__}); waiting {30 * (attempt + 1)} s")
                    time.sleep(30 * (attempt + 1))
            time.sleep(10)

    def process(self):
        out = {}
        stamps = []
        have = []
        for key in QUERIES:
            if not (self.raw_dir / f"{key}.json").exists():
                out[key] = []  # not fetched yet (the public server was busy): the layers that need it skip it
                continue
            have.append(f"{key}.json")
            d = json.loads((self.raw_dir / f"{key}.json").read_text(encoding="utf-8"))
            out[key] = d["elements"]
            stamps.append(d.get("osm3s", {}).get("timestamp_osm_base", ""))
        print("    " + ", ".join(f"{len(v)} {k}" for k, v in out.items()))
        return {"vintage": f"OpenStreetMap via Overpass, base {max(stamps)[:10]}",
                "_files": have, **out}
