"""ERA5-Land daily maximum temperature, June to August 2015 to 2025, on a 0.2 degree lattice over Qatar (Open-Meteo)."""

from __future__ import annotations

import json
import time
import urllib.error

from ..core.source import Source, SourceInfo

API = "https://archive-api.open-meteo.com/v1/archive"
LATS = [round(24.4 + 0.2 * k, 1) for k in range(10)]  # 24.4 to 26.2
LONS = [round(50.7 + 0.2 * k, 1) for k in range(5)]  # 50.7 to 51.5 (0.1 degree is ERA5-Land's own grid; 0.2 keeps the
POINTS = [(la, lo) for la in LATS for lo in LONS]  # request weight under the free limit)
YEARS = list(range(2015, 2026))


class QaClimate(Source):
    info = SourceInfo(
        id="qa_climate",
        title="ERA5-Land daily maximum temperature (Open-Meteo archive)",
        publisher="Copernicus Climate Change Service (ERA5-Land), served by Open-Meteo.com",
        homepage="https://open-meteo.com/en/docs/historical-weather-api",
        license="Copernicus licence for ERA5-Land (CC BY 4.0 with attribution: 'Generated using Copernicus Climate "
        "Change Service information'); Open-Meteo.com serves it through a free endpoint that is for non-commercial use only; the data itself is CC BY 4.0, "
        "and a commercial rebuild needs a paid Open-Meteo plan or the Copernicus Climate Data Store.",
        description="Daily maximum air temperature at 2 m for June to August of 2015 to 2025, at the points of a "
        "0.2 degree lattice (ERA5-Land itself is 0.1 degree, about 9 km). Hot days are the days a point reaches "
        "45 C or more; the map spreads each point over the hexes nearest to it.",
        used_for=["Hot days per year", "Summer daily maximum"],
    )

    def _file(self, y):
        return f"era5land_tmax_jja{y}.json"

    def fetch(self, force=False):
        # Open-Meteo weights a request by locations x days: stay under the free hourly limit and wait on 429.
        lat = ",".join(str(la) for la, _ in POINTS)
        lon = ",".join(str(lo) for _, lo in POINTS)
        for y in YEARS:
            url = (f"{API}?latitude={lat}&longitude={lon}&start_date={y}-06-01&end_date={y}-08-31"
                   f"&daily=temperature_2m_max&models=era5_land&timezone=UTC")
            for attempt in range(10):
                try:
                    self.download(url, self._file(y), force=force)
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code != 429 or attempt == 9:
                        raise
                    print(f"      Open-Meteo limit reached; waiting {300} s")
                    time.sleep(300)

    def process(self):
        per = {p: {} for p in POINTS}
        for y in YEARS:
            res = json.loads((self.raw_dir / self._file(y)).read_text())
            for p, r in zip(POINTS, res if isinstance(res, list) else [res]):
                v = [x for x in r["daily"]["temperature_2m_max"] if x is not None]
                if len(v) > 0.9 * len(r["daily"]["time"]):
                    per[p][y] = (sum(x >= 45 for x in v), sum(x >= 40 for x in v), sum(v) / len(v), r.get("elevation"))
        pts = []
        for (la, lo), ys in per.items():
            if len(ys) < len(YEARS):
                continue  # sea point: ERA5-Land has no data
            n = len(ys)
            pts.append({
                "lat": la, "lon": lo,
                "hot45": round(sum(v[0] for v in ys.values()) / n, 1),
                "hot40": round(sum(v[1] for v in ys.values()) / n, 1),
                "summer_tmax": round(sum(v[2] for v in ys.values()) / n, 1),
            })
        print(f"    {len(pts)} land points of {len(POINTS)}")
        return {"vintage": f"ERA5-Land daily maximum temperature, summers {YEARS[0]}-{YEARS[-1]}",
                "_files": [self._file(y) for y in YEARS], "points": pts}
