"""WRI Global Power Plant Database v1.3.0: the power plants of Qatar (name, capacity, fuel, position)."""

from __future__ import annotations

import csv
import io
import zipfile

from ..core.source import Source, SourceInfo

URL = "https://wri-dataportal-prod.s3.amazonaws.com/manual/global_power_plant_database_v_1_3.zip"
ZIP = "global_power_plant_database_v_1_3.zip"


class QaWriGppd(Source):
    info = SourceInfo(
        id="qa_wri_gppd",
        title="Global Power Plant Database v1.3.0 (Qatar)",
        publisher="World Resources Institute",
        homepage="https://datasets.wri.org/dataset/globalpowerplantdatabase",
        license="CC BY 4.0. World Resources Institute, Global Power Plant Database v1.3.0 (2021)",
        description="Power plants with capacity in megawatts, fuel and position, as compiled by WRI in 2021. "
        "Plants built since then come from OpenStreetMap.",
        used_for=["Power plants on the map"],
    )

    def fetch(self, force=False):
        self.download(URL, ZIP, force=force, expect_binary=True)

    def process(self):
        with zipfile.ZipFile(self.raw_dir / ZIP) as zf:
            name = next(n for n in zf.namelist() if n.endswith("global_power_plant_database.csv"))
            rows = list(csv.DictReader(io.StringIO(zf.read(name).decode("utf-8"))))
        plants = [{"name": r["name"], "mw": float(r["capacity_mw"]), "fuel": r["primary_fuel"],
                   "lat": float(r["latitude"]), "lon": float(r["longitude"]),
                   "year": int(float(r["commissioning_year"])) if r["commissioning_year"] else None,
                   "owner": r["owner"] or None, "gppd_id": r["gppd_idnr"]} for r in rows if r["country"] == "QAT"]
        print(f"    {len(plants)} plants in Qatar")
        return {"vintage": "WRI Global Power Plant Database v1.3.0 (2021)", "_files": [ZIP], "plants": plants}
