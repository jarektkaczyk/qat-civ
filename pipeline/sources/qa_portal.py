"""State of Qatar Open Data portal (data.gov.qa, Opendatasoft): zone tables of the Planning and Statistics Authority
and KAHRAMAA. All datasets here are licensed CC BY 4.0."""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

BASE = "https://www.data.gov.qa/api/explore/v2.1/catalog/datasets"
DATASETS = {
    "zone_population": "population-area-and-population-density-per-square-kilometers-by-zone",
    "electricity": "electricity-total-consumption-by-zone-number",
    "water": "water-total-consumption-by-zone-number",
}


class QaPortal(Source):
    info = SourceInfo(
        id="qa_portal",
        title="State of Qatar Open Data portal: zone tables",
        publisher="Planning and Statistics Authority and KAHRAMAA (Qatar General Electricity and Water Corporation), "
        "through data.gov.qa",
        homepage="https://www.data.gov.qa/",
        license="CC BY 4.0 (Creative Commons Attribution)",
        description="Population, area and density by zone for 2014 to 2019 (annual estimates), and electricity (kWh) "
        "and water (m3) use by zone for 2021 to 2025, each as published on the portal.",
        used_for=["Zone population change 2014-2019", "Electricity and water use by zone"],
    )

    def _path(self, key):
        return f"{DATASETS[key]}.json"

    def fetch(self, force=False):
        for key, ds in DATASETS.items():
            self.download(f"{BASE}/{ds}/exports/json", self._path(key), force=force)
            self.download(f"{BASE}/{ds}", f"{ds}.metas.json", force=force)

    def _rows(self, key):
        return json.loads((self.raw_dir / self._path(key)).read_text(encoding="utf-8"))

    def process(self):
        pop = {}
        for r in self._rows("zone_population"):
            z = int(r["number_of_zone"])
            pop.setdefault(str(z), {})[r["year"]] = r["population"]
        series = {}
        for key, field in (("electricity", "electricity_kwh"), ("water", "water_m3")):
            for r in self._rows(key):
                series.setdefault(str(int(r["zone_number"])), {}).setdefault(field, {})[r["year"]] = r["value"]
        mods = {}
        for key, ds in DATASETS.items():
            m = json.loads((self.raw_dir / f"{ds}.metas.json").read_text(encoding="utf-8"))["metas"]["default"]
            mods[key] = (m.get("modified") or "")[:10]
        files = [self._path(k) for k in DATASETS] + [f"{ds}.metas.json" for ds in DATASETS.values()]
        return {
            "vintage": f"data.gov.qa: zone population 2014-2019; electricity and water 2021-2025 "
                       f"(portal copies modified {mods['zone_population']} and {mods['electricity']})",
            "_files": files,
            "population": pop,
            "utilities": series,
            "modified": mods,
        }
