"""WorldPop Global2 R2025A: population per 3 arc-second pixel (about 90 m) for Qatar, constrained to built-up pixels."""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from ._raster import read_window

BASE = "https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A"
YEARS = list(range(2015, 2026))


def url(year):
    return f"{BASE}/{year}/QAT/v1/100m/constrained/qat_pop_{year}_CN_100m_R2025A_v1.tif"


def file(year):
    return f"qat_pop_{year}_CN_100m_R2025A_v1.tif"


class QaWorldPop(Source):
    info = SourceInfo(
        id="qa_worldpop",
        title="WorldPop Global2 R2025A population counts, Qatar",
        publisher="WorldPop, University of Southampton",
        homepage="https://www.worldpop.org/",
        license="CC BY 4.0. WorldPop (www.worldpop.org), School of Geography and Environmental Science, "
        "University of Southampton",
        description="Modelled residents per pixel (3 arc-seconds, about 90 m by 83 m) for every year 2015 to 2025, "
        "constrained to built-up pixels and adjusted to national totals. Each hex adds the pixels inside it.",
        used_for=["Population density below zone level", "Population change 2015-2025", "Population over time"],
    )

    def fetch(self, force=False):
        for y in YEARS:
            self.download(url(y), file(y), force=force, expect_binary=True)

    def process(self):
        out = {}
        geo = None
        for y in YEARS:
            w = read_window((self.raw_dir / file(y)).read_bytes(), 0, 0, 10000, 10000)
            geo = geo or w["geo"]
            nd = w["nodata"]
            cells = [[r, c, round(v, 2)] for r, row in enumerate(w["rows"]) for c, v in enumerate(row)
                     if v != nd and v > 0.005]
            out[str(y)] = cells
            print(f"    {y}: {len(cells)} pixels, {sum(c[2] for c in cells):,.0f} people")
        return {"vintage": "WorldPop Global2 R2025A v1, constrained, 2015 to 2025",
                "_files": [file(y) for y in YEARS],
                "geo": geo, "years": out}
